/* eslint-disable @typescript-eslint/no-non-null-assertion -- typed-array and fixed-table indexing in hot loops; bounds are guaranteed by the loop headers */
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { useTheme } from '../../app/theme';
import { atlasText } from '../../content/corpus';
import type { AtlasFamily, DecodedAtlas } from '../../api/atlas-decode';
import { familyColour, familyShape, type Shape } from './palette';

export interface AtlasQueryPoint {
  id: string;
  question: string;
  xy: [number, number];
}

/** What the pointer or keyboard is on: a leaf point or a placed question. */
export type AtlasHit = { kind: 'leaf'; index: number } | { kind: 'query'; index: number };

const PAD = 14;
const HIT_PX = 11;
const CELLS = 48;

/** A uniform grid over the unit square, so a hover test touches a handful of points, not all 30 000. */
class PointGrid {
  private readonly start: Int32Array;
  private readonly items: Int32Array;
  constructor(private readonly atlas: DecodedAtlas) {
    const cell = (v: number) => Math.min(CELLS - 1, Math.max(0, Math.floor(v * CELLS)));
    const counts = new Int32Array(CELLS * CELLS + 1);
    for (let i = 0; i < atlas.count; i++) counts[cell(atlas.y[i]!) * CELLS + cell(atlas.x[i]!) + 1]!++;
    for (let c = 0; c < CELLS * CELLS; c++) counts[c + 1]! += counts[c]!;
    this.start = counts.slice();
    this.items = new Int32Array(atlas.count);
    const fill = counts.slice(0, CELLS * CELLS);
    for (let i = 0; i < atlas.count; i++) this.items[fill[cell(atlas.y[i]!) * CELLS + cell(atlas.x[i]!)]!++] = i;
  }
  /** Nearest point within `r` (unit coordinates, separate x/y radii), or -1. */
  nearest(ux: number, uy: number, rx: number, ry: number): number {
    const c0 = Math.max(0, Math.floor((ux - rx) * CELLS));
    const c1 = Math.min(CELLS - 1, Math.floor((ux + rx) * CELLS));
    const r0 = Math.max(0, Math.floor((uy - ry) * CELLS));
    const r1 = Math.min(CELLS - 1, Math.floor((uy + ry) * CELLS));
    let best = -1;
    let bestD = 1;
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const cellId = r * CELLS + c;
        for (let k = this.start[cellId]!; k < this.start[cellId + 1]!; k++) {
          const i = this.items[k]!;
          const dx = (this.atlas.x[i]! - ux) / rx;
          const dy = (this.atlas.y[i]! - uy) / ry;
          const d = dx * dx + dy * dy;
          if (d <= 1 && d < bestD) {
            bestD = d;
            best = i;
          }
        }
      }
    }
    return best;
  }
}

function pathShape(ctx: CanvasRenderingContext2D, shape: Shape, x: number, y: number, r: number) {
  switch (shape) {
    case 'circle':
      ctx.moveTo(x + r, y);
      ctx.arc(x, y, r, 0, Math.PI * 2);
      break;
    case 'square':
      ctx.rect(x - r, y - r, r * 2, r * 2);
      break;
    case 'triangle':
      ctx.moveTo(x, y - r * 1.2);
      ctx.lineTo(x + r * 1.1, y + r * 0.9);
      ctx.lineTo(x - r * 1.1, y + r * 0.9);
      ctx.closePath();
      break;
    default:
      ctx.moveTo(x, y - r * 1.25);
      ctx.lineTo(x + r * 1.25, y);
      ctx.lineTo(x, y + r * 1.25);
      ctx.lineTo(x - r * 1.25, y);
      ctx.closePath();
  }
}

export interface AtlasCanvasProps {
  atlas: DecodedAtlas | null;
  families: AtlasFamily[];
  queries: AtlasQueryPoint[];
  label: string;
  /** Hidden families (legend toggles): their points are not drawn and are skipped by hover and keys. */
  hidden?: ReadonlySet<number>;
  onActive?: (hit: AtlasHit | null) => void;
}

/**
 * The Paragraph Atlas as a 2-D canvas (the 3-D atlas is cut). One canvas, no per-point DOM: points are batched per
 * family and drawn in one pass, scaled by devicePixelRatio, and redrawn on resize and theme change. Pointer hover and
 * keyboard focus both land on an "anchor" readout (leaf index, family, position). Keys: Left/Right change family,
 * Up/Down step through that family's leaves, Home/End jump, Escape clears. The table twin (CorpusView) carries the
 * same data for screen readers.
 */
export function AtlasCanvas({ atlas, families, queries, label, hidden, onActive }: AtlasCanvasProps) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { theme } = useTheme();
  const [active, setActive] = useState<AtlasHit | null>(null);
  const grid = useMemo(() => (atlas ? new PointGrid(atlas) : null), [atlas]);
  const names = useMemo(() => new Map(families.map((f) => [f.id, f.name])), [families]);
  const familyName = useCallback((f: number) => names.get(f) ?? `Family ${f + 1}`, [names]);

  /** Leaf indices per family, in leaf order: the keyboard walks these. */
  const lists = useMemo(() => {
    if (!atlas) return [] as number[][];
    const out: number[][] = Array.from({ length: Math.max(atlas.familyCount, 1) }, () => []);
    for (let i = 0; i < atlas.count; i++) (out[atlas.family[i]!] ??= []).push(i);
    for (const l of out) l.sort((a, b) => atlas.leaf[a]! - atlas.leaf[b]!);
    return out;
  }, [atlas]);

  const choose = useCallback(
    (hit: AtlasHit | null) => {
      setActive(hit);
      onActive?.(hit);
    },
    [onActive],
  );

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext?.('2d');
    if (!canvas || !ctx) return;
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const { width, height } = canvas.getBoundingClientRect();
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const css = getComputedStyle(canvas);
      const rule = css.getPropertyValue('--rule-soft').trim() || 'rgba(0,0,0,.1)';
      const ink = css.getPropertyValue('--ink').trim() || '#15171c';
      const seal = css.getPropertyValue('--seal').trim() || '#a8231b';
      const paper = css.getPropertyValue('--paper-2').trim() || '#ece7da';
      ctx.clearRect(0, 0, width, height);
      ctx.strokeStyle = rule;
      ctx.lineWidth = 1;
      const step = 48;
      ctx.beginPath();
      for (let x = step; x < width; x += step) {
        ctx.moveTo(Math.round(x) + 0.5, 0);
        ctx.lineTo(Math.round(x) + 0.5, height);
      }
      for (let y = step; y < height; y += step) {
        ctx.moveTo(0, Math.round(y) + 0.5);
        ctx.lineTo(width, Math.round(y) + 0.5);
      }
      ctx.stroke();
      const w = Math.max(1, width - PAD * 2);
      const h = Math.max(1, height - PAD * 2);
      if (atlas) {
        const r = atlas.count > 12000 ? 1.5 : 2.2;
        for (let f = 0; f < lists.length; f++) {
          if (hidden?.has(f) || !lists[f]!.length) continue;
          ctx.fillStyle = familyColour(theme, f);
          ctx.beginPath();
          const shape = familyShape(f);
          for (const i of lists[f]!) pathShape(ctx, shape, PAD + atlas.x[i]! * w, PAD + atlas.y[i]! * h, r);
          ctx.fill();
        }
      }
      // placed questions: a seal ring with a number, drawn above the leaves
      ctx.lineWidth = 2;
      ctx.font = '600 11px "IBM Plex Mono", monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      queries.forEach((q, n) => {
        const x = PAD + q.xy[0] * w;
        const y = PAD + q.xy[1] * h;
        ctx.beginPath();
        ctx.arc(x, y, 9, 0, Math.PI * 2);
        ctx.fillStyle = paper;
        ctx.fill();
        ctx.strokeStyle = seal;
        ctx.stroke();
        ctx.fillStyle = ink;
        ctx.fillText(String(n + 1), x, y + 0.5);
      });
      // the active anchor: an ink ring around it
      if (active) {
        const p = active.kind === 'leaf' && atlas ? [atlas.x[active.index]!, atlas.y[active.index]!] : queries[active.index]?.xy;
        if (p) {
          ctx.lineWidth = 2;
          ctx.strokeStyle = ink;
          ctx.beginPath();
          ctx.arc(PAD + p[0]! * w, PAD + p[1]! * h, active.kind === 'query' ? 13 : 7, 0, Math.PI * 2);
          ctx.stroke();
        }
      }
    };
    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(canvas);
    return () => ro.disconnect();
  }, [atlas, lists, queries, theme, active, hidden]);

  const hitAt = useCallback(
    (clientX: number, clientY: number): AtlasHit | null => {
      const canvas = ref.current;
      if (!canvas) return null;
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(1, rect.width - PAD * 2);
      const h = Math.max(1, rect.height - PAD * 2);
      const ux = (clientX - rect.left - PAD) / w;
      const uy = (clientY - rect.top - PAD) / h;
      const qi = queries.findIndex((q) => Math.hypot((q.xy[0] - ux) * w, (q.xy[1] - uy) * h) <= 13);
      if (qi >= 0) return { kind: 'query', index: qi };
      if (!atlas || !grid) return null;
      const i = grid.nearest(ux, uy, HIT_PX / w, HIT_PX / h);
      return i >= 0 && !hidden?.has(atlas.family[i]!) ? { kind: 'leaf', index: i } : null;
    },
    [atlas, grid, queries, hidden],
  );

  const onPointer = (e: PointerEvent) => choose(hitAt(e.clientX, e.clientY));

  const onKey = (e: KeyboardEvent) => {
    if (!atlas) return;
    const visible = lists.map((l, f) => (hidden?.has(f) ? [] : l));
    const families_ = visible.map((l, f) => (l.length ? f : -1)).filter((f) => f >= 0);
    if (!families_.length) return;
    const cur = active?.kind === 'leaf' ? active.index : -1;
    const curFamily = cur >= 0 ? atlas.family[cur]! : families_[0]!;
    const pos = cur >= 0 ? visible[curFamily]!.indexOf(cur) : -1;
    const go = (fam: number, at: number) => {
      const list = visible[fam]!;
      choose({ kind: 'leaf', index: list[Math.min(list.length - 1, Math.max(0, at))]! });
    };
    const fi = families_.indexOf(curFamily);
    switch (e.key) {
      case 'ArrowRight':
        go(families_[(fi + 1) % families_.length]!, 0);
        break;
      case 'ArrowLeft':
        go(families_[(fi - 1 + families_.length) % families_.length]!, 0);
        break;
      case 'ArrowDown':
        go(curFamily, pos + 1);
        break;
      case 'ArrowUp':
        go(curFamily, pos < 0 ? 0 : pos - 1);
        break;
      case 'Home':
        go(curFamily, 0);
        break;
      case 'End':
        go(curFamily, visible[curFamily]!.length - 1);
        break;
      case 'Escape':
        choose(null);
        return;
      default:
        return;
    }
    e.preventDefault();
  };

  const readout = (() => {
    if (!active) return atlas ? atlasText.hint : '';
    if (active.kind === 'query') {
      const q = queries[active.index];
      return q ? `${atlasText.question} ${active.index + 1}: ${q.question}` : '';
    }
    if (!atlas) return '';
    const i = active.index;
    return `${atlasText.leaf} ${atlas.leaf[i]} · ${familyName(atlas.family[i]!)} · x ${atlas.x[i]!.toFixed(3)}, y ${atlas.y[i]!.toFixed(3)}`;
  })();

  return (
    <div
      className="atlas__stage"
      tabIndex={atlas ? 0 : -1}
      role="group"
      aria-label={atlas ? atlasText.explorer : label}
      aria-describedby={atlas ? 'atlas-readout' : undefined}
      onKeyDown={onKey}
      onPointerMove={onPointer}
      onPointerLeave={() => choose(null)}
      onPointerDown={onPointer}
    >
      <canvas ref={ref} className="atlas__canvas" role="img" aria-label={label} />
      <p id="atlas-readout" className="atlas__readout" aria-live="polite">
        {readout}
      </p>
    </div>
  );
}
