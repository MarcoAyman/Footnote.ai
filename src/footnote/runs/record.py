"""RunRecord: the run directory and its manifest (plan 10.7-10.8). Files only; the DB row is the caller's (S7)."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from footnote.runs.canonical import write_json
from footnote.runs.fingerprint import config_digest
from footnote.runs.stage import StageWriter
from footnote.settings import REPO_ROOT, Settings, get_settings
from footnote.types import make_run_id


def git_sha() -> tuple[str | None, bool]:
    """(HEAD sha, working tree dirty). (None, False) outside a git checkout. Never raises."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5, check=True
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            ).stdout.strip()
        )
        return sha or None, dirty
    except (OSError, subprocess.SubprocessError):
        return None, False


class RunRecord:
    def __init__(self, run_id: str, dir: Path) -> None:
        self.run_id = run_id
        self.dir = dir
        self._manifest: dict[str, Any] = {}

    @classmethod
    def create(
        cls,
        kind: str,
        *,
        settings: Settings | None = None,
        runs_dir: Path | None = None,
        now: datetime | None = None,
    ) -> RunRecord:
        s = settings or get_settings()
        now = now or datetime.now(UTC)
        run_id = make_run_id(kind, now, hex_len=s.runs.run_id_hex)
        base = Path(runs_dir) if runs_dir is not None else s.resolve(s.paths.runs_dir)
        rec = cls(run_id, base / run_id)
        rec.dir.mkdir(parents=True, exist_ok=False)
        sha, dirty = git_sha()
        rec._manifest = {
            "run_id": run_id,
            "kind": kind,
            "started_at": now.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "git_sha": sha,
            "git_dirty": dirty,
            "config_digest": config_digest(s),
            "status": "running",
        }
        rec._write()
        return rec

    def _write(self) -> None:
        write_json(self.dir / "manifest.json", self._manifest)

    def update_manifest(self, **fields: Any) -> None:
        self._manifest.update(fields)
        self._write()

    @property
    def manifest(self) -> dict[str, Any]:
        return dict(self._manifest)

    def stage(self, index: int, name: str) -> StageWriter:
        return StageWriter(self.dir, index, name)

    def finish(self, status: Literal["ok", "failed", "invalid"]) -> None:
        self._manifest["status"] = status
        self._manifest["finished_at"] = (
            datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        )
        self._write()
