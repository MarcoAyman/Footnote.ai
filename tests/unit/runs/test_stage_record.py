import json
import re
from datetime import UTC, datetime

import pytest

from footnote.runs.gpulock import GpuBusy, GpuLock
from footnote.runs.record import RunRecord
from footnote.runs.stage import StageTimer, read_stages, write_doc_stage
from footnote.types import StageStatus


def test_run_dir_layout(settings, tmp_path):
    rec = RunRecord.create(
        "eval", settings=settings, runs_dir=tmp_path, now=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    )
    assert re.fullmatch(r"20260102-030405_eval_[0-9a-f]{8}", rec.run_id)
    assert rec.dir == tmp_path / rec.run_id
    m = json.loads((rec.dir / "manifest.json").read_text())
    assert m["status"] == "running" and m["kind"] == "eval" and len(m["config_digest"]) == 64
    assert {"run_id", "started_at", "git_sha", "git_dirty"} <= set(m)
    with rec.stage(0, "retrieve") as st:
        st.input = {"n": 1}
        st.jsonl("hits", [{"b": 1, "a": 2}])
    assert (rec.dir / "stage0-retrieve" / "manifest.json").is_file()
    assert (rec.dir / "stage0-retrieve" / "hits.jsonl").read_text() == '{"a":2,"b":1}\n'
    rec.update_manifest(seed=7)
    rec.finish("ok")
    m = json.loads((rec.dir / "manifest.json").read_text())
    assert m["status"] == "ok" and m["seed"] == 7 and "finished_at" in m
    env = read_stages(rec.dir)
    assert env.subject_id == rec.run_id and [s.name for s in env.stages] == ["retrieve"]


def test_stage_writer_failure_recorded_and_reraised(settings, tmp_path):
    rec = RunRecord.create("eval", settings=settings, runs_dir=tmp_path)
    with pytest.raises(ValueError), rec.stage(1, "boom"):
        raise ValueError("clear text must not be stored")
    text = (rec.dir / "stage1-boom" / "manifest.json").read_text()
    assert "exception:ValueError" in text and "clear text" not in text
    assert json.loads(text)["status"] == "failed"


def test_stage_timer_no_io():
    with StageTimer(2, "x") as t:
        t.notes.append("n")
    assert t.record.status is StageStatus.OK and t.record.ms >= 0


def test_write_doc_stage(settings, tmp_path):
    with StageTimer(3, "chunk") as t:
        pass
    p = write_doc_stage(tmp_path, "doc-1", t.record)
    assert p == tmp_path / "docs" / "doc-1" / "stage3.json" and p.is_file()


def test_gpulock_exclusive_and_stale(tmp_path):
    path = tmp_path / "gpu.lock"
    path.write_text('{"pid": 999999, "kind": "dead", "started_at": "x"}')  # stale note from a dead run
    with GpuLock("ingest", path):
        assert json.loads(path.read_text())["kind"] == "ingest"
        with pytest.raises(GpuBusy), GpuLock("eval", path):
            pass
    with GpuLock("eval", path):  # released: acquirable again
        pass
