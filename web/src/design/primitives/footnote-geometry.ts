/** Pure helpers for footnotes: the screen-reader label and the thread's route. Unit-tested. */

/** What a footnote points at. Mirrors the API `Citation` fields the marker needs. */
export interface FootnoteRef {
  n: number;
  /** Section anchor as printed, e.g. "§ 573c Abs. 1 S. 1 BGB". */
  anchor: string;
  /** 1-based PDF page. */
  page: number;
  verified: boolean;
  file?: string;
}

/** The screen-reader sentence for a footnote (11.4): "Footnote 1: BGB § 573c Abs. 1, page 178, verified". */
export function footnoteLabel(ref: FootnoteRef): string {
  return `Footnote ${ref.n}: ${ref.anchor}, page ${ref.page}, ${ref.verified ? 'verified' : 'not verified'}`;
}

/** A rectangle relative to the thread's container (container-local CSS pixels). */
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/**
 * The thread's route: out of the marker to the right, along a gutter, then into the quote, with rounded corners.
 * Pure, so it is unit-tested. `gutterX` is where the vertical run sits (the start of the evidence pane).
 */
export function threadPath(from: Box, to: Box, gutterX: number, radius = 9): { d: string; start: [number, number]; end: [number, number] } {
  const sx = from.right + 5;
  const sy = (from.top + from.bottom) / 2;
  const tx = to.left - 8;
  const ty = (to.top + to.bottom) / 2;
  const dy = ty - sy;
  const r = Math.min(radius, Math.abs(dy) / 2);
  const dir = Math.sign(dy) || 1;
  const gx = Math.min(Math.max(gutterX, sx + r), tx - r);
  const d =
    Math.abs(dy) < 3
      ? `M${sx} ${sy}H${tx}`
      : `M${sx} ${sy}H${gx - r}Q${gx} ${sy} ${gx} ${sy + dir * r}V${ty - dir * r}Q${gx} ${ty} ${gx + r} ${ty}H${tx}`;
  return { d, start: [sx, sy], end: [tx, ty] };
}
