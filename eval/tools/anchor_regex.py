"""Anchor parsing and matching for the test set (plan 10.2 step 4, 10.3), frozen with it.

An anchor names a legal unit: `§ 573c Abs. 1 BGB`, `Art. 28 Abs. 3 DSGVO`, `Rn. 15`, `Abschnitt 4.14.1 UStAE`,
`Section 573c`, or a court file number `Az. 1 AZR 166/25`. Independent of `src/footnote`.

Matching rule (frozen):
- `§`, `Art.`, `Section`, `Abschnitt`: the unit marker with that number appears on the gold page (normalised text).
  Sub-units (Abs., Satz, Nr.) are recorded but not required on the page.
- `Rn.`: the number appears as a margin number (a line that starts with it, raw pdftotext text) or as
  `Rn./Rz./Tz. <n>` on the gold page.
- `Az.`: a file number names a document, not a page: it must appear somewhere in the gold document.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from eval.tools import text as T

KINDS = ("§", "Art.", "Rn.", "Abschnitt", "Section", "Az.")

_NUM = r"\d+[a-z]?"
_SUB = r"(?:\s*Abs\.?\s*(?P<abs>\d+[a-z]?))?(?:\s*(?:S\.|Satz)\s*(?P<satz>\d+))?(?:\s*Nr\.?\s*(?P<nr>\d+[a-z]?))?"
_LAW = r"(?:\s+(?P<law>[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]*[A-Z][A-Za-z\-]*|[A-Z]{2,}[a-z]*))?"

PATTERNS: dict[str, re.Pattern[str]] = {
    "§": re.compile(r"§§?\s*(?P<unit>" + _NUM + r")" + _SUB + _LAW),
    "Art.": re.compile(r"\b(?:Art\.|Artikel|Article)\s*(?P<unit>" + _NUM + r")" + _SUB + _LAW),
    "Rn.": re.compile(r"\b(?:Rn|Rz|Tz|Randnummer|Randziffer|Textziffer)\.?\s*(?P<unit>\d+)"),
    "Abschnitt": re.compile(r"\b(?:Abschnitt|Abschn\.)\s*(?P<unit>\d+[a-z]?(?:\.\d+[a-z]?)+)" + _LAW),
    "Section": re.compile(r"\bSection\s+(?P<unit>" + _NUM + r")" + _LAW),
    "Az.": re.compile(
        r"\b(?:Az\.?\s*)?(?P<unit>(?:\d{1,2}|[IVX]{1,5})\s+(?:[A-Z][A-Za-z]{0,3})\s+\d{1,4}(?:,\s*\d{1,4})?/\d{2})\b"
    ),
}


@dataclass(frozen=True)
class Anchor:
    kind: str
    unit: str
    abs: str | None = None
    law: str | None = None

    def key(self, default_law: str | None = None) -> tuple[str, str, str]:
        """Group key `(law, kind, unit)`; `law` falls back to the document's law."""
        return (self.law or default_law or "", self.kind, self.unit)

    def label(self) -> str:
        s = f"{self.kind} {self.unit}"
        if self.abs:
            s += f" Abs. {self.abs}"
        if self.law:
            s += f" {self.law}"
        return s


def parse(anchor: str) -> Anchor | None:
    """Parse one anchor string (the item's `anchor` field)."""
    a = T.normalise(anchor)
    if a.startswith("Az"):
        m = PATTERNS["Az."].search(a)
        return Anchor("Az.", _az_key(m["unit"])) if m else None
    for kind in ("§", "Art.", "Abschnitt", "Section", "Rn."):
        m = PATTERNS[kind].match(a) or (PATTERNS[kind].search(a) if kind == "Rn." else None)
        if m:
            gd = m.groupdict()
            return Anchor(kind, m["unit"], gd.get("abs"), gd.get("law"))
    return None


def find_all(text: str) -> list[Anchor]:
    """Every anchor mentioned in a text (questions, pages), in order, de-duplicated."""
    a = T.normalise(text)
    out: list[Anchor] = []
    for kind in KINDS:
        for m in PATTERNS[kind].finditer(a):
            gd = m.groupdict()
            unit = _az_key(m["unit"]) if kind == "Az." else m["unit"]
            if kind == "Az." and not re.search(r"[A-Za-z]", unit.split(" ", 1)[1]):
                continue
            anc = Anchor(kind, unit, gd.get("abs"), gd.get("law"))
            if anc not in out:
                out.append(anc)
    return out


def _az_key(unit: str) -> str:
    return re.sub(r"\s+", " ", unit.strip())


def _unit_re(kind: str, unit: str) -> re.Pattern[str]:
    u = re.escape(unit)
    if kind == "§":
        return re.compile(r"§§?\s*" + u + r"(?![\da-z])")
    if kind == "Art.":
        return re.compile(r"\b(?:Art\.|Artikel|Article)\s*" + u + r"(?![\da-z])")
    if kind == "Section":
        return re.compile(r"\bSection\s+" + u + r"(?![\da-z])")
    if kind == "Abschnitt":
        return re.compile(r"(?:\bAbschnitt|\bAbschn\.|^|\s)\s*" + u + r"(?!\d|\.\d)")
    raise ValueError(kind)


def matches_page(anchor: str, raw_page: str) -> bool:
    """True when a §/Art./Section/Abschnitt/Rn. anchor is present on this raw page text."""
    anc = parse(anchor)
    if anc is None or anc.kind == "Az.":
        return False
    if anc.kind == "Rn.":
        margin = re.compile(r"(?m)^\s*" + re.escape(anc.unit) + r"(?:\s|$)")
        explicit = re.compile(
            r"\b(?:Rn|Rz|Tz|Randnummer|Randziffer|Textziffer)\.?\s*" + re.escape(anc.unit) + r"\b"
        )
        return bool(margin.search(raw_page) or explicit.search(T.normalise(raw_page)))
    return bool(_unit_re(anc.kind, anc.unit).search(T.normalise(raw_page)))


def matches_doc(anchor: str, raw_pages: list[str] | tuple[str, ...]) -> bool:
    """Az. anchors: the file number appears somewhere in the document (squashed comparison)."""
    anc = parse(anchor)
    if anc is None:
        return False
    if anc.kind != "Az.":
        return any(matches_page(anchor, p) for p in raw_pages)
    key = T.squash(anc.unit)
    return any(key in T.squash(p) for p in raw_pages)


def check(anchor: str, file: str, page: int) -> bool:
    """The frozen code check: does `anchor` match gold `file` / `page` (module rule)?"""
    anc = parse(anchor)
    if anc is None:
        return False
    if anc.kind == "Az.":
        return matches_doc(anchor, T.pages(file))
    return matches_page(anchor, T.page_text(file, page))
