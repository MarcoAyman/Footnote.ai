"""I6 section probe + locator check (plan 10.1, decision I6). Owner: P2-B.

- Section probe: every distinct (namespace, section) of a statute-like tree (§ n, Art. n, `Section n`, UStAE
  Abschnitt) is looked up by anchor among the leaves; it is found when a leaf carries that anchor and starts on a
  page the tree gives the section (its heading page through its last page, so a § whose heading closes page 177 and
  whose Abs. 1 opens page 178 still counts).
- Locator check: `pdftotext -enc UTF-8` reads the PDF (one call, pages split at form feeds, the same text as
  `-f p -l p` per page); a leaf passes when its first 60 non-space chars (whitespace-, hyphen- and
  bracket-insensitive, superscripts stripped, NFKC) occur on its page_start or page_end; the keys are the
  leaf's opening lines (those of its first five lines with 12+ chars; one must be on the page), since table cells,
  form fields and letterheads may follow another reading order in pdftotext than in the text lane. OCR leaves have no text layer
  to compare against and are not counted.
"""

from __future__ import annotations

import subprocess
import unicodedata
from bisect import bisect_right
from pathlib import Path

from footnote.ingest.model import Chunk, NodeKind, ProbeResult, TreeResult

_KEY_CHARS = 60
_MIN_KEY = 12  # non-space chars an opening line needs to be compared (each compared up to _KEY_CHARS)
_PDFTOTEXT_TIMEOUT_S = 300
_DROP = str.maketrans("", "", "-‐‑‒–—\u00ad[]_¬|•●▪◦·")
_SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_SUP_DROP = str.maketrans("", "", _SUPERSCRIPTS)
_DIGIT_DROP = str.maketrans("", "", "0123456789")


def _namespaces(tree: TreeResult) -> tuple[list[int], list[tuple[int, str]]]:
    spans = sorted((n.char_start, n.char_end, n.namespace) for n in tree.nodes if n.kind is NodeKind.ANLAGE)
    return [s for s, _, _ in spans], [(e, ns) for _, e, ns in spans]


def namespace_of(starts: list[int], ends: list[tuple[int, str]], offset: int) -> str:
    i = bisect_right(starts, offset) - 1
    if i >= 0 and offset < ends[i][0]:
        return ends[i][1]
    return "main"


def section_probe(tree: TreeResult, chunks: list[Chunk]) -> ProbeResult:
    """Share of the tree's distinct (namespace, section) found as a leaf anchor on the section's pages."""
    sections: dict[tuple[str, str], tuple[int, int]] = {}
    for n in tree.nodes:
        if n.kind is NodeKind.SECTION and n.number:
            key = (n.namespace, n.number)
            if key not in sections:
                sections[key] = (n.page_start, n.page_end)
    if not sections:
        return ProbeResult(applies=False)
    starts, ends = _namespaces(tree)
    pages: dict[tuple[str, str], list[int]] = {}
    for c in chunks:
        if c.level == "leaf" and c.anchors.section:
            key = (namespace_of(starts, ends, c.char_start), c.anchors.section)
            pages.setdefault(key, []).append(c.page_start)
    misses: list[str] = []
    found = 0
    for key, (ps, pe) in sections.items():
        if any(ps <= p <= pe for p in pages.get(key, [])):
            found += 1
        else:
            misses.append(f"{key[0]}:{key[1]}")
    total = len(sections)
    return ProbeResult(
        applies=True,
        sections_total=total,
        sections_found=found,
        share=round(found / total, 6),
        misses=misses[:20],
    )


def _norm(text: str, digits: bool) -> str:
    t = unicodedata.normalize("NFKC", text.translate(_SUP_DROP))
    t = "".join(t.split()).translate(_DROP)
    return t.translate(_DIGIT_DROP) if digits else t


def _openings(head: str) -> list[str]:
    """The leaf's opening lines: those of its first five lines with at least _MIN_KEY non-space chars (else the
    longest of them). pdftotext may put table cells, form fields or a letterhead in another reading order than the
    text lane, so a leaf is located when one of its opening lines is on the page; a wrong page has none of them."""
    lines = [ln for ln in head.split("\n")[:5] if ln.strip()]
    keep = [ln for ln in lines if len("".join(ln.split())) >= _MIN_KEY]
    return keep or [max(lines, key=lambda ln: len("".join(ln.split())), default="")]


def pdf_pages_text(pdf_path: Path) -> list[str] | None:
    """Page texts from pdftotext (no shell, timeout); None when the tool fails."""
    try:
        out = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(pdf_path), "-"],
            capture_output=True,
            timeout=_PDFTOTEXT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", errors="replace").split("\f")


def locator_check(pdf_path: Path, chunks: list[Chunk], probe: ProbeResult) -> ProbeResult:
    """Fill the locator fields of `probe`: leaves whose opening text pdftotext finds on their reported page."""
    leaves = [c for c in chunks if c.level == "leaf" and "ocr" not in c.flags]
    pages = pdf_pages_text(pdf_path) if leaves else []
    if pages is None:
        return probe.model_copy(update={"locator_total": len(leaves), "locator_ok": 0, "locator_share": 0.0})
    cache: dict[tuple[int, bool], str] = {}

    def page(p: int, digits: bool) -> str:
        if (p, digits) not in cache:
            cache[(p, digits)] = _norm(pages[p - 1], digits) if 0 < p <= len(pages) else ""
        return cache[(p, digits)]

    ok = 0
    misses: list[int] = []
    for c in leaves:
        lines = _openings(c.text.split("\f", 1)[0])
        digits = any(ch in _SUPERSCRIPTS for ch in "".join(lines))
        keys = [k for k in (_norm(ln, digits)[:_KEY_CHARS] for ln in lines) if k]
        if not keys or any(k in page(c.page_start, digits) or k in page(c.page_end, digits) for k in keys):
            ok += 1  # (no comparable text before the page break also passes)
        else:
            misses.append(c.ordinal)
    total = len(leaves)
    return probe.model_copy(
        update={
            "locator_total": total,
            "locator_ok": ok,
            "locator_share": round(ok / total, 6) if total else 1.0,
            "locator_misses": misses[:20],
        }
    )


__all__ = ["locator_check", "namespace_of", "pdf_pages_text", "section_probe"]
