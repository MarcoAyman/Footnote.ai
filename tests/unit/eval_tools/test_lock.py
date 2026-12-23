"""The frozen lock: split files (git-ignored until the test set is published) must match it when present; the lock itself is well formed."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LOCK = ROOT / "eval" / "testset" / "de_v1.lock"


@pytest.mark.skipif(not LOCK.exists(), reason="lock not written yet")
def test_lock_counts_match_the_plan():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    dev, test = lock["files"]["dev"], lock["files"]["test"]
    assert (dev["items"], dev["answerable"], dev["unanswerable"]) == (60, 48, 12)
    assert (test["items"], test["answerable"], test["unanswerable"]) == (140, 112, 28)
    assert dev["by_type"].get("A5", 0) == 0
    assert not set(lock["groups"]["dev"]) & set(lock["groups"]["test"])


@pytest.mark.skipif(
    not (LOCK.exists() and (ROOT / "eval/testset/de_v1/dev.jsonl").exists()),
    reason="split files are git-ignored",
)
def test_split_files_match_lock():
    from eval.tools import group_split

    assert group_split.verify(with_corpus=False) == []
