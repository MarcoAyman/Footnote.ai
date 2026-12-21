"""I4 tree + page map: one source of truth (statutes, `Section n`, decisions, clauses, generic). Owner: P2-B.

The tree indexes the one document text that `model.assemble` builds (decision P1); every node is a
`[char_start, char_end)` slice of it, pages come from the page map. The text is read line by line (a line is an
element, or one line of a multi-line element) and each family picks a parser (`config/chunking.yaml`):

- `statute` (F1, F2): preamble (page-1 metadata block), table of contents (excluded from coverage), divisions
  (Buch/Teil/Abschnitt/Titel/Untertitel/Kapitel; English Book/Division/Title/Subtitle/Chapter; EStG `I.`/`1.`/`a)`),
  sections (`§ n Title`, `Section n` + title line, `Artikel n` + title line), Absätze / subsections `(n)`, Nr. `1.`,
  Buchst. `a)`, Satz markers (superscript digits, decision P10), editorial blocks (`Fußnote`, `(+++ … +++)`,
  `(weggefallen)` stubs; P11), Anlagen as their own namespace (`anlage-<n>`), EU recitals as RN nodes.
- `guidance` (F4): numbered Abschnitte (`15.2.`), Absätze, Satz markers, Rz./Tz./Rn. margin numbers.
- `decision` (F3): parts (Leitsatz, Tenor, Tatbestand, Entscheidungsgründe, Gründe) and Randnummern, taken from
  margin elements or leading numbers, strictly sequential (1, 2, 3 …), placed on the body line they stand beside.
- `contract` (F9, F10): clauses (`§ n`, `n.`, `I.`, `Art. n`) and sub-clauses (`(n)`, `n.m`, inline
  `§ 4 Abs. 1:`).
- `generic` (everything else and every fallback): headings by element kind, bold or font size; blocks; tables.

Section headings are accepted only on the longest increasing run of their numbers per namespace (a stray
`§ 573 Abs. 3 …` at a line start cannot derail the outline), and in bold when the document sets its headings in bold.
Every text region ends up in a leaf-level node (PARA, BLOCK, EDITORIAL, RN, CLAUSE, TABLE): what is not one is a
heading or marker, which the chunker counts as `labels`, or the TOC.

The DOCUMENT root carries the held law abbreviation as its label (`BGB`, empty when none) and the document title.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from footnote.ingest import family as fam
from footnote.ingest.model import (
    PAGE_SEP,
    Box,
    DocContext,
    DocText,
    ElementKind,
    Family,
    IngestError,
    IngestFailure,
    IngestWarning,
    NodeKind,
    NormaliseResult,
    TreeDetail,
    TreeNode,
    TreeResult,
    assemble,
)
from footnote.runs.stage import StageTimer
from footnote.types import StageStatus

STAGE_VERSION = 3  # bump when the output for the same input changes (resume fingerprint)

SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUP_TO_DIGITS = str.maketrans(SUPERSCRIPTS, "0123456789")

# Node kinds whose text the chunker turns into leaves (CLAUSE only when it has no sub-clauses).
LEAF_KINDS = frozenset({NodeKind.PARA, NodeKind.BLOCK, NodeKind.EDITORIAL, NodeKind.RN, NodeKind.TABLE})
# Kinds that absorb following content lines (inline marks sit inside them).
_ABSORB = frozenset(
    {
        NodeKind.PARA,
        NodeKind.BLOCK,
        NodeKind.EDITORIAL,
        NodeKind.RN,
        NodeKind.NUMBER,
        NodeKind.LETTER,
        NodeKind.TABLE,
    }
)


# Kinds that may open inside an open block / Abs. (Nr. items, Buchst.); everything else closes _FLAT nodes first.
_NESTING = frozenset({NodeKind.NUMBER, NodeKind.LETTER})
_FLAT = frozenset({NodeKind.BLOCK, NodeKind.EDITORIAL, NodeKind.TABLE, NodeKind.NUMBER, NodeKind.LETTER})


# --- lines -----------------------------------------------------------------------------------------


@dataclass(slots=True)
class Line:
    """One line of the document text, with the element it came from."""

    start: int
    end: int
    page: int
    text: str  # == doc.text[start:end]
    kind: ElementKind
    bold: bool
    size: float | None
    box: Box
    first: bool  # first line of its element


def doc_lines(normalised: NormaliseResult, doc: DocText) -> list[Line]:
    """The lines of `doc.text` in order, walking the elements exactly as `model.assemble` joins them."""
    by_page: dict[int, list[Any]] = {g.page: [] for g in normalised.pages}
    for el in normalised.elements:
        if el.kind is not ElementKind.IMAGE:
            by_page.setdefault(el.page, []).append(el)
    out: list[Line] = []
    for span in doc.page_map.spans:
        pos = span.char_start
        for j, el in enumerate(sorted(by_page.get(span.page, []), key=lambda e: e.order)):
            if j:
                pos += 1  # ELEMENT_SEP
            first = True
            for part in el.text.split("\n"):
                if part.strip():
                    lead = len(part) - len(part.lstrip())
                    s = part.strip()
                    out.append(
                        Line(
                            start=pos + lead,
                            end=pos + lead + len(s),
                            page=span.page,
                            text=s,
                            kind=el.kind,
                            bold=el.bold,
                            size=el.size,
                            box=el.bbox,
                            first=first,
                        )
                    )
                    first = False
                pos += len(part) + 1
            pos -= 1
    return out


# --- builder ---------------------------------------------------------------------------------------


@dataclass
class _Raw:
    kind: NodeKind
    parent: int | None
    level: int
    start: int
    end: int
    label: str
    number: str | None = None
    title: str | None = None
    namespace: str = "main"
    idx: int = 0
    kw: str | None = None  # division keyword (rank bookkeeping only)


class _Builder:
    """Opens nodes at line starts; a node closes at the end of the last line consumed before the next sibling."""

    def __init__(self, doc: DocText, label: str, title: str | None) -> None:
        self.doc = doc
        self.raw: list[_Raw] = [_Raw(NodeKind.DOCUMENT, None, 0, 0, len(doc.text), label, None, title)]
        self.stack: list[int] = [0]
        self.last_end = 0

    def top(self) -> _Raw:
        return self.raw[self.stack[-1]]

    def open_kinds(self) -> list[NodeKind]:
        return [self.raw[i].kind for i in self.stack]

    def find_open(self, *kinds: NodeKind) -> _Raw | None:
        for i in reversed(self.stack):
            if self.raw[i].kind in kinds:
                return self.raw[i]
        return None

    def close_to(self, level: int) -> None:
        while len(self.stack) > 1 and self.raw[self.stack[-1]].level >= level:
            n = self.raw[self.stack.pop()]
            n.end = max(n.start, self.last_end)

    def open(
        self,
        level: int,
        kind: NodeKind,
        start: int,
        label: str,
        number: str | None = None,
        title: str | None = None,
        namespace: str | None = None,
    ) -> _Raw:
        if kind not in _NESTING:  # a block / note / table never holds structure: close it first
            while len(self.stack) > 1 and self.raw[self.stack[-1]].kind in _FLAT:
                n = self.raw[self.stack.pop()]
                n.end = max(n.start, self.last_end)
        self.close_to(level)
        parent = self.stack[-1]
        ns = namespace or self.raw[parent].namespace
        node = _Raw(kind, parent, level, start, start, label, number, title, ns, len(self.raw))
        self.raw.append(node)
        self.stack.append(len(self.raw) - 1)
        return node

    def inline(
        self, parent: _Raw, kind: NodeKind, start: int, end: int, label: str, number: str | None = None
    ) -> None:
        """A closed node with an explicit span (Satz markers, editorial stubs inside a heading line)."""
        self.raw.append(
            _Raw(
                kind,
                parent.idx,
                parent.level + 1,
                start,
                end,
                label,
                number,
                None,
                parent.namespace,
                len(self.raw),
            )
        )

    def consume(self, line: Line) -> None:
        self.last_end = line.end

    def ensure_leaf(self, start: int) -> _Raw:
        """The node that takes a content line: the open leaf-level node, or a new BLOCK under the container."""
        top = self.top()
        if top.kind in _ABSORB or (top.kind is NodeKind.CLAUSE and top.level >= _SUBCLAUSE):
            return top
        return self.open(top.level + 1, NodeKind.BLOCK, start, "")

    def finish(self) -> list[TreeNode]:
        self.close_to(1)
        self.raw[0].end = len(self.doc.text)
        order = sorted(range(len(self.raw)), key=lambda i: (self.raw[i].start, self.raw[i].level, i))
        new_idx = {old: new for new, old in enumerate(order)}
        pm = self.doc.page_map
        nodes: list[TreeNode] = []
        for new, old in enumerate(order):
            r = self.raw[old]
            end = max(r.start, r.end)
            nodes.append(
                TreeNode(
                    idx=new,
                    parent=None if r.parent is None else new_idx[r.parent],
                    kind=r.kind,
                    label=r.label,
                    number=r.number,
                    title=r.title,
                    namespace=r.namespace,
                    char_start=r.start,
                    char_end=end,
                    page_start=pm.page_of(r.start),
                    page_end=pm.page_of(max(r.start, end - 1)),
                )
            )
        return nodes


# Levels (smaller = higher). Divisions take 2 + their rank.
_L_FRONT = 1  # PREAMBLE, TOC, ANLAGE
_L_SECTION = 30
_L_PARA = 31
_SUBCLAUSE = 32  # contract sub-clauses absorb content


# --- shared patterns -------------------------------------------------------------------------------

_SEC_DE = re.compile(
    r"^(?P<sym>§§?)\s*(?P<num>\d{1,4}[a-z]{0,2})"
    r"(?:\s*(?:bis|und|u\.|,|-|–)\s*(?P<num2>\d{1,4}[a-z]{0,2}))?"
    r"(?:\s+(?P<title>\S.*))?$"
)
_SEC_EN = re.compile(
    r"^(?P<sym>Sections?)\s+(?P<num>\d{1,4}[a-z]{0,2})"
    r"(?:\s*(?:–|-|to|,|and)\s*(?P<num2>\d{1,4}[a-z]{0,2}))?$"
)
_SEC_ART = re.compile(
    r"^(?P<sym>Artikel|Article|Art\.?)\s*(?P<num>\d{1,4}[a-z]{0,2})(?:\s+(?P<title>\S.*))?$"
)
_SEC_ABSCHNITT = re.compile(r"^(?P<num>\d{1,3}[a-z]?\.\d{1,3}[a-z]?)\.\s+(?P<title>[A-ZÄÖÜ„\"(].*)$")
_PARA = re.compile(r"^\((?P<num>\d{1,3}[a-z]{0,2})\)(?:\s+(?P<rest>.*)|$)")
_NUMBER = re.compile(r"^(?P<num>\d{1,3}[a-z]?)\.(?:\s+(?P<rest>.*)|$)")
_LETTER = re.compile(r"^(?P<num>[a-z]{1,3})\)(?:\s+(?P<rest>.*)|$)")
_DIV_KW_DE = (
    "Buch|Teil|Abschnitt|Unterabschnitt|Titel|Untertitel|Kapitel|Unterkapitel|Hauptstück|Gliederungseinheit"
)
_DIV_KW_UP = "BUCH|TEIL|ABSCHNITT|UNTERABSCHNITT|TITEL|KAPITEL"
_DIV_KW_EN = "Book|Part|Division|Subdivision|Title|Subtitle|Chapter|Subchapter"
_ORDINAL = (
    r"(?:Erst|Zweit|Dritt|Viert|Fünft|Sechst|Siebt|Siebent|Acht|Neunt|Zehnt|Elft|Zwölft|Dreizehnt|Vierzehnt|"
    r"Fünfzehnt|Sechzehnt|Siebzehnt|Achtzehnt|Neunzehnt|Zwanzigst)(?:e|er|es|en)"
)
_DIV = re.compile(
    rf"^(?:(?P<kw>{_DIV_KW_DE}|{_DIV_KW_UP}|{_DIV_KW_EN})\s+(?P<num>\d{{1,3}}[a-z]?|[IVXLC]{{1,7}})\.?"
    rf"|(?P<ord>{_ORDINAL})\s+(?P<kw2>{_DIV_KW_DE}))$"
)
_NUMDIV = re.compile(r"^(?P<num>[IVX]{1,5}|\d{1,2}|[a-z])[.)]\s+(?P<title>[A-ZÄÖÜ][^.;:]{2,88})$")
_ANLAGE = re.compile(
    r"^(?P<kw>Anlagen?|Anhang|ANHANG|Anhänge|Annex|ANNEX|Appendix|Schedule)\s+(?P<num>[0-9]{1,2}[a-z]?|[IVXLC]{1,6})"
    r"(?P<rest>.*)$"
)
_ANLAGE_REST = re.compile(r"^(?:\s*\((?:zu|to)\b[^)]*\).*|\s+Tabelle\s+\w+.*|\s+[-–].*|\s*)$")
_TOC_HEAD = re.compile(
    r"^(?:Inhaltsübersicht|Inhaltsverzeichnis|Inhalt|INHALT|INHALTSVERZEICHNIS|Table of Contents|Contents|"
    r"TABLE OF CONTENTS|CONTENTS|Gliederung)(?:\s+(?:Inhaltsübersicht|Inhaltsverzeichnis))?:?$"
)
_DOTS = re.compile(r"(?:\.{4,}|…{2,}|(?:\. ){4,}|_{4,})\s*[\dIVXivx]+\s*$")
_REF_WORDS = re.compile(
    r"^(?:Abs\.|Absatz|Absätze|Absatzes|Satz|Sätze|Satzes|Nr\.|Nrn\.|Nummer|Nummern|Buchst\.|Buchstabe|"
    r"Halbsatz|Hs\.|S\.|f\.|ff\.|Doppelbuchstabe|Unterabs\.|Unterabsatz|Alt\.|Var\.|i\.\s?V\.|bis\b|und\b|"
    r"oder\b|sowie\b|des\b|der\b|in\b)"
)
_EDITORIAL_STUB = re.compile(
    r"^\(?(?:weggefallen|gegenstandslos|aufgehoben|entfallen|repealed|deleted|nicht mehr anzuwenden)\)?\.?$",
    re.IGNORECASE,
)
_ABBR_LINE = re.compile(r"^[A-ZÄÖÜ][A-Za-zÄÖÜäöüß0-9-]{0,18}(?: \d{4})?$")
_LOWER_START = re.compile(r"^[a-zäöüß]")


def sup_number(marker: str) -> str:
    return marker.translate(SUP_TO_DIGITS)


def num_key(num: str) -> tuple[int, str]:
    """Sort key of a section / paragraph number: "573c" -> (573, "c"), Roman numerals by value."""
    m = re.match(r"^(\d+)([a-z]*)$", num)
    if m:
        return int(m.group(1)), m.group(2)
    if re.fullmatch(r"[IVXLC]+", num):
        return _roman(num), ""
    return 10**6, num


def _roman(s: str) -> int:
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    total = 0
    for a, b in zip(s, s[1:] + " ", strict=False):
        v = vals[a]
        total += -v if b != " " and vals.get(b, 0) > v else v
    return total


def _lis(keys: list[Any]) -> list[int]:
    """Indices of one longest strictly increasing subsequence of `keys` (earliest tie-break, deterministic)."""
    if not keys:
        return []
    tails: list[Any] = []
    tails_idx: list[int] = []
    prev = [-1] * len(keys)
    for i, k in enumerate(keys):
        lo, hi = 0, len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            if tails[mid] < k:
                lo = mid + 1
            else:
                hi = mid
        if lo == len(tails):
            tails.append(k)
            tails_idx.append(i)
        else:
            tails[lo] = k
            tails_idx[lo] = i
        prev[i] = tails_idx[lo - 1] if lo else -1
    out = []
    j = tails_idx[-1]
    while j != -1:
        out.append(j)
        j = prev[j]
    return out[::-1]


def _is_content(text: str) -> bool:
    """A sentence-like line (body text), as opposed to a heading, title or TOC entry."""
    if _DOTS.search(text):
        return False
    if _PARA.match(text):
        rest = _PARA.match(text).group("rest") or ""  # type: ignore[union-attr]
        return len(rest) >= 20 and not _LOWER_START.match(rest)
    words = text.split()
    return len(text) >= 40 and len(words) >= 6 and text[-1] in ".;:" and any(w[:1].islower() for w in words)


def _title_ok(title: str | None) -> bool:
    """A § heading title, not a reference that wrapped to a line start (`§ 573 Abs. 3 angegebenen …`)."""
    if not title:
        return True
    if _REF_WORDS.match(title) or _LOWER_START.match(title) or title[0] in ",;.)§0123456789":
        return False
    first = title.split()[0].rstrip(",.;:")
    rest = title.split()[1:2]
    if sum(ch.isupper() for ch in first) >= 2 and first.isalpha() and rest and _LOWER_START.match(rest[0]):
        return False  # "§ 556 BGB abgerechnet." (a citation of another law)
    return not title.rstrip().endswith(",")


# --- metadata block (page 1) -----------------------------------------------------------------------


_NOT_HELD = frozenset({"EU", "EG", "EWG", "EC", "EEC", "EURATOM", "EGKS"})


def _law_and_title(lines: list[Line], ctx_title: str | None) -> tuple[str, str | None]:
    """Held law abbreviation + title from the page-1 block (`Title` / `ABBR` / `Ausfertigungsdatum`).

    Falls back to an `(ABBR)` in the manifest title and to the manifest title itself.
    """
    page1 = [ln for ln in lines if ln.page <= 2][:60]
    abbr = ""
    title: str | None = None
    for i, ln in enumerate(page1):
        if not (
            ln.text.startswith(("Ausfertigungsdatum", "Vollzitat"))
            or re.search(r"\b(?:version promulgated|in the version)\b", ln.text)
        ):
            continue
        for j in range(i - 1, max(-1, i - 4), -1):
            cand = page1[j].text
            if _ABBR_LINE.match(cand) and sum(c.isupper() for c in cand) >= 2:
                abbr = cand
                parts: list[str] = []
                for k in range(j - 1, max(-1, j - 4), -1):
                    t = page1[k].text
                    if t.endswith(".") or len(t) > 120:
                        break
                    parts.insert(0, t)
                title = " ".join(parts) or None
                break
        break
    if not abbr and ctx_title:
        found = [
            x for x in re.findall(r"\(([A-ZÄÖÜ][\w-]*[A-Z][\w-]*)\)", ctx_title) if x.upper() not in _NOT_HELD
        ]
        if found:
            abbr = found[-1]  # "Datenschutz-Grundverordnung (EU) 2016/679 (DSGVO)" -> DSGVO
    return abbr, title or ctx_title


# --- table of contents -----------------------------------------------------------------------------


def _struct_key(text: str) -> str | None:
    """Comparable key of a heading-like line (TOC entry or body heading)."""
    m = _DIV.match(text)
    if m:
        return (
            (m.group("kw") or m.group("kw2") or "").lower() + " " + (m.group("num") or m.group("ord") or "")
        )
    m = _SEC_DE.match(text)
    if m:
        return "§ " + m.group("num")
    m = _SEC_EN.match(text)
    if m:
        return "section " + m.group("num")
    m = _SEC_ART.match(text)
    if m:
        return "art " + m.group("num")
    m = _NUMDIV.match(text)
    if m:
        return "div " + m.group("num") + " " + m.group("title")[:30].lower()
    m = _ANLAGE.match(text)
    if m:
        return "anlage " + m.group("num")
    return None


def find_toc(lines: list[Line]) -> tuple[int, int] | None:
    """(first line, first body line) of the table of contents, or None.

    The TOC header (`Inhaltsübersicht`, `Contents`, ...) sits in the first third of the document. The body starts
    at the last repeat of the first TOC entry before the first sentence-like line, or after the last dotted
    entry (`Titel ..... 12`) for TOCs with page numbers.
    """
    if not lines:
        return None
    limit = max(10, len(lines) // 3)
    last_page = lines[-1].page
    for h in range(min(limit, len(lines))):
        if lines[h].page > max(3, min(40, last_page // 2 + 1)):
            break
        if not _TOC_HEAD.match(lines[h].text):
            continue
        first_key = None
        for ln in lines[h + 1 : h + 40]:
            first_key = _struct_key(ln.text)
            if first_key:
                break
        dotted = [i for i in range(h + 1, min(len(lines), h + 4000)) if _DOTS.search(lines[i].text)]
        content = None
        in_ed = False
        for i in range(h + 1, len(lines)):
            t = lines[i].text
            if t.startswith("(+++"):
                in_ed = "+++)" not in t
                continue
            if in_ed:
                in_ed = "+++)" not in t
                continue
            if _is_content(t):
                content = i
                break
        if content is None:
            return None
        if len(dotted) >= 3 and dotted[0] < h + 30:
            end = dotted[0]
            for i in dotted[1:]:
                if i - end > 15:
                    break
                end = i
            return h, end + 1
        if first_key is None:
            return None
        body = None
        for i in range(content - 1, h, -1):
            if _struct_key(lines[i].text) == first_key:
                body = i
                break
        if body is None or body <= h + 1:
            return None
        return h, body
    return None


# --- parsers ---------------------------------------------------------------------------------------


@dataclass
class _Cfg:
    tree: str
    sections: list[str] = field(default_factory=list)
    recitals: bool = False
    margin: bool = False
    parts: bool = False


_PART_WORDS = {
    "leitsatz": "Leitsatz",
    "leitsätze": "Leitsätze",
    "orientierungssatz": "Orientierungssatz",
    "tenor": "Tenor",
    "tatbestand": "Tatbestand",
    "entscheidungsgründe": "Entscheidungsgründe",
    "gründe": "Gründe",
    "sachverhalt": "Sachverhalt",
    "gründe i": "Gründe",
    "rechtsmittelbelehrung": "Rechtsmittelbelehrung",
}


def _part_of(text: str) -> str | None:
    t = text.strip().rstrip(":").strip()
    if re.fullmatch(r"(?:\S ){3,}\S", t):  # letter-spaced "G r ü n d e"
        t = t.replace(" ", "")
    return _PART_WORDS.get(t.lower())


class _Parser:
    """One pass over the lines with the recognizers a family enables."""

    def __init__(
        self,
        doc: DocText,
        lines: list[Line],
        cfg: _Cfg,
        language: str,
        law: str,
        title: str | None,
    ) -> None:
        self.doc = doc
        self.lines = lines
        self.cfg = cfg
        self.language = language
        self.b = _Builder(doc, law, title)
        self.numbered = False
        self.div_rank: dict[str, int] = {}
        self.anlage_at: dict[int, tuple[str, str]] = {}
        self.sec_at: dict[int, dict[str, Any]] = {}
        self.div_at: dict[int, dict[str, Any]] = {}
        self.rn_at: dict[int, tuple[str, str]] = {}  # start line -> (number, label printed at the start)
        self.part_at: dict[int, str] = {}
        self.bold_mode = False

    # -- pre-passes --------------------------------------------------------------------------------

    def _section_match(self, text: str) -> dict[str, Any] | None:
        for name in self.cfg.sections:
            if name == "paragraph":
                m = _SEC_DE.match(text)
                if m and (m.group("num2") is None or m.group("sym") == "§§") and _title_ok(m.group("title")):
                    num = m.group("num")
                    label = f"{m.group('sym')} {num}" + (f" bis {m.group('num2')}" if m.group("num2") else "")
                    return {
                        "num": num,
                        "num2": m.group("num2"),
                        "label": label,
                        "title": m.group("title"),
                        "style": "de",
                    }
            elif name == "section_en":
                m = _SEC_EN.match(text)
                if m:
                    num = m.group("num")
                    label = f"Section {num}" if not m.group("num2") else f"Sections {num}-{m.group('num2')}"
                    return {"num": num, "num2": m.group("num2"), "label": label, "title": None, "style": "en"}
            elif name == "article":
                m = _SEC_ART.match(text)
                if m and _title_ok(m.group("title")):
                    sym = "Art." if m.group("sym").startswith("Art") else "Article"
                    return {
                        "num": m.group("num"),
                        "num2": None,
                        "label": f"{sym} {m.group('num')}",
                        "title": m.group("title"),
                        "style": "en" if not m.group("title") else "de",
                    }
            elif name == "abschnitt":
                m = _SEC_ABSCHNITT.match(text)
                if m and not _DOTS.search(text) and len(text) <= 160:
                    return {
                        "num": m.group("num"),
                        "num2": None,
                        "label": m.group("num") + ".",
                        "title": m.group("title"),
                        "style": "de",
                    }
        return None

    def prepass(self, body_from: int) -> None:
        lines = self.lines
        # Anlagen (namespaces) first: they restart § numbering.
        seen_section = False
        ns_at: list[str] = ["main"] * len(lines)
        ns = "main"
        for i in range(body_from, len(lines)):
            t = lines[i].text
            if not seen_section and self._section_match(t):
                seen_section = True
            m = _ANLAGE.match(t)
            if (
                m
                and seen_section
                and _ANLAGE_REST.match(m.group("rest"))
                and (lines[i].bold or not self.bold_any())
            ):
                num = m.group("num")
                kw = "Anlage" if m.group("kw").lower().startswith("anl") else m.group("kw").capitalize()
                ns = f"anlage-{num}"
                self.anlage_at[i] = (f"{kw} {num}", ns)
            ns_at[i] = ns
        # Section candidates per namespace, then the longest increasing run of numbers.
        cands: list[tuple[int, dict[str, Any]]] = []
        for i in range(body_from, len(lines)):
            if i in self.anlage_at:
                continue
            sm = self._section_match(lines[i].text)
            if sm:
                sm["bold"] = lines[i].bold
                sm["ns"] = ns_at[i]
                cands.append((i, sm))
        if len(cands) >= 5 and sum(c["bold"] for _, c in cands) >= 0.5 * len(cands):
            self.bold_mode = True
            cands = [(i, c) for i, c in cands if c["bold"]]
        by_ns: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        for i, c in cands:
            by_ns.setdefault(c["ns"], []).append((i, c))
        for items in by_ns.values():
            keep = _lis([num_key(c["num"]) for _, c in items])
            for k in keep:
                i, c = items[k]
                self.sec_at[i] = c
        # Divisions: a keyword line alone (title on the next line) or EStG-style "I. Title" before a section.
        for i in range(body_from, len(lines)):
            if i in self.sec_at or i in self.anlage_at:
                continue
            t = lines[i].text
            m = _DIV.match(t)
            if m:
                kw = (m.group("kw") or m.group("kw2")).capitalize()
                num = m.group("num") or m.group("ord")
                self.div_at[i] = {"kw": kw, "label": t, "num": num, "inline_title": None}
                continue
            m = _NUMDIV.match(t)
            if m and (lines[i].bold or not self.bold_mode) and self._next_is_section(i):
                num = m.group("num")
                kw = "roman" if re.fullmatch(r"[IVX]+", num) else ("arabic" if num.isdigit() else "letter")
                self.div_at[i] = {"kw": kw, "label": t, "num": num, "inline_title": m.group("title")}

    def bold_any(self) -> bool:
        return any(ln.bold for ln in self.lines[:2000])

    def _next_is_section(self, i: int) -> bool:
        for j in range(i + 1, min(len(self.lines), i + 4)):
            t = self.lines[j].text
            if self._section_match(t) or _DIV.match(t) or _NUMDIV.match(t):
                return True
        return False

    def _div_level(self, kw: str) -> int:
        """Division depth by first appearance: a new keyword nests under the divisions open at that moment."""
        if kw not in self.div_rank:
            open_ranks = [
                self.div_rank[r.kw]
                for r in (self.b.raw[i] for i in self.b.stack)
                if r.kind is NodeKind.DIVISION and r.kw in self.div_rank
            ]
            self.div_rank[kw] = (max(open_ranks) + 1) if open_ranks else 0
        return 2 + min(self.div_rank[kw], 20)

    # -- the main pass -----------------------------------------------------------------------------

    def statute(self) -> None:
        lines, b = self.lines, self.b
        toc = find_toc(lines)
        body_from = toc[1] if toc else 0
        self.prepass(body_from)
        firsts = [i for i in (*self.sec_at, *self.div_at, *self.anlage_at) if i >= body_from]
        first_struct = min(firsts) if firsts else len(lines)
        pre_end = toc[0] if toc else first_struct
        if pre_end > 0:
            b.open(_L_FRONT, NodeKind.PREAMBLE, lines[0].start, "Preamble")
            self._front(0, pre_end)
        if toc:
            b.open(_L_FRONT, NodeKind.TOC, lines[toc[0]].start, lines[toc[0]].text)
            for ln in lines[toc[0] : toc[1]]:
                b.consume(ln)
            b.close_to(_L_FRONT)
        start = toc[1] if toc else pre_end
        if not toc and pre_end > 0:
            b.close_to(_L_FRONT)
        self._body(start, len(lines))

    def _front(self, a: int, z: int) -> None:
        """Preamble lines: blocks, editorial notes and (EU acts) recitals."""
        b = self.b
        ed: str | None = None
        last_recital = 0
        for ln in self.lines[a:z]:
            t = ln.text
            if ed == "+++":
                b.consume(ln)
                if "+++)" in t:
                    b.close_to(2)
                    ed = None
                continue
            if t.startswith("(+++") or t == "Fußnote":
                b.open(2, NodeKind.EDITORIAL, ln.start, "Fußnote" if t == "Fußnote" else "")
                ed = "+++" if (t.startswith("(+++") and "+++)" not in t) or t == "Fußnote" else None
                b.consume(ln)
                if ed is None:
                    b.close_to(2)
                continue
            m = _PARA.match(t)
            if self.cfg.recitals and m and num_key(m.group("num")) == (last_recital + 1, ""):
                last_recital += 1
                b.open(2, NodeKind.RN, ln.start, f"({m.group('num')})", m.group("num"), "Erwägungsgrund")
                self.numbered = True
                b.consume(ln)
                continue
            b.ensure_leaf(ln.start)
            b.consume(ln)
        b.close_to(2)

    def _body(self, a: int, z: int) -> None:
        lines, b = self.lines, self.b
        ed: str | None = None  # "+++" until "+++)", "fn" until the next heading
        last_para: dict[int, tuple[int, str]] = {}
        last_num: dict[int, tuple[int, str]] = {}
        last_letter: dict[int, str] = {}
        i = a
        while i < z:
            ln = lines[i]
            t = ln.text
            if ed == "+++":
                b.consume(ln)
                if "+++)" in t:
                    ed = None
                    self._close_editorial()
                i += 1
                continue
            if i in self.anlage_at:
                label, ns = self.anlage_at[i]
                start = ln.start
                if (
                    i > a
                    and lines[i - 1].text in ("Anlagen", "Anhänge", "Annexes")
                    and b.top().kind is NodeKind.BLOCK
                ):
                    start = lines[i - 1].start
                rest = _ANLAGE.match(t).group("rest").strip() or None  # type: ignore[union-attr]
                b.open(_L_FRONT, NodeKind.ANLAGE, start, label, label.split()[-1], rest, namespace=ns)
                self.numbered = True
                ed = None
                b.consume(ln)
                i += 1
                continue
            if i in self.div_at:
                d = self.div_at[i]
                node = b.open(
                    self._div_level(d["kw"]),
                    NodeKind.DIVISION,
                    ln.start,
                    d["label"],
                    d["num"],
                    d["inline_title"],
                )
                node.kw = d["kw"]
                ed = None
                b.consume(ln)
                i += 1
                if d["inline_title"] is None and i < z and self._title_line(i):
                    node.title = lines[i].text
                    b.consume(lines[i])
                    i += 1
                continue
            if i in self.sec_at:
                s = self.sec_at[i]
                node = b.open(_L_SECTION, NodeKind.SECTION, ln.start, s["label"], s["num"], s["title"])
                self.numbered = True
                ed = None
                b.consume(ln)
                i += 1
                title_lines: list[Line] = []
                if s["style"] == "en" and s["title"] is None:
                    while i < z and len(title_lines) < 3 and self._title_line(i, after=title_lines):
                        title_lines.append(lines[i])
                        i += 1
                elif s["title"] and i < z and self._title_continues(ln, i):
                    title_lines.append(lines[i])
                    i += 1
                for tl in title_lines:
                    b.consume(tl)
                if title_lines:
                    node.title = " ".join(
                        ([s["title"]] if s["title"] else []) + [x.text for x in title_lines]
                    )
                stub = title_lines[-1] if title_lines else ln
                if node.title and _EDITORIAL_STUB.match(node.title.split()[-1] if node.title else ""):
                    # "§§ 3 bis 6 (weggefallen)": the stub is the § body (a leaf with flag editorial).
                    pos = self.doc.text.rfind("(", stub.start, stub.end)
                    if pos < 0:
                        pos = stub.start
                    b.inline(node, NodeKind.EDITORIAL, pos, stub.end, "")
                last_para[id(node)] = (0, "")
                continue
            sec = b.find_open(NodeKind.SECTION)
            if ed != "fn" and (t.startswith("(+++") or t == "Fußnote"):
                lvl = _L_PARA if sec is not None else b.top().level + 1
                b.open(lvl, NodeKind.EDITORIAL, ln.start, "Fußnote" if t == "Fußnote" else "")
                b.consume(ln)
                if t == "Fußnote":
                    ed = "fn"
                elif "+++)" not in t:
                    ed = "+++"
                else:
                    self._close_editorial()
                i += 1
                continue
            if ed == "fn":
                b.consume(ln)
                i += 1
                continue
            m = _PARA.match(t)
            if m and sec is not None and not _LOWER_START.match(m.group("rest") or ""):
                k = num_key(m.group("num"))
                if k > last_para.get(id(sec), (0, "")):
                    last_para[id(sec)] = k
                    b.open(_L_PARA, NodeKind.PARA, ln.start, f"({m.group('num')})", m.group("num"))
                    b.consume(ln)
                    i += 1
                    continue
            unit = b.find_open(NodeKind.PARA, NodeKind.BLOCK, NodeKind.RN)
            m = _NUMBER.match(t)
            if m and unit is not None or (m and sec is not None):
                unit = unit or b.ensure_leaf(ln.start)
                k = num_key(m.group("num"))
                prev = last_num.get(id(unit))
                if (prev is None and k[0] == 1) or (
                    prev is not None and (k[0] == prev[0] + 1 or (k[0] == prev[0] and k[1] > prev[1]))
                ):
                    last_num[id(unit)] = k
                    b.open(unit.level + 1, NodeKind.NUMBER, ln.start, f"{m.group('num')}.", m.group("num"))
                    b.consume(ln)
                    i += 1
                    continue
            m = _LETTER.match(t)
            if m and b.find_open(NodeKind.NUMBER, NodeKind.PARA, NodeKind.BLOCK) is not None:
                host = b.find_open(NodeKind.NUMBER, NodeKind.PARA, NodeKind.BLOCK)
                assert host is not None
                letter = m.group("num")
                prev_l = last_letter.get(id(host))
                if _letter_follows(prev_l, letter):
                    last_letter[id(host)] = letter
                    b.open(host.level + 1, NodeKind.LETTER, ln.start, f"{letter})", letter)
                    b.consume(ln)
                    i += 1
                    continue
            b.ensure_leaf(ln.start)
            b.consume(ln)
            i += 1

    def _close_editorial(self) -> None:
        ed = self.b.find_open(NodeKind.EDITORIAL)
        if ed is not None:
            self.b.close_to(ed.level)

    def _title_line(self, i: int, after: list[Line] | None = None) -> bool:
        """Line i is a heading title (division or English section), not body text or another heading."""
        ln = self.lines[i]
        t = ln.text
        if i in self.sec_at or i in self.div_at or i in self.anlage_at:
            return False
        if _PARA.match(t) or t.startswith("(+++") or t == "Fußnote" or len(t) > 160:
            return False
        if self.bold_mode:
            return ln.bold
        if after:
            # continuation of a wrapped title: the previous title line ran to the margin
            return len(after[-1].text) >= 70 and not t.endswith(".") and len(t) < 90
        return not (len(t) > 120 and t.endswith("."))

    def _title_continues(self, head: Line, i: int) -> bool:
        """A `§ n Title` heading whose title wrapped onto line i."""
        ln = self.lines[i]
        t = ln.text
        if (
            i in self.sec_at
            or i in self.div_at
            or i in self.anlage_at
            or _PARA.match(t)
            or t.startswith("(+++")
        ):
            return False
        if self.bold_mode:
            return ln.bold and head.bold and len(t) < 120
        return len(head.text) >= 80 and len(t) < 60 and not t.endswith(".") and t[:1].isupper()

    # -- decisions, guidance -----------------------------------------------------------------------

    def margin_numbers(self, a: int) -> None:
        """Randnummern: strictly sequential numbers standing alone or leading a line, placed on their body line.

        A number in the left margin (or just before its paragraph) opens the RN at the number itself, labelled with
        it; a number in the right margin opens the RN at the body line it stands beside.
        """
        lines = self.lines
        expected = 1
        page_cols: dict[int, tuple[float, float]] = {}
        for i in range(a, len(lines)):
            ln = lines[i]
            t = ln.text
            num = None
            inline = False
            m = re.fullmatch(r"(\d{1,4})", t)
            if m:
                num = int(m.group(1))
            else:
                m = re.match(r"^(\d{1,4})\s+(?=[A-ZÄÖÜ„\"(§])(\S.*)$", t)
                if m and len(m.group(2).split()) >= 4 and any(w[:1].islower() for w in m.group(2).split()):
                    num, inline = int(m.group(1)), True
            if num is None or num != expected:
                continue
            if inline:
                target, label = i, str(num)
            else:
                beside = self._beside(i, page_cols)
                target, label = (i, str(num)) if beside == i + 1 else (beside, "")
            if target in self.rn_at or target in self.part_at:
                continue
            self.rn_at[target] = (str(num), label)
            expected += 1

    def _beside(self, i: int, cols: dict[int, tuple[float, float]]) -> int:
        """The body line a margin number stands beside (same page, nearest vertical position)."""
        ln = self.lines[i]
        x0, y0, x1, y1 = ln.box
        if x1 <= x0:
            return i + 1 if i + 1 < len(self.lines) else i
        page = ln.page
        if page not in cols:
            body = [x.box for x in self.lines if x.page == page and len(x.text) >= 40]
            if body:
                cols[page] = (median(b[0] for b in body), median(b[2] for b in body))
            else:
                cols[page] = (x0, x1)
        left, right = cols[page]
        in_margin = x1 <= left + 2 or x0 >= right - 2
        if not in_margin:
            return i + 1 if i + 1 < len(self.lines) and self.lines[i + 1].page == page else i
        mid = (y0 + y1) / 2
        best, best_d = i, 1e9
        for j in range(max(0, i - 12), min(len(self.lines), i + 13)):
            if j == i or self.lines[j].page != page:
                continue
            b0 = self.lines[j].box
            if b0[2] <= b0[0] or re.fullmatch(r"\d{1,4}", self.lines[j].text):
                continue
            d = abs((b0[1] + b0[3]) / 2 - mid)
            if d < best_d:
                best, best_d = j, d
        return best if best_d <= max(6.0, (y1 - y0) * 1.2) else i + 1 if i + 1 < len(self.lines) else i

    def _front_and_toc(self, toc: tuple[int, int] | None, body_from: int, first: int) -> None:
        """Preamble before the TOC, the TOC, and the lines between the TOC and the first structural line."""
        lines, b = self.lines, self.b
        if toc:
            if toc[0] > 0:
                b.open(_L_FRONT, NodeKind.PREAMBLE, lines[0].start, "Preamble")
                for ln in lines[: toc[0]]:
                    b.ensure_leaf(ln.start)
                    b.consume(ln)
                b.close_to(_L_FRONT)
            b.open(_L_FRONT, NodeKind.TOC, lines[toc[0]].start, lines[toc[0]].text)
            for ln in lines[toc[0] : toc[1]]:
                b.consume(ln)
            b.close_to(_L_FRONT)
        if body_from < first:
            b.open(_L_FRONT, NodeKind.PREAMBLE, lines[body_from].start, "Preamble")
            for ln in lines[body_from:first]:
                b.ensure_leaf(ln.start)
                b.consume(ln)
            b.close_to(_L_FRONT)

    def _open_rn(self, i: int, level: int) -> None:
        num, label = self.rn_at[i]
        self.b.open(level, NodeKind.RN, self.lines[i].start, label, num)
        self.numbered = True

    def decision(self) -> None:
        lines, b = self.lines, self.b
        toc = find_toc(lines)
        body_from = toc[1] if toc else 0
        for i in range(body_from, len(lines)):
            p = _part_of(lines[i].text)
            if p:
                self.part_at[i] = p
        self.margin_numbers(body_from)
        first = min([*self.part_at, *self.rn_at], default=len(lines))
        self._front_and_toc(toc, body_from, first)
        for i in range(first, len(lines)):
            ln = lines[i]
            if i in self.part_at:
                b.open(2, NodeKind.PART, ln.start, ln.text, None, self.part_at[i])
                self.numbered = True
                b.consume(ln)
                continue
            if i in self.rn_at:
                part = b.find_open(NodeKind.PART)
                self._open_rn(i, part.level + 1 if part else 2)
                b.consume(ln)
                continue
            b.ensure_leaf(ln.start)
            b.consume(ln)

    def guidance(self) -> None:
        """Statute-like Abschnitte (`15.2.`) with Absätze, else margin numbers (Rz./Tz./Rn.) as RN leaves."""
        lines, b = self.lines, self.b
        toc = find_toc(lines)
        body_from = toc[1] if toc else 0
        self.prepass(body_from)
        if len(self.sec_at) >= 3:
            self.sec_at.clear()
            self.div_at.clear()
            self.anlage_at.clear()
            self.statute()
            return
        self.sec_at.clear()
        self.div_at.clear()
        self.anlage_at.clear()
        self.margin_numbers(body_from)
        if len(self.rn_at) < 3:
            self.rn_at.clear()
            self.generic()
            return
        first = min(self.rn_at)
        self._front_and_toc(toc, body_from, first)
        for i in range(first, len(lines)):
            ln = lines[i]
            if i in self.rn_at:
                div = b.find_open(NodeKind.DIVISION)
                self._open_rn(i, div.level + 1 if div else 2)
                b.consume(ln)
                continue
            h = _heading_number(ln.text)
            if (
                h
                and (ln.bold or ln.kind is ElementKind.HEADING)
                and len(ln.text) <= 140
                and not _is_content(ln.text)
            ):
                b.open(2 + min(h.count("."), 6), NodeKind.DIVISION, ln.start, ln.text, h)
                b.consume(ln)
                continue
            b.ensure_leaf(ln.start)
            b.consume(ln)

    # -- contracts ---------------------------------------------------------------------------------

    def contract(self) -> None:
        lines, b = self.lines, self.b
        toc = find_toc(lines)
        body_from = toc[1] if toc else 0
        clauses: dict[int, dict[str, Any]] = {}
        cands: list[tuple[int, dict[str, Any]]] = []
        for i in range(body_from, len(lines)):
            c = _clause_head(lines[i])
            if c:
                cands.append((i, c))
        # Keep the dominant clause style, on its longest increasing run.
        if cands:
            style = Counter(c["style"] for _, c in cands).most_common(1)[0][0]
            same = [(i, c) for i, c in cands if c["style"] == style]
            keep = _lis(
                [num_key(c["num"]) if c["style"] != "dotted" else _dotted_key(c["num"]) for _, c in same]
            )
            for k in keep:
                clauses[same[k][0]] = same[k][1]
        if len(clauses) < 2:
            self.generic()
            return
        first = min(clauses)
        self._front_and_toc(toc, body_from, first)
        last_sub: dict[int, tuple[int, str]] = {}
        for i in range(first, len(lines)):
            ln = lines[i]
            t = ln.text
            if i in clauses:
                c = clauses[i]
                b.open(_L_SECTION, NodeKind.CLAUSE, ln.start, c["label"], c["num"], c["title"])
                self.numbered = True
                b.consume(ln)
                continue
            top_clause = next(
                (
                    b.raw[j]
                    for j in reversed(b.stack)
                    if b.raw[j].kind is NodeKind.CLAUSE and b.raw[j].level < _SUBCLAUSE
                ),
                None,
            )
            if top_clause is not None:
                sub = _subclause(t, top_clause)
                if sub:
                    k = num_key(sub["num"]) if sub["num"].isalnum() else (0, sub["num"])
                    prev = last_sub.get(id(top_clause), (0, ""))
                    if sub["style"] == "inline" or k > prev:
                        last_sub[id(top_clause)] = k
                        b.open(_SUBCLAUSE, NodeKind.CLAUSE, ln.start, sub["label"], sub["num"])
                        b.consume(ln)
                        continue
                if _is_heading(ln, self) and not _is_content(t):
                    b.open(_L_FRONT + 1, NodeKind.HEADING, ln.start, t)
                    b.consume(ln)
                    continue
            b.ensure_leaf(ln.start)
            b.consume(ln)

    # -- generic -----------------------------------------------------------------------------------

    def generic(self) -> None:
        """Headings by element kind, bold or larger font; tables; everything else in blocks."""
        lines, b = self.lines, self.b
        toc = find_toc(lines)
        sizes = [ln.size for ln in lines if ln.size]
        self.body_size = median(sizes) if sizes else None
        i = 0
        while i < len(lines):
            ln = lines[i]
            if toc and i == toc[0]:
                b.open(_L_FRONT, NodeKind.TOC, ln.start, ln.text)
                for x in lines[toc[0] : toc[1]]:
                    b.consume(x)
                b.close_to(_L_FRONT)
                i = toc[1]
                continue
            if ln.kind is ElementKind.TABLE:
                if b.top().kind is not NodeKind.TABLE or ln.first:
                    host = b.find_open(NodeKind.HEADING)
                    b.open((host.level + 1) if host else 2, NodeKind.TABLE, ln.start, "")
                b.consume(ln)
                i += 1
                continue
            if _is_heading(ln, self) and not _is_content(ln.text):
                lvl = _heading_level(ln, self)
                b.open(lvl, NodeKind.HEADING, ln.start, ln.text, _heading_number(ln.text))
                b.consume(ln)
                i += 1
                continue
            if b.top().kind is NodeKind.TABLE:
                b.close_to(b.top().level)
            b.ensure_leaf(ln.start)
            b.consume(ln)
            i += 1

    # -- Satz markers ------------------------------------------------------------------------------

    def sentences(self) -> None:
        """Superscript Satz markers inside Absätze and blocks become SENTENCE nodes (P10)."""
        text = self.doc.text
        for r in list(self.b.raw):
            if r.kind not in (NodeKind.PARA, NodeKind.BLOCK) or r.end <= r.start:
                continue
            seg = text[r.start : r.end]
            if not any(ch in SUPERSCRIPTS for ch in seg):
                continue
            marks: list[tuple[int, str]] = []
            expected = 1
            for m in _SATZ.finditer(seg):
                n = int(sup_number(m.group(1)))
                if n == expected:
                    marks.append((r.start + m.start(1), str(n)))
                    expected += 1
            if len(marks) < 2:
                continue
            for k, (pos, n) in enumerate(marks):
                end = marks[k + 1][0] if k + 1 < len(marks) else r.end
                while end > pos and text[end - 1].isspace():
                    end -= 1
                self.b.inline(r, NodeKind.SENTENCE, pos, end, f"Satz {n}", n)
            self.numbered = True


_SATZ = re.compile(rf"(?:^|(?<=[\s„\"(\[]))([{SUPERSCRIPTS}]{{1,3}})(?=[^\s{SUPERSCRIPTS}])")


def _letter_follows(prev: str | None, cur: str) -> bool:
    if prev is None:
        return cur in ("a", "aa", "aaa")
    if len(cur) != len(prev) or len(set(cur)) != 1 or len(set(prev)) != 1:
        return False
    return ord(cur[0]) == ord(prev[0]) + 1


def _dotted_key(num: str) -> tuple[int, ...]:
    return tuple(int(x) for x in num.split(".") if x.isdigit())


_CLAUSE_SEC = re.compile(r"^(?P<sym>§)\s*(?P<num>\d{1,3}[a-z]?)\s+(?P<title>[A-ZÄÖÜ„\"(].{0,100})$")
_CLAUSE_ROMAN = re.compile(r"^(?P<num>[IVXL]{1,6})\.\s+(?P<title>[A-ZÄÖÜ„\"(].{0,100})$")
_CLAUSE_NUM = re.compile(r"^(?P<num>\d{1,2})\.?\s+(?P<title>[A-ZÄÖÜ][^.;:]{1,90})$")
_CLAUSE_ART = re.compile(
    r"^(?P<sym>Art\.|Artikel|Article|Section|Clause|Ziffer|Ziff\.|Nr\.|Punkt)\s*(?P<num>\d{1,3}[a-z]?)\.?"
    r"(?:\s+(?P<title>[A-ZÄÖÜ„\"(].{0,100}))?$"
)
_SUB_INLINE = re.compile(r"^§\s*(?P<sec>\d{1,3}[a-z]?)\s+Abs\.\s*(?P<num>\d{1,3}[a-z]?)\s*:")
_SUB_DOTTED = re.compile(r"^(?P<num>\d{1,2}\.\d{1,2}(?:\.\d{1,2})*)\.?\s+(?=\S)")


def _clause_head(ln: Line) -> dict[str, Any] | None:
    t = ln.text
    if _DOTS.search(t) or len(t) > 130:
        return None
    m = _CLAUSE_SEC.match(t)
    if m and _title_ok(m.group("title")):
        return {
            "style": "sec",
            "num": m.group("num"),
            "label": f"§ {m.group('num')}",
            "title": m.group("title"),
        }
    m = _CLAUSE_ART.match(t)
    if m and _title_ok(m.group("title")):
        sym = m.group("sym")
        return {
            "style": "art:" + sym,
            "num": m.group("num"),
            "label": f"{sym} {m.group('num')}",
            "title": m.group("title"),
        }
    m = _CLAUSE_ROMAN.match(t)
    if m:
        return {
            "style": "roman",
            "num": m.group("num"),
            "label": f"{m.group('num')}.",
            "title": m.group("title"),
        }
    m = _CLAUSE_NUM.match(t)
    if m and (ln.bold or ln.kind is ElementKind.HEADING or len(t) <= 60) and not t.endswith((".", ",", ";")):
        return {
            "style": "num",
            "num": m.group("num"),
            "label": f"{m.group('num')}.",
            "title": m.group("title"),
        }
    return None


def _subclause(text: str, clause: _Raw) -> dict[str, Any] | None:
    m = _SUB_INLINE.match(text)
    if m and m.group("sec") == (clause.number or ""):
        return {"style": "inline", "num": m.group("num"), "label": m.group(0)}
    m = _PARA.match(text)
    if m and not _LOWER_START.match(m.group("rest") or ""):
        return {"style": "para", "num": m.group("num"), "label": f"({m.group('num')})"}
    m = _SUB_DOTTED.match(text)
    if m and clause.number and m.group("num").split(".")[0] == clause.number:
        return {"style": "dotted", "num": m.group("num").split(".", 1)[1], "label": m.group("num")}
    return None


_HEAD_NUM = re.compile(r"^(?P<num>(?:\d{1,2}\.){1,4}\d{0,2}|[IVX]{1,5}\.|[A-H]\.)\s+\S")


def _heading_number(text: str) -> str | None:
    m = _HEAD_NUM.match(text)
    return m.group("num").rstrip(".") if m else None


def _is_heading(ln: Line, p: _Parser) -> bool:
    t = ln.text
    if len(t) > 140 or len(t) < 2 or t.endswith((",", ";")) or _DOTS.search(t):
        return False
    if ln.kind is ElementKind.HEADING:
        return True
    if ln.kind in (ElementKind.TABLE, ElementKind.CAPTION, ElementKind.FOOTNOTE, ElementKind.LIST_ITEM):
        return False
    body = getattr(p, "body_size", None)
    big = bool(ln.size and body and ln.size >= body * 1.15)
    return (ln.bold or big) and not t.endswith(".") and len(t.split()) <= 16 and any(c.isalpha() for c in t)


def _heading_level(ln: Line, p: _Parser) -> int:
    num = _heading_number(ln.text)
    if num and "." in num:
        return 2 + min(num.count(".") + 1, 8)
    body = getattr(p, "body_size", None)
    if ln.size and body and ln.size >= body * 1.6:
        return 2
    if ln.size and body and ln.size >= body * 1.3:
        return 3
    return 4 if ln.kind is not ElementKind.HEADING else 3


# --- the stage ------------------------------------------------------------------------------------


def _cfg_for(family: Family | None, settings: Any) -> _Cfg:
    rules = fam.chunking_rules(settings)
    row = (rules.get("families") or {}).get((family or Family.F11).value, {})
    return _Cfg(
        tree=row.get("tree", "generic"),
        sections=list(row.get("sections", [])),
        recitals=bool(row.get("recitals", False)),
    )


def parse(
    normalised: NormaliseResult,
    *,
    family: Family | None,
    language: str,
    title: str | None,
    doc_key: str | None,
    settings: Any,
) -> TreeResult:
    """The tree of one normalised document (pure: no I/O besides the cached chunking rules)."""
    doc = assemble(normalised)
    if not doc.text.replace(PAGE_SEP, "").strip():
        raise IngestFailure(IngestError.EMPTY_DOCUMENT)
    lines = doc_lines(normalised, doc)
    for ln in lines[:50]:
        assert doc.text[ln.start : ln.end] == ln.text
    if family is None:
        family = fam.detect_family(doc, [])
    cfg = _cfg_for(family, settings)
    rules = fam.chunking_rules(settings)
    law, doc_title = _law_and_title(lines, title)
    law = (rules.get("law_overrides") or {}).get(doc_key or "") or law
    if family.value not in set(rules.get("law_families") or []):
        law = ""
    p = _Parser(doc, lines, cfg, language, law, doc_title)
    if cfg.tree == "statute":
        p.statute()
    elif cfg.tree == "decision":
        p.decision()
    elif cfg.tree == "guidance":
        p.guidance()
    elif cfg.tree == "contract":
        p.contract()
    else:
        p.generic()
    if not p.numbered and cfg.tree != "generic":
        p = _Parser(doc, lines, cfg, language, law, doc_title)
        p.generic()
    p.b.close_to(1)  # close the nodes still open at the end, so the last Abs. has its span
    p.sentences()
    nodes = p.b.finish()
    numbered = p.numbered or any(n.kind in (NodeKind.SECTION, NodeKind.CLAUSE, NodeKind.RN) for n in nodes)
    return TreeResult(doc=doc, nodes=nodes, family=family, language=language, numbered=numbered)


def _depth(nodes: list[TreeNode]) -> int:
    depth = [0] * len(nodes)
    for n in nodes:
        if n.parent is not None:
            depth[n.idx] = depth[n.parent] + 1
    return max(depth, default=0)


def build_tree(ctx: DocContext, rec: StageTimer, normalised: NormaliseResult) -> TreeResult:
    """doc = model.assemble(normalised); nodes over doc.text offsets. No numbering -> generic tree by font size,
    rec.status warn + note no_numbering. Uploads: detect the family here (TreeResult.family)."""
    src = ctx.source
    language = src.language if src.doc_key else fam.detect_language(assemble(normalised).text)
    tree = parse(
        normalised,
        family=src.family,
        language=language,
        title=src.title,
        doc_key=src.doc_key,
        settings=ctx.settings,
    )
    counts = Counter(n.kind.value for n in tree.nodes)
    if not tree.numbered:
        rec.status = StageStatus.WARN
        rec.notes.append(IngestWarning.NO_NUMBERING.value)
    namespaces = sorted({n.namespace for n in tree.nodes})
    rec.input = {"elements": len(normalised.elements), "pages": len(normalised.pages)}
    rec.output = {
        "nodes": len(tree.nodes),
        "sections": counts.get(NodeKind.SECTION.value, 0),
        "chars": len(tree.doc.text),
        "numbered": tree.numbered,
    }
    rec.detail = TreeDetail(
        numbered=tree.numbered,
        family=tree.family.value if tree.family else None,
        node_counts=dict(sorted(counts.items())),
        depth=_depth(tree.nodes),
        namespaces=namespaces,
        outline=[
            {"idx": n.idx, "kind": n.kind.value, "label": n.label, "page": n.page_start}
            for n in tree.nodes[:200]
            if n.kind not in (NodeKind.SENTENCE, NodeKind.NUMBER, NodeKind.LETTER)
        ],
    ).model_dump(mode="json")
    return tree


__all__ = ["LEAF_KINDS", "SUPERSCRIPTS", "Line", "build_tree", "doc_lines", "find_toc", "num_key", "parse"]


def page_index(starts: list[int], offset: int) -> int:
    """Index of the span holding `offset` in sorted `starts` (helper for callers that cache span starts)."""
    return max(0, bisect_right(starts, offset) - 1)
