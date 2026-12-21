"""Pre-registered dev tuning (plan 10.4, PREREGISTRATION 6). Pure decision logic; the runs are in `run.py`.

1. Retrieval grid: RRF k in {30, 60} x anchor weight in {1, 2} x BM25 weight in {0.5, 1}, dense weight 1, 8 points,
   each a retrieval-only dev run. Argmax dev MRR@10 (the canonical 6-dp value metrics.py writes); ties go to the
   simpler setting: fewest departures from the starting config (k 60, weights 1), then k 60 first, then anchor 1,
   then BM25 1.
2. Refusal thresholds on the grid winner's run. Only `grade_low_min` decides a refusal (grade `none` -> refused by
   code at Q4); `grade_ok_min` only labels `ok` against `low` and refuses nothing. The curve sweeps `grade_low_min`
   over 0.00..1.00 in steps of 0.01 over the retrieval-stage refusals (Q2 law not in scope, Q4 grade `none`), which
   are the only refusals a threshold can move. Chosen: maximum dev refusal accuracy subject to dev false refusals
   <= 5%; ties go to the value nearest the starting 0.30, then the lower one. `grade_ok_min` keeps its starting value
   0.50 unless the chosen `grade_low_min` is higher, then it equals it (ok_min >= low_min).
No other grid point and no structural change is tried here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

STARTING = {
    "rrf_k": 60,
    "anchor": 1.0,
    "bm25": 1.0,
    "dense": 1.0,
    "grade_ok_min": 0.50,
    "grade_low_min": 0.30,
}
GRID_K = (60, 30)
GRID_ANCHOR = (1.0, 2.0)
GRID_BM25 = (1.0, 0.5)
FALSE_REFUSAL_MAX = Fraction(5, 100)
THRESHOLDS = tuple(round(i / 100, 2) for i in range(101))


@dataclass(frozen=True)
class GridPoint:
    rrf_k: int
    anchor: float
    bm25: float
    dense: float = 1.0

    @property
    def simplicity(self) -> tuple[int, bool, bool, bool]:
        d = (
            self.rrf_k != STARTING["rrf_k"],
            self.anchor != STARTING["anchor"],
            self.bm25 != STARTING["bm25"],
        )
        return (sum(d), *d)

    def as_dict(self) -> dict[str, Any]:
        return {"rrf_k": self.rrf_k, "anchor": self.anchor, "bm25": self.bm25, "dense": self.dense}


def grid() -> list[GridPoint]:
    """The 8 pre-registered points, starting config first."""
    return [GridPoint(k, a, b) for k in GRID_K for a in GRID_ANCHOR for b in GRID_BM25]


def choose_arm(results: Sequence[tuple[GridPoint, float]]) -> GridPoint:
    """Argmax MRR@10; ties to the simpler setting (see module docstring)."""
    if not results:
        raise ValueError("no grid results")
    return min(results, key=lambda r: (-round(r[1], 6), r[0].simplicity))[0]


@dataclass(frozen=True)
class GradeRow:
    """One dev item at Q4 of the winner's retrieval-only run."""

    item_id: str
    answerable: bool
    code_refused: bool  # refused at Q2 (law not in scope): no threshold moves it
    anchor_hit: bool
    signal: float | None


def refused_at(row: GradeRow, low_min: float) -> bool:
    if row.code_refused:
        return True
    if row.anchor_hit:
        return False
    return row.signal is None or row.signal < low_min


def curve(rows: Sequence[GradeRow], thresholds: Sequence[float] = THRESHOLDS) -> list[dict[str, Any]]:
    ans = [r for r in rows if r.answerable]
    una = [r for r in rows if not r.answerable]
    out = []
    for t in thresholds:
        ru = sum(refused_at(r, t) for r in una)
        ra = sum(refused_at(r, t) for r in ans)
        frr = Fraction(ra, len(ans)) if ans else Fraction(0)
        out.append(
            {
                "grade_low_min": t,
                "refused_unanswerable": ru,
                "refused_answerable": ra,
                "refusal_accuracy": round(ru / len(una), 6) if una else None,
                "false_refusal_rate": round(float(frr), 6),
                "feasible": frr <= FALSE_REFUSAL_MAX,
            }
        )
    return out


def choose_threshold(
    points: Sequence[dict[str, Any]], start: float = STARTING["grade_low_min"]
) -> dict[str, Any]:
    feasible = [p for p in points if p["feasible"]]
    if not feasible:
        raise ValueError("no threshold keeps false refusals <= 5%")
    return min(
        feasible,
        key=lambda p: (-p["refused_unanswerable"], abs(p["grade_low_min"] - start), p["grade_low_min"]),
    )


def ok_min_for(low_min: float) -> float:
    return max(STARTING["grade_ok_min"], low_min)


_KEYS = {
    "rrf_k": (r"^  rrf_k:[ \t]*)([^ \t#\n]+)", "{:d}"),
    "anchor": (r"^    anchor:[ \t]*)([^ \t#\n]+)", "{:.1f}"),
    "bm25": (r"^    bm25:[ \t]*)([^ \t#\n]+)", "{:.1f}"),
    "grade_ok_min": (r"^  grade_ok_min:[ \t]*)([^ \t#\n]+)", "{:.2f}"),
    "grade_low_min": (r"^  grade_low_min:[ \t]*)([^ \t#\n]+)", "{:.2f}"),
}


def update_settings_text(text: str, values: dict[str, Any]) -> str:
    """Rewrite the given keys inside the `retrieval:` block only, keeping comments and alignment.
    Each key must occur exactly once there."""
    m = re.search(r"^retrieval:\n(?:(?:[ \t].*|)\n)*", text, re.MULTILINE)
    if m is None:
        raise ValueError("no retrieval block in settings")
    block = m.group(0)
    for key, value in values.items():
        pattern, fmt = _KEYS[key]
        rx = re.compile("(" + pattern, re.MULTILINE)
        if len(rx.findall(block)) != 1:
            raise ValueError(f"retrieval.{key} must occur exactly once")
        new = fmt.format(value)
        block = rx.sub(lambda mm, new=new: mm.group(1) + new.ljust(len(mm.group(2))), block)
    return text[: m.start()] + block + text[m.end() :]


def write_settings(path: Path, values: dict[str, Any]) -> None:
    path.write_text(update_settings_text(path.read_text(encoding="utf-8"), values), encoding="utf-8")
