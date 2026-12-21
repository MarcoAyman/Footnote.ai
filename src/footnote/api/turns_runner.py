"""The query pipeline Q0-Q10 and the background turn runner (P4-D).

`run_query` composes retrieve/ (P4-A), answer/ (P4-B) and memory/ (P4-C) and is shared by the turn runner,
POST /ask, `footnote ask` and the eval run (stateless when `req.session_id` is None: no DB writes, no memory).
`TurnRunner` executes stored turns in a thread pool (`api.turn_workers`), one session strictly in seq order, writes
one encrypted trace per stage (traces.insert: summary = counts/codes from rec.input/output/notes, payload = the full
StageRecord) and finishes the turn row (turns.finish) last, so a poller sees a final status only with its traces.

Exception text never reaches a record, a clear column or a log line: stages note `exception:<TypeName>` only.
"""

from __future__ import annotations

import heapq
import logging
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Self

from footnote.api.errors import MESSAGES
from footnote.api.schemas import Memory, MemoryNote, Turn, TurnError
from footnote.retrieve.model import (
    QUERY_STAGES,
    ArmName,
    ArmResult,
    Citation,
    CompactionResult,
    FiltersDetail,
    FuseDetail,
    GenerateDetail,
    HistoryTurn,
    IntakeDetail,
    Note,
    Passage,
    PromptDetail,
    QueryCode,
    QueryFailure,
    QueryRequest,
    QueryResult,
    RefusalDecision,
    RefuseDetail,
    SearchDetail,
    SelectDetail,
    StoreDetail,
    TokenEstimate,
    VerifyDetail,
)
from footnote.runs.stage import StageTimer
from footnote.settings import Settings, get_settings
from footnote.types import (
    ErrorCode,
    StageRecord,
    StageStatus,
    StageSubject,
    TurnOutcome,
    TurnStatus,
    utc_now_iso,
)

log = logging.getLogger("footnote.api")

_ERROR_TEXT = {
    "interrupted": "The server restarted while this turn was running.",
    "schema_failed": "The model did not return a valid answer.",
}
_STORE_INDEX = 10


# --- stage plumbing ---------------------------------------------------------------------------------


def _counts(d: dict[str, Any]) -> dict[str, Any]:
    """Only numbers and flags may reach the clear `traces.summary`."""
    return {k: v for k, v in d.items() if isinstance(v, (int, float, bool)) or v is None}


class _Flow:
    """Collects the StageRecords of one query and hands each to `on_stage` as soon as it ends."""

    def __init__(self, on_stage: Callable[[StageRecord], None] | None) -> None:
        self.recs: dict[int, StageRecord] = {}
        self._on_stage = on_stage

    def emit(self, rec: StageRecord) -> None:
        self.recs[rec.index] = rec
        if self._on_stage is not None:
            self._on_stage(rec)

    def stage(self, index: int) -> _Emit:
        return _Emit(self, index)

    def skip_rest(self, upto: int = 9) -> None:
        for spec in QUERY_STAGES:
            if spec.index <= upto and spec.index not in self.recs:
                self.emit(
                    StageRecord(
                        index=spec.index,
                        name=spec.name,
                        status=StageStatus.SKIPPED,
                        started_at=utc_now_iso(),
                        ms=0,
                    )
                )

    def ordered(self) -> list[StageRecord]:
        return [self.recs[i] for i in sorted(self.recs)]


class _Emit(StageTimer):
    """StageTimer that emits its record when it ends; a QueryFailure becomes a failed stage with its code."""

    def __init__(self, flow: _Flow, index: int) -> None:
        super().__init__(index, QUERY_STAGES[index].name)
        self._flow = flow

    def __enter__(self) -> Self:
        super().__enter__()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if isinstance(exc, QueryFailure):
            self._ms = int((time.perf_counter() - self._t0) * 1000)
            self.status = StageStatus.FAILED
            self.notes.append((exc.note or exc.code).value)
            self._finish()
            return False
        return super().__exit__(exc_type, exc, tb)

    def _finish(self) -> None:
        self._flow.emit(self.record)

    def set_detail(self, model: Any) -> None:
        self.detail = model.model_dump(mode="json")


# --- run_query --------------------------------------------------------------------------------------


@dataclass
class _Prep:
    """Q5 + Q6 for one target: the selection, the messages, the budget and the estimate."""

    passages: list[Passage]
    messages: list[dict[str, Any]]
    budget: Any
    estimate: TokenEstimate


def run_query(
    req: QueryRequest,
    *,
    conn: Any,
    keys: Any,
    settings: Settings,
    on_stage: Callable[[StageRecord], None] | None = None,
    until: str | None = None,
) -> QueryResult:
    """Q0..Q9 (Q10 belongs to the runner). Every stage yields a StageRecord (index/name per QUERY_STAGES, detail per
    STAGE_DETAIL) passed to `on_stage` as soon as it ends; a refusal or failure records the remaining stages as
    `skipped`. `until` stops after the named stage (eval retrieval-only: "fuse"). QueryFailure -> status failed with
    its error code; any other exception -> failed internal_error, note `exception:<TypeName>`."""
    t_start = time.perf_counter()
    flow = _Flow(on_stage)
    state: dict[str, Any] = {"language": "de", "query": req.question, "model": None}
    try:
        res = _pipeline(req, conn=conn, keys=keys, settings=settings, flow=flow, until=until, state=state)
    except Exception as exc:  # noqa: BLE001 - type name only
        code = exc.code if isinstance(exc, QueryFailure) else ErrorCode.INTERNAL_ERROR
        flow.skip_rest()
        res = QueryResult(
            status=TurnStatus.FAILED,
            language=state["language"],
            query=state["query"],
            provider=req.provider,
            model=state.get("model"),
            error_code=code,
        )
    res.stages = flow.ordered()
    res.latency_ms = int((time.perf_counter() - t_start) * 1000)
    return res


def _pipeline(
    req: QueryRequest,
    *,
    conn: Any,
    keys: Any,
    settings: Settings,
    flow: _Flow,
    until: str | None,
    state: dict[str, Any],
) -> QueryResult:
    from footnote.answer import prompt as ans_prompt
    from footnote.answer import refuse as ans_refuse
    from footnote.answer import render as ans_render
    from footnote.answer import verify as ans_verify
    from footnote.answer.generate import generate
    from footnote.llm.client import LLMClient
    from footnote.llm.fallback import Target, product_targets
    from footnote.llm.profiles import get_profile
    from footnote.memory import compact as mem_compact
    from footnote.memory import rewrite as mem_rewrite
    from footnote.memory import tokens as mem_tokens
    from footnote.memory import tracker as mem_tracker
    from footnote.memory import window as mem_window
    from footnote.retrieve import anchors as r_anchors
    from footnote.retrieve import dense as r_dense
    from footnote.retrieve import fuse as r_fuse
    from footnote.retrieve import grade as r_grade
    from footnote.retrieve import lexical as r_lex
    from footnote.retrieve import scope as r_scope
    from footnote.retrieve import select as r_select

    rcfg = settings.retrieval
    prompts = ans_prompt.load_prompts(settings)
    language = ans_prompt.detect_language(req.question)
    state["language"] = language

    def partial_result() -> QueryResult:
        return QueryResult(
            status=TurnStatus.ANSWERED, language=language, query=state["query"], provider=req.provider
        )

    # Q0 intake -------------------------------------------------------------------------------
    with flow.stage(0) as t:
        scope = r_scope.resolve_scope(
            conn, session_id=req.session_id, document_ids=req.document_ids, keys=keys
        )
        if not scope.document_ids:
            raise QueryFailure(ErrorCode.NO_DOCUMENTS)
        t.input = {"chars": len(req.question), "history": len(req.history), "notes": len(req.notes)}
        t.output = {"scope": len(scope.document_ids)}
        t.set_detail(
            IntakeDetail(
                chars=len(req.question),
                language=language,
                seq=req.seq,
                provider=req.provider,
                thinking=req.thinking,
                scope_count=len(scope.document_ids),
            )
        )
    if until == "intake":
        return partial_result()

    if req.eval_mode:
        targets = [Target(req.provider, req.model or settings.providers.ollama.chat_model)]
    else:
        targets = product_targets(req.provider, settings)

    # Q1 rewrite ------------------------------------------------------------------------------
    with flow.stage(1) as t:
        rw = mem_rewrite.rewrite(req.question, req.history, targets=targets, seq=req.seq, settings=settings)
        state["query"] = rw.query
        t.input = {"history": len(req.history)}
        t.output = {"ran": rw.ran}
        if rw.code is not None:
            t.notes.append(rw.code.value)
        t.set_detail(rw)
    query = state["query"]
    if until == "rewrite":
        return partial_result()

    # Q2 anchors + law refusal ----------------------------------------------------------------
    code_refusal: RefusalDecision | None = None
    with flow.stage(2) as t:
        anchors = r_anchors.parse_anchors(query, r_anchors.load_lexicon(settings))
        law_checks, refusal = r_scope.law_check(anchors, scope)
        t.input = {"laws": len(anchors.laws), "anchors": len(anchors.anchors)}
        t.output = {"documents": len(scope.document_ids), "refused": refusal is not None}
        if refusal is not None:
            t.notes.extend(refusal.codes)
            code_refusal = refusal
        elif not law_checks:
            t.notes.append(QueryCode.NO_LAW_NAMED.value)
        t.set_detail(FiltersDetail(anchors=anchors, scope=scope, law_checks=law_checks, refusal=refusal))
    if until == "anchors":
        return partial_result()
    if code_refusal is not None:
        return _refuse(flow, code_refusal, language, prompts, req)

    # Q3 search -------------------------------------------------------------------------------
    store = r_lex.get_store()
    top_k = rcfg.top_k_per_arm
    with flow.stage(3) as t:
        arms: list[ArmResult] = []
        stems: list[str] = []
        embed_ms = 0
        try:
            store.ensure_scope(conn, scope, keys=keys, settings=settings)
        except Exception as exc:  # noqa: BLE001 - the BM25 arm then fails below; the others still run
            log.warning("bm25 load failed: %s", type(exc).__name__)
        for name in (ArmName.ANCHOR, ArmName.BM25, ArmName.DENSE):
            t0 = time.perf_counter()
            try:
                if name is ArmName.ANCHOR:
                    arm = r_anchors.anchor_arm(conn, anchors, scope, keys=keys, top_k=top_k)
                elif name is ArmName.BM25:
                    arm, stems = store.search(query, scope, top_k=top_k)
                else:
                    arm, embed_ms = r_dense.dense_search(conn, query, scope, top_k=top_k, settings=settings)
            except Exception as exc:  # noqa: BLE001 - one arm failing never fails the turn
                log.warning("arm %s failed: %s", name.value, type(exc).__name__)
                arm = ArmResult(
                    arm=name,
                    status=StageStatus.FAILED,
                    ms=int((time.perf_counter() - t0) * 1000),
                    code=QueryCode.ARM_FAILED.value,
                )
            if arm.status is StageStatus.FAILED:
                arm = arm.model_copy(update={"code": f"{QueryCode.ARM_FAILED.value}:{name.value}"})
                t.notes.append(arm.code or "")
            arms.append(arm)
        t.input = {"scope": len(scope.document_ids)}
        t.output = {a.arm.value: len(a.hits) for a in arms}
        t.set_detail(SearchDetail(arms=arms, query_stems=stems, embed_ms=embed_ms))
        if all(a.status is StageStatus.FAILED for a in arms):
            raise QueryFailure(ErrorCode.INTERNAL_ERROR)
    if until == "search":
        return partial_result()

    # Q4 fuse + grade -------------------------------------------------------------------------
    with flow.stage(4) as t:
        fused = r_fuse.fuse(arms, k=rcfg.rrf_k, weights=rcfg.weights, facts=store.facts, limit=top_k)
        graded = r_grade.grade(
            fused, ok_min=rcfg.grade_ok_min, low_min=rcfg.grade_low_min, top_n=rcfg.fused_top_k
        )
        grade_refusal = r_grade.grade_refusal(graded)
        t.input = {a.arm.value: len(a.hits) for a in arms}
        t.output = {"fused": len(fused)}
        t.notes.append(f"grade_{graded.grade.value}")
        t.set_detail(
            FuseDetail(
                rrf_k=rcfg.rrf_k,
                weights={
                    ArmName.ANCHOR: rcfg.weights.anchor,
                    ArmName.BM25: rcfg.weights.bm25,
                    ArmName.DENSE: rcfg.weights.dense,
                },
                fused=fused,
                grade=graded,
                refusal=grade_refusal,
                atlas_xy=_atlas_xy(fused[: rcfg.fused_top_k], settings),
            )
        )
    if until == "fuse":
        return partial_result()
    if grade_refusal is not None:
        return _refuse(flow, grade_refusal, language, prompts, req)

    # Q5 select + Q6 prompt (re-run for a fallback target: its window differs) -----------------
    keep_last = settings.memory.keep_last_answered
    preps: dict[Any, _Prep] = {}

    def prepare(target: Any) -> _Prep:
        if target in preps:
            return preps[target]
        budget = mem_window.budget(target.provider, thinking=req.thinking, settings=settings)
        with flow.stage(5) as t5:
            sel = r_select.select(
                conn,
                fused,
                budget_tokens=budget.context_budget,
                max_passages=settings.answer.max_passages,
                keys=keys,
                count_tokens=lambda s: mem_tokens.count(s, settings=settings),
            )
            t5.input = {"fused": len(fused)}
            t5.output = {"passages": len(sel.passages), "tokens": sel.used_tokens}
            t5.notes.extend(sorted({s.code.value for s in sel.skipped}))
            t5.set_detail(
                SelectDetail(
                    budget_tokens=budget.context_budget,
                    used_tokens=sel.used_tokens,
                    passages=sel.passages,
                    skipped=sel.skipped,
                )
            )
        history, notes = list(req.history), list(req.notes)
        rescue: CompactionResult | None = None

        def messages_for(h: list[HistoryTurn], n: list[Note]) -> list[dict[str, Any]]:
            return ans_prompt.build_messages(
                question=req.question,
                language=language,
                passages=sel.passages,
                history=h,
                notes=n,
                prompts=prompts,
            )

        def estimate_for(h: list[HistoryTurn], n: list[Note], msgs: list[dict[str, Any]]) -> TokenEstimate:
            def e(s: str) -> int:
                return mem_tokens.estimate(s, settings=settings)

            return TokenEstimate(
                system=e(msgs[0]["content"]) if msgs else 0,
                notes=sum(e(ans_prompt.render_note(x, prompts)) for x in n),
                turns=sum(mem_tracker.turn_tokens(x, settings) for x in h),
                context=e(ans_prompt.render_context(sel.passages, prompts)),
                question=e(req.question),
                total=mem_tokens.estimate_messages(msgs, settings=settings),
                factor=settings.memory.estimate_factor,
            )

        with flow.stage(6) as t6:
            messages = messages_for(history, notes)
            est = estimate_for(history, notes, messages)
            if not mem_window.fits(est, budget):
                if req.session_id is None:
                    raise QueryFailure(ErrorCode.WINDOW_OVERFLOW, QueryCode.WINDOW_OVERFLOW)

                def still_overflows(new_notes: list[Note]) -> bool:
                    h = mem_tracker.full_turns(req.history, new_notes)
                    return not mem_window.fits(estimate_for(h, new_notes, messages_for(h, new_notes)), budget)

                rescue, notes = mem_compact.rescue(
                    conn,
                    req.session_id,
                    req.history,
                    req.notes,
                    keep_last=keep_last,
                    still_overflows=still_overflows,
                    keys=keys,
                    settings=settings,
                )
                history = mem_tracker.full_turns(req.history, notes)
                messages = messages_for(history, notes)
                est = estimate_for(history, notes, messages)
                t6.notes.append(QueryCode.WINDOW_RESCUE.value)
                if not mem_window.fits(est, budget):
                    raise QueryFailure(ErrorCode.WINDOW_OVERFLOW, QueryCode.WINDOW_OVERFLOW)
            profile = get_profile(target.provider, settings)
            body = LLMClient(profile, settings=settings).build_body(
                messages,
                target.model,
                req.thinking,
                ans_prompt.response_format(prompts),
                budget.output_reserve,
            )
            request = {
                "url": profile.base_url.rstrip("/") + "/chat/completions",
                "headers": profile.masked_headers(),
                "body": body,
            }
            t6.input = {"messages": len(messages)}
            t6.output = {"estimate": est.total, "room": budget.room}
            t6.set_detail(
                PromptDetail(window=budget, estimate=est, fits=True, rescue=rescue, request=request)
            )
        preps[target] = _Prep(sel.passages, messages, budget, est)
        return preps[target]

    first = prepare(targets[0])
    if until in ("select", "prompt"):
        res = partial_result()
        res.passages = first.passages
        return res

    # Q7 generate -----------------------------------------------------------------------------
    def build(target: Any) -> dict[str, Any]:
        p = prepare(target)
        return {
            "messages": p.messages,
            "thinking": req.thinking,
            "response_format": ans_prompt.response_format(prompts),
            "max_tokens": p.budget.output_reserve,
        }

    with flow.stage(7) as t:
        gen = generate(
            targets,
            build,
            schema=prompts.schema,
            repair_template=prompts.raw["repair"],
            repair_calls=settings.answer.schema_repair_calls,
        )
        prep = prepare(gen.target)
        state["model"] = gen.target.model
        last = gen.chats[-1] if gen.chats else None
        prompt_tokens = last.prompt_tokens if last else None
        completion_tokens = last.completion_tokens if last else None
        t.input = {"messages": len(prep.messages)}
        t.output = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
        if gen.repaired:
            t.notes.append(QueryCode.SCHEMA_REPAIRED.value)
        if gen.fallback:
            t.notes.append(QueryCode.FALLBACK.value)
        t.set_detail(
            GenerateDetail(
                provider=gen.target.provider,
                model=gen.target.model,
                fallback=gen.fallback,
                reply=gen.answer.model_dump(mode="json") if gen.answer else None,
                raw=gen.raw if gen.answer is None else None,
                reasoning=gen.reasoning,
                repaired=gen.repaired,
                estimate=prep.estimate.total,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                room=prep.budget.room,
                calibration=(prompt_tokens / prep.estimate.total)
                if prompt_tokens and prep.estimate.total
                else None,
            )
        )
        if gen.answer is None:
            raise QueryFailure(ErrorCode.INTERNAL_ERROR, QueryCode.SCHEMA_FAILED)
        if mem_window.truncation_guard(prompt_tokens, prep.budget):
            raise QueryFailure(ErrorCode.WINDOW_OVERFLOW, QueryCode.TRUNCATION_GUARD)
    answer = gen.answer
    passages = prep.passages
    if until == "generate":
        res = partial_result()
        res.passages = passages
        return res

    # Q8 verify -------------------------------------------------------------------------------
    with flow.stage(8) as t:
        checks, sentences = ans_verify.verify(
            answer,
            passages,
            min_quote_words=settings.answer.min_quote_words,
            leaf_texts=_leaf_texts(conn, passages, keys),
        )
        checks, boxes = ans_verify.attach_boxes(conn, checks, passages, keys=keys)
        backed = sum(1 for s in sentences if s.backed)
        t.input = {"citations": len(answer.citations), "sentences": len(sentences)}
        t.output = {"backed": backed, "cut": len(sentences) - backed}
        t.notes.extend(sorted({c.code.value for c in checks if c.code is not None}))
        t.set_detail(
            VerifyDetail(checks=checks, sentences=sentences, backed=backed, cut=len(sentences) - backed)
        )
    if until == "verify":
        res = partial_result()
        res.passages = passages
        return res

    # Q9 refuse + render ----------------------------------------------------------------------
    with flow.stage(9) as t:
        outcome, decision = ans_refuse.decide(code_refusal=None, answer=answer, sentences=sentences)
        unbacked: list[str] = []
        cites: list[Citation] = []
        if outcome == "refused":
            text = ans_render.refusal_answer(decision.reason or "model", answer.language, prompts.raw)
        else:
            text, unbacked, renumber = ans_render.render_answer(
                sentences, checks, language=answer.language, prompts=prompts.raw
            )
            cites = ans_render.citations(
                checks, renumber, passages, boxes=boxes, top_score=fused[0].score if fused else None
            )
        t.input = {"sentences": len(sentences)}
        t.output = {"citations": len(cites), "unbacked": len(unbacked)}
        t.notes.extend(decision.codes)
        t.set_detail(RefuseDetail(outcome=outcome, decision=decision))
    return QueryResult(
        status=TurnStatus(outcome),
        refusal_reason=decision.reason if outcome == "refused" else None,
        language=answer.language,
        query=query,
        answer=text,
        unbacked=unbacked,
        citations=cites,
        passages=passages,
        provider=gen.target.provider,
        model=gen.target.model,
        fallback=gen.fallback,
        reasoning=gen.reasoning,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        est_tokens=prep.estimate.total,
    )


def _refusal_text(prompts: Any, decision: RefusalDecision, language: str) -> str:
    reason = decision.reason.value if decision.reason else "model"
    return prompts.raw["refusal_text"][reason][language]


def _refuse(
    flow: _Flow, decision: RefusalDecision, language: str, prompts: Any, req: QueryRequest
) -> QueryResult:
    """A code refusal (Q2 law, Q4 evidence): stages between are skipped, Q9 records the decision."""
    flow.skip_rest(upto=8)
    with flow.stage(9) as t:
        t.output = {"refused": True}
        t.notes.extend(decision.codes)
        t.set_detail(RefuseDetail(outcome="refused", decision=decision))
    return QueryResult(
        status=TurnStatus.REFUSED,
        refusal_reason=decision.reason,
        language=language,  # type: ignore[arg-type]
        query=req.question,
        answer=_refusal_text(prompts, decision, language),
        provider=req.provider,
    )


_ATLAS: dict[str, Any] = {}


def _atlas_xy(fused: list[Any], settings: Settings) -> tuple[float, float] | None:
    """Centroid (0..1) of the fused top-k leaves in the P2-C atlas export; None when no atlas exists."""
    import json

    d = settings.resolve(settings.paths.atlas_dir)
    meta, binf = d / "atlas.json", d / "atlas.bin"
    try:
        stamp = (meta.stat().st_mtime_ns, binf.stat().st_mtime_ns)
    except OSError:
        return None
    if _ATLAS.get("stamp") != stamp:
        try:
            from footnote.ingest.atlas import decode_atlas

            ids = json.loads(meta.read_text(encoding="utf-8"))["leaf_ids"]
            xy, _fam, leaf = decode_atlas(binf.read_bytes())
        except (OSError, ValueError, KeyError):
            return None
        _ATLAS.update(
            stamp=stamp, index={ids[int(i)]: k for k, i in enumerate(leaf) if int(i) < len(ids)}, xy=xy
        )
    index = _ATLAS["index"]
    rows = [index[h.chunk_id] for h in fused if h.chunk_id in index]
    if not rows:
        return None
    pts = _ATLAS["xy"][rows].astype("float64")
    cx, cy = pts.mean(axis=0)
    return (round(float(cx), 4), round(float(cy), 4))


def _leaf_texts(conn: Any, passages: list[Passage], keys: Any) -> dict[str, str]:
    from footnote.db.repos import chunks

    out: dict[str, str] = {}
    for p in passages:
        for lid in p.leaf_ids:
            if lid not in out:
                row = chunks.get_by_display_id(conn, lid, keys=keys, scope=[p.document_id])
                if row is not None:
                    out[lid] = row.text
    return out


# --- the turn runner --------------------------------------------------------------------------------


@dataclass
class LiveTurn:
    """In-process state of a running turn, served by GET /turns/{tid} until the traces are stored."""

    turn_id: uuid.UUID
    session_id: uuid.UUID
    stage: str | None = None
    stages: list[StageRecord] = field(default_factory=list)


class TurnRunner:
    """Thread pool over stored `running` turns; one session strictly in seq order."""

    def __init__(
        self, settings: Settings | None = None, *, query: Callable[..., QueryResult] | None = None
    ) -> None:
        self.settings = settings or get_settings()
        self._query = query or run_query
        self._pool = ThreadPoolExecutor(max_workers=self.settings.api.turn_workers, thread_name_prefix="turn")
        self._lock = threading.Lock()
        self._pending: dict[uuid.UUID, list[tuple[int, int, uuid.UUID]]] = {}
        self._active: set[uuid.UUID] = set()
        self._live: dict[uuid.UUID, LiveTurn] = {}
        self._n = 0

    def submit(self, session_id: uuid.UUID, turn_id: uuid.UUID, seq: int | None = None) -> None:
        """Queue a stored `running` turn; returns at once (the route answers 202)."""
        if seq is None:
            from footnote.db.pool import connection
            from footnote.db.repos import turns

            with connection() as conn:
                seq = turns.seq_of(conn, turn_id) or 0
        with self._lock:
            self._live[turn_id] = LiveTurn(turn_id, session_id, stage=QUERY_STAGES[0].name)
            self._n += 1
            heapq.heappush(self._pending.setdefault(session_id, []), (seq, self._n, turn_id))
            if session_id in self._active:
                return
            self._active.add(session_id)
        self._pool.submit(self._drain, session_id)

    def live(self, turn_id: uuid.UUID) -> LiveTurn | None:
        with self._lock:
            return self._live.get(turn_id)

    def recover(self, conn: Any) -> int:
        """At startup: turns left `running` by a dead process -> failed, error_code `interrupted`."""
        from footnote.db.repos import turns

        return len(turns.recover_running(conn))

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _drain(self, session_id: uuid.UUID) -> None:
        while True:
            with self._lock:
                heap = self._pending.get(session_id)
                if not heap:
                    self._active.discard(session_id)
                    self._pending.pop(session_id, None)
                    return
                _, _, tid = heapq.heappop(heap)
            try:
                self._execute(session_id, tid)
            except Exception as exc:  # noqa: BLE001 - never kill the drain loop; type name only
                log.error("turn failed: %s", type(exc).__name__)
                self._fail(tid)
            finally:
                with self._lock:
                    self._live.pop(tid, None)

    def _fail(self, tid: uuid.UUID) -> None:
        from footnote.crypto.keys import get_key_manager
        from footnote.db.pool import connection
        from footnote.db.repos import turns

        try:
            with connection() as conn:
                turns.finish(
                    conn,
                    tid,
                    keys=get_key_manager(),
                    status=TurnStatus.FAILED,
                    error_code=ErrorCode.INTERNAL_ERROR.value,
                )
        except Exception as exc:  # noqa: BLE001
            log.error("turn fail-write failed: %s", type(exc).__name__)

    def _execute(self, session_id: uuid.UUID, tid: uuid.UUID) -> None:
        from footnote.crypto.keys import get_key_manager
        from footnote.db.pool import connection
        from footnote.db.repos import turns

        keys = get_key_manager()
        live = self.live(tid) or LiveTurn(tid, session_id)

        def on_stage(rec: StageRecord) -> None:
            with self._lock:
                live.stages = sorted(
                    [r for r in live.stages if r.index != rec.index] + [rec], key=lambda r: r.index
                )
                live.stage = next((x.name for x in QUERY_STAGES if x.index > rec.index), None)

        with connection() as conn:
            row = turns.get(conn, tid, keys=keys)
            if row is None or row.status is not TurnStatus.RUNNING:
                return
            history, notes = load_history(conn, session_id, row.seq, keys=keys)
        req = QueryRequest(
            question=row.question,
            provider=row.provider,
            thinking=row.think,
            session_id=session_id,
            seq=row.seq,
            document_ids=list(row.scope_ids) or None,
            history=history,
            notes=notes,
        )
        with connection() as conn:
            res = self._query(req, conn=conn, keys=keys, settings=self.settings, on_stage=on_stage)
        self._finish(session_id, row, req, res, keys)

    def _finish(
        self, session_id: uuid.UUID, row: Any, req: QueryRequest, res: QueryResult, keys: Any
    ) -> None:
        """Q10: tracker + compaction after a complete answer, traces, then the turn row (status last)."""
        from footnote.db.pool import connection
        from footnote.db.repos import sessions, traces, turns

        store_rec = _store_stage(self.settings, session_id, row, req, res, keys)
        stages = [r for r in res.stages if r.index != _STORE_INDEX] + [store_rec]
        with connection() as conn:
            key_id = sessions.key_id_for(conn, session_id)
            if key_id is None:  # session deleted meanwhile
                return
            dek = keys.dek(key_id)
            for rec in stages:
                traces.insert(
                    conn,
                    dek=dek,
                    subject=StageSubject.TURN,
                    subject_id=row.id,
                    stage=rec.index,
                    name=rec.name,
                    status=rec.status,
                    ms=rec.ms,
                    summary={
                        "input": _counts(rec.input),
                        "output": _counts(rec.output),
                        "notes": list(rec.notes),
                    },
                    payload=rec.model_dump(mode="json"),
                    session_id=session_id,
                )
            fb = {"hops": [h.model_dump(mode="json") for h in res.fallback]} if res.fallback else None
            turns.finish(
                conn,
                row.id,
                keys=keys,
                status=res.status,
                answer=res.answer,
                citations=[c.model_dump(mode="json") for c in res.citations] if res.citations else None,
                reasoning=res.reasoning,
                rewrite=res.query if res.query != row.question else None,
                refusal_reason=res.refusal_reason,
                model=res.model,
                fallback=fb,
                prompt_tokens=res.prompt_tokens,
                completion_tokens=res.completion_tokens,
                est_tokens=res.est_tokens,
                latency_ms=res.latency_ms,
                error_code=res.error_code.value if res.error_code else None,
            )


def _store_stage(
    s: Settings, session_id: uuid.UUID, row: Any, req: QueryRequest, res: QueryResult, keys: Any
) -> StageRecord:
    """Q10: tracker decision (and compaction) after a complete answer, as a StageRecord."""
    from footnote.db.pool import connection
    from footnote.memory import compact as mem_compact
    from footnote.memory import tracker as mem_tracker
    from footnote.memory import window as mem_window

    t0 = time.perf_counter()
    started = utc_now_iso()
    tracker = compaction = None
    codes: list[str] = []
    status = StageStatus.OK
    if res.status in (TurnStatus.ANSWERED, TurnStatus.PARTIAL, TurnStatus.REFUSED):
        try:
            history = [
                *req.history,
                HistoryTurn(seq=row.seq, question=row.question, answer=res.answer or "", status=res.status),
            ]
            budget = mem_window.budget(req.provider, thinking=req.thinking, settings=s)
            tracker = mem_tracker.decide(
                system_tokens=_system_tokens(s),
                history=history,
                notes=req.notes,
                budget=budget,
                keep_last=s.memory.keep_last_answered,
                settings=s,
            )
            if tracker.compact and tracker.candidates:
                with connection() as conn:
                    compaction = mem_compact.compact(
                        conn, session_id, tracker.candidates, mode="trigger", keys=keys, settings=s
                    )
                codes.append(QueryCode.COMPACTED.value)
        except Exception as exc:  # noqa: BLE001 - memory trouble never fails an answered turn
            status = StageStatus.WARN
            codes.append(f"exception:{type(exc).__name__}")
    return StageRecord(
        index=_STORE_INDEX,
        name="store",
        status=status,
        started_at=started,
        ms=int((time.perf_counter() - t0) * 1000),
        input={"turn_seq": row.seq},
        output={"compacted": len(compaction.noted) if compaction else 0},
        notes=codes,
        detail=StoreDetail(stored=True, tracker=tracker, compaction=compaction).model_dump(mode="json"),
    )


def _system_tokens(s: Settings) -> int:
    from footnote.answer import prompt as ans_prompt
    from footnote.memory import tokens as mem_tokens

    raw = ans_prompt.load_prompts(s).raw
    text = raw["system"].replace("{language_name}", raw.get("languages", {}).get("de", "German"))
    return mem_tokens.estimate(text, settings=s)


_RUNNER: TurnRunner | None = None
_RUNNER_LOCK = threading.Lock()


def get_runner() -> TurnRunner:
    global _RUNNER
    with _RUNNER_LOCK:
        if _RUNNER is None:
            _RUNNER = TurnRunner()
        return _RUNNER


def reset_runner() -> None:
    """Tests and shutdown: drop the singleton (its pool is shut down)."""
    global _RUNNER
    with _RUNNER_LOCK:
        if _RUNNER is not None:
            _RUNNER.shutdown()
        _RUNNER = None


# --- history + views --------------------------------------------------------------------------------


def _citations_of(raw: Any) -> list[Citation]:
    out: list[Citation] = []
    for c in raw or []:
        try:
            out.append(Citation.model_validate(c))
        except ValueError:
            continue
    return out


def load_history(
    conn: Any, session_id: uuid.UUID, before_seq: int | None, *, keys: Any
) -> tuple[list[HistoryTurn], list[Note]]:
    """Earlier complete turns (failed never) as `HistoryTurn` plus the notes in force (P4-C `load_notes`), oldest
    first. A turn with a note is dropped from the full turns by the tracker, not here."""
    from footnote.db.repos import turns
    from footnote.memory import compact as mem_compact

    history: list[HistoryTurn] = []
    for r in turns.list_for_session(conn, session_id, keys=keys):
        if before_seq is not None and r.seq >= before_seq:
            continue
        if r.status not in (TurnStatus.ANSWERED, TurnStatus.PARTIAL, TurnStatus.REFUSED):
            continue
        answer = r.answer or ""
        cites = _citations_of(r.citations)
        if cites:
            from footnote.answer.render import history_answer

            answer = history_answer(answer, cites)
        history.append(HistoryTurn(seq=r.seq, question=r.question, answer=answer, status=r.status))
    notes = [
        n
        for n in mem_compact.load_notes(conn, session_id, keys=keys)
        if before_seq is None or n.turn_seq < before_seq
    ]
    return history, notes


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _error_for(code: str | None) -> TurnError | None:
    if not code:
        return None
    try:
        msg = MESSAGES[ErrorCode(code)]
    except (ValueError, KeyError):
        msg = _ERROR_TEXT.get(code, "The turn failed.")
    return TurnError(code=code, message=msg)


def _mask(request: dict[str, Any] | None) -> dict[str, Any] | None:
    """Defence in depth: whatever was stored, Authorization is shown masked."""
    if not request or not isinstance(request.get("headers"), dict):
        return request
    h = {k: ("Bearer ****" if k.lower() == "authorization" else v) for k, v in request["headers"].items()}
    return {**request, "headers": h}


def turn_view(conn: Any, row: Any, *, keys: Any, live: LiveTurn | None) -> Turn:
    """TurnRow + decrypted traces (or `live`) -> Turn: stages, request/reply/checks/tokens/memory from the Q6/Q7/
    Q8/Q10 details, citations/answer from the row, timings_ms per stage, error {code, fixed message}."""
    from footnote.db.repos import sessions, traces

    stage: str | None = None
    stages: list[StageRecord] = []
    if row.status is TurnStatus.RUNNING and live is not None:
        stages, stage = list(live.stages), live.stage
    else:
        key_id = sessions.key_id_for(conn, row.session_id)
        if key_id is not None:
            dek = keys.dek(key_id)
            for tr in traces.list_for_subject(conn, StageSubject.TURN, row.id, dek=dek):
                if tr.payload is not None:
                    stages.append(StageRecord.model_validate(tr.payload))
    return turn_from(row, stages, stage)


def turn_from(
    row: Any, stages: list[StageRecord], stage: str | None, *, created_at: str | None = None, cls: type = Turn
) -> Any:
    """Assemble the API Turn from a row-like object and its stage records (shared with stateless ask)."""
    by = {r.name: (r.detail or {}) for r in stages}
    gen, prompt, fuse = by.get("generate", {}), by.get("prompt", {}), by.get("fuse", {})
    verify = by.get("verify") or None
    tokens = None
    if gen or prompt:
        tokens = {
            "estimate": gen.get("estimate") or (prompt.get("estimate") or {}).get("total"),
            "prompt_tokens": gen.get("prompt_tokens"),
            "completion_tokens": gen.get("completion_tokens"),
            "room": gen.get("room") or (prompt.get("window") or {}).get("room"),
            "window": (prompt.get("window") or {}).get("window"),
        }
    timings = {r.name: r.ms for r in stages}
    timings["total"] = row.latency_ms if row.latency_ms is not None else sum(r.ms for r in stages)
    done = row.status in (TurnStatus.ANSWERED, TurnStatus.PARTIAL, TurnStatus.REFUSED)
    unbacked = (
        [x["text"] for x in (verify or {}).get("sentences", []) if not x.get("backed")]
        if row.status in (TurnStatus.ANSWERED, TurnStatus.PARTIAL)
        else []
    )
    xy = fuse.get("atlas_xy")
    return cls(
        id=row.id,
        session_id=row.session_id,
        seq=row.seq,
        status=row.status,
        stage=stage,
        outcome=TurnOutcome(row.status.value) if done else None,
        refusal_reason=row.refusal_reason,
        question=row.question,
        rewrite=row.rewrite,
        answer=row.answer,
        unbacked=unbacked,
        citations=_citations_of(row.citations),
        stages=stages,
        request=_mask(prompt.get("request")),
        reply=gen.get("reply"),
        checks=verify,
        tokens=tokens,
        memory=by.get("store") or None,
        provider=row.provider,
        model=row.model,
        fallback=row.fallback or None,
        thinking=row.think,
        atlas_xy=(xy[0], xy[1]) if xy else None,
        timings_ms=timings,
        error=_error_for(row.error_code),
        created_at=created_at or _iso(row.created_at),
    )


def memory_view(conn: Any, session_id: uuid.UUID, *, keys: Any, settings: Settings) -> Memory:
    from footnote.answer import prompt as ans_prompt
    from footnote.db.repos import sessions
    from footnote.memory import tracker as mem_tracker
    from footnote.memory import window as mem_window
    from footnote.types import SessionStatus

    sess = sessions.get(conn, session_id, keys=keys)
    if sess is None:
        raise LookupError("session")
    budget = mem_window.budget(sess.provider, thinking=sess.thinking, settings=settings)
    history, notes = load_history(conn, session_id, None, keys=keys)
    prompts = ans_prompt.load_prompts(settings)
    projected: int | None = None
    if history:
        projected = mem_tracker.decide(
            system_tokens=_system_tokens(settings),
            history=history,
            notes=notes,
            budget=budget,
            keep_last=settings.memory.keep_last_answered,
            settings=settings,
        ).projected
    return Memory(
        session_id=session_id,
        provider=sess.provider,
        window_tokens=budget.window,
        room_tokens=budget.room,
        projected_tokens=projected,
        line=budget.line_share,
        line_tokens=budget.line_tokens,
        line_lowered=budget.lowered,
        context_budget_tokens=budget.context_budget,
        notes=[MemoryNote.from_note(n, ans_prompt.render_note(n, prompts), None) for n in notes],
        full_turns=[t.seq for t in mem_tracker.full_turns(history, notes)],
        compacting=sess.status is SessionStatus.COMPACTING,
    )


# --- lifespan ---------------------------------------------------------------------------------------


def on_startup(settings: Settings) -> None:
    """API lifespan start: TurnRunner.recover, then Bm25Store.build_library in a thread (non-blocking)."""
    try:
        from footnote.db.pool import connection

        with connection() as conn:
            n = get_runner().recover(conn)
        if n:
            log.info("recovered %d interrupted turn(s)", n)
    except Exception as exc:  # noqa: BLE001 - no database yet: the API still starts (health says down)
        log.warning("turn recovery skipped: %s", type(exc).__name__)
        return
    threading.Thread(target=_build_library, args=(settings,), name="bm25-build", daemon=True).start()


def _build_library(settings: Settings) -> None:
    try:
        from footnote.crypto.keys import get_key_manager
        from footnote.db.pool import connection
        from footnote.retrieve import lexical

        with connection() as conn:
            lexical.get_store().build_library(conn, keys=get_key_manager(), settings=settings)
    except NotImplementedError:
        pass
    except Exception as exc:  # noqa: BLE001
        log.warning("bm25 build failed: %s", type(exc).__name__)


def on_shutdown() -> None:
    """API lifespan end: TurnRunner.shutdown."""
    reset_runner()


__all__ = [
    "LiveTurn",
    "TurnRunner",
    "get_runner",
    "load_history",
    "memory_view",
    "on_shutdown",
    "on_startup",
    "reset_runner",
    "run_query",
    "turn_view",
]
