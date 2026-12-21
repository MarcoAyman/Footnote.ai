"""`footnote eval run | tune | rescore | hydrate` (plan 10.3-10.8).

An eval run sends every item of a split, one at a time and statelessly, through `api.turns_runner.run_query`
(eval mode: pinned model, no fallback, no model walk) and writes a run record under the git-ignored `runs/`:

    runs/<YYYYMMDD-HHMMSS_<kind>_<8hex>>/
      manifest.json                  RunRecord: git sha, dirty flag, config digest, status
      stage0-setup/setup.json        split, lock sha256, pins, settings that matter, retrieval-only flag
      stage1-retrieve/items.jsonl    per item: StageRecords Q0-Q4 (intake .. fuse + grade)
      stage2-context/items.jsonl     Q5-Q6 (select, prompt incl. the exact request)
      stage3-generate/items.jsonl    Q7 (raw reply)
      stage4-verify/items.jsonl      Q8
      stage5-refuse/items.jsonl      Q9
      stage6-judge/manifest.json     skipped: no judge is wired yet (judged metric "not run")
      results.jsonl                  the metrics.py input contract (footnote.evalrun.record)
      stage7-metrics/                written by eval/tools/metrics.py in a separate process

Never prints item text: progress lines carry the item id and status only.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from footnote.evalrun import guard, record, scoring, tune
from footnote.runs.canonical import write_json, write_jsonl
from footnote.runs.fingerprint import config_digest
from footnote.runs.record import RunRecord
from footnote.settings import REPO_ROOT, Settings, get_settings
from footnote.types import StageStatus

STAGE_GROUPS = (
    (1, "retrieve", ("intake", "rewrite", "anchors", "search", "fuse")),
    (2, "context", ("select", "prompt")),
    (3, "generate", ("generate",)),
    (4, "verify", ("verify",)),
    (5, "refuse", ("refuse",)),
)
DEV_ARMS = Path("docs/results/dev_arms.json")
DEV_CURVE = Path("docs/results/dev_refusal_curve.json")
DEV_RUN = Path("docs/results/dev_run.json")
EVAL_LOG = Path("docs/eval.md")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def load_items(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return sorted(rows, key=lambda r: r["id"])


def with_retrieval(settings: Settings, **values: Any) -> Settings:
    """A settings copy with retrieval values replaced (rrf_k, anchor, bm25, dense, grade_ok_min, grade_low_min)."""
    r = settings.retrieval
    w = r.weights.model_copy(update={k: float(values[k]) for k in ("anchor", "bm25", "dense") if k in values})
    upd: dict[str, Any] = {"weights": w}
    upd.update({k: values[k] for k in ("rrf_k", "grade_ok_min", "grade_low_min") if k in values})
    return settings.model_copy(update={"retrieval": r.model_copy(update=upd)})


def pinned_model(provider: str, settings: Settings) -> str:
    return settings.providers.ollama.chat_model if provider == "ollama" else settings.eval.cloud_answerer


class _Leaves:
    """(document_id, ordinal) -> (file, page_start, page_end, text), cached for the run."""

    def __init__(self, conn: Any, keys: Any) -> None:
        self.conn, self.keys = conn, keys
        self.cache: dict[tuple[str, int], record.Leaf | None] = {}
        self.names: dict[str, str] = {}

    def __call__(self, document_id: str, ordinal: int) -> record.Leaf | None:
        key = (document_id, ordinal)
        if key not in self.cache:
            self.cache[key] = self._load(document_id, ordinal)
        return self.cache[key]

    def _load(self, document_id: str, ordinal: int) -> record.Leaf | None:
        import uuid

        from footnote.db.repos import chunks, documents

        did = uuid.UUID(document_id)
        if document_id not in self.names:
            row = documents.get(self.conn, did, keys=self.keys)
            self.names[document_id] = row.name if row else ""
        display = f"{document_id[:8]}:{ordinal:05d}"
        try:
            ch = chunks.get_by_display_id(self.conn, display, keys=self.keys, scope=[did])
        except ValueError:
            ch = None
        if ch is None or not self.names[document_id]:
            return None
        return (self.names[document_id], ch.page_start, ch.page_end, ch.text)


def execute(
    split: str,
    *,
    provider: str,
    settings: Settings,
    retrieval_only: bool,
    kind: str,
    quiet: bool = False,
) -> tuple[RunRecord, dict[str, Any]]:
    """One run over a split; returns the record and the whole-split metrics document."""
    from footnote.api import turns_runner
    from footnote.crypto.keys import get_key_manager
    from footnote.db.pool import connection
    from footnote.retrieve.model import QueryRequest
    from footnote.types import Provider

    items_path, lock_sha = guard.split_file(split)
    items = load_items(items_path)
    model = pinned_model(provider, settings)
    rec = RunRecord.create(kind, settings=settings)
    r = settings.retrieval
    setup = {
        "split": split,
        "items_path": items_path.relative_to(REPO_ROOT).as_posix(),
        "lock_sha256": lock_sha,
        "n_items": len(items),
        "provider": provider,
        "retrieval_only": retrieval_only,
        "slice": False,
        "pins": {
            "provider": provider,
            "model": None if retrieval_only else model,
            "model_digest": settings.providers.ollama.chat_model_digest
            if provider == "ollama" and not retrieval_only
            else None,
            "judge_model": None,
        },
        "retrieval": {
            "rrf_k": r.rrf_k,
            "weights": r.weights.model_dump(mode="json"),
            "top_k_per_arm": r.top_k_per_arm,
            "fused_top_k": r.fused_top_k,
            "grade_ok_min": r.grade_ok_min,
            "grade_low_min": r.grade_low_min,
        },
        "config_digest": config_digest(settings),
        "eval": {"fallback": settings.eval.fallback, "model_walk": settings.eval.model_walk},
    }
    with rec.stage(0, "setup") as st:
        st.output = {"items": len(items), "provider": provider, "retrieval_only": retrieval_only}
        st.json("setup", setup)
    rec.update_manifest(
        split=split,
        provider=provider,
        retrieval_only=retrieval_only,
        lock_sha256=lock_sha,
        pins=setup["pins"],
    )

    keys = get_key_manager()
    rows: list[dict[str, Any]] = []
    traces: list[tuple[str, list[dict[str, Any]], dict[str, Any]]] = []
    until = "fuse" if retrieval_only else None
    t0 = time.perf_counter()
    with connection() as conn:
        leaves = _Leaves(conn, keys)
        for i, it in enumerate(items, 1):
            req = QueryRequest(
                question=it["question"],
                provider=Provider(provider),
                eval_mode=True,
                model=None if retrieval_only else model,
            )
            res = turns_runner.run_query(req, conn=conn, keys=keys, settings=settings, until=until)
            stages = [s.model_dump(mode="json") for s in res.stages]
            row = record.result_row(
                it["id"],
                status=res.status.value,
                refusal_reason=res.refusal_reason,
                stages=stages,
                top_k=r.fused_top_k,
                lookup=leaves,
                retrieval_only=retrieval_only,
            )
            rows.append(row)
            summary = {
                "status": row["status"],
                "refusal_reason": row["refusal_reason"],
                "error_code": res.error_code.value if res.error_code else None,
                "latency_ms": res.latency_ms,
                "grade": record.grade_info(stages),
                "model": res.model,
            }
            traces.append((it["id"], stages, summary))
            if not quiet:
                print(f"[{i}/{len(items)}] {it['id']} {row['status']} {res.latency_ms} ms", flush=True)
    elapsed = int((time.perf_counter() - t0) * 1000)

    for index, name, names in STAGE_GROUPS:
        if retrieval_only and index > 1:
            break
        with rec.stage(index, name) as st:
            out = []
            for item_id, stages, summary in traces:
                part = [s for s in stages if s["name"] in names]
                out.append(
                    {"item_id": item_id, "stages": part, **({"summary": summary} if index == 1 else {})}
                )
            st.output = {
                "items": len(out),
                "ms_sum": sum(s["ms"] for _, ss, _ in traces for s in ss if s["name"] in names),
            }
            st.jsonl("items", out)
    if not retrieval_only:
        with rec.stage(6, "judge") as st:
            st.status = StageStatus.SKIPPED
            st.notes.append("judge_not_wired")
    write_jsonl(rec.dir / scoring.RESULTS, rows)

    with rec.stage(7, "metrics") as st:
        doc = scoring.score_run(rec.dir, items_path)
        st.output = {"invalid": doc["invalid"], "failed_share": doc["failed_share"]}
    status = "invalid" if doc["invalid"] else "ok"
    rec.update_manifest(elapsed_ms=elapsed, failed_share=doc["failed_share"])
    rec.finish(status)  # type: ignore[arg-type]
    return rec, doc


def _headline(doc: dict[str, Any], retrieval_only: bool) -> list[str]:
    m = doc["metrics"]
    keys = ["mrr_at_10", "recall_at_5", "recall_at_10", "ndcg_at_10", "page_mrr_at_10"]
    keys += ["refusal_accuracy", "false_refusal_rate"]
    if not retrieval_only:
        keys += ["correctly_cited", "exact_citation", "fabricated_quote_rate"]
    out = []
    for k in keys:
        v = m.get(k) or {}
        out.append(f"{k}: {v.get('value')} (95% CI {v.get('lo')}-{v.get('hi')}, n={v.get('n')})")
    return out


# --- footnote eval run ------------------------------------------------------------------------------


def cli_eval_run(args: argparse.Namespace) -> int:
    from footnote.runs.gpulock import GpuBusy, GpuLock

    s = get_settings()
    split = args.split
    provider = args.provider or s.eval.headline_provider
    if provider not in ("ollama", "nvidia"):
        print("eval run: --provider must be ollama or nvidia", file=sys.stderr)
        return 2
    if getattr(args, "slice", False):
        print("eval run --slice: the slice index is not built yet (phase P6)", file=sys.stderr)
        return 1
    retrieval_only = bool(getattr(args, "retrieval_only", False))
    try:
        guard.split_file(split)
        digest = guard.check_test_guard(s) if split == "test" else None
    except guard.GuardError as exc:
        print(f"eval run refused: {exc}", file=sys.stderr)
        return 1
    kind = f"{'retr' if retrieval_only else 'eval'}-{split}"
    rec: RunRecord | None = None
    status = "failed"
    started = _now()
    try:
        with GpuLock(kind):
            rec, doc = execute(split, provider=provider, settings=s, retrieval_only=retrieval_only, kind=kind)
        status = "invalid" if doc["invalid"] else "ok"
        print(f"run {rec.run_id}: {status}")
        for line in _headline(doc, retrieval_only):
            print(line)
        if split == "dev" and not retrieval_only:
            write_dev_run(rec, doc, s)
        if split == "test" and not retrieval_only:
            print(f"written: {write_test_run(rec, doc, s)}")
        return 0 if status == "ok" else 1
    except GpuBusy:
        print("eval run refused: the GPU lock is held by another run", file=sys.stderr)
        status = "gpu_busy"
        return 1
    except KeyboardInterrupt:
        status = "interrupted"
        raise
    finally:
        if split == "test" and status != "gpu_busy":
            from footnote.runs.record import git_sha

            guard.append_test_run(
                {
                    "run_id": rec.run_id if rec else None,
                    "split": "test",
                    "provider": provider,
                    "retrieval_only": retrieval_only,
                    "git_sha": git_sha()[0],
                    "config_digest": digest,
                    "pins": (rec.manifest.get("pins") if rec else None)
                    or {"provider": provider, "model": None if retrieval_only else pinned_model(provider, s)},
                    "status": status,
                    "started_at": started,
                    "finished_at": _now(),
                }
            )


def write_dev_run(rec: RunRecord, doc: dict[str, Any], settings: Settings) -> None:
    """docs/results/dev_run.json: numbers of the last full dev run (ids and numbers only)."""
    write_json(settings.resolve(DEV_RUN), result_document(rec, doc, "dev"))


def write_test_run(rec: RunRecord, doc: dict[str, Any], settings: Settings) -> Path:
    """docs/results/test_<provider>_<run id>.json: one file per test run, so all runs and their spread are
    published (PREREGISTRATION 5). Ids and numbers only."""
    out = result_document(rec, doc, "test")
    path = settings.resolve(Path("docs/results") / f"test_{out['provider']}_{rec.run_id}.json")
    write_json(path, out)
    return path


def result_document(rec: RunRecord, doc: dict[str, Any], split: str) -> dict[str, Any]:
    """The published numbers of one full run (ids and numbers only, no item text)."""
    from footnote.evalrun import export

    setup = json.loads((rec.dir / "stage0-setup" / "setup.json").read_text(encoding="utf-8"))
    return {
        "placeholder": False,
        "run_id": rec.run_id,
        "created_at": _now(),
        "provider": setup["provider"],
        "split": split,
        "lock_sha256": setup["lock_sha256"],
        "pins": setup["pins"],
        "retrieval": setup["retrieval"],
        "config_digest": setup["config_digest"],
        "n_items": doc["n_items"],
        "n_answerable": doc["n_answerable"],
        "n_unanswerable": doc["n_unanswerable"],
        "failed_share": doc["failed_share"],
        "invalid": doc["invalid"],
        "refusals_by_reason": doc["metrics"].get("refusals_by_reason"),
        "judge_run": doc["metrics"].get("judge_run"),
        "metrics": {
            k: v
            for k, v in export.run_keys(rec.dir / scoring.METRICS_DIR).items()
            # no judge ran: the judged keys would read as a 0 score, so they are left out
            if doc["metrics"].get("judge_run") or not k.startswith("answer_correctness")
        },
    }


# --- footnote eval tune -----------------------------------------------------------------------------


def _grade_rows(run_dir: Path, items: list[dict[str, Any]]) -> list[tune.GradeRow]:
    answerable = {it["id"]: bool(it["answerable"]) for it in items}
    out = []
    for ln in (run_dir / "stage1-retrieve" / "items.jsonl").read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        row = json.loads(ln)
        sm = row["summary"]
        g = sm.get("grade") or {}
        out.append(
            tune.GradeRow(
                item_id=row["item_id"],
                answerable=answerable[row["item_id"]],
                code_refused=sm["status"] == "refused" and sm["refusal_reason"] == "code",
                anchor_hit=bool(g.get("anchor_hit")),
                signal=g.get("signal"),
            )
        )
    return out


def _metric(doc: dict[str, Any], key: str) -> dict[str, Any]:
    return doc["metrics"][key]


def cli_tune(args: argparse.Namespace) -> int:
    from footnote.runs.gpulock import GpuBusy, GpuLock

    base = get_settings()
    start = tune.STARTING
    base = with_retrieval(base, **start)  # every grid point starts from the pre-registered config
    items_path, lock_sha = guard.split_file("dev")
    items = load_items(items_path)
    arms: list[dict[str, Any]] = []
    results: list[tuple[tune.GridPoint, float]] = []
    run_dirs: dict[tune.GridPoint, Path] = {}
    try:
        with GpuLock("tune-dev"):
            for gp in tune.grid():
                s = with_retrieval(base, **gp.as_dict())
                rec, doc = execute(
                    "dev", provider="ollama", settings=s, retrieval_only=True, kind="tune-dev", quiet=True
                )
                mrr = _metric(doc, "mrr_at_10")
                results.append((gp, mrr["value"]))
                run_dirs[gp] = rec.dir
                arms.append(
                    {
                        **gp.as_dict(),
                        "run_id": rec.run_id,
                        "mrr_at_10": mrr,
                        "recall_at_5": _metric(doc, "recall_at_5"),
                        "recall_at_10": _metric(doc, "recall_at_10"),
                        "ndcg_at_10": _metric(doc, "ndcg_at_10"),
                        "page_mrr_at_10": _metric(doc, "page_mrr_at_10"),
                        "starting": gp.simplicity[0] == 0,
                    }
                )
                print(f"k={gp.rrf_k} anchor={gp.anchor} bm25={gp.bm25}: MRR@10 {mrr['value']} ({rec.run_id})")
    except GpuBusy:
        print("eval tune refused: the GPU lock is held by another run", file=sys.stderr)
        return 1
    win = tune.choose_arm(results)
    for a in arms:
        a["chosen"] = (a["rrf_k"], a["anchor"], a["bm25"]) == (win.rrf_k, win.anchor, win.bm25)
    start_mrr = next(v for gp, v in results if gp.simplicity[0] == 0)
    win_mrr = dict(results)[win]

    rows = _grade_rows(run_dirs[win], items)
    points = tune.curve(rows)
    chosen = tune.choose_threshold(points)
    low = chosen["grade_low_min"]
    ok = tune.ok_min_for(low)
    start_point = next(p for p in points if p["grade_low_min"] == start["grade_low_min"])

    rule_grid = (
        "argmax dev MRR@10 over RRF k {30,60} x anchor {1,2} x BM25 {0.5,1}; ties to the simpler setting"
    )
    write_json(
        base.resolve(DEV_ARMS),
        {
            "placeholder": False,
            "split": "dev",
            "lock_sha256": lock_sha,
            "rule": rule_grid,
            "rows": arms,
            "chosen": win.as_dict(),
            "starting": {k: start[k] for k in ("rrf_k", "anchor", "bm25", "dense")},
        },
    )
    write_json(
        base.resolve(DEV_CURVE),
        {
            "placeholder": False,
            "split": "dev",
            "lock_sha256": lock_sha,
            "run_id": run_dirs[win].name,
            "basis": "retrieval-stage refusals (Q2 law not in scope, Q4 grade none) of the grid winner's run",
            "rule": "max dev refusal accuracy s.t. dev false refusals <= 5%; ties nearest 0.30, then lower",
            "n_answerable": sum(r.answerable for r in rows),
            "n_unanswerable": sum(not r.answerable for r in rows),
            "rows": points,
            "chosen": {**chosen, "grade_ok_min": ok},
            "starting": {**start_point, "grade_ok_min": start["grade_ok_min"]},
        },
    )
    values = {
        "rrf_k": win.rrf_k,
        "anchor": win.anchor,
        "bm25": win.bm25,
        "grade_ok_min": ok,
        "grade_low_min": low,
    }
    tune.write_settings(base.resolve("config/settings.yaml"), values)
    _log_tune(base, arms, win, start_mrr, win_mrr, chosen, ok, start_point, run_dirs[win].name)
    print(
        f"grid winner: k={win.rrf_k} anchor={win.anchor} bm25={win.bm25} MRR@10 {win_mrr} (start {start_mrr})"
    )
    print(
        f"thresholds: grade_low_min {low} grade_ok_min {ok}; dev refusal accuracy {chosen['refusal_accuracy']}"
        f" false refusals {chosen['false_refusal_rate']} (start {start_point['refusal_accuracy']}"
        f" / {start_point['false_refusal_rate']})"
    )
    print(
        "written: config/settings.yaml, docs/results/dev_arms.json, docs/results/dev_refusal_curve.json, docs/eval.md"
    )
    return 0


def _log_tune(
    s: Settings,
    arms: list[dict[str, Any]],
    win: tune.GridPoint,
    start_mrr: float,
    win_mrr: float,
    chosen: dict[str, Any],
    ok: float,
    start_point: dict[str, Any],
    win_run: str,
) -> None:
    path = s.resolve(EVAL_LOG)
    if not path.exists():
        path.write_text(
            "# Evaluation log\n\nEvery tuning attempt on the dev split, adopted or not (plan 10.4, PREREGISTRATION 6),"
            " and every deviation (PREREGISTRATION 7). Numbers come from run records under `runs/` and the files in"
            " `docs/results/`.\n",
            encoding="utf-8",
        )
    lines = [
        f"\n## {date.today().isoformat()}: retrieval grid and refusal thresholds (`make tune`)\n",
        "Retrieval-only dev runs, 60 items (48 answerable, 12 unanswerable). Full table: `docs/results/dev_arms.json`.\n",
        "| RRF k | anchor | BM25 | MRR@10 | 95% CI | run |",
        "|---:|---:|---:|---:|---|---|",
    ]
    for a in arms:
        m = a["mrr_at_10"]
        mark = " (chosen)" if a["chosen"] else (" (start)" if a["starting"] else "")
        lines.append(
            f"| {a['rrf_k']} | {a['anchor']} | {a['bm25']} | {m['value']}{mark} | {m['lo']}-{m['hi']} | `{a['run_id']}` |"
        )
    lines += [
        "",
        (
            f"- Grid winner: RRF k {win.rrf_k}, anchor {win.anchor}, BM25 {win.bm25}, dense 1.0; MRR@10 {win_mrr}"
            f" against {start_mrr} for the starting config. Adopted (the grid is pre-registered)."
        ),
        (
            f"- Refusal thresholds (curve: `docs/results/dev_refusal_curve.json`, run `{win_run}`): grade_low_min"
            f" {chosen['grade_low_min']}, grade_ok_min {ok}. Dev refusal accuracy {chosen['refusal_accuracy']}"
            f" ({chosen['refused_unanswerable']} refused), false refusals {chosen['false_refusal_rate']}"
            f" ({chosen['refused_answerable']}); the starting 0.30 gave {start_point['refusal_accuracy']} /"
            f" {start_point['false_refusal_rate']}. Basis: retrieval-stage refusals (Q2 law not in scope, Q4 grade"
            " none), the only ones a threshold moves; model and verify refusals come on top in a full run."
            " grade_ok_min refuses nothing and keeps its starting 0.50 unless grade_low_min is higher."
        ),
        "- No structural change tried. No deviation.",
        "",
    ]
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


# --- footnote eval rescore --------------------------------------------------------------------------


def resolve_run(ref: str, settings: Settings) -> Path:
    p = Path(ref)
    if p.is_dir():
        return p
    cand = settings.resolve(settings.paths.runs_dir) / ref
    if cand.is_dir():
        return cand
    raise FileNotFoundError(f"run not found: {ref}")


def rescore(run_dir: Path) -> tuple[bool, list[str]]:
    """Recompute stage7-metrics into a temp dir and compare every file byte for byte. (identical, differing)."""
    setup = json.loads((run_dir / "stage0-setup" / "setup.json").read_text(encoding="utf-8"))
    items_path = REPO_ROOT / setup["items_path"]
    if guard.file_sha256(items_path) != setup["lock_sha256"]:
        raise guard.GuardError("split file no longer matches the run's lock sha256")
    stored = run_dir / scoring.METRICS_DIR
    if not (stored / "metrics.json").is_file():
        raise FileNotFoundError("the run has no stage7-metrics/metrics.json")
    tmp = Path(tempfile.mkdtemp(prefix="rescore-"))
    try:
        fresh = tmp / scoring.METRICS_DIR
        shutil.copytree(run_dir / "stage0-setup", tmp / "stage0-setup")
        shutil.copy2(run_dir / scoring.RESULTS, tmp / scoring.RESULTS)
        scoring.score_run(tmp, items_path, fresh)
        a, b = set(scoring.metric_files(stored)), set(scoring.metric_files(fresh))
        a.discard(Path("manifest.json"))
        differ = sorted(str(p) for p in a ^ b)
        differ += sorted(str(p) for p in a & b if (stored / p).read_bytes() != (fresh / p).read_bytes())
        return not differ, differ
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cli_rescore(args: argparse.Namespace) -> int:
    s = get_settings()
    try:
        run_dir = resolve_run(args.run, s)
        same, differ = rescore(run_dir)
    except (FileNotFoundError, guard.GuardError, scoring.ScoringError) as exc:
        print(f"rescore: {exc}", file=sys.stderr)
        return 1
    if same:
        print(f"rescore {run_dir.name}: byte-identical")
        return 0
    print(f"rescore {run_dir.name}: DIFFERS in {', '.join(differ)}", file=sys.stderr)
    return 1


# --- footnote eval hydrate --------------------------------------------------------------------------


def cli_hydrate(args: argparse.Namespace) -> int:
    import subprocess

    return subprocess.run([sys.executable, "-m", "eval.tools.hydrate"], cwd=REPO_ROOT, check=False).returncode
