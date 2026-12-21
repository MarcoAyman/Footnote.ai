"""footnote.evalrun.guard: lock check, test-split guard and the test-run log (no real split files)."""

import hashlib
import json

import pytest

from footnote.evalrun import guard


def _lock(tmp_path, content=b'{"id":"x"}\n'):
    split = tmp_path / "eval" / "testset" / "de_v1"
    split.mkdir(parents=True)
    (split / "dev.jsonl").write_bytes(content)
    lock = {
        "files": {
            "dev": {"path": "eval/testset/de_v1/dev.jsonl", "sha256": hashlib.sha256(content).hexdigest()}
        }
    }
    (tmp_path / guard.LOCK).write_text(json.dumps(lock), encoding="utf-8")
    return split / "dev.jsonl"


def test_split_file_matches_lock(tmp_path):
    path = _lock(tmp_path)
    got, sha = guard.split_file("dev", root=tmp_path)
    assert got == path and sha == hashlib.sha256(path.read_bytes()).hexdigest()


def test_split_file_refuses_drift_and_unknown(tmp_path):
    path = _lock(tmp_path)
    path.write_bytes(b'{"id":"y"}\n')
    with pytest.raises(guard.GuardError, match="does not match"):
        guard.split_file("dev", root=tmp_path)
    with pytest.raises(guard.GuardError, match="not in the lock"):
        guard.split_file("test", root=tmp_path)


def test_guard_refuses_dirty_tree(settings, monkeypatch):
    monkeypatch.setattr(guard, "git_sha", lambda: ("abc", True))
    with pytest.raises(guard.GuardError, match="not clean"):
        guard.check_test_guard(settings)


def test_guard_refuses_missing_tag_and_other_digest(settings, monkeypatch):
    monkeypatch.setattr(guard, "git_sha", lambda: ("abc", False))
    monkeypatch.setattr(guard, "tag_digest", lambda **_: None)
    with pytest.raises(guard.GuardError, match="missing"):
        guard.check_test_guard(settings)
    monkeypatch.setattr(guard, "tag_digest", lambda **_: "0" * 64)
    with pytest.raises(guard.GuardError, match="differs"):
        guard.check_test_guard(settings)


def test_guard_passes_on_equal_digest(settings, monkeypatch):
    from footnote.runs.fingerprint import config_digest

    monkeypatch.setattr(guard, "git_sha", lambda: ("abc", False))
    monkeypatch.setattr(guard, "tag_digest", lambda **_: config_digest(settings))
    assert guard.check_test_guard(settings) == config_digest(settings)


def test_freeze_message_round_trips(settings):
    from footnote.runs.fingerprint import config_digest

    m = guard._DIGEST_RE.search(guard.freeze_message(settings))
    assert m and m.group(1) == config_digest(settings)


def test_append_test_run(tmp_path):
    (tmp_path / "eval").mkdir()
    guard.append_test_run({"run_id": "r1", "status": "ok"}, root=tmp_path)
    guard.append_test_run({"run_id": "r2", "status": "failed"}, root=tmp_path)
    lines = (tmp_path / guard.TEST_RUNS).read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["run_id"] for x in lines] == ["r1", "r2"]
