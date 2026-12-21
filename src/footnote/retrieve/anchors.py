"""Q2 anchors from the query + the Q3 anchor arm (P4-A).

Lexicon rules (config/lexicon.yaml header): abbreviations match case-insensitively right after a trigger (§, §§, Art.,
Artikel, Section, Sec.); standalone only with exact case, >= 2 capitals and not in `trigger_only`; aliases
case-insensitively on word boundaries. A bare word like "AG", "BMF", "BFH", "BGH", "EuGH", "GmbH", "IBAN" never
counts as a law.

Exact references: `§ n [Abs. m] [Satz k] [Nr. j] [lit. x] [LAW]`, `§§ n, m LAW`, `Art. n ...`, `Section n (m)`,
`Rn./Rz./Tz. n`, case numbers (`IX ZR 123/22`, `V R 7/21`, `1 BvR 12/20`, `C-311/18`). Parsing is pure string work:
deterministic, no I/O.
"""

from __future__ import annotations

import hashlib
import itertools
import re
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from footnote.db.repos import chunks as chunks_repo
from footnote.db.repos.documents import case_no_hmac
from footnote.retrieve.model import (
    Anchor,
    ArmHit,
    ArmName,
    ArmResult,
    LawMention,
    QueryAnchors,
    QueryCode,
    Scope,
)
from footnote.settings import Settings, get_settings
from footnote.types import StageStatus, chunk_display_id

# Court, authority and state names that are also lexicon keys (LAG = Landesarbeitsgericht, SG = Sozialgericht,
# BMG = a ministry, MV = Mecklenburg-Vorpommern ...): they count as laws only right after a trigger.
STANDALONE_DENY = frozenset({"SG", "LAG", "WTO", "BMG", "MV", "RV", "WO"})
MAX_KEY_TOKENS = 6  # longest whitespace n-gram tried against the lexicon
SCORE_EXACT = 1.0  # law + section (+ para) or a case number
SCORE_LAWLESS = 0.5  # section / Rn. without a law


@dataclass(frozen=True)
class Lexicon:
    by_upper: dict[str, str]  # uppercase abbr -> canonical key
    aliases: dict[str, str]  # casefolded alias -> canonical key
    trigger_only: frozenset[str]  # canonical keys
    sha256: str  # of the lexicon file (recorded in run manifests)


_LEX_CACHE: dict[tuple[str, float], Lexicon] = {}
_MATCHERS: dict[str, _Matchers] = {}
_LOCK = threading.Lock()


def _build_lexicon(raw: bytes) -> Lexicon:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    data: Any = yaml.load(raw.decode("utf-8"), Loader=loader) or {}
    laws: dict[str, Any] = data.get("laws") or {}
    by_upper: dict[str, str] = {}
    aliases: dict[str, str] = {}
    for key in sorted(laws):  # sorted: duplicates resolve the same way on every load
        by_upper.setdefault(key.upper(), key)
        entry = laws[key] or {}
        for alias in entry.get("aliases") or []:
            folded = str(alias).casefold().strip()
            if not folded:
                continue
            have = aliases.get(folded)
            if have is None or (len(key), key) < (len(have), have):
                aliases[folded] = key
    return Lexicon(
        by_upper=by_upper,
        aliases=aliases,
        trigger_only=frozenset(str(k) for k in data.get("trigger_only") or []),
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def load_lexicon(settings: Settings | None = None) -> Lexicon:
    """Parse `paths.lexicon_path` once per mtime (cached)."""
    s = settings or get_settings()
    path = Path(s.resolve(s.paths.lexicon_path))
    key = (str(path), path.stat().st_mtime)
    with _LOCK:
        hit = _LEX_CACHE.get(key)
        if hit is not None:
            return hit
    lex = _build_lexicon(path.read_bytes())
    with _LOCK:
        _LEX_CACHE.clear()
        _LEX_CACHE[key] = lex
    return lex


# --- matchers (compiled once per lexicon) --------------------------------------------------------


@dataclass(frozen=True)
class _Matchers:
    standalone: frozenset[str]  # exact-case keys allowed without a trigger
    alias_re: re.Pattern[str] | None


def _alias_pattern(folded: str) -> str:
    # The dict is keyed by casefold ("ß" -> "ss"): accept both spellings in the text.
    return re.escape(folded).replace("ss", "(?:ss|ß)")


def _matchers(lex: Lexicon) -> _Matchers:
    with _LOCK:
        hit = _MATCHERS.get(lex.sha256)
    if hit is not None:
        return hit
    standalone = frozenset(
        key
        for key in lex.by_upper.values()
        if sum(ch.isupper() for ch in key) >= 2 and key not in lex.trigger_only and key not in STANDALONE_DENY
    )
    alts = sorted(lex.aliases, key=lambda a: (-len(a), a))
    alias_re = (
        re.compile(
            r"(?<!\w)(" + "|".join(_alias_pattern(a) for a in alts) + r")(?:e?s)?(?!\w)", re.IGNORECASE
        )
        if alts
        else None
    )
    m = _Matchers(standalone=standalone, alias_re=alias_re)
    with _LOCK:
        _MATCHERS[lex.sha256] = m
    return m


# --- query parsing -------------------------------------------------------------------------------

_WORD = re.compile(r"[^\s,;:!?()\[\]{}\"'„“”‚‘’«»]+")
_TRIGGER = re.compile(
    r"(?<![\w§])(?P<trig>§§|§|Artt\.|Art\.|Art(?=\s*\d)|Artikels?|Articles?|Sections?|Secs?\.)\s*(?=\d)",
    re.IGNORECASE,
)
_NUM = re.compile(r"(\d{1,4}[a-zA-Z]{0,2})(?![\w/])")
_MODS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "para",
        re.compile(
            r"\s*(?:Abs\.|Absatz|Abs(?=\s*\d)|subsection|para\.?)\s*\(?(\d{1,3}[a-z]?)\)?", re.IGNORECASE
        ),
    ),
    ("paren", re.compile(r"\s*\((\d{1,3}[a-z]?)\)")),
    ("sentence", re.compile(r"\s*(?:Satz|S\.|sentence)\s*(\d{1,2})(?!\w)", re.IGNORECASE)),
    ("nr", re.compile(r"\s*(?:Nr\.|Nummer|no\.|number)\s*(\d{1,3}[a-z]?)(?!\w)", re.IGNORECASE)),
    (
        "lit",
        re.compile(r"\s*(?:lit\.|Buchst\.|Buchstabe|letter|point)\s*\(?([a-z]{1,2})\)?(?!\w)", re.IGNORECASE),
    ),
    ("plit", re.compile(r"\s*\(([a-z])\)")),
)
_LIST_SEP = re.compile(r"\s*(?:,|und|and|bis|u\.|-|–)\s*(?=\d)", re.IGNORECASE)
_LAW_GLUE = re.compile(r"\s*(?:(?:des|der|dem|im|of\s+the|of|in\s+the|under\s+the|under)\s+)?", re.IGNORECASE)
_RN = re.compile(r"(?<!\w)(?:Rn\.?|Rz\.?|Tz\.?|Randnummer|Randnr\.)\s*(\d{1,4})(?!\w)", re.IGNORECASE)
_AZ = re.compile(
    r"(?<![\w/-])(?:(?:[IVXL]{1,5}|\d{1,2})\s+[A-Z][A-Za-z]{0,3}\s+\d{1,5}/\d{2}(?:\d{2})?|C-\d{1,4}/\d{2})(?![\w/])"
)


@dataclass(frozen=True)
class _Law:
    abbr: str
    start: int
    end: int
    via: str  # abbr | alias


@dataclass
class _Ref:
    kind: str  # section | article
    style: str  # para | art | sec
    section: str
    start: int
    end: int
    para: str | None = None
    sentence: str | None = None
    nr: str | None = None
    lit: str | None = None


def _style(trig: str) -> tuple[str, str, bool]:
    t = trig.lower()
    if t.startswith("§"):
        return "section", "para", t == "§§"
    if t.startswith("art"):
        return "article", "art", t in ("artt.", "articles")
    return "section", "sec", t in ("sections", "secs.")


def _label(r: _Ref, law: str | None) -> str:
    if r.style == "sec":
        out = f"Section {r.section}"
        if r.para:
            out += f" ({r.para})"
        if r.sentence:
            out += f" sentence {r.sentence}"
        if r.nr:
            out += f" no. {r.nr}"
        if r.lit:
            out += f" ({r.lit})"
    else:
        out = ("§ " if r.style == "para" else "Art. ") + r.section
        if r.para:
            out += f" Abs. {r.para}"
        if r.sentence:
            out += f" Satz {r.sentence}"
        if r.nr:
            out += f" Nr. {r.nr}"
        if r.lit:
            out += f" lit. {r.lit}"
    return f"{out} {law}" if law else out


def _words(text: str, pos: int) -> list[re.Match[str]]:
    out: list[re.Match[str]] = []
    for m in _WORD.finditer(text, pos):
        if out and text[out[-1].end() : m.start()].strip():
            break
        if not out and text[pos : m.start()].strip():
            break
        out.append(m)
        if len(out) >= MAX_KEY_TOKENS:
            break
    return out


def _candidates(text: str, toks: list[re.Match[str]], n: int) -> tuple[tuple[str, int], ...]:
    """The n-gram of `toks` joined by single spaces, as typed and without a trailing full stop."""
    cand = " ".join(t.group(0) for t in toks[:n])
    end = toks[n - 1].end()
    bare = cand.rstrip(".")
    return ((cand, end), (bare, end - (len(cand) - len(bare)))) if bare and bare != cand else ((cand, end),)


def _key_at(text: str, pos: int, lex: Lexicon) -> _Law | None:
    """Longest lexicon key (case-insensitive) starting at `pos` (after optional whitespace)."""
    toks = _words(text, pos)
    for n in range(len(toks), 0, -1):
        for cand, end in _candidates(text, toks, n):
            key = lex.by_upper.get(cand.upper())
            if key is not None:
                return _Law(key, toks[0].start(), end, "abbr")
    return None


def _alias_at(text: str, pos: int, lex: Lexicon, m: _Matchers) -> _Law | None:
    if m.alias_re is None:
        return None
    hit = m.alias_re.match(text, pos)
    if hit is None:
        return None
    key = lex.aliases.get(hit.group(1).casefold())
    return _Law(key, hit.start(), hit.end(), "alias") if key else None


def _parse_refs(query: str, lex: Lexicon, m: _Matchers) -> tuple[list[Anchor], list[LawMention]]:
    anchors: list[Anchor] = []
    laws: list[LawMention] = []
    pos = 0
    while True:
        t = _TRIGGER.search(query, pos)
        if t is None:
            break
        kind, style, plural = _style(t.group("trig"))
        refs: list[_Ref] = []
        cur = t.end()
        first_start = t.start()
        while True:
            n = _NUM.match(query, cur)
            if n is None:
                break
            r = _Ref(kind, style, n.group(1).lower(), first_start if not refs else n.start(), n.end())
            cur = n.end()
            while True:  # modifiers in any order, each at most once
                for name, rx in _MODS:
                    mm = rx.match(query, cur)
                    if mm is None:
                        continue
                    val = mm.group(1)
                    if name in ("para", "paren") and r.para is None:
                        r.para = val
                    elif name == "sentence" and r.sentence is None:
                        r.sentence = val
                    elif name == "nr" and r.nr is None:
                        r.nr = val
                    elif name in ("lit", "plit") and r.lit is None:
                        r.lit = val.lower()
                    else:
                        continue
                    cur = mm.end()
                    r.end = cur
                    break
                else:
                    break
            refs.append(r)
            sep = _LIST_SEP.match(query, cur) if plural else None
            if sep is None:
                break
            cur = sep.end()
        if not refs:
            pos = t.end()
            continue
        glue = _LAW_GLUE.match(query, refs[-1].end)
        at = glue.end() if glue else refs[-1].end
        law = _key_at(query, at, lex) or _alias_at(query, at, lex, m)
        if law is None and glue and glue.end() > refs[-1].end:  # glue word without a law after it
            law = _key_at(query, refs[-1].end, lex)
        abbr = None
        if law is not None:
            abbr = law.abbr
            laws.append(
                LawMention(
                    abbr=law.abbr,
                    surface=query[law.start : law.end],
                    start=law.start,
                    end=law.end,
                    via=law.via,  # type: ignore[arg-type]
                    after_trigger=True,
                )
            )
            pos = law.end
        else:
            pos = refs[-1].end
        for r in refs:
            anchors.append(
                Anchor(
                    kind=r.kind,  # type: ignore[arg-type]
                    law=abbr,
                    section=r.section,
                    para=r.para,
                    sentence=r.sentence,
                    label=_label(r, abbr),
                    start=r.start,
                    end=r.end,
                )
            )
    return anchors, laws


def _overlaps(a: tuple[int, int], spans: Iterable[tuple[int, int]]) -> bool:
    return any(a[0] < e and s < a[1] for s, e in spans)


def parse_anchors(query: str, lexicon: Lexicon) -> QueryAnchors:
    """Laws named and exact references (§ n [Abs. m] [Satz k] [LAW], Art. n [LAW], Section n (m), Rn./Rz. n,
    Az. like "IX ZR 123/22" / "V R 7/21"), offsets into `query`, sorted by start. A reference followed by a law
    gets `law` set; "§ 573c BGB" yields one Anchor and one LawMention. Deterministic, no I/O."""
    m = _matchers(lexicon)
    anchors, laws = _parse_refs(query, lexicon, m)
    for hit in _AZ.finditer(query):
        if _overlaps(hit.span(), [(a.start, a.end) for a in anchors]):
            continue
        az = " ".join(hit.group(0).split())
        anchors.append(Anchor(kind="az", az=az, label=f"Az. {az}", start=hit.start(), end=hit.end()))
    for hit in _RN.finditer(query):
        if _overlaps(hit.span(), [(a.start, a.end) for a in anchors]):
            continue
        anchors.append(
            Anchor(kind="rn", rn=hit.group(1), label=f"Rn. {hit.group(1)}", start=hit.start(), end=hit.end())
        )
    taken = [(a.start, a.end) for a in anchors] + [(x.start, x.end) for x in laws]
    extra: list[LawMention] = []
    if m.alias_re is not None:
        for hit in m.alias_re.finditer(query):
            key = lexicon.aliases.get(hit.group(1).casefold())
            if key and not _overlaps(hit.span(), taken):
                extra.append(
                    LawMention(
                        abbr=key,
                        surface=hit.group(0),
                        start=hit.start(),
                        end=hit.end(),
                        via="alias",
                        after_trigger=False,
                    )
                )
    taken += [(x.start, x.end) for x in extra]
    toks = list(_WORD.finditer(query))
    i = 0
    while i < len(toks):
        best: tuple[str, int, int, int] | None = None
        for n in range(min(MAX_KEY_TOKENS, len(toks) - i), 0, -1):
            group = toks[i : i + n]
            if any(query[a.end() : b.start()].strip() for a, b in itertools.pairwise(group)):
                continue
            for cand, end in _candidates(query, group, n):
                if cand in m.standalone:
                    best = (cand, group[0].start(), end, n)
                    break
            if best:
                break
        if best and not _overlaps((best[1], best[2]), taken):
            extra.append(
                LawMention(
                    abbr=best[0],
                    surface=query[best[1] : best[2]],
                    start=best[1],
                    end=best[2],
                    via="abbr",
                    after_trigger=False,
                )
            )
            taken.append((best[1], best[2]))
            i += best[3]
        else:
            i += 1
    all_laws = sorted(laws + extra, key=lambda x: (x.start, x.end))
    all_anchors = sorted(anchors, key=lambda a: (a.start, a.end))
    return QueryAnchors(laws=all_laws, anchors=all_anchors)


# --- Q3 anchor arm -------------------------------------------------------------------------------


def _hits(scored: dict[tuple[Any, int], tuple[float, list[str]]], top_k: int) -> list[ArmHit]:
    rows = sorted(
        ((score, chunk_display_id(did, o), did, o, labels) for (did, o), (score, labels) in scored.items()),
        key=lambda r: (-r[0], r[1]),
    )
    return [
        ArmHit(chunk_id=cid, document_id=did, ordinal=o, rank=i, score=score, matched=labels)
        for i, (score, cid, did, o, labels) in enumerate(rows[:top_k], start=1)
    ]


def _add(scored: dict, key: tuple[Any, int], score: float, label: str) -> None:
    have = scored.get(key)
    if have is None:
        scored[key] = (score, [label])
        return
    labels = have[1] if label in have[1] else [*have[1], label]
    scored[key] = (max(have[0], score), labels)


def anchor_arm(conn: Any, anchors: QueryAnchors, scope: Scope, *, keys: Any, top_k: int) -> ArmResult:
    """SQL on chunks.anchor_* (index anchor_law, anchor_section, anchor_para) within scope, leaves only. Exact
    law+section(+para) -> score 1.0; section without law -> 0.5. Az.: normalise, HMAC per scope DEK, match
    documents.case_no_hmac; then the chunk with that Rn., else the decision's leaves in ordinal order. No anchors ->
    status skipped, code arm_skipped. Ranks by (score desc, chunk_id asc). A database error -> status failed,
    code arm_failed (the exception text is dropped)."""
    t0 = time.perf_counter()
    if not anchors.anchors:
        return ArmResult(
            arm=ArmName.ANCHOR, status=StageStatus.SKIPPED, ms=0, code=QueryCode.ARM_SKIPPED.value
        )
    ids = list(scope.document_ids)
    try:
        with conn.transaction():
            scored, searched = _anchor_scores(conn, anchors, ids, keys=keys)
    except Exception:  # noqa: BLE001 - an arm failure is listed, never raised (Q5)
        return ArmResult(
            arm=ArmName.ANCHOR,
            status=StageStatus.FAILED,
            ms=int((time.perf_counter() - t0) * 1000),
            code=QueryCode.ARM_FAILED.value,
        )
    return ArmResult(
        arm=ArmName.ANCHOR,
        status=StageStatus.OK,
        ms=int((time.perf_counter() - t0) * 1000),
        searched=searched,
        hits=_hits(scored, top_k),
    )


def _anchor_scores(conn: Any, anchors: QueryAnchors, ids: list[Any], *, keys: Any) -> tuple[dict, int]:
    scored: dict[tuple[Any, int], tuple[float, list[str]]] = {}
    if not ids:
        return scored, 0
    sections = sorted({a.section for a in anchors.anchors if a.kind in ("section", "article") and a.section})
    rns = [a for a in anchors.anchors if a.kind == "rn" and a.rn]
    azs = [a for a in anchors.anchors if a.kind == "az" and a.az]
    looked: set[tuple[Any, int]] = set()
    if sections:
        rows = chunks_repo.leaves_by_section(conn, ids, sections)
        looked.update((r.document_id, r.ordinal) for r in rows)
        for a in anchors.anchors:
            if a.kind not in ("section", "article") or not a.section:
                continue
            same = [r for r in rows if r.anchor_section == a.section]
            if a.law:
                same = [r for r in same if (r.anchor_law or "").upper() == a.law.upper()]
                for attr, want in (("anchor_para", a.para), ("anchor_sentence", a.sentence)):
                    if want is not None:
                        narrowed = [r for r in same if getattr(r, attr) == want]
                        same = narrowed or same
                score = SCORE_EXACT
            else:
                score = SCORE_LAWLESS
            for r in same:
                _add(scored, (r.document_id, r.ordinal), score, a.label)
    az_docs: list[Any] = []
    want_rn = {a.rn: a.label for a in rns}
    if azs:
        docs = chunks_repo.case_hmacs(conn, ids)
        for a in azs:
            assert a.az is not None
            per_key: dict[str, str] = {}
            for did, key_id, hmac in docs:
                if key_id not in per_key:
                    per_key[key_id] = case_no_hmac(keys.dek(key_id), a.az)
                if per_key[key_id] != hmac:
                    continue
                az_docs.append(did)
                leaves = chunks_repo.leaves_by_rn(conn, [did], None)
                looked.update((r.document_id, r.ordinal) for r in leaves)
                pick = [r for r in leaves if r.anchor_rn in want_rn]
                for r in pick or leaves:
                    _add(scored, (r.document_id, r.ordinal), SCORE_EXACT, a.label)
                    if pick:
                        _add(scored, (r.document_id, r.ordinal), SCORE_EXACT, want_rn[r.anchor_rn])
    if rns and not az_docs:
        rows = chunks_repo.leaves_by_rn(conn, ids, sorted(want_rn))
        looked.update((r.document_id, r.ordinal) for r in rows)
        for a in rns:
            for r in rows:
                if r.anchor_rn == a.rn:
                    _add(scored, (r.document_id, r.ordinal), SCORE_LAWLESS, a.label)
    return scored, len(looked)
