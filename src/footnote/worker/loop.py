"""The ingestion worker (plan 4.1, 6): claim a job, run the pipeline, finish or fail the job. Owner: P2-C.

`footnote worker [--once]`: the janitor runs first (finish deletes, requeue stale jobs), then the loop polls the
`jobs` table every `worker.poll_interval_s`. One job at a time. A job whose session is deleted meanwhile is
cancelled by the delete itself (`jobs.finish` / `jobs.fail` only move a job that is still `running`).
"""

from __future__ import annotations

import argparse
import logging
import signal
import time
from types import FrameType

from footnote.settings import Settings, get_settings

log = logging.getLogger("footnote.worker")

_STOP = False


def _on_signal(signum: int, frame: FrameType | None) -> None:
    global _STOP
    _STOP = True


def work_once(*, settings: Settings | None = None) -> bool:
    """Claim the oldest queued job and run it. True if a job was processed, False if the queue was empty."""
    from footnote.db.pool import connection
    from footnote.db.repos import documents, jobs
    from footnote.ingest import model as m
    from footnote.ingest import pipeline
    from footnote.types import DocumentStatus

    s = settings or get_settings()
    with connection() as conn:
        job = jobs.claim_next(conn)
    if job is None:
        return False
    code: str | None = None
    try:
        outcome = pipeline.run_job(job, settings=s)
        if outcome.status == "failed":
            code = outcome.error_code or m.IngestError.INTERNAL_ERROR.value
    except Exception as exc:  # noqa: BLE001 - type name only: messages can carry document text
        log.error("job %s failed: %s", job.id, type(exc).__name__)
        code = m.IngestError.INTERNAL_ERROR.value
        try:
            with connection() as conn:
                documents.set_status(conn, job.document_id, DocumentStatus.FAILED, error_code=code)
        except Exception as exc2:  # noqa: BLE001
            log.error("job %s: could not mark the document failed: %s", job.id, type(exc2).__name__)
    with connection() as conn:
        if code is None:
            jobs.finish(conn, job.id)
        else:
            jobs.fail(conn, job.id, code)
    return True


def cli_worker(args: argparse.Namespace) -> int:
    from footnote.worker.janitor import run_janitor

    s = get_settings()
    counts = run_janitor()
    print("janitor " + " ".join(f"{k}={v}" for k, v in counts.items()), flush=True)
    if getattr(args, "once", False):
        work_once(settings=s)
        return 0
    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)
    print("worker ready", flush=True)
    while not _STOP:
        if not work_once(settings=s):
            time.sleep(s.worker.poll_interval_s)
    return 0
