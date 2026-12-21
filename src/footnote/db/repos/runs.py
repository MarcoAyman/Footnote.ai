"""runs: one row per run record (plan 6, 10.7). Written by the caller; RunRecord writes files only (S7)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import psycopg
from psycopg.rows import dict_row

from footnote.types import Provider

_COLS = "run_id, kind, started_at, finished_at, provider, model, config_digest, fingerprint, git_sha, status"
RunStatus = Literal["running", "ok", "failed", "invalid"]


@dataclass(frozen=True)
class RunRow:
    run_id: str
    kind: str
    started_at: datetime
    finished_at: datetime | None
    provider: Provider | None
    model: str | None
    config_digest: str
    fingerprint: str | None
    git_sha: str | None
    status: str


def _row(r: dict[str, Any]) -> RunRow:
    return RunRow(**{**r, "provider": Provider(r["provider"]) if r["provider"] else None})


def insert(
    conn: psycopg.Connection,
    *,
    run_id: str,
    kind: str,
    provider: Provider | None,
    model: str | None,
    config_digest: str,
    git_sha: str | None,
    started_at: datetime | None = None,
) -> RunRow:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "INSERT INTO runs (run_id, kind, started_at, provider, model, config_digest, git_sha) "
            f"VALUES (%s, %s, COALESCE(%s, now()), %s, %s, %s, %s) RETURNING {_COLS}",
            (
                run_id,
                kind,
                started_at,
                Provider(provider).value if provider is not None else None,
                model,
                config_digest,
                git_sha,
            ),
        )
        .fetchone()
    )
    return _row(r)


def finish(
    conn: psycopg.Connection,
    run_id: str,
    *,
    status: Literal["ok", "failed", "invalid"],
    fingerprint: str | None = None,
) -> bool:
    if status not in ("ok", "failed", "invalid"):
        raise ValueError("run status must be ok, failed or invalid")
    cur = conn.execute(
        "UPDATE runs SET status = %s, fingerprint = COALESCE(%s, fingerprint), finished_at = now() WHERE run_id = %s",
        (status, fingerprint, run_id),
    )
    return cur.rowcount > 0


def get(conn: psycopg.Connection, run_id: str) -> RunRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM runs WHERE run_id = %s", (run_id,))
        .fetchone()
    )
    return _row(r) if r else None
