"""Opt-in (FOOTNOTE_LIVE=1, GPU free per `make gpu-check`): one real note on the local model."""

from footnote.memory import compact
from footnote.retrieve.model import HistoryTurn
from footnote.types import TurnStatus


def test_real_note():
    t = HistoryTurn(
        seq=1,
        question="Bis wann ist die Miete zu zahlen?",
        answer="Die Miete ist bis zum dritten Werktag eines Monats zu zahlen [1].",
        status=TurnStatus.ANSWERED,
    )
    n = compact.write_note(t, ["§ 4 Mietvertrag"])
    assert n.why_null_code is None and 0 < len(n.reply_gave.split()) <= 60
