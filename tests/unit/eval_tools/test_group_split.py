"""Group keys, groups and the deterministic split (eval/tools/group_split.py), without the corpus."""

import pytest

from eval.tools import group_split as G


def _it(iid, typ, file=None, page=1, anchor="", question="Frage ohne Fundstelle?", law=None):
    gold = [] if file is None else [{"file": file, "pages": [page], "anchor": anchor}]
    it = {"id": iid, "type": typ, "question": question, "gold": gold, "alt_gold": []}
    if law:
        it["law"] = law
    return it


def test_keys_pages_units_twins_and_laws():
    k = G.item_keys(_it("de1-A1-001", "A1", "A01_bgb.pdf", 178, "§ 573c Abs. 1 BGB"))
    assert {"twin:A01+A14", "page:A01_bgb.pdf:178", "unit:BGB|§|573c"} <= k
    k2 = G.item_keys(_it("de1-A1-002", "A1", "A03_ao.pdf", 133, "§ 169 AO"))
    assert "unit:AO|§|169" in k2
    assert "law:MiLoG" in G.item_keys(_it("de1-U1-001", "U1", law="MiLoG"))
    assert G.item_keys(_it("de1-U2-001", "U2")) == {"solo:de1-U2-001"}


def test_twins_and_shared_units_form_one_group():
    pool = [
        _it("de1-A1-001", "A1", "A01_bgb.pdf", 178, "§ 573c BGB"),
        _it("de1-A6-001", "A6", "A14_bgb-en.pdf", 160),
        _it("de1-A2-001", "A2", "A03_ao.pdf", 5),
        _it("de1-A2-002", "A2", "A04_estg.pdf", 7, question="Was gilt nach § 169 AO?"),
        _it("de1-A1-002", "A1", "A03_ao.pdf", 133, "§ 169 AO"),
    ]
    groups = G.build_groups(pool)
    sets = [{it["id"] for it in g} for g in groups]
    assert {"de1-A1-001", "de1-A6-001"} in sets
    assert {"de1-A2-002", "de1-A1-002"} in sets
    assert {"de1-A2-001"} in sets


def test_assign_meets_quotas_without_straddling():
    pool = [_it(f"de1-A2-{n:03d}", "A2", "A04_estg.pdf", n) for n in range(1, 13)]
    pool += [_it("de1-A5-001", "A5", "A01_bgb.pdf", 242), _it("de1-A1-001", "A1", "A01_bgb.pdf", 178)]
    pool += [_it(f"de1-U2-{n:03d}", "U2") for n in range(1, 5)]
    quota = {
        "dev": {"A1": 0, "A2": 3, "A5": 0, "U2": 1},
        "test": {"A1": 1, "A2": 6, "A5": 1, "U2": 2},
    }
    groups = G.build_groups(pool)
    split = G.assign(groups, quota)
    assert G.assign(groups, quota) == split
    dev_ids = {it["id"] for it in split["dev"]}
    test_ids = {it["id"] for it in split["test"]}
    assert not dev_ids & test_ids
    assert "de1-A5-001" in test_ids and "de1-A1-001" in test_ids  # twin group with A5 is forced to test
    assert sum(it["type"] == "A2" for it in split["dev"]) == 3
    assert sum(it["type"] == "A2" for it in split["test"]) == 6
    for g in groups:
        ids = {it["id"] for it in g}
        assert not (ids & dev_ids and ids & test_ids)


def test_assign_fails_loudly_when_pool_is_short():
    groups = G.build_groups([_it("de1-A2-001", "A2", "A04_estg.pdf", 1)])
    with pytest.raises(RuntimeError):
        G.assign(groups, {"dev": {"A2": 1}, "test": {"A2": 1}})


def test_fetch_only_excerpt_stays_under_the_licence_window():
    import re

    gold = {
        "file": "C15_vfa-standard-clinical-trial-agreement-en.pdf",
        "excerpt": "Parties that are small (e.g. local, non-profit or one-person groups) and also some others",
    }
    out = G.human_excerpt(gold)
    assert out.endswith(" …")
    assert len(re.findall(r"[^\W_]+|§", out.lower())) <= G.SHORT_EXCERPT_WORDS
