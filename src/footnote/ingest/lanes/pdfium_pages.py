"""Glyphs, rows and segments of one PDF page from pypdfium2 (shared by triage and the text lane). Owner: P2-A.

Coordinates are PDF points with the origin at the top-left of the rotation-normalised page (decision P2), rounded to
two decimals so artefacts stay byte-stable. A row is one baseline (superscripts and subscripts join the row they sit
on); a row splits into segments at gaps wider than `SEGMENT_GAP_EM` font sizes (margin numbers, table cells).
"""

from __future__ import annotations

import ctypes
import unicodedata
from dataclasses import dataclass, field

import pypdfium2 as pdfium
import pypdfium2.raw as R

SEGMENT_GAP_EM = 2.0  # gap (in font sizes) that splits a row into segments
MARGIN_GAP_EM = 0.9  # a bare number (margin Rn./Rz.) followed by this gap is its own segment
SPACE_GAP_EM = 0.15  # gap (in font sizes) between runs that gets a space
SUPER_MAX_SIZE = 0.85  # a glyph this much smaller than its row and raised is a superscript
SUPER_MIN_RAISE = 0.18  # raised by at least this share of the row size
DUP_EM = 0.12  # the same char within this share of the font size is a duplicate draw (fake bold)
ROW_BASE_TOL = 0.35  # baselines within this share of the font size belong to one row
SUPERSCRIPT_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_BOLD_WORDS = ("bold", "black", "heavy", "semibold", "demibold", "demi")
_FORCE_BOLD = 1 << 18


@dataclass(slots=True)
class Glyph:
    ch: str
    x0: float
    y0: float
    x1: float
    y1: float
    base: float  # baseline y (top-left origin)
    size: float
    font: int  # index into PageGlyphs.fonts
    space: bool = False


@dataclass(slots=True)
class Segment:
    """Glyphs of one row between wide gaps, left to right, with the chars that become the element text."""

    glyphs: list[Glyph]
    text: str = ""
    spans: list[tuple[int, int, int]] = field(default_factory=list)  # (start, end, glyph index) per non-space

    @property
    def x0(self) -> float:
        return min(g.x0 for g in self.glyphs if not g.space)

    @property
    def x1(self) -> float:
        return max(g.x1 for g in self.glyphs if not g.space)


@dataclass(slots=True)
class Row:
    base: float
    size: float
    segments: list[Segment]

    @property
    def top(self) -> float:
        return min(g.y0 for s in self.segments for g in s.glyphs if not g.space)


@dataclass(slots=True)
class PageGlyphs:
    page: int
    width: float
    height: float
    rotation: int
    glyphs: list[Glyph]
    fonts: list[tuple[str, bool]]  # (name, bold)
    unmapped: int = 0  # chars pdfium could not map to Unicode
    raw_chars: int = 0


def _font_info(font: ctypes.c_void_p) -> tuple[str, bool]:
    buf = ctypes.create_string_buffer(256)
    n = R.FPDFFont_GetBaseFontName(font, buf, 256)
    name = buf.raw[: max(0, n - 1)].decode("utf-8", "replace") if n else ""
    name = name.split("+", 1)[-1] if "+" in name[:8] else name
    weight = R.FPDFFont_GetWeight(font)
    flags = R.FPDFFont_GetFlags(font)
    low = name.lower()
    bold = weight >= 600 or bool(flags & _FORCE_BOLD) or any(w in low for w in _BOLD_WORDS)
    return name, bold


def page_box(page: pdfium.PdfPage) -> tuple[float, float, float, float]:
    """Crop box (left, bottom, right, top) in user space. A page with neither CropBox nor MediaBox makes
    pypdfium2 report US Letter (612x792) while pdfium renders it at its real size, so then use the rendered size."""
    box = page.get_cropbox(fallback_ok=False) or page.get_mediabox(fallback_ok=False)
    if box is not None:
        return box
    w, h = page.get_size()
    if int(page.get_rotation()) % 360 in (90, 270):
        w, h = h, w
    return 0.0, 0.0, w, h


def _transform(rotation: int, width0: float, height0: float):
    """User space (bottom-left origin, crop box at 0,0) -> rotation-normalised top-left origin."""
    if rotation == 90:
        return lambda x, y: (y, x)
    if rotation == 180:
        return lambda x, y: (width0 - x, y)
    if rotation == 270:
        return lambda x, y: (height0 - y, width0 - x)
    return lambda x, y: (x, height0 - y)


def page_glyphs(pdf: pdfium.PdfDocument, page_no: int) -> PageGlyphs:
    """Every glyph of a page (1-based `page_no`), deduplicated (fake bold draws each glyph twice)."""
    page = pdf[page_no - 1]
    try:
        rotation = int(page.get_rotation()) % 360
        left, bottom, right, top = page_box(page)
        width0, height0 = right - left, top - bottom
        width, height = (height0, width0) if rotation in (90, 270) else (width0, height0)
        tf = _transform(rotation, width0, height0)
        tp = page.get_textpage()
        try:
            raw = tp.raw
            n = R.FPDFText_CountChars(raw)
            rect = R.FS_RECTF()
            ox, oy = ctypes.c_double(), ctypes.c_double()
            mat = R.FS_MATRIX()
            fonts: list[tuple[str, bool]] = []
            font_idx: dict[int, int] = {}
            glyphs: list[Glyph] = []
            seen: dict[tuple[str, int, int], list[tuple[float, float]]] = {}
            unmapped = 0
            for i in range(n):
                u = R.FPDFText_GetUnicode(raw, i)
                if u in (0x0D, 0x0A) or u == 0:
                    continue
                if R.FPDFText_HasUnicodeMapError(raw, i):
                    unmapped += 1
                ch = chr(u) if u < 0x110000 else "�"
                if u == 0x02:  # pdfium's marker for a hyphen at a line end
                    ch = "-"
                elif u == 0x09:
                    ch = " "
                R.FPDFText_GetLooseCharBox(raw, i, ctypes.byref(rect))
                R.FPDFText_GetCharOrigin(raw, i, ctypes.byref(ox), ctypes.byref(oy))
                R.FPDFText_GetMatrix(raw, i, ctypes.byref(mat))
                scale = abs(mat.a * mat.d - mat.b * mat.c) ** 0.5 or 1.0
                size = (R.FPDFText_GetFontSize(raw, i) or 1.0) * scale
                obj = R.FPDFText_GetTextObject(raw, i)
                key = 0
                if obj:
                    font = R.FPDFTextObj_GetFont(obj)
                    key = ctypes.cast(font, ctypes.c_void_p).value or 0
                    if key not in font_idx:
                        font_idx[key] = len(fonts)
                        fonts.append(_font_info(font))
                elif key not in font_idx:
                    font_idx[key] = len(fonts)
                    fonts.append(("", False))
                ax, ay = tf(rect.left - left, rect.top - bottom)
                bx, by = tf(rect.right - left, rect.bottom - bottom)
                base = tf(ox.value - left, oy.value - bottom)[1]
                x0, x1 = (ax, bx) if ax <= bx else (bx, ax)
                y0, y1 = (ay, by) if ay <= by else (by, ay)
                space = ch.isspace() or unicodedata.category(ch) == "Zs"
                if not space and _duplicate(seen, ch, x0, base, float(size)):
                    continue
                glyphs.append(
                    Glyph(
                        ch=" " if space else ch,
                        x0=round(x0, 2),
                        y0=round(y0, 2),
                        x1=round(x1, 2),
                        y1=round(y1, 2),
                        base=round(base, 2),
                        size=round(float(size), 2),
                        font=font_idx[key],
                        space=space,
                    )
                )
        finally:
            tp.close()
    finally:
        page.close()
    return PageGlyphs(
        page=page_no,
        width=round(width, 2),
        height=round(height, 2),
        rotation=rotation,
        glyphs=glyphs,
        fonts=fonts,
        unmapped=unmapped,
        raw_chars=n,
    )


def _duplicate(seen: dict, ch: str, x0: float, base: float, size: float) -> bool:
    """True if the same char was already placed within DUP_EM font sizes (fake bold); else remember it."""
    cell = max(DUP_EM * size, 0.1)
    kx, ky = int(x0 // cell), int(base // cell)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for px, pb in seen.get((ch, kx + dx, ky + dy), ()):
                if abs(px - x0) < cell and abs(pb - base) < cell:
                    return True
    seen.setdefault((ch, kx, ky), []).append((x0, base))
    return False


def _runs(glyphs: list[Glyph]) -> list[list[Glyph]]:
    """Stream-order runs: consecutive glyphs on one baseline going left to right."""
    runs: list[list[Glyph]] = []
    cur: list[Glyph] = []
    for g in glyphs:
        if cur:
            last = cur[-1]
            size = max(last.size, g.size, 1.0)
            same_base = abs(g.base - last.base) <= ROW_BASE_TOL * size
            forward = g.x0 >= last.x0 - 0.5 * size
            if not (same_base and forward):
                runs.append(cur)
                cur = []
        cur.append(g)
    if cur:
        runs.append(cur)
    return [r for r in runs if any(not g.space for g in r)]


def _dominant(values: list[float]) -> float:
    counts: dict[float, int] = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return max(sorted(counts), key=lambda v: counts[v])


def rows(pg: PageGlyphs) -> list[Row]:
    """Rows top to bottom; superscripts/subscripts join the row they overlap; each row cut into segments."""
    runs = _runs(pg.glyphs)
    info = []
    for r in runs:
        ink = [g for g in r if not g.space]
        info.append((_dominant([g.base for g in ink]), _dominant([g.size for g in ink]), r))
    # Main runs first (largest size), then attach small raised/lowered runs to the row they overlap.
    order = sorted(range(len(info)), key=lambda i: (-info[i][1], info[i][0], i))
    groups: list[dict] = []
    for i in order:
        base, size, run = info[i]
        ink = [g for g in run if not g.space]
        top, bot = min(g.y0 for g in ink), max(g.y1 for g in ink)
        target = None
        for grp in groups:
            if abs(grp["base"] - base) <= ROW_BASE_TOL * max(size, grp["size"]):
                target = grp
                break
        if target is None and size <= SUPER_MAX_SIZE * max((g["size"] for g in groups), default=0):
            x0, x1 = min(g.x0 for g in ink), max(g.x1 for g in ink)
            cands = [
                grp
                for grp in groups
                if size <= SUPER_MAX_SIZE * grp["size"]
                and top < grp["bot"]
                and bot > grp["top"]
                and any(x0 <= gx1 + grp["size"] and x1 >= gx0 - grp["size"] for gx0, gx1 in grp["spans"])
            ]
            # A raised glyph belongs to the nearest row whose baseline is below it (superscript), else the
            # nearest row above it (subscript).
            below = [g for g in cands if g["base"] >= base]
            pool = below or cands
            if pool:
                target = min(pool, key=lambda g: (abs(g["base"] - base), g["base"]))
        if target is None:
            target = {"base": base, "size": size, "top": top, "bot": bot, "runs": [], "spans": []}
            groups.append(target)
        target["runs"].append(run)
        target["top"], target["bot"] = min(target["top"], top), max(target["bot"], bot)
        target["spans"].append((min(g.x0 for g in ink), max(g.x1 for g in ink)))
    out: list[Row] = []
    for grp in sorted(groups, key=lambda g: (g["base"], g["top"])):
        # Runs left to right; inside a run keep the stream order (generated spaces have unreliable boxes).
        ordered = sorted(grp["runs"], key=lambda r: min(g.x0 for g in r if not g.space))
        glyphs = [g for r in ordered for g in r]
        out.append(Row(base=grp["base"], size=grp["size"], segments=_segments(glyphs, grp)))
    return out


def _segments(glyphs: list[Glyph], grp: dict) -> list[Segment]:
    size = grp["size"] or 1.0
    segs: list[Segment] = []
    cur: list[Glyph] = []
    last_ink: Glyph | None = None
    for g in glyphs:
        if g.space:
            if cur:
                cur.append(g)
            continue
        if last_ink is not None:
            gap = g.x0 - last_ink.x1
            bare_number = all(x.space or (x.ch.isascii() and x.ch.isdigit()) for x in cur) and len(cur) <= 4
            if gap > SEGMENT_GAP_EM * size or (bare_number and gap > MARGIN_GAP_EM * size):
                segs.append(Segment(glyphs=cur))
                cur = []
        cur.append(g)
        last_ink = g
    if cur:
        segs.append(Segment(glyphs=cur))
    for s in segs:
        _text(s, grp)
    return [s for s in segs if s.text.strip()]


def _neighbours(glyphs: list[Glyph]) -> list[Glyph | None]:
    """Per glyph the nearest non-digit ink glyph of the segment (previous on a tie), or None."""
    letters = [i for i, g in enumerate(glyphs) if not g.space and not g.ch.isdigit()]
    out: list[Glyph | None] = []
    j = 0
    for i in range(len(glyphs)):
        while j + 1 < len(letters) and abs(letters[j + 1] - i) < abs(letters[j] - i):
            j += 1
        out.append(glyphs[letters[j]] if letters else None)
    return out


def _is_super(g: Glyph, ref: Glyph | None, size: float, base: float) -> bool:
    """A digit smaller than and raised above its neighbouring letters (else the row): a superscript. A digit set
    like the letters next to it (a street number in a letterhead, "Seite 5" in a small header) is not."""
    if not (g.ch.isdigit() and g.ch.isascii()):
        return False
    if ref is not None:
        size, base = ref.size or size, ref.base
    return g.size <= SUPER_MAX_SIZE * size and base - g.base >= SUPER_MIN_RAISE * size


def _text(seg: Segment, grp: dict) -> None:
    """Element text of a segment: one space per gap, superscript digits as Unicode superscripts."""
    size, base = grp["size"] or 1.0, grp["base"]
    near = _neighbours(seg.glyphs)
    parts: list[str] = []
    spans: list[tuple[int, int, int]] = []
    pos = 0
    prev: Glyph | None = None
    pending_space = False
    for idx, g in enumerate(seg.glyphs):
        if g.space:
            pending_space = prev is not None
            continue
        if prev is not None and (pending_space or g.x0 - prev.x1 > SPACE_GAP_EM * size):
            parts.append(" ")
            pos += 1
        pending_space = False
        ch = g.ch
        if _is_super(g, near[idx], size, base):
            ch = ch.translate(SUPERSCRIPT_DIGITS)
        parts.append(ch)
        spans.append((pos, pos + len(ch), idx))
        pos += len(ch)
        prev = g
    seg.text = "".join(parts).rstrip()
    seg.spans = spans
