"""Tokenizer estimates (pinned count) and the tracker rules."""

from footnote.memory import tokens, tracker
from footnote.memory import window as w
from footnote.retrieve.model import HistoryTurn, Note
from footnote.types import Provider, TurnStatus

TEXT = "Der Mieter zahlt die Miete bis zum dritten Werktag eines jeden Monats."


def test_pinned_counts():
    assert tokens.count(TEXT) == 16
    assert tokens.estimate(TEXT) == 18  # ceil(16 * 1.1)
    assert tokens.count("") == 0
    one = tokens.estimate_messages([{"role": "user", "content": "Hallo"}])
    assert one > tokens.estimate("Hallo")  # template markers are counted


def test_sha_mismatch_refuses(make_settings):
    s = make_settings({"memory": {"tokenizer_sha256": "0" * 64}})
    import pytest

    with pytest.raises(RuntimeError):
        tokens.count("x", settings=s)


def T(seq, st=TurnStatus.ANSWERED):
    return HistoryTurn(seq=seq, question=f"q{seq}", answer=f"a{seq}", status=st)


def N(seq, why=None):
    return Note(turn_seq=seq, user_message=f"q{seq}", reply_gave="" if why else "x", why_null_code=why)


def test_failed_excluded_refused_complete_last_two_kept():
    hist = [T(1), T(2, TurnStatus.FAILED), T(3, TurnStatus.REFUSED), T(4), T(5, TurnStatus.PARTIAL), T(6)]
    assert [t.seq for t in tracker.full_turns(hist, [])] == [1, 3, 4, 5, 6]
    assert tracker.compaction_candidates(hist, [], keep_last=2) == [1, 3, 4]
    # a noted turn is no longer full; a failed note leaves it full
    assert tracker.compaction_candidates(hist, [N(1)], keep_last=2) == [3, 4]
    assert tracker.compaction_candidates(hist, [N(1, "note_failed")], keep_last=2) == [1, 3, 4]


def test_no_candidates_no_compaction_above_line():
    b = w.budget(Provider.OLLAMA, thinking=False)
    d = tracker.decide(system_tokens=9000, history=[T(1), T(2)], notes=[], budget=b, keep_last=2)
    assert d.projected >= b.line_tokens and not d.compact and d.candidates == []


def test_notes_count_less_than_turns():
    b = w.budget(Provider.OLLAMA, thinking=False)
    hist = [T(i) for i in range(1, 5)]
    big = HistoryTurn(seq=1, question="q " * 500, answer="a " * 500, status=TurnStatus.ANSWERED)
    hist[0] = big
    full = tracker.decide(system_tokens=800, history=hist, notes=[], budget=b, keep_last=2)
    noted = tracker.decide(system_tokens=800, history=hist, notes=[N(1)], budget=b, keep_last=2)
    assert noted.projected < full.projected
