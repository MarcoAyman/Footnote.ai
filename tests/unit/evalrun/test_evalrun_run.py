"""footnote.evalrun.run: settings overrides, the test-split refusal and the byte-identical rescore."""

import argparse
import hashlib
import json

from footnote.evalrun import guard, run, scoring


def test_with_retrieval_overrides_only_given_values(settings):
    before = settings.retrieval.rrf_k
    other = 30 if before != 30 else 60
    s = run.with_retrieval(settings, rrf_k=other, anchor=2, grade_low_min=0.4)
    assert (s.retrieval.rrf_k, s.retrieval.weights.anchor, s.retrieval.grade_low_min) == (other, 2.0, 0.4)
    assert s.retrieval.weights.bm25 == settings.retrieval.weights.bm25
    assert settings.retrieval.rrf_k == before  # the original is untouched


def test_pinned_model(settings):
    assert run.pinned_model("ollama", settings) == settings.providers.ollama.chat_model
    assert run.pinned_model("nvidia", settings) == settings.eval.cloud_answerer


def test_test_split_refused_without_guard(settings, monkeypatch, capsys):
    monkeypatch.setattr(guard, "split_file", lambda split, root=None: (None, "x"))

    def refuse(_s):
        raise guard.GuardError("the working tree is not clean (commit or stash first)")

    monkeypatch.setattr(guard, "check_test_guard", refuse)
    called = []
    monkeypatch.setattr(run, "execute", lambda *a, **k: called.append(1))
    monkeypatch.setattr(guard, "append_test_run", lambda e, root=None: called.append(e))
    args = argparse.Namespace(split="test", provider="ollama", slice=False, retrieval_only=False)
    assert run.cli_eval_run(args) == 1
    assert not called  # nothing ran, nothing logged
    assert "refused" in capsys.readouterr().err


def _fake_run(tmp_path, monkeypatch):
    items = tmp_path / "dev.jsonl"
    items.write_text('{"id":"a","type":"A1"}\n', encoding="utf-8")
    monkeypatch.setattr(run, "REPO_ROOT", tmp_path)
    rd = tmp_path / "runs" / "r1"
    (rd / "stage0-setup").mkdir(parents=True)
    setup = {"items_path": "dev.jsonl", "lock_sha256": hashlib.sha256(items.read_bytes()).hexdigest()}
    (rd / "stage0-setup" / "setup.json").write_text(json.dumps(setup), encoding="utf-8")
    (rd / "results.jsonl").write_text('{"item_id":"a","status":"failed"}\n', encoding="utf-8")

    def fake_score(run_dir, items_path, out=None):
        out = out or run_dir / scoring.METRICS_DIR
        (out / "by_type" / "A1").mkdir(parents=True, exist_ok=True)
        body = (run_dir / "results.jsonl").read_bytes()
        (out / "metrics.json").write_bytes(body)
        (out / "by_type" / "A1" / "metrics.json").write_bytes(body)
        return {}

    monkeypatch.setattr(scoring, "score_run", fake_score)
    fake_score(rd, items)
    (rd / scoring.METRICS_DIR / "manifest.json").write_text("{}", encoding="utf-8")
    return rd


def test_rescore_identical_then_detects_change(tmp_path, monkeypatch):
    rd = _fake_run(tmp_path, monkeypatch)
    assert run.rescore(rd) == (True, [])
    (rd / scoring.METRICS_DIR / "by_type" / "A1" / "metrics.json").write_text("tampered", encoding="utf-8")
    same, differ = run.rescore(rd)
    assert not same and differ == ["by_type/A1/metrics.json"]


def test_rescore_refuses_changed_split(tmp_path, monkeypatch):
    rd = _fake_run(tmp_path, monkeypatch)
    (tmp_path / "dev.jsonl").write_text('{"id":"b"}\n', encoding="utf-8")
    try:
        run.rescore(rd)
    except guard.GuardError as exc:
        assert "lock" in str(exc)
    else:
        raise AssertionError("rescore must refuse a changed split file")
