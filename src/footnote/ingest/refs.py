"""Laws cited by a passage (`chunks.ref_laws`, P9). Owner: P2-B.

A citation is a trigger (`§`, `§§`, `Art.`, `Artikel`, `Section`, `Article`) followed by reference tokens (numbers,
Abs./Satz/Nr./Buchst., `bis`, `und`, letters `a`/`aa`) and then a law abbreviation: `§ 573c Abs. 1 BGB`,
`§§ 1, 2 UStG`, `Art. 6 Abs. 1 Buchst. f DSGVO`. Abbreviations are returned uppercase, sorted and unique, and the
law the document holds is never returned. When `paths.lexicon_path` exists (P4 builds it), an abbreviation must be
in the lexicon; otherwise the abbreviation pattern decides.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from footnote.settings import Settings, get_settings

_TRIGGER = re.compile(r"(?<![\w§])(?:§§?|Art\.|Artikel|Artikels|Articles?|[Ss]ections?)(?=[\s\d])")
_TOKEN = re.compile(r"\S+")
_STRIP = ",;:)(]["
# Words that may sit between the trigger and the abbreviation.
_REF_WORDS = {
    "abs",
    "absatz",
    "absatzes",
    "absätze",
    "satz",
    "satzes",
    "sätze",
    "s",
    "nr",
    "nrn",
    "nummer",
    "nummern",
    "buchst",
    "buchstabe",
    "buchstaben",
    "doppelbuchst",
    "doppelbuchstabe",
    "halbsatz",
    "hs",
    "lit",
    "uabs",
    "unterabs",
    "unterabsatz",
    "alt",
    "alternative",
    "var",
    "und",
    "u",
    "bis",
    "oder",
    "sowie",
    "f",
    "ff",
    "i",
    "v",
    "m",
    "ivm",
    "iVm",
    "vgl",
    "subsection",
    "subsections",
    "sentence",
    "sentences",
    "no",
    "nos",
    "number",
    "numbers",
    "para",
    "paragraph",
    "point",
    "points",
    "and",
    "or",
    "to",
    "of",
    "the",
    "§",
    "§§",
    "art",
    "artikel",
}
_NUMLIKE = re.compile(r"^(?:\d+[a-z]{0,2}|[a-z]{1,2}|\(\d+[a-z]?\)|\([a-z]{1,2}\)|[ivx]+|[IVX]+)$")
_ABBR = re.compile(r"^[A-ZÄÖÜ][A-Za-zÄÖÜäöüß-]*$")
# Shapes that look like abbreviations but name gazettes or citations, not laws.
_NOT_LAWS = {"BGBL", "BSTBL", "ABL", "GVBL", "RGBL", "BANZ", "ECLI", "EU", "EG", "EWG", "EC", "EEC", "OJ"}
_ROMAN = re.compile(r"^[IVXLC]+$")
_MAX_GAP = 24  # reference tokens allowed between the trigger and the abbreviation


def _is_abbr(tok: str) -> bool:
    if not _ABBR.match(tok) or len(tok) > 14 or _ROMAN.match(tok):
        return False
    upper = sum(1 for ch in tok if ch.isupper())
    return upper >= 2 and tok.upper() not in _NOT_LAWS


@lru_cache(maxsize=4)
def _lexicon(path: str, mtime: float) -> frozenset[str] | None:
    try:
        data: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    names: set[str] = set()

    def take(obj: Any) -> None:
        if isinstance(obj, str):
            names.add(obj.upper())
        elif isinstance(obj, dict):
            if "abbr" in obj and isinstance(obj["abbr"], str):
                names.add(obj["abbr"].upper())
            else:
                for k, v in obj.items():
                    if isinstance(k, str):
                        names.add(k.upper())
                    if isinstance(v, dict) and isinstance(v.get("abbr"), str):
                        names.add(v["abbr"].upper())
        elif isinstance(obj, list):
            for x in obj:
                take(x)

    take(data.get("laws", data) if isinstance(data, dict) else data)
    return frozenset(names) or None


def lexicon(settings: Settings | None = None) -> frozenset[str] | None:
    """Known law abbreviations (uppercase) from `paths.lexicon_path`, or None when it does not exist yet."""
    s = settings or get_settings()
    path = s.resolve(s.paths.lexicon_path)
    if not path.is_file():
        return None
    return _lexicon(str(path), path.stat().st_mtime)


def cited_laws(text: str, held: str | None, *, settings: Settings | None = None) -> list[str]:
    """Uppercase abbreviations of the laws `text` cites, sorted and unique, without `held`."""
    if not text or not _TRIGGER.search(text):
        return []
    known = lexicon(settings)
    held_up = (held or "").upper()
    found: set[str] = set()
    for m in _TRIGGER.finditer(text):
        gap = 0
        for tm in _TOKEN.finditer(text, m.end()):
            raw = tm.group()
            tok = raw.strip(_STRIP)
            core = tok.rstrip(".")
            if not core:
                continue
            if _is_abbr(core) and (known is None or core.upper() in known):
                found.add(core.upper())
                break
            if core.lower() in _REF_WORDS or _NUMLIKE.match(core) or core in {"-", "–"}:
                gap += 1
                if gap > _MAX_GAP:
                    break
                continue
            # "i.V.m." and similar dotted short forms
            if re.fullmatch(r"(?:[a-zA-Z]\.){1,4}[a-zA-Z]?", tok):
                gap += 1
                continue
            break
    found.discard(held_up)
    found.discard("")
    return sorted(found)
