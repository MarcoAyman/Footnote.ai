"""Anchor parsing and page matching (eval/tools/anchor_regex.py)."""

from eval.tools import anchor_regex as A


def test_parse_kinds():
    assert A.parse("§ 573c Abs. 1 BGB") == A.Anchor("§", "573c", "1", "BGB")
    assert A.parse("Art. 28 Abs. 3 DSGVO") == A.Anchor("Art.", "28", "3", "DSGVO")
    assert A.parse("Rn. 15") == A.Anchor("Rn.", "15")
    assert A.parse("Abschnitt 4.12.9 UStAE") == A.Anchor("Abschnitt", "4.12.9", None, "UStAE")
    assert A.parse("Section 573c") == A.Anchor("Section", "573c")
    assert A.parse("Az. 1 AZR 166/25") == A.Anchor("Az.", "1 AZR 166/25")
    assert A.parse("Az. III ZR 199/25").unit == "III ZR 199/25"
    assert A.parse("nothing here") is None


def test_find_all_in_question():
    got = A.find_all("Nach § 573c Abs. 1 BGB und Art. 6 DSGVO sowie BAG 1 AZR 166/25, Rn. 12")
    kinds = [(a.kind, a.unit) for a in got]
    assert ("§", "573c") in kinds and ("Art.", "6") in kinds and ("Rn.", "12") in kinds
    assert ("Az.", "1 AZR 166/25") in kinds


def test_matches_page_units():
    page = "Fußnote\n§ 573c Fristen der ordentlichen Kündigung\n(1) Die Kündigung ist zulässig.\n"
    assert A.matches_page("§ 573c Abs. 1 BGB", page)
    assert not A.matches_page("§ 573 BGB", page)
    assert not A.matches_page("§ 573d BGB", page)
    assert A.matches_page("Abschnitt 4.12.9 UStAE", "Seite 276\n4.12.9. Beherbergungsumsätze\n(1) Die")
    assert not A.matches_page("Abschnitt 4.12.9 UStAE", "4.12.91. Andere")


def test_matches_margin_numbers():
    page = "Text davor.\n30\nDie Verarbeitung muss nachvollziehbar sein.\n31\nAufzeichnungen"
    assert A.matches_page("Rn. 31", page)
    assert not A.matches_page("Rn. 32", page)
    assert A.matches_page("Rn. 15", "In Randziffer 15 Satz 3 wird")


def test_az_matches_document_not_page():
    pages = ["BUNDESARBEITSGERICHT Beschluss 1 AZR 166/25", "Gründe"]
    assert A.matches_doc("Az. 1 AZR 166/25", pages)
    assert not A.matches_doc("Az. 1 AZR 167/25", pages)
    assert not A.matches_page("Az. 1 AZR 166/25", pages[0])
