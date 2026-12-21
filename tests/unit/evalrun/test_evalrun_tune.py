"""footnote.evalrun.tune: the pre-registered grid, its tie rule, the threshold curve and the settings writer."""

import pytest

from footnote.evalrun import tune
from footnote.evalrun.tune import GradeRow, GridPoint


def test_grid_is_the_preregistered_eight():
    g = tune.grid()
    assert len(g) == 8 and len(set(g)) == 8
    assert g[0] == GridPoint(60, 1.0, 1.0)
    assert {p.rrf_k for p in g} == {30, 60}
    assert {p.anchor for p in g} == {1.0, 2.0}
    assert {p.bm25 for p in g} == {0.5, 1.0}
    assert {p.dense for p in g} == {1.0}


def test_argmax_and_ties_to_simpler():
    g = tune.grid()
    best = GridPoint(30, 2.0, 0.5)
    assert tune.choose_arm([(p, 0.9 if p == best else 0.5) for p in g]) == best
    assert tune.choose_arm([(p, 0.7) for p in g]) == GridPoint(60, 1.0, 1.0)
    # one departure each: k 60 is kept before anchor 1 before bm25 1
    tied = [(GridPoint(30, 1.0, 1.0), 0.8), (GridPoint(60, 2.0, 1.0), 0.8), (GridPoint(60, 1.0, 0.5), 0.8)]
    assert tune.choose_arm(tied) == GridPoint(60, 1.0, 0.5)
    # equal at 6 dp is a tie
    assert tune.choose_arm(
        [(GridPoint(30, 1.0, 1.0), 0.80000001), (GridPoint(60, 1.0, 1.0), 0.8)]
    ) == GridPoint(60, 1.0, 1.0)


def _rows():
    ans = [
        GradeRow(f"a{i}", True, False, False, s) for i, s in enumerate([0.40, 0.55, 0.60, 0.70] + [0.8] * 36)
    ]
    ans.append(GradeRow("anch", True, False, True, 0.10))  # anchor hit: never refused by grade
    una = [
        GradeRow("u1", False, True, False, None),  # code refusal: always refused
        GradeRow("u2", False, False, False, 0.45),
        GradeRow("u3", False, False, False, 0.50),
        GradeRow("u4", False, False, False, 0.65),
    ]
    return ans + una


def test_curve_counts_and_constraint():
    pts = {p["grade_low_min"]: p for p in tune.curve(_rows())}
    assert pts[0.0]["refused_unanswerable"] == 1 and pts[0.0]["refused_answerable"] == 0
    assert pts[0.46]["refused_unanswerable"] == 2 and pts[0.46]["refused_answerable"] == 1
    assert pts[0.56]["refused_answerable"] == 2 and pts[0.56]["feasible"]  # 2/41 <= 5%
    assert pts[0.61]["refused_answerable"] == 3 and not pts[0.61]["feasible"]  # 3/41 > 5%


def test_choose_threshold_max_accuracy_then_nearest_start():
    chosen = tune.choose_threshold(tune.curve(_rows()))
    # 3 of 4 unanswerable refused for low_min in (0.50, 0.55]; nearest to 0.30 is 0.51
    assert chosen["grade_low_min"] == 0.51 and chosen["refused_unanswerable"] == 3


def test_choose_threshold_infeasible():
    rows = [GradeRow("a", True, True, False, None), GradeRow("u", False, False, False, 0.2)]
    with pytest.raises(ValueError):
        tune.choose_threshold(tune.curve(rows))


def test_ok_min_never_below_low_min():
    assert tune.ok_min_for(0.3) == 0.5
    assert tune.ok_min_for(0.62) == 0.62


SETTINGS = """paths:
  anchor: keep        # an unrelated key with the same name
retrieval:
  top_k_per_arm: 50
  rrf_k: 60                 # RRF constant
  weights:                  # weighted RRF
    anchor: 1.0
    bm25: 1.0
    dense: 1.0
  grade_ok_min: 0.50        # ok
  grade_low_min: 0.30       # none below

answer:
  rrf_k: 99
"""


def test_settings_writer_touches_only_the_retrieval_block():
    out = tune.update_settings_text(
        SETTINGS, {"rrf_k": 30, "anchor": 2.0, "bm25": 0.5, "grade_ok_min": 0.5, "grade_low_min": 0.42}
    )
    assert "  rrf_k: 30                 # RRF constant" in out
    assert "    anchor: 2.0\n" in out and "    bm25: 0.5\n" in out and "    dense: 1.0\n" in out
    assert "  grade_low_min: 0.42       # none below" in out
    assert "  anchor: keep" in out and "  rrf_k: 99" in out
    assert tune.update_settings_text(out, {"rrf_k": 60}).count("rrf_k: 60") == 1


def test_settings_writer_on_repo_settings(settings):
    from footnote.settings import REPO_ROOT

    text = (REPO_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8")
    same = tune.update_settings_text(
        text, {"rrf_k": settings.retrieval.rrf_k, "grade_low_min": settings.retrieval.grade_low_min}
    )
    assert same.splitlines()[0] == text.splitlines()[0] and len(same) == len(text)
