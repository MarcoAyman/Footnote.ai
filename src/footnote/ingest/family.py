"""Family detection for documents outside the library profile (uploads, ad-hoc PDFs). Owner: P2-B.

Library documents carry their family from the profile; this runs only when `DocSource.family` is None. It scores
cue phrases in the first pages plus the numbering the tree found, and falls back to F11 (brochure / generic) when
no family scores clearly. A statute is only claimed with statute cues (Ausfertigungsdatum, Vollzitat, ...), never
from `§` numbering alone, because contracts use `§ n` clauses too.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from footnote.ingest.model import DocText, Family, NodeKind, TreeNode
from footnote.settings import Settings, get_settings

_HEAD_PAGES = 3

# family -> (pattern, weight); matched case-insensitively against the first pages.
_CUES: dict[Family, list[tuple[str, float]]] = {
    Family.F1: [
        (r"\bAusfertigungsdatum\b", 3),
        (r"\bVollzitat\b", 3),
        (r"zuletzt (?:geändert|ge\s?ändert) durch", 2),
        (r"gesetze-im-internet", 2),
        (r"\bInhaltsübersicht\b", 1),
        (r"\b(?:Gesetz|Verordnung|Ordnung)\b.{0,40}\bin der Fassung\b", 1),
        (r"\bversion promulgated\b|\blast amended by\b", 2),
    ],
    Family.F2: [
        (r"Amtsblatt der Europäischen Union", 3),
        (r"Bundesgesetzblatt", 2),
        (r"\bin Erwägung nachstehender Gründe\b", 3),
        (r"\bHABEN FOLGENDE\b", 2),
        (r"\b(?:VERORDNUNG|RICHTLINIE) \((?:EU|EG|EWG)\)", 2),
        (r"\bDer Bundestag hat\b.{0,40}\bbeschlossen\b", 2),
    ],
    Family.F3: [
        (r"\bIm Namen des Volkes\b", 3),
        (r"\bTenor\b", 2),
        (r"\bTatbestand\b", 2),
        (r"\bEntscheidungsgründe\b", 3),
        (r"\bECLI:", 2),
        (r"\b(?:Urteil|Beschluss) vom\b", 2),
        (r"\bAktenzeichen\b|\bAz\.", 1),
        (r"\bvorgehend\b|\bVorinstanz", 1),
    ],
    Family.F4: [
        (r"\bBundesministerium der Finanzen\b|\bBMF\b", 2),
        (r"\bGZ\b|\bDOK\b", 2),
        (r"\bBetreff\b", 1),
        (r"\bRz\.|\bRn\.|\bTz\.", 1),
        (r"\bAnwendungserlass\b|\bVerwaltungsanweisung\b|\bobersten Finanzbehörden\b", 2),
    ],
    Family.F5: [
        (r"\bKennzahl\b|\bZeile \d+", 2),
        (r"\bVordruck\b|\bFormular\b|\bAnleitung\b", 2),
        (r"\bbitte ankreuzen\b|\bUnterschrift des\b", 1),
    ],
    Family.F6: [(r"\bTabelle\b", 1), (r"\bSteuerklasse\b|\bNutzungsdauer\b|\bLohnsteuertabelle\b", 3)],
    Family.F7: [
        (r"\bJahresabschluss\b|\bGeschäftsbericht\b|\bAnnual Report\b|\bKonzernabschluss\b", 3),
        (r"\bBilanz\b|\bGewinn- und Verlustrechnung\b|\bLagebericht\b", 2),
        (r"\bMonatsbericht\b|\bStatistik\b", 1),
    ],
    Family.F8: [(r"\bMietspiegel\b", 4), (r"\bortsübliche Vergleichsmiete\b", 2)],
    Family.F9: [
        (r"\b\w*vertrag\b|\bVereinbarung\b|\bagreement\b|\bcontract\b", 2),
        (r"\bzwischen\b.{0,200}\bund\b", 2),
        (r"\b(?:Vermieter|Mieter|Arbeitgeber|Arbeitnehmer|Auftraggeber|Auftragnehmer)(?:in)?\b", 2),
        (r"\bVertragsparteien\b|\bthe parties\b|\bbetween\b", 1),
        (r"\bUnterschrift(?:en)?\b|\bOrt, Datum\b|\bsignature\b", 1),
    ],
    Family.F10: [
        (r"\bAllgemeine(?:n)? (?:Geschäfts|Versicherungs|Beförderungs)bedingungen\b", 4),
        (r"\bAGB\b|\bAVB\b|\bTerms and Conditions\b|\bGeneral Terms\b", 3),
        (r"\bGeltungsbereich\b|\bScope of application\b", 1),
    ],
}
_MIN_SCORE = 4.0


def _head_text(doc: DocText) -> str:
    spans = doc.page_map.spans[:_HEAD_PAGES]
    if not spans:
        return ""
    return doc.text[spans[0].char_start : spans[-1].char_end]


def detect_family(doc: DocText, nodes: list[TreeNode]) -> Family:
    """Best-scoring family for an upload; F11 when nothing scores at least `_MIN_SCORE`."""
    head = _head_text(doc)
    scores: dict[Family, float] = {}
    for fam, cues in _CUES.items():
        scores[fam] = sum(w for pat, w in cues if re.search(pat, head, flags=re.IGNORECASE))
    kinds = [n.kind for n in nodes]
    sections = kinds.count(NodeKind.SECTION)
    if kinds.count(NodeKind.RN) >= 5:
        scores[Family.F3] += 2
    if sections >= 5 and scores[Family.F1] >= 3:
        scores[Family.F1] += 2
    if kinds.count(NodeKind.CLAUSE) >= 3 or (sections >= 3 and scores[Family.F9] >= 2):
        scores[Family.F9] += 1
    # Ties break by the order of the families (F1 before F9), which keeps the result deterministic.
    best = max(scores.items(), key=lambda kv: (kv[1], -list(Family).index(kv[0])))
    return best[0] if best[1] >= _MIN_SCORE else Family.F11


# --- per-family rules (config/chunking.yaml) -------------------------------------------------------


@lru_cache(maxsize=4)
def _rules(path: str, mtime: float) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def chunking_rules(settings: Settings | None = None) -> dict[str, Any]:
    """`config/chunking.yaml` (`paths.chunking_path`): per-family tree + chunker rules, frozen at P2 values."""
    s = settings or get_settings()
    path = s.resolve(s.paths.chunking_path)
    if not path.is_file():
        return {}
    return _rules(str(path), path.stat().st_mtime)


# --- language (uploads; library documents take the manifest language) ------------------------------

_STOP_DE = frozenset(
    [
        "der",
        "die",
        "das",
        "und",
        "ist",
        "nicht",
        "ein",
        "eine",
        "einer",
        "des",
        "dem",
        "den",
        "zu",
        "von",
        "mit",
        "auf",
        "für",
        "im",
        "wird",
        "werden",
        "sich",
        "auch",
        "nach",
        "bei",
        "oder",
        "als",
        "wenn",
        "sind",
        "kann",
        "so",
        "durch",
        "über",
    ]
)
_STOP_EN = frozenset(
    [
        "the",
        "and",
        "of",
        "to",
        "is",
        "in",
        "that",
        "for",
        "be",
        "on",
        "with",
        "as",
        "by",
        "this",
        "are",
        "or",
        "not",
        "an",
        "at",
        "from",
        "which",
        "shall",
        "any",
        "may",
        "it",
        "if",
    ]
)


def detect_language(text: str) -> str:
    """Language "de" or "en" by stopword ratio over the first 20,000 characters (ties -> "de")."""
    words = re.findall(r"[a-zäöüß]+", text[:20000].lower())
    de = sum(1 for w in words if w in _STOP_DE)
    en = sum(1 for w in words if w in _STOP_EN)
    return "en" if en > de else "de"
