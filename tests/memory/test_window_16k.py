"""The plan's worked numbers for the 16K local window and the 128K cloud window (8)."""

import pytest

from footnote.memory import tracker
from footnote.memory import window as w
from footnote.retrieve.model import HistoryTurn, TokenEstimate
from footnote.types import Provider, TurnStatus


def test_local_numbers():
    b = w.budget(Provider.OLLAMA, thinking=False)
    assert (b.window, b.line_tokens, b.room, b.context_budget, b.output_reserve) == (
        16384,
        11469,
        14336,
        6000,
        2048,
    )
    assert not b.lowered and b.line_share == 0.70
    t = w.budget(Provider.OLLAMA, thinking=True)
    assert (t.room, t.context_budget, t.thinking_reserve) == (10240, 4000, 4096)


def test_cloud_numbers():
    b = w.budget(Provider.NVIDIA, thinking=False)
    assert (b.window, b.room, b.context_budget) == (131072, 126976, 12000)
    assert w.budget(Provider.NVIDIA, thinking=True).room == 105976


def test_override_is_lowered(make_settings):
    s = make_settings({"memory": {"trigger_override_tokens": 4000}})
    b = w.budget(Provider.OLLAMA, thinking=False, settings=s)
    assert b.line_tokens == 4000 and b.lowered


def _turn(seq, status=TurnStatus.ANSWERED):
    return HistoryTurn(seq=seq, question=f"q{seq}", answer=f"a{seq}", status=status)


@pytest.mark.parametrize(("history_tokens", "compact"), [(4668, False), (4669, True), (5400, True)])
def test_projected_line(monkeypatch, history_tokens, compact):
    """system 799 + history + 6000 context: the line is 11,469 (>= compacts)."""
    monkeypatch.setattr(
        "footnote.memory.tokens.estimate_messages", lambda m, settings=None: history_tokens // 3
    )
    b = w.budget(Provider.OLLAMA, thinking=False)
    d = tracker.decide(
        system_tokens=799,
        history=[_turn(1), _turn(2), _turn(3)],
        notes=[],
        budget=b,
        keep_last=2,
    )
    assert d.projected == 799 + 3 * (history_tokens // 3) + 6000
    assert d.compact == (d.projected >= 11469 and d.candidates == [1])


def test_fits_and_guard():
    b = w.budget(Provider.OLLAMA, thinking=False)
    est = lambda total: TokenEstimate(
        system=0, notes=0, turns=0, context=0, question=0, total=total, factor=1.1
    )
    assert w.fits(est(14336), b) and not w.fits(est(14337), b)
    assert (
        not w.truncation_guard(14336, b) and w.truncation_guard(14337, b) and not w.truncation_guard(None, b)
    )
