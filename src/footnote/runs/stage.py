"""Stage timing and stage files (plan 5, 10.7). Notes hold codes and type names only, never exception text."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from footnote.runs.canonical import write_json, write_jsonl
from footnote.types import StageEnvelope, StageRecord, StageStatus, StageSubject, stage_dir_name, utc_now_iso


class StageTimer:
    """Context manager that fills a StageRecord. No I/O (encrypted turn traces use it directly)."""

    def __init__(self, index: int, name: str) -> None:
        self.index = index
        self.name = name
        self.input: dict[str, Any] = {}
        self.output: dict[str, Any] = {}
        self.notes: list[str] = []
        self.detail: dict[str, Any] | None = None
        self.status: StageStatus = StageStatus.OK
        self._started_at = utc_now_iso()
        self._t0 = time.perf_counter()
        self._ms = 0

    def __enter__(self) -> StageTimer:
        self._started_at = utc_now_iso()
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self._ms = int((time.perf_counter() - self._t0) * 1000)
        if exc_type is not None:
            self.status = StageStatus.FAILED
            self.notes.append(f"exception:{exc_type.__name__}")
        self._finish()
        return False

    def _finish(self) -> None:
        """Hook for subclasses; runs after status and timing are final."""

    @property
    def record(self) -> StageRecord:
        return StageRecord(
            index=self.index,
            name=self.name,
            status=self.status,
            started_at=self._started_at,
            ms=self._ms,
            input=self.input,
            output=self.output,
            notes=list(self.notes),
            detail=self.detail,
        )


class StageWriter(StageTimer):
    """Writes `<run_dir>/stageN-<name>/manifest.json` (a StageRecord) plus jsonl/json artefacts."""

    def __init__(self, run_dir: Path, index: int, name: str) -> None:
        super().__init__(index, name)
        self.dir = Path(run_dir) / stage_dir_name(index, name)

    def jsonl(self, name: str, rows: Iterable[Any]) -> Path:
        path = self.dir / f"{name}.jsonl"
        write_jsonl(path, rows)
        return path

    def json(self, name: str, obj: Any) -> Path:
        path = self.dir / f"{name}.json"
        write_json(path, obj)
        return path

    def _finish(self) -> None:
        write_json(self.dir / "manifest.json", self.record)


def write_doc_stage(run_dir: Path, doc_id: uuid.UUID | str, record: StageRecord) -> Path:
    """`<run_dir>/docs/<doc_id>/stage{index}.json` for per-document ingest stages."""
    path = Path(run_dir) / "docs" / str(doc_id) / f"stage{record.index}.json"
    write_json(path, record)
    return path


def read_stages(run_dir: Path) -> StageEnvelope:
    """Every `stageN-*/manifest.json` of a run, ordered by index, as the glass-box envelope."""
    run_dir = Path(run_dir)
    records = []
    for manifest in run_dir.glob("stage*-*/manifest.json"):
        records.append(StageRecord.model_validate(json.loads(manifest.read_text(encoding="utf-8"))))
    records.sort(key=lambda r: r.index)
    return StageEnvelope(subject=StageSubject.RUN, subject_id=run_dir.name, stages=records)
