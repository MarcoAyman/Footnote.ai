"""Q2 anchors from the query + the Q3 anchor arm (P4-A). Stub: signatures fixed by the P4 spine.

Lexicon rules (config/lexicon.yaml header): abbreviations match case-insensitively right after a trigger (§, §§,
Art., Artikel, Section, Sec.); standalone only with exact case, >= 2 capitals and not in `trigger_only`; aliases
case-insensitively on word boundaries. A bare word like "AG", "BMF", "BFH", "BGH", "EuGH", "GmbH", "IBAN" never
counts as a law.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from footnote.retrieve.model import ArmResult, QueryAnchors, Scope
from footnote.settings import Settings


@dataclass(frozen=True)
class Lexicon:
    by_upper: dict[str, str]  # uppercase abbr -> canonical key
    aliases: dict[str, str]  # casefolded alias -> canonical key
    trigger_only: frozenset[str]  # canonical keys
    sha256: str  # of the lexicon file (recorded in run manifests)


def load_lexicon(settings: Settings | None = None) -> Lexicon:
    """Parse `paths.lexicon_path` once per mtime (cached)."""
    raise NotImplementedError("P4-A")


def parse_anchors(query: str, lexicon: Lexicon) -> QueryAnchors:
    """Laws named and exact references (§ n [Abs. m] [Satz k] [LAW], Art. n [LAW], Section n (m), Rn./Rz. n,
    Az. like "IX ZR 123/22" / "V R 7/21"), offsets into `query`, sorted by start. A reference followed by a law
    gets `law` set; "§ 573c BGB" yields one Anchor and one LawMention. Deterministic, no I/O."""
    raise NotImplementedError("P4-A")


def anchor_arm(conn: Any, anchors: QueryAnchors, scope: Scope, *, keys: Any, top_k: int) -> ArmResult:
    """SQL on chunks.anchor_* (index anchor_law, anchor_section, anchor_para) within scope, leaves only. Exact
    law+section(+para) -> score 1.0; section without law -> 0.5. Az.: normalise, HMAC per scope DEK, match
    documents.case_no_hmac; then the chunk with that Rn., else the decision's leaves in ordinal order. No anchors ->
    status skipped, code arm_skipped. Ranks by (score desc, chunk_id asc)."""
    raise NotImplementedError("P4-A")
