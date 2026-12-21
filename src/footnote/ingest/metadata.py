"""I6 metadata + probe: document metadata, ref_laws, section probe, locator check (pdftotext). Owner: P2-B.

DocMeta: title (page-1 block, else the manifest title), family, doc_kind (`FAMILY_KIND`), language (library: the
manifest; uploads: detected in I4), law_abbr (the tree root: the law the document holds), stand (statute page 1:
the `Stand:` block, preferring its "zuletzt geändert durch …" part), court + case number + decision date
(decisions, first page), pages. Chunks come back with `ref_laws` (laws cited, never the held one) and sorted flags.
"""

from __future__ import annotations

import re
from collections import Counter

from footnote.ingest import probe as pr
from footnote.ingest.model import (
    FAMILY_KIND,
    PROBE_GATED,
    Chunk,
    ChunkResult,
    DocContext,
    DocMeta,
    Family,
    IngestWarning,
    MetadataDetail,
    MetadataResult,
    TreeResult,
)
from footnote.ingest.refs import cited_laws
from footnote.runs.stage import StageTimer
from footnote.types import StageStatus

STAGE_VERSION = 3  # bump when the output for the same input changes (resume fingerprint)

_STAND_HEAD = re.compile(r"^(?:Stand|Status|Version information)\s*:\s*(?P<rest>.*)$")
_STAND_MORE = re.compile(r"^(?:[a-zäöü(]|zuletzt|Hinweis|Neugefasst|last|The translation)")
_LAST_CHANGE = re.compile(r"(?:zuletzt (?:geändert|ge\s?ändert) durch|last amended by)\s.*", re.IGNORECASE)
_COURTS = (
    "Bundesverfassungsgericht",
    "Bundesgerichtshof",
    "Bundesfinanzhof",
    "Bundesarbeitsgericht",
    "Bundessozialgericht",
    "Bundesverwaltungsgericht",
    "Gerichtshof der Europäischen Union",
    "Europäischer Gerichtshof für Menschenrechte",
    "Oberlandesgericht",
    "Landgericht",
    "Amtsgericht",
    "Finanzgericht",
    "Landesarbeitsgericht",
    "Arbeitsgericht",
    "Verwaltungsgericht",
    "Oberverwaltungsgericht",
    "Kammergericht",
)
_COURT_UP = {c.upper(): c for c in _COURTS}
_COURT = re.compile(
    r"\b(?P<c>"
    + "|".join(
        sorted({*(re.escape(c) for c in _COURTS), *(re.escape(c) for c in _COURT_UP)}, key=len, reverse=True)
    )
    + r")(?P<place>(?:\s+[A-ZÄÖÜ][a-zäöüß]+){0,2})?"
)
_AZ = re.compile(
    r"\b(?:(?:[IVX]{1,5}|\d{1,2})\s?[A-Z][A-Za-z]{0,3}\s?\d{1,5}/\d{2}(?:\s?\([A-Z]\))?|[CT]-\d{1,4}/\d{2})\b"
)
_AZ_LABEL = re.compile(r"(?:Aktenzeichen|Az\.?|Geschäftszeichen|Rechtssache)\s*:?\s*(?P<az>[^\n,;]{3,40})")
_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "januar",
            "februar",
            "märz",
            "april",
            "mai",
            "juni",
            "juli",
            "august",
            "september",
            "oktober",
            "november",
            "dezember",
        ],
        start=1,
    )
}
_DATE_WORDS = re.compile(r"\b(?P<d>\d{1,2})\.\s?(?P<m>[A-Za-zäÄ]+)\s(?P<y>\d{4})\b")
_DATE_NUM = re.compile(r"\b(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4})\b")
_DECIDED_CUE = re.compile(
    r"(?:Urteil|Beschluss|Entscheidungsdatum|Datum|vom|Verkündet am|Judgment of)", re.IGNORECASE
)
_PLACE_STOP = {
    "Im",
    "In",
    "Der",
    "Die",
    "Das",
    "Urteil",
    "Beschluss",
    "Aktenzeichen",
    "Az",
    "Vom",
    "Entscheidung",
}


def _iso(d: int, m: int, y: int) -> str | None:
    if 1 <= m <= 12 and 1 <= d <= 31 and 1800 <= y <= 2100:
        return f"{y:04d}-{m:02d}-{d:02d}"
    return None


def _first_pages(tree: TreeResult, n: int = 2) -> str:
    spans = tree.doc.page_map.spans[:n]
    return tree.doc.text[spans[0].char_start : spans[-1].char_end] if spans else ""


def stand_of(tree: TreeResult) -> str | None:
    """The `Stand:` block of a statute's page 1 (its "zuletzt geändert durch …" part when present)."""
    lines = [ln.strip() for ln in _first_pages(tree, 1).split("\n") if ln.strip()]
    for i, ln in enumerate(lines):
        m = _STAND_HEAD.match(ln)
        if not m:
            continue
        parts = [m.group("rest")]
        for nxt in lines[i + 1 : i + 4]:
            if _STAND_MORE.match(nxt) and not _STAND_HEAD.match(nxt):
                parts.append(nxt)
            else:
                break
        block = " ".join(p for p in parts if p).strip()
        last = _LAST_CHANGE.search(block)
        return (last.group(0) if last else block) or None
    return None


def decision_meta(tree: TreeResult) -> tuple[str | None, str | None, str | None]:
    """(court, case number, decision date ISO) from the first pages of a decision."""
    head = _first_pages(tree, 2)
    court = None
    m = _COURT.search(head)
    if m:
        court = _COURT_UP.get(m.group("c"), m.group("c"))
        place = [w for w in (m.group("place") or "").split() if w not in _PLACE_STOP][:1]
        if place and court in (
            "Oberlandesgericht",
            "Landgericht",
            "Amtsgericht",
            "Finanzgericht",
            "Landesarbeitsgericht",
            "Arbeitsgericht",
            "Verwaltungsgericht",
            "Oberverwaltungsgericht",
        ):
            court = f"{court} {place[0]}"
    az = None
    lm = _AZ_LABEL.search(head)
    if lm and _AZ.search(lm.group("az")):
        az = _AZ.search(lm.group("az")).group(0)  # type: ignore[union-attr]
    if az is None:
        am = _AZ.search(head)
        az = am.group(0) if am else None
    decided = None
    for cue in _DECIDED_CUE.finditer(head):
        window = head[cue.end() : cue.end() + 40]
        dm = _DATE_WORDS.search(window)
        if dm and dm.group("m").lower() in _MONTHS:
            decided = _iso(int(dm.group("d")), _MONTHS[dm.group("m").lower()], int(dm.group("y")))
        else:
            nm = _DATE_NUM.search(window)
            if nm:
                decided = _iso(int(nm.group("d")), int(nm.group("m")), int(nm.group("y")))
        if decided:
            break
    return court, (az.strip() if az else None), decided


def with_refs(chunks: list[Chunk], held: str | None) -> tuple[list[Chunk], Counter[str]]:
    """Chunks with ref_laws filled (leaves and parents) and flags sorted; law -> leaves citing it."""
    out: list[Chunk] = []
    counts: Counter[str] = Counter()
    for c in chunks:
        refs = cited_laws(c.text, held)
        if c.level == "leaf":
            counts.update(refs)
        out.append(c.model_copy(update={"ref_laws": refs, "flags": sorted(set(c.flags))}))
    return out, counts


def extract_metadata(
    ctx: DocContext, rec: StageTimer, tree: TreeResult, chunks: ChunkResult
) -> MetadataResult:
    """Probe below ingest.probe_min_share on a statute -> warn probe_low; locator below ingest.locator_min_share ->
    warn locator_low. pdftotext reads ctx.pdf_path (in /dev/shm for uploads)."""
    s = ctx.settings
    root = tree.nodes[0]
    held = root.label or None
    family = tree.family or ctx.source.family
    meta = DocMeta(
        title=root.title or ctx.source.title,
        family=family,
        doc_kind=FAMILY_KIND.get(family) if family else None,
        language=tree.language,
        law_abbr=held,
        pages=len(tree.doc.page_map.spans),
    )
    if held:
        meta.stand = stand_of(tree)
    if family is Family.F3:
        meta.court, meta.case_no, meta.decided_on = decision_meta(tree)
    out, ref_counts = with_refs(chunks.chunks, held)
    ctx.check_deadline()
    probe = pr.section_probe(tree, out)
    if family in PROBE_GATED and not probe.applies:
        probe = probe.model_copy(update={"applies": True, "share": 0.0})
    probe = pr.locator_check(ctx.pdf_path, out, probe)
    if probe.applies and probe.share < s.ingest.probe_min_share:
        rec.status = StageStatus.WARN
        rec.notes.append(IngestWarning.PROBE_LOW.value)
    if probe.locator_total and probe.locator_share < s.ingest.locator_min_share:
        rec.status = StageStatus.WARN
        rec.notes.append(IngestWarning.LOCATOR_LOW.value)
    rec.input = {"leaves": len(chunks.leaves()), "nodes": len(tree.nodes)}
    rec.output = {
        "probe_share": probe.share,
        "sections": probe.sections_total,
        "locator_share": probe.locator_share,
        "ref_laws": len(ref_counts),
    }
    rec.detail = MetadataDetail(meta=meta, probe=probe, ref_laws=dict(sorted(ref_counts.items()))).model_dump(
        mode="json"
    )
    return MetadataResult(meta=meta, chunks=out, probe=probe)


__all__ = ["STAGE_VERSION", "decision_meta", "extract_metadata", "stand_of", "with_refs"]
