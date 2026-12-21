"""I5 chunk: dispatch to chunk_law / chunk_generic by family, coverage audit, hard leaf max. Owner: P2-B.

Both chunkers share one engine (`build_chunks`): it walks the I4 tree, turns every leaf-level node (Abs., block,
editorial note, Rn., table, sub-clause) into one or more leaves, and gives every leaf a parent (its §, decision
part, clause or heading section). Every chunk is a slice of the one document text (decision P1):
`chunk.text == doc.text[chunk.char_start:chunk.char_end]`.

- Leaves start after their printed marker (`(1) `, `23 `, `§ 4 Abs. 1: `); markers and headings are counted as
  `labels` in the coverage audit (they live in the parent text and the trail), the TOC as `toc`.
- A structural leaf (Abs., §, clause) above `chunking.leaf_split_tokens` is split at Satz boundaries (superscript
  Satz markers, Nr. items, else sentence ends) and flagged `split`; prose (blocks outside a §/clause, TOC) is cut into
  ~`generic_words` word windows with `generic_overlap_words` overlap; tables into row groups (rows are atomic).
- A parent is its container's text when it fits `chunking.parent_cap_tokens`; else a window of neighbouring leaves
  around each leaf (still a slice). Parents and leaves share one ordinal space in document order, parent first.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from statistics import median
from typing import Literal

import numpy as np

from footnote.ingest import family as fam
from footnote.ingest.model import (
    FAMILY_CHUNKER,
    Anchors,
    Chunk,
    ChunkDetail,
    Chunker,
    ChunkKind,
    ChunkResult,
    CoverageAudit,
    DocContext,
    Family,
    IngestError,
    IngestFailure,
    IngestWarning,
    Lane,
    NodeKind,
    TreeNode,
    TreeResult,
)
from footnote.ingest.tokens import count_tokens, count_tokens_many
from footnote.runs.stage import StageTimer
from footnote.settings import Settings
from footnote.types import StageStatus

STAGE_VERSION = 3  # bump when the output for the same input changes (resume fingerprint)

INLINE = frozenset({NodeKind.SENTENCE, NodeKind.NUMBER, NodeKind.LETTER})
LEAF_NODE_KINDS = frozenset({NodeKind.PARA, NodeKind.BLOCK, NodeKind.EDITORIAL, NodeKind.RN, NodeKind.TABLE})
CONTAINERS = frozenset(
    {
        NodeKind.SECTION,
        NodeKind.PART,
        NodeKind.CLAUSE,
        NodeKind.HEADING,
        NodeKind.DIVISION,
        NodeKind.ANLAGE,
        NodeKind.PREAMBLE,
        NodeKind.TOC,
        NodeKind.DOCUMENT,
    }
)
# Sentence end inside a long Abs. without Satz markers: ". " before an uppercase start (not "Abs. 1", "§ 5").
_SENT_END = re.compile(r"(?<=[.;:!?])\s+(?=[A-ZÄÖÜ„\"(])")
_WORD = re.compile(r"\S+")
_LABEL_MAX = 300  # chars of a heading region counted as label (coverage)


@dataclass
class Leaf:
    start: int
    end: int
    kind: ChunkKind
    container: int  # tree node idx of the parent container
    anchors: Anchors
    trail: list[str]
    flags: set[str] = field(default_factory=set)


class _Index:
    """Tree lookups: children, ancestors, the trail and anchors of a node."""

    def __init__(self, tree: TreeResult, settings: Settings, mode: Literal["law", "generic"]) -> None:
        self.tree = tree
        self.nodes = tree.nodes
        self.text = tree.doc.text
        self.mode = mode
        self.settings = settings
        rules = fam.chunking_rules(settings)
        self.title_chars = int(rules.get("trail_title_chars", 60))
        labels = rules.get("labels") or {}
        self.abschnitt = str(labels.get("abschnitt", "Abschn."))
        self.children: list[list[int]] = [[] for _ in self.nodes]
        for n in self.nodes:
            if n.parent is not None:
                self.children[n.parent].append(n.idx)
        root = self.nodes[0]
        self.law = root.label or None
        self.head = self.law or (root.title or "").strip()[: self.title_chars] or None
        self.en = tree.language == "en"
        self.labels: list[tuple[int, int]] = []  # marker spans stripped from leaf starts

    def chain(self, idx: int) -> list[TreeNode]:
        """Ancestors root-first, ending with the node itself."""
        out: list[TreeNode] = []
        cur: int | None = idx
        while cur is not None:
            out.append(self.nodes[cur])
            cur = self.nodes[cur].parent
        return out[::-1]

    def container_of(self, idx: int) -> int:
        """Nearest container above the node (top clause for a sub-clause)."""
        cur = self.nodes[idx].parent
        while cur is not None:
            n = self.nodes[cur]
            if n.kind in CONTAINERS and not _is_subclause(self, n):
                return cur
            cur = n.parent
        return 0

    def trim(self, start: int, end: int) -> tuple[int, int]:
        t = self.text
        while start < end and t[start].isspace():
            start += 1
        while end > start and t[end - 1].isspace():
            end -= 1
        return start, end

    def strip_marker(self, n: TreeNode, start: int, end: int) -> int:
        """Start after the printed marker of an Abs. / Rn. / sub-clause / fallback § (`(1)`, `23`, `§ 4 Abs. 1:`)."""
        label = n.label
        if not label or n.kind not in (NodeKind.PARA, NodeKind.RN, NodeKind.CLAUSE, NodeKind.SECTION):
            return start
        if self.text.startswith(label, start):
            pos = start + len(label)
            while pos < end and self.text[pos].isspace():
                pos += 1
            if pos < end:
                self.labels.append((start, pos))
                return pos
        return start

    # -- anchors + trail ---------------------------------------------------------------------------

    def describe(self, idx: int) -> tuple[Anchors, list[str], set[str]]:
        chain = self.chain(idx)
        trail: list[str] = [self.head] if self.head else []
        flags: set[str] = set()
        sec: TreeNode | None = None
        para: TreeNode | None = None
        clause: TreeNode | None = None
        sub: TreeNode | None = None
        rn: TreeNode | None = None
        anlage: TreeNode | None = None
        for n in chain[1:]:
            k = n.kind
            if k is NodeKind.ANLAGE:
                anlage = n
                flags.add("anlage")
                trail.append(self._titled(n.label, n.title))
            elif k in (NodeKind.DIVISION, NodeKind.PART, NodeKind.HEADING):
                trail.append(self._titled(n.label, n.title if n.title and n.title not in n.label else None))
            elif k is NodeKind.SECTION:
                sec = n
                trail.append(n.label)
            elif k is NodeKind.PARA:
                para = n
                trail.append(f"({n.number})" if self.en else f"Abs. {n.number}")
            elif k is NodeKind.CLAUSE:
                if _is_subclause(self, n):
                    sub = n
                    trail.append(f"Abs. {n.number}" if clause and clause.label.startswith("§") else n.label)
                else:
                    clause = n
                    trail.append(self._titled(n.label, n.title))
            elif k is NodeKind.RN:
                rn = n
                trail.append(self._rn_label(n))
            elif k is NodeKind.EDITORIAL:
                flags.add("editorial")
            elif k is NodeKind.TABLE:
                flags.add("table")
            elif k is NodeKind.TOC:
                flags.add("toc")
        a = Anchors()
        if sec is not None:
            a.law = self.law
            a.section = sec.number
            if para is not None:
                a.para = para.number
            a.label = self._section_label(sec, para, anlage)
        elif clause is not None and clause.label.startswith("§") and clause.number:
            a.section = clause.number
            a.para = sub.number if sub is not None and sub.number else None
            a.label = f"§ {clause.number}" + (f" Abs. {a.para}" if a.para else "")
        if rn is not None and rn.number:
            a.rn = rn.number
            if a.label is None:
                a.label = self._rn_label(rn)
        if anlage is None and sec is None and self.mode == "law" and a.label is None and self.law:
            a.law = None
        return a, [x for x in trail if x], flags

    def _titled(self, label: str, title: str | None) -> str:
        s = f"{label} {title}" if title else label
        return s.strip()[: self.title_chars].rstrip()

    def _rn_label(self, n: TreeNode) -> str:
        if n.title == "Erwägungsgrund":
            return f"Erwägungsgrund {n.number}"
        if self.tree.family is Family.F4:
            return f"Rz. {n.number}"
        return f"Rn. {n.number}"

    def _section_label(self, sec: TreeNode, para: TreeNode | None, anlage: TreeNode | None) -> str:
        lab = sec.label
        if re.fullmatch(r"\d+[a-z]?\.\d+[a-z]?\.?", lab):
            lab = f"{self.abschnitt} {lab.rstrip('.')}"
        if para is not None:
            lab += f" ({para.number})" if lab.startswith(("Section", "Article")) else f" Abs. {para.number}"
        if anlage is not None:
            lab = f"{anlage.label} {lab}"
        if self.law and not lab.startswith(("Section", "Article")):
            lab += f" {self.law}"
        return lab


def _is_subclause(ix: _Index, n: TreeNode) -> bool:
    return (
        n.kind is NodeKind.CLAUSE
        and n.parent is not None
        and ix.nodes[n.parent].kind
        in (
            NodeKind.CLAUSE,
            NodeKind.BLOCK,
        )
    )


# --- leaves ----------------------------------------------------------------------------------------


def _segments(start: int, end: int, holes: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    pos = start
    for s, e in sorted(holes):
        if s > pos:
            out.append((pos, min(s, end)))
        pos = max(pos, e)
    if pos < end:
        out.append((pos, end))
    return [(s, e) for s, e in out if e > s]


def _has_leaf(ix: _Index, idx: int) -> bool:
    for c in ix.children[idx]:
        n = ix.nodes[c]
        if n.kind in INLINE:
            continue
        if n.kind in LEAF_NODE_KINDS or not ix.children[c] or _has_leaf(ix, c):
            return True
    return False


def _context(ix: _Index, idx: int) -> NodeKind | None:
    """The structural home of a node: SECTION / CLAUSE / RN when it sits inside one, else None (prose)."""
    cur: int | None = idx
    while cur is not None:
        k = ix.nodes[cur].kind
        if k in (NodeKind.SECTION, NodeKind.CLAUSE, NodeKind.RN):
            return k
        if k in (NodeKind.TOC, NodeKind.ANLAGE, NodeKind.PREAMBLE, NodeKind.DIVISION, NodeKind.PART):
            return None
        cur = ix.nodes[cur].parent
    return None


def _leaf_kind(ix: _Index, n: TreeNode, ctx: NodeKind | None) -> ChunkKind:
    if n.kind is NodeKind.TABLE:
        return ChunkKind.TABLE_ROWS
    if n.kind is NodeKind.RN or ctx is NodeKind.RN:
        return ChunkKind.MARGIN_PARA if ix.tree.family is Family.F4 else ChunkKind.RN
    if ctx is NodeKind.CLAUSE:
        return ChunkKind.CLAUSE
    if ctx is NodeKind.SECTION:
        return ChunkKind.LAW_PARA if n.kind is NodeKind.PARA else ChunkKind.LAW_SECTION
    return ChunkKind.PROSE


def _collect(ix: _Index) -> list[tuple[int, int, int]]:
    """(node idx, start, end) of every leaf region, in document order (before splitting)."""
    out: list[tuple[int, int, int]] = []

    def walk(idx: int) -> None:
        n = ix.nodes[idx]
        kids = [c for c in ix.children[idx] if ix.nodes[c].kind not in INLINE]
        if n.kind is NodeKind.TOC:
            out.append((idx, n.char_start, n.char_end))
            return
        if n.kind is NodeKind.HEADING:  # generic headings are text too: they open the prose run below them
            out.append((idx, n.char_start, min([ix.nodes[c].char_start for c in kids] + [n.char_end])))
        is_leaf = n.kind in LEAF_NODE_KINDS or (
            n.kind in (NodeKind.SECTION, NodeKind.CLAUSE, NodeKind.RN) and not _has_leaf(ix, idx)
        )
        if is_leaf:
            holes = [(ix.nodes[c].char_start, ix.nodes[c].char_end) for c in kids]
            for s, e in _segments(n.char_start, n.char_end, holes):
                out.append((idx, s, e))
        for c in kids:
            walk(c)

    walk(0)
    out.sort(key=lambda x: (x[1], x[2]))
    return out


def _cut_points(ix: _Index, idx: int, start: int, end: int) -> tuple[list[int], dict[int, str]]:
    """Satz boundaries inside [start, end): superscript Satz nodes + Nr./Buchst. starts, else sentence ends."""
    sat: dict[int, str] = {}
    cuts: set[int] = set()

    def inline(i: int) -> None:
        for c in ix.children[i]:
            n = ix.nodes[c]
            if n.kind in INLINE and start <= n.char_start < end:
                if n.char_start > start:
                    cuts.add(n.char_start)
                if n.kind is NodeKind.SENTENCE and n.number:
                    sat[n.char_start] = n.number
            if n.kind in INLINE:
                inline(c)

    inline(idx)
    if not sat:
        for m in _SENT_END.finditer(ix.text, start, end):
            if start < m.end() < end:
                cuts.add(m.end())
    return sorted(cuts), sat


def _split(
    ix: _Index, idx: int, start: int, end: int, tokens: int, limit: int
) -> list[tuple[int, int, str | None]]:
    """Greedy packs of Satz pieces, each <= limit tokens when the pieces allow it: (start, end, first Satz)."""
    cuts, sat = _cut_points(ix, idx, start, end)
    if not cuts:
        return [(start, end, None)]
    bounds = [start, *cuts, end]
    pieces = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    counts = count_tokens_many([ix.text[s:e] for s, e in pieces], ix.settings)
    parts: list[tuple[int, int]] = []
    cur_s, cur_e, cur_t = pieces[0][0], pieces[0][1], counts[0]
    for (s, e), t in zip(pieces[1:], counts[1:], strict=True):
        if cur_t + t > limit:
            parts.append((cur_s, cur_e))
            cur_s, cur_e, cur_t = s, e, t
        else:
            cur_e, cur_t = e, cur_t + t
    parts.append((cur_s, cur_e))
    sat_starts = sorted(sat)
    out: list[tuple[int, int, str | None]] = []
    for s, e in parts:
        s2, e2 = ix.trim(s, e)
        if e2 <= s2:
            continue
        first = None
        for p in sat_starts:
            if p <= s2 + 1:
                first = sat[p]
        out.append((s2, e2, first))
    return out or [(start, end, None)]


def _windows(ix: _Index, start: int, end: int) -> list[tuple[int, int]]:
    """~generic_words word windows with generic_overlap_words overlap."""
    words = [(m.start(), m.end()) for m in _WORD.finditer(ix.text, start, end)]
    if not words:
        return []
    size = ix.settings.chunking.generic_words
    step = max(1, size - ix.settings.chunking.generic_overlap_words)
    if len(words) <= size:
        return [(words[0][0], words[-1][1])]
    out: list[tuple[int, int]] = []
    i = 0
    while True:
        j = min(i + size, len(words))
        out.append((words[i][0], words[j - 1][1]))
        if j == len(words):
            break
        i += step
    return out


def _row_groups(ix: _Index, start: int, end: int) -> list[tuple[int, int]]:
    """Table rows (lines) packed into groups of ~generic_words words; a row is never cut."""
    rows: list[tuple[int, int]] = []
    pos = start
    for line in ix.text[start:end].split("\n"):
        s, e = ix.trim(pos, pos + len(line))
        if e > s:
            rows.append((s, e))
        pos += len(line) + 1
    size = ix.settings.chunking.generic_words
    out: list[tuple[int, int]] = []
    cur: tuple[int, int] | None = None
    words = 0
    for s, e in rows:
        w = len(ix.text[s:e].split())
        if cur is not None and words + w > size:
            out.append(cur)
            cur, words = None, 0
        cur = (cur[0], e) if cur else (s, e)
        words += w
    if cur:
        out.append(cur)
    return out


def _halve(ix: _Index, s: int, e: int, limit: int) -> list[tuple[int, int]]:
    """Last resort for prose/table pieces above the hard max: cut at word boundaries until each fits."""
    if count_tokens(ix.text[s:e], ix.settings) <= limit:
        return [(s, e)]
    words = [(m.start(), m.end()) for m in _WORD.finditer(ix.text, s, e)]
    if len(words) < 2:
        return [(s, e)]
    mid = len(words) // 2
    return _halve(ix, words[0][0], words[mid - 1][1], limit) + _halve(ix, words[mid][0], words[-1][1], limit)


_PROSE_RUN = frozenset({NodeKind.BLOCK, NodeKind.HEADING})


def _container(ix: _Index, idx: int) -> int:
    n = ix.nodes[idx]
    return ix.container_of(idx) if n.kind not in CONTAINERS or _is_subclause(ix, n) else idx


def _structural(ix: _Index, idx: int, s: int, e: int, t: int, ctx: NodeKind | None) -> list[Leaf]:
    """An Abs. / § / clause / Rn. leaf, split at Satz boundaries above leaf_split_tokens."""
    st = ix.settings.chunking
    n = ix.nodes[idx]
    kind = _leaf_kind(ix, n, ctx)
    anchors, trail, flags = ix.describe(idx)
    container = _container(ix, idx)
    parts = _split(ix, idx, s, e, t, st.leaf_split_tokens) if t > st.leaf_split_tokens else [(s, e, None)]
    if t > st.leaf_hard_max_tokens:  # one Satz above the hard max: cut it at word boundaries
        parts = [
            (hs, he, first if hs == ps else None)
            for ps, pe, first in parts
            for hs, he in _halve(ix, ps, pe, st.leaf_hard_max_tokens)
        ]
    out: list[Leaf] = []
    for ps, pe, first in parts:
        a = anchors.model_copy()
        f = set(flags)
        if len(parts) > 1:
            f.add("split")
            if first:
                a.sentence = first
                a.label = (a.label or "").replace(f" {ix.law}", "") + f" Satz {first}"
                if ix.law and a.section:
                    a.label += f" {ix.law}"
        out.append(Leaf(ps, pe, kind, container, a, list(trail), f))
    return out


def _prose(ix: _Index, run: list[tuple[int, int, int]], ctx: NodeKind | None) -> list[Leaf]:
    """Word windows over a run of prose regions (or the row groups of one table); each window takes the node,
    trail and container of the region it starts in."""
    st = ix.settings.chunking
    first = ix.nodes[run[0][0]]
    rs, re_ = run[0][1], run[-1][2]
    is_table = first.kind is NodeKind.TABLE
    spans = _row_groups(ix, rs, re_) if is_table else _windows(ix, rs, re_)
    starts = [r[1] for r in run]
    out: list[Leaf] = []
    for ws, we in spans:
        idx = run[max(0, bisect_right(starts, ws) - 1)][0]
        n = ix.nodes[idx]
        anchors, trail, flags = ix.describe(idx)
        if is_table:
            flags.add("table")
        kind = _leaf_kind(ix, n, ctx)
        container = _container(ix, idx)
        pieces = _halve(ix, ws, we, st.leaf_hard_max_tokens)
        for ps, pe in pieces:
            f = set(flags) | ({"split"} if len(pieces) > 1 else set())
            tr = list(trail)
            if is_table and ps > rs:
                nl = ix.text.find("\n", rs, re_)
                head = ix.text[rs : nl if nl >= 0 else re_].strip()
                if head:
                    tr.append(head[: ix.title_chars].rstrip())
            out.append(Leaf(ps, pe, kind, container, anchors.model_copy(), tr, f))
    return out


def _leaves(ix: _Index) -> list[Leaf]:
    out: list[Leaf] = []
    regions = _collect(ix)
    pending: list[tuple[int, int, int, bool]] = []  # node, start, end, structural
    for idx, s, e in regions:
        n = ix.nodes[idx]
        s, e = ix.trim(s, e)
        if e <= s:
            continue
        ctx = _context(ix, idx)
        structural = ctx in (NodeKind.SECTION, NodeKind.CLAUSE, NodeKind.RN) and n.kind is not NodeKind.TABLE
        if structural and s == ix.trim(n.char_start, n.char_end)[0]:
            s = ix.strip_marker(n, s, e)
        pending.append((idx, s, e, structural))
    tokens = count_tokens_many([ix.text[s:e] for _, s, e, _ in pending], ix.settings)
    i = 0
    while i < len(pending):
        idx, s, e, structural = pending[i]
        t = tokens[i]
        n = ix.nodes[idx]
        ctx = _context(ix, idx)
        if structural or (n.kind is NodeKind.EDITORIAL and ctx is not None):
            out.extend(_structural(ix, idx, s, e, t, ctx))
            i += 1
            continue
        if n.kind not in _PROSE_RUN:
            out.extend(_prose(ix, [(idx, s, e)], ctx))
            i += 1
            continue
        run = [(idx, s, e)]  # headings + blocks back to back (only whitespace between) are windowed together
        i += 1
        while i < len(pending):
            idx2, s2, e2, st2 = pending[i]
            if st2 or ix.nodes[idx2].kind not in _PROSE_RUN or ix.text[run[-1][2] : s2].strip():
                break
            run.append((idx2, s2, e2))
            i += 1
        out.extend(_prose(ix, run, ctx))
    out.sort(key=lambda lf: (lf.start, lf.end))
    return out


# --- parents ---------------------------------------------------------------------------------------


def _prefix_within(ix: _Index, s: int, e: int, cap: int) -> int:
    """Largest word-boundary end in (s, e] whose slice fits `cap` tokens."""
    words = [m.end() for m in _WORD.finditer(ix.text, s, e)]
    lo, hi = 0, len(words) - 1
    best = words[0] if words else e
    while lo <= hi:
        mid = (lo + hi) // 2
        if count_tokens(ix.text[s : words[mid]], ix.settings) <= cap:
            best, lo = words[mid], mid + 1
        else:
            hi = mid - 1
    return best


def _parents(ix: _Index, leaves: list[Leaf], leaf_tokens: list[int]) -> list[tuple[int, int, int]]:
    """Parent span per leaf: (container idx, start, end)."""
    cap = ix.settings.chunking.parent_cap_tokens
    by_container: dict[int, list[int]] = {}
    for i, lf in enumerate(leaves):
        by_container.setdefault(lf.container, []).append(i)
    out: list[tuple[int, int, int]] = [(0, 0, 0)] * len(leaves)
    for cidx, members in by_container.items():
        c = ix.nodes[cidx]
        if cidx == 0 or c.kind is NodeKind.TOC:
            cs, ce = leaves[members[0]].start, leaves[members[-1]].end
        else:
            cs, ce = ix.trim(c.char_start, max(c.char_end, leaves[members[-1]].end))
        approx = sum(leaf_tokens[i] for i in members)
        if approx <= cap and count_tokens(ix.text[cs:ce], ix.settings) <= cap:
            for i in members:
                out[i] = (cidx, cs, ce)
            continue
        toks = [leaf_tokens[i] for i in members]
        for pos, i in enumerate(members):
            lo = hi = pos
            total = toks[pos]
            grow = True
            while grow:
                grow = False
                if hi + 1 < len(members) and total + toks[hi + 1] <= cap:
                    hi += 1
                    total += toks[hi]
                    grow = True
                if lo > 0 and total + toks[lo - 1] <= cap:
                    lo -= 1
                    total += toks[lo]
                    grow = True
            s = cs if lo == 0 and cidx != 0 else leaves[members[lo]].start
            e = leaves[members[hi]].end
            while count_tokens(ix.text[s:e], ix.settings) > cap:
                if s < leaves[members[lo]].start:
                    s = leaves[members[lo]].start
                elif hi > pos:
                    hi -= 1
                    e = leaves[members[hi]].end
                elif lo < pos:
                    lo += 1
                    s = leaves[members[lo]].start
                else:
                    e = _prefix_within(ix, s, e, cap)
                    break
            out[i] = (cidx, s, max(e, s + 1))
    return out


def _parent_meta(ix: _Index, cidx: int, leaf: Leaf) -> tuple[ChunkKind, Anchors, list[str]]:
    c = ix.nodes[cidx]
    kind = {
        NodeKind.SECTION: ChunkKind.LAW_SECTION,
        NodeKind.PART: ChunkKind.DECISION_PART,
    }.get(c.kind, ChunkKind.SECTION_PARENT)
    a = Anchors()
    if c.kind is NodeKind.SECTION:
        a = Anchors(law=leaf.anchors.law, section=leaf.anchors.section)
        a.label = (
            re.sub(r" (?:Abs\. \S+|\(\S+\))(?: Satz \S+)?", "", leaf.anchors.label or "", count=1) or None
        )
    elif c.kind is NodeKind.CLAUSE and leaf.anchors.section:
        a = Anchors(section=leaf.anchors.section, label=f"§ {leaf.anchors.section}")
    _, trail, _ = ix.describe(cidx)
    if c.kind is NodeKind.DOCUMENT:
        trail = [ix.head] if ix.head else []
    return kind, a, trail


# --- assembly --------------------------------------------------------------------------------------


def build_chunks(tree: TreeResult, settings: Settings, mode: Literal["law", "generic"]) -> list[Chunk]:
    """Leaves + parents of one tree, ordinals assigned (shared engine of chunk_law / chunk_generic)."""
    ix = _Index(tree, settings, mode)
    leaves = _leaves(ix)
    if not leaves:
        return []
    leaf_tokens = count_tokens_many([ix.text[lf.start : lf.end] for lf in leaves], settings)
    spans = _parents(ix, leaves, leaf_tokens)
    pm = tree.doc.page_map
    ocr_pages = {sp.page for sp in pm.spans if sp.lane is Lane.OCR}

    def pages(s: int, e: int) -> tuple[int, int]:
        return pm.pages_for(s, e)

    parent_keys: dict[tuple[int, int], int] = {}
    parent_rows: list[tuple[int, int, int, Leaf]] = []
    for lf, (cidx, s, e) in zip(leaves, spans, strict=True):
        if (s, e) not in parent_keys:
            parent_keys[(s, e)] = len(parent_rows)
            parent_rows.append((cidx, s, e, lf))
    parent_tokens = count_tokens_many([ix.text[s:e] for _, s, e, _ in parent_rows], settings)
    items: list[tuple[tuple[int, int, int], Chunk, int | None]] = []
    for pi, ((cidx, s, e, lf), t) in enumerate(zip(parent_rows, parent_tokens, strict=True)):
        kind, a, trail = _parent_meta(ix, cidx, lf)
        ps, pe = pages(s, e)
        flags = {f for f in lf.flags if f in ("anlage", "toc")}
        if ocr_pages.intersection(range(ps, pe + 1)):
            flags.add("ocr")
        ch = Chunk(
            ordinal=0,
            level="parent",
            kind=kind,
            text=ix.text[s:e],
            trail=trail,
            char_start=s,
            char_end=e,
            page_start=ps,
            page_end=pe,
            printed_page=pm.printed(ps),
            tokens=t,
            anchors=a,
            flags=sorted(flags),
        )
        items.append(((s, 0, -e), ch, -1 - pi))
    for lf, t, (_, s, e) in zip(leaves, leaf_tokens, spans, strict=True):
        ps, pe = pages(lf.start, lf.end)
        flags = set(lf.flags)
        if ocr_pages.intersection(range(ps, pe + 1)):
            flags.add("ocr")
        ch = Chunk(
            ordinal=0,
            level="leaf",
            kind=lf.kind,
            text=ix.text[lf.start : lf.end],
            trail=lf.trail,
            char_start=lf.start,
            char_end=lf.end,
            page_start=ps,
            page_end=pe,
            printed_page=pm.printed(ps),
            tokens=t,
            anchors=lf.anchors,
            flags=sorted(flags),
        )
        items.append(((lf.start, 1, -lf.end), ch, parent_keys[(s, e)]))
    order = sorted(range(len(items)), key=lambda i: items[i][0])
    parent_ord: dict[int, int] = {}
    out: list[Chunk] = []
    for new, i in enumerate(order):
        _, ch, ref = items[i]
        ch.ordinal = new
        if ref is not None and ref < 0:
            parent_ord[-1 - ref] = new
        out.append(ch)
    for new, i in enumerate(order):
        _, ch, ref = items[i]
        if ref is not None and ref >= 0:
            ch.parent_ordinal = parent_ord[ref]
    return out


# --- coverage --------------------------------------------------------------------------------------


def coverage(tree: TreeResult, chunks: list[Chunk]) -> CoverageAudit:
    """Non-whitespace chars of the document inside at least one leaf; TOC and uncovered labels excluded."""
    text = tree.doc.text
    n = len(text)
    nonws = np.zeros(n, dtype=bool)
    for m in _WORD.finditer(text):
        nonws[m.start() : m.end()] = True
    covered = np.zeros(n, dtype=bool)
    for c in chunks:
        if c.level == "leaf":
            covered[c.char_start : c.char_end] = True
    toc = np.zeros(n, dtype=bool)
    labels = np.zeros(n, dtype=bool)
    first_child: dict[int, int] = {}
    for node in tree.nodes:
        if node.parent is not None and node.kind not in INLINE:
            first_child.setdefault(node.parent, node.char_start)
    for node in tree.nodes:
        if node.kind is NodeKind.TOC:
            toc[node.char_start : node.char_end] = True
        elif node.kind not in LEAF_NODE_KINDS and node.kind not in INLINE and node.idx != 0:
            # heading lines: from the node start to its first child, at most _LABEL_MAX chars (more is body text
            # the tree failed to place, and counts as a gap)
            head_end = min(
                first_child.get(node.idx, node.char_end), node.char_end, node.char_start + _LABEL_MAX
            )
            labels[node.char_start : head_end] = True
        if (
            node.kind in (NodeKind.PARA, NodeKind.RN, NodeKind.CLAUSE)
            and node.label
            and text.startswith(node.label, node.char_start)  # markers stripped from leaf starts
        ):
            labels[node.char_start : node.char_start + len(node.label)] = True
    ex_toc_all = nonws & toc
    ex_labels = nonws & labels & ~covered & ~toc
    body = nonws & ~toc & ~ex_labels
    cov = body & covered
    body_n = int(body.sum())
    cov_n = int(cov.sum())
    gap = body & ~covered
    gaps: list[tuple[int, int]] = []
    if gap.any():
        idx = np.flatnonzero(gap)
        start = prev = int(idx[0])
        for q in idx[1:]:
            p = int(q)
            if p - prev > 1 and text[prev + 1 : p].strip():  # covered text in between: a new gap
                gaps.append((start, prev + 1))
                if len(gaps) >= 20:
                    break
                start = p
            prev = p
        else:
            gaps.append((start, prev + 1))
    return CoverageAudit(
        body_chars=body_n,
        covered_chars=cov_n,
        gap_share=round(1 - cov_n / body_n, 6) if body_n else 0.0,
        excluded={"labels": int(ex_labels.sum()), "toc": int(ex_toc_all.sum())},
        gaps=gaps[:20],
    )


# --- the stage -------------------------------------------------------------------------------------


def chunker_for(tree: TreeResult) -> Chunker:
    return FAMILY_CHUNKER[tree.family or Family.F11]


def chunk(ctx: DocContext, rec: StageTimer, tree: TreeResult) -> ChunkResult:
    """Invariant: chunk.text == tree.doc.text[char_start:char_end]. Gap > ingest.coverage_gap_warn -> warn
    coverage_gap; a leaf > chunking.leaf_hard_max_tokens -> IngestFailure(leaf_over_max)."""
    from footnote.ingest.chunk_generic import chunk_generic
    from footnote.ingest.chunk_law import chunk_law

    settings = ctx.settings
    chunker = chunker_for(tree)
    chunks = chunk_law(tree, settings) if chunker is Chunker.LAW else chunk_generic(tree, settings)
    ctx.check_deadline()
    leaves = [c for c in chunks if c.level == "leaf"]
    if any(c.tokens > settings.chunking.leaf_hard_max_tokens for c in leaves):
        raise IngestFailure(IngestError.LEAF_OVER_MAX)
    audit = coverage(tree, chunks)
    if audit.gap_share > settings.ingest.coverage_gap_warn:
        rec.status = StageStatus.WARN
        rec.notes.append(IngestWarning.COVERAGE_GAP.value)
    toks = sorted(c.tokens for c in leaves)
    parents = [c for c in chunks if c.level == "parent"]
    stats = {
        "median": int(median(toks)) if toks else 0,
        "p95": toks[min(len(toks) - 1, int(len(toks) * 0.95))] if toks else 0,
        "max": toks[-1] if toks else 0,
    }
    rec.input = {"nodes": len(tree.nodes)}
    rec.output = {
        "leaves": len(leaves),
        "parents": len(parents),
        "gap_share": audit.gap_share,
        "kinds": dict(sorted(Counter(c.kind.value for c in leaves).items())),
    }
    picks = [leaves[i] for i in sorted({0, len(leaves) // 2, len(leaves) - 1})] if leaves else []
    rec.detail = ChunkDetail(
        chunker=chunker.value,
        leaves=len(leaves),
        parents=len(parents),
        tokens=stats,
        parent_tokens_max=max((c.tokens for c in parents), default=0),
        coverage=audit,
        samples=[
            {
                "ordinal": c.ordinal,
                "anchors": c.anchors.model_dump(mode="json"),
                "pages": [c.page_start, c.page_end],
                "preview": c.text[:120],
            }
            for c in picks
        ],
    ).model_dump(mode="json")
    return ChunkResult(chunker=chunker, chunks=chunks, coverage=audit)


__all__ = ["STAGE_VERSION", "build_chunks", "chunk", "chunker_for", "coverage"]
