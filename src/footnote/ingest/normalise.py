"""I3 normalise: clean without losing positions (config/normalise.yaml), with an edit ledger. Owner: P2-A.

Every step yields edits `(start, end, replacement)` on the current text of one element. Applying them keeps the
element's word boxes aligned (each box's [start, end) is remapped; a box whose text was deleted is dropped) and adds
ledger entries with offsets into the SOURCE element text (the convert output), found by walking the element's own
edit history backwards. Joining two lines (dehyphenation or a soft hyphen at a line end) happens last, after every
text edit, so ledger offsets always refer to one source element: the joined element keeps the first element's
order, the second element's words shift behind it, and a zero-width ledger entry records the join.

Steps and limits: config/normalise.yaml. A step whose changed chars exceed its limit x the document chars warns
`normalise_change_share`; the step still runs.
"""

from __future__ import annotations

import bisect
import math
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from footnote.ingest.model import (
    ConvertResult,
    DocContext,
    Edit,
    Element,
    ElementKind,
    IngestWarning,
    Lane,
    NormaliseDetail,
    NormaliseResult,
    WordBox,
)
from footnote.runs.stage import StageTimer
from footnote.types import StageStatus

STAGE_VERSION = 2  # bump when the output for the same input changes (resume fingerprint)

SAMPLES = 3
SAMPLE_CONTEXT = 24
FURNITURE_KINDS = frozenset({ElementKind.PAGE_HEADER, ElementKind.PAGE_FOOTER, ElementKind.PAGE_NUMBER})
BAND_KINDS = frozenset({ElementKind.TEXT, ElementKind.HEADING, ElementKind.CAPTION, ElementKind.MARGIN})
JOIN_KINDS = frozenset({ElementKind.TEXT, ElementKind.LIST_ITEM, ElementKind.FOOTNOTE, ElementKind.CAPTION})
SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
TO_SUPER = str.maketrans("0123456789", SUPERSCRIPTS)
LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
_LIGATURE_RE = re.compile("[" + "".join(LIGATURES) + "]")
_SPACE_RE = re.compile(r"[\u00a0\u2000-\u200a\u202f\u205f\u3000\t]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_MULTI_SPACE_RE = re.compile(r" {2,}")
# Satz markers stand at the element start or after a sentence end / closing bracket ("(1) ¹Die", "… ist. ²Die");
# a superscript run after an ordinary word (a street number in a letterhead) is left alone.
_SUPER_GLUE_RE = re.compile(rf"(?:^|(?<=[.;:!?)]\s))([{SUPERSCRIPTS}]+) +(?=[^\W\d_]|[§„\"(])")
_PLAIN_SATZ_RE = re.compile(r"(?:^|(?<=[.;:!?]\s)|(?<=\)\s))(\d{1,2})(?=[A-ZÄÖÜ][a-zäöüß])")
_BLANKS_RE = re.compile(r"_{3,}")
_INNER_HYPHEN_RE = re.compile(r"(?<=[^\W\d_])([-¬]) +(?=([a-zäöüß][^\s]*))")
_SOFT_RE = re.compile("\u00ad *")


@lru_cache(maxsize=4)
def load_config(path: str) -> dict[str, Any]:
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    cfg["_printed"] = [
        (re.compile(p["re"]), bool(p.get("of_total", False))) for p in cfg["printed_page_patterns"]
    ]
    cfg["_page_number"] = [re.compile(p) for p in cfg["page_number_patterns"]]
    cfg["_keep_next"] = frozenset(w.lower() for w in cfg["dehyphenate_keep_next"])
    cfg["_glyph_map"] = {str(k): str(v) for k, v in (cfg.get("glyph_map") or {}).items() if len(str(k)) == 1}
    return cfg


# --- working elements and the edit engine ----------------------------------------------------------


@dataclass
class Work:
    el: Element
    text: str
    words: list[tuple[int, int, tuple[float, float, float, float]]]
    history: list[list[tuple[int, int, int]]] = field(default_factory=list)
    removed: bool = False
    join_next: bool = False

    @classmethod
    def of(cls, el: Element) -> Work:
        return cls(el=el, text=el.text, words=[(w.start, w.end, w.box) for w in el.words])


def _fwd(b: int, edits: list[tuple[int, int, str]], end_side: bool) -> int:
    """New position of boundary `b` after `edits` (sorted, disjoint, each replacing a non-empty range)."""
    shift = 0
    for s, e, r in edits:
        if b >= e:
            shift += len(r) - (e - s)
        elif b > s:  # inside a replaced range: the start or the end of its replacement
            return s + shift + (len(r) if end_side else 0)
        else:
            break
    return b + shift


def _back(b: int, step: list[tuple[int, int, int]], end_side: bool) -> int:
    """Inverse of one step's edits: position before the step of boundary `b` after it."""
    shift = 0
    for s, e, k in step:
        out_s = s + shift
        if b < out_s:
            break
        if b == out_s:  # at a deletion the next char came from after it; a replacement starts at s
            return e if (k == 0 and not end_side) else s
        if b < out_s + k:
            return e if end_side else s
        shift += k - (e - s)
    return b - shift


def to_source(w: Work, b: int, end_side: bool = False) -> int:
    for step in reversed(w.history):
        b = _back(b, step, end_side)
    return b


class Ledger:
    def __init__(self, total_chars: int, cfg: dict[str, Any]) -> None:
        self.total = max(total_chars, 1)
        self.cfg = cfg
        self.edits: list[Edit] = []
        self.counts: dict[str, int] = {}
        self.changed: dict[str, int] = {}
        self.samples: dict[str, list[tuple[str, str]]] = {}

    def apply(self, w: Work, step: str, edits: list[tuple[int, int, str]]) -> None:
        if not edits:
            return
        edits = sorted(edits)
        parts: list[str] = []
        pos = 0
        for s, e, r in edits:
            parts.append(w.text[pos:s])
            parts.append(r)
            pos = e
            self.edits.append(
                Edit(
                    step=step,
                    page=w.el.page,
                    order=w.el.order,
                    src_start=to_source(w, s),
                    src_end=to_source(w, e, end_side=True),
                    replacement=r,
                )
            )
        parts.append(w.text[pos:])
        new = "".join(parts)
        samples = self.samples.setdefault(step, [])
        if len(samples) < SAMPLES:
            s, e, r = edits[0]
            ns = _fwd(s, edits, False)
            samples.append(
                (
                    w.text[max(0, s - SAMPLE_CONTEXT) : e + SAMPLE_CONTEXT],
                    new[max(0, ns - SAMPLE_CONTEXT) : ns + len(r) + SAMPLE_CONTEXT],
                )
            )
        words = []
        for ws, we, box in w.words:
            a, b = _fwd(ws, edits, False), _fwd(we, edits, True)
            if b > a:
                words.append((a, b, box))
        w.words = words
        w.history.append([(s, e, len(r)) for s, e, r in edits])
        w.text = new
        self.counts[step] = self.counts.get(step, 0) + len(edits)
        self.changed[step] = self.changed.get(step, 0) + sum(max(e - s, len(r)) for s, e, r in edits)

    def remove(self, w: Work, step: str) -> None:
        self.apply(w, step, [(0, len(w.text), "")])
        w.removed = True

    def note_join(self, nxt: Work, step: str) -> None:
        self.edits.append(
            Edit(step=step, page=nxt.el.page, order=nxt.el.order, src_start=0, src_end=0, replacement="")
        )

    def share(self, step: str) -> float:
        return round(self.changed.get(step, 0) / self.total, 6)


# --- printed page + furniture ----------------------------------------------------------------------


def _signature(text: str) -> str:
    return " ".join(re.sub(r"\d+", "#", text.lower()).split())


def _in_band(el: Element, height: float, band: float) -> bool:
    return el.bbox[3] <= band * height or el.bbox[1] >= (1 - band) * height


def furniture(
    pages: dict[int, list[Work]], heights: dict[int, float], cfg: dict[str, Any]
) -> tuple[set[int], dict[int, str | None]]:
    """(ids of furniture works, printed page per page). Pure function of the elements (unit-tested).

    A band element is running furniture when its digit-masked text repeats on enough pages AND at most one number
    position varies across those repeats (the page number); body lines that merely share a template ("§ 3 Abs. 1"
    vs "§ 4 Abs. 2") vary in more places and stay.
    """
    band = float(cfg["band"])
    band_works: dict[int, list[Work]] = {}
    groups: dict[str, dict[int, list[str]]] = {}
    for p, works in pages.items():
        cand = [
            w
            for w in works
            if w.el.kind in FURNITURE_KINDS
            or (w.el.kind in BAND_KINDS and _in_band(w.el, heights.get(p, 0.0), band))
        ]
        band_works[p] = cand
        for w in cand:
            groups.setdefault(_signature(w.text), {}).setdefault(p, re.findall(r"\d+", w.text))
    n_pages = sum(1 for works in pages.values() if works)
    need = max(int(cfg["furniture_min_pages"]), math.ceil(float(cfg["furniture_min_share"]) * n_pages))
    running = {sig for sig, by_page in groups.items() if len(by_page) >= need and _varying(by_page) <= 1}
    total_pages = len(heights)
    out: set[int] = set()
    printed: dict[int, str | None] = {}
    for p, cand in band_works.items():
        furn = [
            w
            for w in cand
            if w.el.kind in FURNITURE_KINDS
            or _signature(w.text) in running
            or any(rx.match(w.text) for rx in cfg["_page_number"])
        ]
        out.update(id(w) for w in furn)
        printed[p] = _printed(furn, cfg, total_pages)
    return out, printed


def _varying(by_page: dict[int, list[str]]) -> int:
    """Number positions whose value differs across the pages of one signature."""
    nums = list(by_page.values())
    width = min(len(n) for n in nums)
    return sum(1 for j in range(width) if len({n[j] for n in nums}) > 1)


def _printed(furn: list[Work], cfg: dict[str, Any], total_pages: int) -> str | None:
    for rx, of_total in cfg["_printed"]:
        for w in furn:
            m = rx.search(w.text)
            if m and (not of_total or int(m.group(2)) == total_pages):
                return m.group(1)
    return None


# --- text steps (each returns edits on one element) ------------------------------------------------


def step_spaces(w: Work) -> list[tuple[int, int, str]]:
    edits = [(m.start(), m.end(), " ") for m in _SPACE_RE.finditer(w.text) if m.group() != " "]
    edits += [(m.start(), m.end(), "") for m in _ZERO_WIDTH_RE.finditer(w.text)]
    return edits


def step_collapse(w: Work) -> list[tuple[int, int, str]]:
    edits = [(m.start() + 1, m.end(), "") for m in _MULTI_SPACE_RE.finditer(w.text)]
    t = w.text
    lead = len(t) - len(t.lstrip(" "))
    trail = len(t) - len(t.rstrip(" "))
    if lead and lead < len(t):
        edits = [e for e in edits if e[0] >= lead] + [(0, lead, "")]
    if trail and trail < len(t):
        edits = [e for e in edits if e[1] <= len(t) - trail] + [(len(t) - trail, len(t), "")]
    return _disjoint(edits)


def step_soft_hyphen(w: Work) -> list[tuple[int, int, str]]:
    edits = [(m.start(), m.end(), "") for m in _SOFT_RE.finditer(w.text)]
    if w.text.rstrip(" ").endswith("\u00ad"):
        w.join_next = True
    return edits


def step_ligatures(w: Work, glyphs: dict[str, str] | None = None) -> list[tuple[int, int, str]]:
    """Unicode ligatures, plus the broken-font glyphs of config `glyph_map` (e.g. Calibri's "ti" as U+019F)."""
    edits = [(m.start(), m.end(), LIGATURES[m.group()]) for m in _LIGATURE_RE.finditer(w.text)]
    if glyphs:
        edits += [(i, i + 1, glyphs[c]) for i, c in enumerate(w.text) if c in glyphs]
    return _disjoint(edits)


def step_nfc(w: Work) -> list[tuple[int, int, str]]:
    t = w.text
    if unicodedata.is_normalized("NFC", t):
        return []
    edits = []
    i = 0
    while i < len(t):
        j = i + 1
        while j < len(t) and unicodedata.combining(t[j]):
            j += 1
        cluster = t[i:j]
        norm = unicodedata.normalize("NFC", cluster)
        if norm != cluster:
            edits.append((i, j, norm))
        i = j
    return edits


def step_nb_hyphen(w: Work) -> list[tuple[int, int, str]]:
    return [(i, i + 1, "-") for i, c in enumerate(w.text) if c == "\u2011"]


def step_superscript(w: Work) -> list[tuple[int, int, str]]:
    edits = [(m.end(1), m.end(), "") for m in _SUPER_GLUE_RE.finditer(w.text)]
    edits += [(m.start(1), m.end(1), m.group(1).translate(TO_SUPER)) for m in _PLAIN_SATZ_RE.finditer(w.text)]
    return _disjoint(edits)


def step_blanks(w: Work) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), "[___]") for m in _BLANKS_RE.finditer(w.text)]


def _disjoint(edits: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    for e in sorted(edits):
        if out and e[0] < out[-1][1]:
            continue
        out.append(e)
    return out


def _first_word(text: str) -> str:
    m = re.match(r"\S+", text.lstrip())
    return m.group().lower() if m else ""


_TOKEN_STRIP = ".,;:!?()[]{}\"'„“”‚‘’«»"


def lexicon(works: list[Work]) -> tuple[str, ...]:
    """Sorted lowercased tokens of the document (before joins): decides whether a line-end hyphen is a real one."""
    out: set[str] = set()
    for w in works:
        for t in w.text.split():
            t = t.strip(_TOKEN_STRIP).lower()
            if len(t) > 3:
                out.add(t)
    return tuple(sorted(out))


def _has_prefix(lex: tuple[str, ...], prefix: str) -> bool:
    i = bisect.bisect_left(lex, prefix)
    return i < len(lex) and lex[i].startswith(prefix)


def _real_hyphen(head: str, tail: str, lex: tuple[str, ...]) -> bool:
    """True for "öffentlich-" + "rechtlichen" when the document spells the compound hyphenated elsewhere
    ("öffentlich-rechtlich", any ending) and never closed up."""
    head, tail = head.lower(), tail.strip(_TOKEN_STRIP).lower()
    if not head or not tail:
        return False
    stem = tail[: max(4, len(tail) - 2)]
    return _has_prefix(lex, f"{head}-{stem}") and not _has_prefix(lex, f"{head}{stem}")


def _last_word(text: str) -> str:
    m = re.search(r"([^\W\d_]+)[-¬]$", text)
    return m.group(1) if m else ""


def step_dehyphenate(
    w: Work, nxt: Work | None, keep: frozenset[str], lex: tuple[str, ...] = ()
) -> list[tuple[int, int, str]]:
    """Inside an element (layout/OCR paragraphs keep line breaks as spaces) and at its end (text-lane lines).

    A hyphen stays when the next word is a conjunction ("Ein- und Ausgaben") or when the document spells the
    hyphenated compound elsewhere and never the closed form ("öffentlich-rechtlich"); the line break goes either way.
    "¬" is always a hyphenation sign.
    """
    edits = []
    if w.el.lane is not Lane.TEXT:
        for m in _INNER_HYPHEN_RE.finditer(w.text):
            nxt_word = m.group(2).rstrip(".,;:").lower()
            if m.group(1) != "¬" and (nxt_word in keep or nxt_word.rstrip(".") in keep):
                continue
            head = _last_word(w.text[: m.end(1)])
            if m.group(1) == "-" and head and _real_hyphen(head, m.group(2), lex):
                edits.append((m.end(1), m.end(), ""))
            else:
                edits.append((m.start(1), m.end(), ""))
    t = w.text
    if nxt is not None and len(t) >= 2 and t[-1] in "-¬" and t[-2].isalpha() and not w.join_next:
        head = nxt.text.lstrip()
        word = _first_word(head)
        if head[:1].islower() and head[:1].isalpha() and (t[-1] == "¬" or word.rstrip(".,;:") not in keep):
            if not (t[-1] == "-" and _real_hyphen(_last_word(t), word, lex)):
                edits.append((len(t) - 1, len(t), ""))
            w.join_next = True
    return _disjoint(edits)


TEXT_STEPS = {
    "spaces": lambda w: _disjoint(step_spaces(w)),
    "soft_hyphen": step_soft_hyphen,
    "ligatures": step_ligatures,
    "nfc": step_nfc,
    "nb_hyphen": step_nb_hyphen,
    "superscript": step_superscript,
    "blanks": step_blanks,
}


def _next_joinable(works: list[Work], i: int) -> Work | None:
    """The next live text element on the same page after works[i] (margin numbers are skipped)."""
    for w in works[i + 1 :]:
        if w.removed:
            continue
        if w.el.kind is ElementKind.MARGIN:
            continue
        return w if w.el.kind in JOIN_KINDS else None
    return None


def run_steps(converted: ConvertResult, cfg: dict[str, Any]) -> tuple[NormaliseResult, Ledger]:
    """Normalise a ConvertResult (pure; no context needed)."""
    heights = {g.page: g.height for g in converted.pages}
    pages: dict[int, list[Work]] = {g.page: [] for g in converted.pages}
    for el in sorted(converted.elements, key=lambda e: (e.page, e.order)):
        pages.setdefault(el.page, []).append(Work.of(el))
    total = sum(len(el.text) for el in converted.elements)
    ledger = Ledger(total, cfg)
    steps = list(cfg["steps"])
    furn_ids, printed = furniture(pages, heights, cfg)
    printed_pages: dict[int, str | None] = {g.page: printed.get(g.page) for g in converted.pages}
    if "printed_page" in steps:
        ledger.counts["printed_page"] = sum(v is not None for v in printed_pages.values())
    keep = cfg["_keep_next"]
    lex: tuple[str, ...] = ()
    for step in steps:
        if step == "printed_page":
            continue
        if step == "dehyphenate":
            lex = lexicon([w for works in pages.values() for w in works if not w.removed])
        for works in pages.values():
            for i, w in enumerate(works):
                if w.removed or w.el.kind is ElementKind.IMAGE:
                    continue
                if step == "furniture":
                    if id(w) in furn_ids:
                        ledger.remove(w, step)
                elif step == "spaces":
                    ledger.apply(w, step, TEXT_STEPS[step](w))
                    ledger.apply(w, step, step_collapse(w))
                elif step == "dehyphenate":
                    nxt = _next_joinable(works, i) if w.el.kind in JOIN_KINDS else None
                    ledger.apply(w, step, step_dehyphenate(w, nxt, keep, lex))
                elif step == "ligatures":
                    ledger.apply(w, step, step_ligatures(w, cfg.get("_glyph_map")))
                else:
                    ledger.apply(w, step, TEXT_STEPS[step](w))
    elements: list[Element] = []
    for works in pages.values():
        i = 0
        while i < len(works):
            w = works[i]
            if w.removed:
                i += 1
                continue
            text, words, bbox = w.text, list(w.words), list(w.el.bbox)
            j = i
            while works[j].join_next:
                nxt = _next_joinable(works, j)
                if nxt is None:
                    break
                off = len(text)
                lead = len(nxt.text) - len(nxt.text.lstrip())
                text += nxt.text[lead:]
                words += [(a - lead + off, b - lead + off, box) for a, b, box in nxt.words if a >= lead]
                nb = nxt.el.bbox
                bbox = [min(bbox[0], nb[0]), min(bbox[1], nb[1]), max(bbox[2], nb[2]), max(bbox[3], nb[3])]
                ledger.note_join(nxt, "dehyphenate")
                nxt.removed = True
                j = works.index(nxt)
            if text.strip() or w.el.kind is ElementKind.IMAGE:
                elements.append(
                    w.el.model_copy(
                        update={
                            "text": text,
                            "bbox": tuple(round(v, 2) for v in bbox),
                            "words": [WordBox(start=a, end=b, box=box) for a, b, box in words],
                        }
                    )
                )
            i += 1
    result = NormaliseResult(
        pages=list(converted.pages),
        elements=elements,
        printed_pages=printed_pages,
        edits=ledger.edits,
        step_counts={s: ledger.counts.get(s, 0) for s in steps},
    )
    return result, ledger


def normalise(ctx: DocContext, rec: StageTimer, converted: ConvertResult) -> NormaliseResult:
    """Read printed pages from running footers/headers, then remove them; keep WordBox offsets aligned with the
    cleaned text. A step over its change-share limit -> rec.status warn + note normalise_change_share."""
    cfg = load_config(str(ctx.settings.resolve(ctx.settings.paths.normalise_path)))
    result, ledger = run_steps(converted, cfg)
    shares = {s: ledger.share(s) for s in cfg["steps"] if s != "printed_page"}
    over = [s for s, v in shares.items() if v > float(cfg["steps"][s]["limit"])]
    for s in over:
        rec.notes.append(f"{IngestWarning.NORMALISE_CHANGE_SHARE.value}:{s}")
    if over:
        rec.status = StageStatus.WARN
    read = sum(v is not None for v in result.printed_pages.values())
    rec.input = {"elements": len(converted.elements), "chars": ledger.total if converted.elements else 0}
    rec.output = {
        "elements": len(result.elements),
        "chars": sum(len(e.text) for e in result.elements),
        "edits": len(result.edits),
        "printed_pages": read,
    }
    rec.detail = NormaliseDetail(
        steps=result.step_counts,
        change_share=shares,
        over_limit=over,
        samples={k: v for k, v in sorted(ledger.samples.items())},
        printed_pages_read=read,
    ).model_dump(mode="json")
    return result
