"""Ingestion orchestration (plan 5.1): stage order, resume, run files, upload jobs and the `ingest` CLI. Spine-owned.

Stage functions live in their builders' modules (`model.STAGES[*].target`) with the signature
`fn(ctx: DocContext, rec: StageTimer, *artefacts_of_deps) -> Artefact`. They fill `rec` (status, notes, counts,
detail) and raise `IngestFailure(code)` to fail the document; any other exception becomes `internal_error`.

Resume contract (library runs): every stage record carries `input.fingerprint` = sha256 over (stage index, stage
version, document sha256, run config digest, the output fingerprints of its deps) and `output.fingerprint` = sha256 of
its artefact. A stage is skipped when its record is ok|warn, the input fingerprint matches and the stored artefact
still hashes to the output fingerprint; the store stage is skipped only if `store.is_stored` also confirms the row.
Uploads never write clear artefacts: all stages run in memory; records go to `traces` (summary = input/output/notes,
payload = the whole record, encrypted with the session key).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import json
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from footnote.ingest import model as m
from footnote.ingest.library import LibraryDoc, library_docs
from footnote.ingest.tmp import shm_workdir
from footnote.runs.canonical import sha256_canonical, write_json
from footnote.runs.record import RunRecord
from footnote.runs.stage import StageTimer, write_doc_stage
from footnote.settings import Settings, get_settings
from footnote.types import StageRecord, StageStatus, library_document_id, stage_dir_name, utc_now_iso

RUN_KIND = "ingest"
ART_DIR = "art"


# --- fingerprints ----------------------------------------------------------------------------------


def artefact_fingerprint(art: Any) -> str:
    """sha256 of an artefact: canonical JSON, except EmbedResult = meta + raw float32 bytes."""
    if isinstance(art, m.EmbedResult):
        vec = np.ascontiguousarray(np.asarray(art.vectors, dtype=np.float32))
        h = hashlib.sha256(
            sha256_canonical({"model": art.model, "digest": art.digest, "ordinals": art.ordinals}).encode()
        )
        h.update(vec.tobytes())
        return h.hexdigest()
    return sha256_canonical(art)


def input_fingerprint(spec: m.StageSpec, version: int, doc_sha256: str, config: str, deps: list[str]) -> str:
    return sha256_canonical(
        {"stage": spec.index, "version": version, "doc": doc_sha256, "config": config, "deps": deps}
    )


# --- sinks -----------------------------------------------------------------------------------------


class StageSink(Protocol):
    def start(self, spec: m.StageSpec) -> None: ...
    def load(self, spec: m.StageSpec, input_fp: str) -> tuple[Any, str] | None: ...
    def save(self, spec: m.StageSpec, record: StageRecord, artefact: Any | None) -> None: ...


class FileSink:
    """Library runs: runs/<run>/docs/<doc_id>/stageN.json (records) + art/stageN-<name>.json|.npy (artefacts)."""

    def __init__(self, run_dir: Path, source: m.DocSource, settings: Settings) -> None:
        self.run_dir = run_dir
        self.doc_dir = run_dir / "docs" / source.document_id
        self.source = source
        self.settings = settings
        write_json(self.doc_dir / "source.json", source)

    def _art(self, spec: m.StageSpec, ext: str) -> Path:
        return self.doc_dir / ART_DIR / f"stage{spec.index}-{spec.name}.{ext}"

    def start(self, spec: m.StageSpec) -> None:
        return None

    def load(self, spec: m.StageSpec, input_fp: str) -> tuple[Any, str] | None:
        rec_path = self.doc_dir / f"stage{spec.index}.json"
        if not rec_path.is_file():
            return None
        rec = StageRecord.model_validate(json.loads(rec_path.read_text(encoding="utf-8")))
        if rec.status not in (StageStatus.OK, StageStatus.WARN) or rec.input.get("fingerprint") != input_fp:
            return None
        art = self._read(spec)
        if art is None:
            return None
        fp = artefact_fingerprint(art)
        if fp != rec.output.get("fingerprint"):
            return None
        if spec.name == "store":
            store_mod = importlib.import_module("footnote.ingest.store")
            if not store_mod.is_stored(self.source.document_id, art.fingerprint, self.settings):
                return None
        return art, fp

    def _read(self, spec: m.StageSpec) -> Any | None:
        typ = m.ARTEFACT_TYPES[spec.index]
        if typ is m.EmbedResult:
            meta_p, vec_p = self._art(spec, "json"), self._art(spec, "npy")
            if not (meta_p.is_file() and vec_p.is_file()):
                return None
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            return m.EmbedResult(**meta, vectors=np.load(vec_p, allow_pickle=False))
        path = self._art(spec, "json")
        if not path.is_file():
            return None
        return typ.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def save(self, spec: m.StageSpec, record: StageRecord, artefact: Any | None) -> None:
        if artefact is not None:
            if isinstance(artefact, m.EmbedResult):
                meta = artefact.model_dump(exclude={"vectors"})
                write_json(self._art(spec, "json"), meta)
                vec_p = self._art(spec, "npy")
                tmp = vec_p.with_suffix(".tmp.npy")
                np.save(tmp, np.asarray(artefact.vectors, dtype=np.float32), allow_pickle=False)
                tmp.replace(vec_p)
            else:
                write_json(self._art(spec, "json"), artefact)
        write_doc_stage(self.run_dir, self.source.document_id, record)


class TraceSink:
    """Uploads: one encrypted `traces` row per stage; documents.status/stage follow the stages. Never resumes."""

    def __init__(self, document_id: uuid.UUID, session_id: uuid.UUID, dek: bytes) -> None:
        self.document_id = document_id
        self.session_id = session_id
        self.dek = dek

    def start(self, spec: m.StageSpec) -> None:
        from footnote.db.pool import connection
        from footnote.db.repos import documents
        from footnote.types import DocumentStatus

        with connection() as conn:
            documents.set_status(conn, self.document_id, DocumentStatus.PROCESSING, stage=spec.name)

    def load(self, spec: m.StageSpec, input_fp: str) -> tuple[Any, str] | None:
        return None

    def save(self, spec: m.StageSpec, record: StageRecord, artefact: Any | None) -> None:
        from footnote.db.pool import connection
        from footnote.db.repos import traces

        summary = {"input": record.input, "output": record.output, "notes": record.notes}
        with connection() as conn:
            traces.insert(
                conn,
                dek=self.dek,
                subject="ingest",
                subject_id=self.document_id,
                stage=record.index,
                name=record.name,
                status=record.status,
                ms=record.ms,
                summary=summary,
                payload=record.model_dump(mode="json"),
                session_id=self.session_id,
            )


# --- one document ----------------------------------------------------------------------------------


@dataclass
class DocOutcome:
    document_id: str
    doc_key: str | None
    status: str  # ready | failed | partial (stopped by --until)
    error_code: str | None = None
    failed_stage: str | None = None
    searchable: bool = True
    resumed: list[str] = field(default_factory=list)  # stage names skipped by fingerprint
    warnings: dict[str, int] = field(default_factory=dict)


def _resolve(target: str) -> tuple[Callable[..., Any], int]:
    mod_name, func = target.split(":")
    mod = importlib.import_module(mod_name)
    return getattr(mod, func), int(getattr(mod, "STAGE_VERSION", 1))


def run_document(
    ctx: m.DocContext,
    sink: StageSink,
    *,
    config: str,
    until: str = "store",
    resolve: Callable[[str], tuple[Callable[..., Any], int]] = _resolve,
) -> DocOutcome:
    """Run stages 1..`until` for one document. Unsearchable documents run triage, then store (row only)."""
    stop = m.STAGE_BY_NAME[until].index
    src = ctx.source
    out = DocOutcome(
        document_id=src.document_id, doc_key=src.doc_key, status="partial", searchable=src.searchable
    )
    arts: dict[int, Any] = {}
    fps: dict[int, str] = {}
    notes: list[str] = []
    for spec in m.DOC_STAGES:
        if spec.index > stop:
            break
        assert spec.target is not None
        if not src.searchable and spec.name not in ("triage", "store"):
            rec = StageTimer(spec.index, spec.name)
            rec.status = StageStatus.SKIPPED
            rec.notes.append(m.IngestWarning.NOT_SEARCHABLE.value)
            sink.save(spec, rec.record, None)
            arts[spec.index], fps[spec.index] = None, "none"
            continue
        fn, version = resolve(spec.target)
        in_fp = input_fingerprint(spec, version, src.sha256, config, [fps[d] for d in spec.deps])
        hit = sink.load(spec, in_fp)
        if hit is not None:
            arts[spec.index], fps[spec.index] = hit
            out.resumed.append(spec.name)
            continue
        ctx.check_deadline()
        sink.start(spec)
        rec = StageTimer(spec.index, spec.name)
        art: Any = None
        code: m.IngestError | None = None
        try:
            with rec:
                art = fn(ctx, rec, *[arts[d] for d in spec.deps])
        except m.IngestFailure as exc:
            code = exc.code
        except Exception:  # noqa: BLE001 - StageTimer noted exception:<Type>; never the message
            code = m.IngestError.INTERNAL_ERROR
        rec.input["fingerprint"] = in_fp
        if code is not None:
            rec.notes.append(code.value)
            sink.save(spec, rec.record, None)
            out.status, out.error_code, out.failed_stage = "failed", code.value, spec.name
            break
        fps[spec.index] = artefact_fingerprint(art)
        rec.output["fingerprint"] = fps[spec.index]
        notes.extend(rec.notes)
        sink.save(spec, rec.record, art)
        arts[spec.index] = art
    else:
        out.status = "ready"
    out.warnings = m.warning_counts(notes)
    return out


def _context(
    src: m.DocSource,
    pdf: bytes,
    pdf_path: Path,
    workdir: Path,
    settings: Settings,
    job: str,
    run_dir: Path | None,
) -> m.DocContext:
    return m.DocContext(
        source=src,
        pdf=pdf,
        pdf_path=pdf_path,
        workdir=workdir,
        settings=settings,
        job=job,
        run_dir=run_dir,
        deadline=time.monotonic() + settings.ingest.doc_time_limit_s,
    )


# --- library runs ----------------------------------------------------------------------------------


def find_resumable_run(settings: Settings, index: str, config: str) -> RunRecord | None:
    """Latest ingest run left `running` (killed) with the same index and config digest."""
    base = settings.resolve(settings.paths.runs_dir)
    for d in sorted(base.glob(f"*_{RUN_KIND}_*"), reverse=True):
        mf = d / "manifest.json"
        if not mf.is_file():
            continue
        man = json.loads(mf.read_text(encoding="utf-8"))
        if (
            man.get("status") == "running"
            and man.get("index") == index
            and man.get("config_digest") == config
        ):
            rec = RunRecord(man["run_id"], d)
            rec._manifest = man
            return rec
    return None


def _stage0(run: RunRecord, docs: list[LibraryDoc]) -> None:
    with run.stage(0, "fetch") as st:
        rows = [
            {
                "doc_key": d.source.doc_key,
                "file": d.source.name,
                "bytes": d.source.bytes,
                "sha256": d.source.sha256,
                "state": d.source.fetch.value,
                "document_id": d.source.document_id,
            }
            for d in docs
        ]
        st.jsonl("fetch", rows)
        drift = [d.source.doc_key or "" for d in docs if d.source.fetch is m.FetchState.DRIFT]
        missing = [d.source.doc_key or "" for d in docs if d.source.fetch is m.FetchState.MISSING]
        st.input = {"manifest_rows": len(docs)}
        st.output = {
            "ok": len(docs) - len(drift) - len(missing),
            "drift": len(drift),
            "missing": len(missing),
        }
        st.notes = [m.IngestWarning.FETCH_DRIFT.value] * bool(drift) + [
            m.IngestError.FETCH_MISSING.value
        ] * bool(missing)
        st.status = StageStatus.WARN if (drift or missing) else StageStatus.OK
        st.detail = m.FetchDetail(
            total=len(docs), ok=st.output["ok"], drift=drift, missing=missing
        ).model_dump(mode="json")


def _summaries(run: RunRecord) -> None:
    """Run-level stageN-<name>/manifest.json for per-document stages: status counts and warning totals."""
    for spec in m.DOC_STAGES:
        counts: dict[str, int] = {}
        warns: dict[str, int] = {}
        ms = 0
        for p in sorted((run.dir / "docs").glob(f"*/stage{spec.index}.json")):
            rec = StageRecord.model_validate(json.loads(p.read_text(encoding="utf-8")))
            counts[rec.status.value] = counts.get(rec.status.value, 0) + 1
            ms += rec.ms
            for k, v in m.warning_counts(rec.notes).items():
                warns[k] = warns.get(k, 0) + v
        if not counts:
            continue
        status = (
            StageStatus.FAILED
            if counts.get("failed")
            else StageStatus.WARN
            if counts.get("warn")
            else StageStatus.OK
        )
        summary = StageRecord(
            index=spec.index,
            name=spec.name,
            status=status,
            started_at=utc_now_iso(),
            ms=ms,
            output={"documents": counts},
            notes=sorted(warns),
            detail={"warnings": warns},
        )
        write_json(run.dir / stage_dir_name(spec.index, spec.name) / "manifest.json", summary)


def _job_name(src: m.DocSource, run_id: str) -> str:
    key = (src.doc_key or src.document_id[:8]).lower()
    return f"{key}-{run_id.rsplit('_', 1)[-1]}"


def ingest_documents(
    docs: list[LibraryDoc], run: RunRecord, settings: Settings, *, until: str = "store"
) -> list[DocOutcome]:
    config = run.manifest["config_digest"]
    outcomes: list[DocOutcome] = []
    for d in docs:
        src = d.source
        if src.fetch is m.FetchState.MISSING:
            outcomes.append(
                DocOutcome(
                    src.document_id,
                    src.doc_key,
                    "failed",
                    m.IngestError.FETCH_MISSING.value,
                    "fetch",
                    src.searchable,
                )
            )
            continue
        pdf = d.path.read_bytes()
        sink = FileSink(run.dir, src, settings)
        with shm_workdir(_job_name(src, run.run_id), shm_dir=settings.resolve(settings.paths.shm_dir)) as wd:
            ctx = _context(src, pdf, d.path, wd, settings, _job_name(src, run.run_id), run.dir)
            outcome = run_document(ctx, sink, config=config, until=until)
        outcomes.append(outcome)
        _print_outcome(outcome)
    return outcomes


def _print_outcome(o: DocOutcome) -> None:
    extra = f" {o.failed_stage}:{o.error_code}" if o.error_code else ""
    resumed = f" (resumed {len(o.resumed)})" if o.resumed else ""
    print(f"{o.doc_key or o.document_id[:8]:<6} {o.status}{extra}{resumed}", flush=True)


def _finish_run(run: RunRecord, outcomes: list[DocOutcome], settings: Settings, *, until: str) -> None:
    _summaries(run)
    if until == "store" and run.manifest.get("index") in ("all", "slice"):
        atlas_mod = importlib.import_module("footnote.ingest.atlas")
        # A failed atlas never fails the ingest (I9): StageWriter records it as failed, the run goes on.
        with contextlib.suppress(Exception), run.stage(9, "atlas") as st:
            atlas_mod.build_atlas(run.dir, st, settings)
    failed = {
        o.doc_key or o.document_id: f"{o.failed_stage}:{o.error_code}"
        for o in outcomes
        if o.status == "failed"
    }
    fingerprint = None
    if until == "store":
        fingerprint = importlib.import_module("footnote.ingest.store").library_fingerprint(settings)
    run.update_manifest(
        documents=len(outcomes),
        ready=sum(o.status == "ready" for o in outcomes),
        searchable_ready=sum(o.status == "ready" and o.searchable for o in outcomes),
        failed=failed,
        until=until,
        embedder_digest=settings.embedding.digest,
        fingerprint=fingerprint,
    )
    run.finish("ok")
    if until == "store":
        _db_run(run, settings, finish=True, fingerprint=fingerprint)


def _db_run(run: RunRecord, settings: Settings, *, finish: bool, fingerprint: str | None = None) -> None:
    """The `runs` table row (S7: the caller writes it). Only for runs that reach the store stage."""
    from footnote.db.pool import connection
    from footnote.db.repos import runs
    from footnote.types import Provider

    with connection() as conn:
        if finish:
            runs.finish(conn, run.run_id, status="ok", fingerprint=fingerprint)
        elif runs.get(conn, run.run_id) is None:
            runs.insert(
                conn,
                run_id=run.run_id,
                kind=RUN_KIND,
                provider=Provider.OLLAMA,
                model=settings.embedding.model,
                config_digest=run.manifest["config_digest"],
                git_sha=run.manifest.get("git_sha"),
            )


def ingest_library(
    settings: Settings | None = None,
    *,
    index: str = "all",
    fresh: bool = False,
    only: set[str] | None = None,
    until: str = "store",
) -> tuple[RunRecord, list[DocOutcome]]:
    """`make ingest-library`: resumes the latest killed run with the same index and config unless `fresh`."""
    from footnote.runs.fingerprint import config_digest
    from footnote.runs.gpulock import GpuLock

    s = settings or get_settings()
    docs = library_docs(s, index=index, only=only)
    config = config_digest(s)
    run = None if fresh else find_resumable_run(s, index, config)
    if run is None:
        run = RunRecord.create(RUN_KIND, settings=s)
        run.update_manifest(index=index, only=sorted(only) if only else None)
    print(f"ingest run {run.run_id} ({len(docs)} documents)", flush=True)
    if until == "store":
        _db_run(run, s, finish=False)
    lock_path = s.resolve(s.probe.ingest_lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(run.run_id + "\n", encoding="utf-8")
    try:
        _stage0(run, docs)
        if m.STAGE_BY_NAME[until].index >= m.STAGE_BY_NAME["embed"].index:
            with GpuLock(RUN_KIND):
                outcomes = ingest_documents(docs, run, s, until=until)
        else:
            outcomes = ingest_documents(docs, run, s, until=until)
        _finish_run(run, outcomes, s, until=until)
    finally:
        lock_path.unlink(missing_ok=True)
    return run, outcomes


def adhoc_doc(path: Path, settings: Settings) -> LibraryDoc:
    """A PDF outside the manifest (e.g. data/samples/Mietvertrag_Mueller.pdf): family detected, never stored."""
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    src = m.DocSource(
        document_id=str(library_document_id(sha)),
        scope="library",
        name=path.name,
        sha256=sha,
        bytes=len(data),
    )
    return LibraryDoc(source=src, path=path)


# --- uploads (worker hand-off) ---------------------------------------------------------------------


def enqueue_upload(conn: Any, document_id: uuid.UUID) -> int:
    """Called by the upload route after the documents row and the encrypted blob exist (same transaction)."""
    from footnote.db.repos import jobs

    return jobs.enqueue(conn, kind=m.JOB_KIND_INGEST, document_id=document_id)


def ingest_upload(document_id: uuid.UUID, *, job: str, settings: Settings | None = None) -> DocOutcome:
    """Decrypt the blob into memory, run every stage, trace each one; the store stage sets `ready`.

    The caller (worker loop, P2-C) finishes or fails the job from the outcome. A missing row = `cancelled`.
    """
    from footnote.crypto.blobs import read_blob
    from footnote.crypto.keys import get_key_manager
    from footnote.db.pool import connection
    from footnote.db.repos import documents
    from footnote.runs.fingerprint import config_digest
    from footnote.types import DocumentStatus

    s = settings or get_settings()
    keys = get_key_manager()
    with connection() as conn:
        row = documents.get(conn, document_id, keys=keys)
    if row is None or row.session_id is None:
        return DocOutcome(str(document_id), None, "failed", m.IngestError.CANCELLED.value, None)
    dek = keys.dek(row.key_id)
    pdf = read_blob(dek, document_id)
    src = m.DocSource(
        document_id=str(document_id),
        scope="session",
        name=row.name,
        sha256=hashlib.sha256(pdf).hexdigest(),
        bytes=len(pdf),
        language=row.language,
        session_id=str(row.session_id),
    )
    sink = TraceSink(document_id, row.session_id, dek)
    with shm_workdir(job, shm_dir=s.resolve(s.paths.shm_dir)) as wd:
        pdf_path = wd / "doc.pdf"
        pdf_path.write_bytes(pdf)
        ctx = _context(src, pdf, pdf_path, wd, s, job, None)
        outcome = run_document(ctx, sink, config=config_digest(s))
    if outcome.status == "failed":
        with connection() as conn:
            documents.set_status(
                conn,
                document_id,
                DocumentStatus.FAILED,
                stage=outcome.failed_stage,
                error_code=outcome.error_code,
            )
    return outcome


def run_job(job: Any, *, settings: Settings | None = None) -> DocOutcome:
    """Worker entry point for one claimed `jobs` row (kind `ingest`)."""
    if job.kind != m.JOB_KIND_INGEST:
        raise ValueError("unknown job kind")
    return ingest_upload(job.document_id, job=f"job{job.id}", settings=settings)


# --- CLI -------------------------------------------------------------------------------------------


def _only(value: str | None) -> set[str] | None:
    return {v.strip() for v in value.split(",") if v.strip()} if value else None


def cli_ingest_library(args: argparse.Namespace) -> int:
    run, outcomes = ingest_library(
        index=args.index, fresh=args.fresh, only=_only(args.only), until=args.until
    )
    failed = [o for o in outcomes if o.status == "failed"]
    print(
        f"run {run.run_id}: {len(outcomes) - len(failed)} {args.until if args.until != 'store' else 'ready'}, "
        f"{len(failed)} failed"
    )
    return 0


def cli_ingest_doc(args: argparse.Namespace) -> int:
    s = get_settings()
    ref = args.ref
    docs = library_docs(s, only={ref})
    if docs:
        doc = docs[0]
        until = args.until
    else:
        path = Path(ref)
        if not path.is_file():
            print("ingest doc: not a manifest doc_id, file name or PDF path", file=sys.stderr)
            return 2
        doc = adhoc_doc(path, s)
        until = (
            args.until
            if m.STAGE_BY_NAME[args.until].index <= m.STAGE_BY_NAME["metadata"].index
            else "metadata"
        )
    if args.run:
        base = s.resolve(s.paths.runs_dir)
        run_dir = Path(args.run) if Path(args.run).is_dir() else base / args.run
        run = RunRecord(run_dir.name, run_dir)
        run._manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    else:
        run = RunRecord.create(RUN_KIND, settings=s)
        run.update_manifest(index="doc", only=[doc.source.doc_key or doc.source.name])
    [outcome] = ingest_documents([doc], run, s, until=until)
    if not args.run:
        _summaries(run)
        run.update_manifest(
            documents=1,
            ready=int(outcome.status == "ready"),
            until=until,
            failed={}
            if outcome.status != "failed"
            else {outcome.doc_key or outcome.document_id: f"{outcome.failed_stage}:{outcome.error_code}"},
        )
        run.finish("ok")
    print(f"run {run.run_id}: docs/{outcome.document_id}/")
    return 0 if outcome.status != "failed" else 1


def latest_run(settings: Settings) -> Path | None:
    runs = sorted(settings.resolve(settings.paths.runs_dir).glob(f"*_{RUN_KIND}_*"))
    return runs[-1] if runs else None


def run_status(run_dir: Path) -> dict[str, Any]:
    """Per-document last stage + status from the run files (no DB)."""
    man = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    docs = []
    for doc_dir in sorted((run_dir / "docs").glob("*")):
        src = json.loads((doc_dir / "source.json").read_text(encoding="utf-8"))
        recs = sorted(
            (
                StageRecord.model_validate(json.loads(p.read_text(encoding="utf-8")))
                for p in doc_dir.glob("stage*.json")
            ),
            key=lambda r: r.index,
        )
        last = recs[-1] if recs else None
        code = next((n for n in (last.notes if last else []) if n in {e.value for e in m.IngestError}), None)
        docs.append(
            {
                "doc_key": src.get("doc_key"),
                "document_id": src["document_id"],
                "stage": last.name if last else None,
                "status": last.status.value if last else None,
                "code": code,
                "warnings": m.warning_counts(n for r in recs for n in r.notes),
            }
        )
    return {
        "run_id": man["run_id"],
        "status": man.get("status"),
        "index": man.get("index"),
        "documents": docs,
    }


def cli_ingest_status(args: argparse.Namespace) -> int:
    s = get_settings()
    run_dir = (s.resolve(s.paths.runs_dir) / args.run) if args.run else latest_run(s)
    if run_dir is None or not (run_dir / "manifest.json").is_file():
        print("ingest status: no ingest run found", file=sys.stderr)
        return 1
    st = run_status(run_dir)
    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return 0
    print(f"{st['run_id']}  status={st['status']}  index={st['index']}  documents={len(st['documents'])}")
    for d in st["documents"]:
        warn = ",".join(f"{k}={v}" for k, v in d["warnings"].items())
        print(
            f"  {d['doc_key'] or d['document_id'][:8]:<6} {d['stage'] or '-':<10} {d['status'] or '-':<8} "
            f"{d['code'] or ''} {warn}"
        )
    return 0


__all__ = [
    "DocOutcome",
    "FileSink",
    "TraceSink",
    "cli_ingest_doc",
    "cli_ingest_library",
    "cli_ingest_status",
    "enqueue_upload",
    "ingest_library",
    "ingest_upload",
    "run_document",
    "run_job",
]
