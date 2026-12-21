import { useLayoutEffect, useState, type RefObject } from 'react';
import type { StepId } from '../../content/story';

/** How the sheet sits in the stage window: scale about its top centre, then a shift (px). */
export interface Frame {
  s: number;
  ty: number;
  tx: number;
}

const TOP: Frame = { s: 1, ty: 0, tx: 0 };

/** Top of `el` inside `root` in untransformed layout pixels (offsetTop ignores CSS transforms). */
function topIn(el: HTMLElement, root: HTMLElement): number {
  let y = 0;
  let n: HTMLElement | null = el;
  while (n && n !== root) {
    y += n.offsetTop;
    n = n.offsetParent as HTMLElement | null;
  }
  return y;
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/**
 * The frame for each step: the page top as it arrives; the whole page for furniture and tree; the three twin
 * sentences for the leaves; § 573c Abs. 1 for the verifier (and behind the plates that cover the sheet).
 */
export function frameFor(id: StepId, win: HTMLElement, sheet: HTMLElement): Frame {
  const wh = win.clientHeight;
  const h = sheet.offsetHeight;
  if (!wh || !h) return TOP;
  const fit = (top: number, bottom: number, room: number): Frame => {
    const s = clamp((wh * room) / Math.max(1, bottom - top), 0.05, 1);
    const ty = clamp(wh / 2 - (s * (top + bottom)) / 2, wh - h * s, 0);
    return { s, ty: h * s < wh ? (wh - h * s) / 2 : ty, tx: 0 };
  };
  if (id === 'triage') return TOP;
  if (id === 'furniture') return fit(0, h, 0.94);
  if (id === 'tree') {
    // the whole page, pushed to the right so the tree card has the left margin
    const f = fit(0, h, 0.94);
    const ww = win.clientWidth;
    return { ...f, tx: Math.max(0, (ww - ww * f.s) / 2 - 12) };
  }
  if (id === 'leaves') {
    const twins = [...sheet.querySelectorAll<HTMLElement>('.a[data-twin]')];
    const first = twins[0];
    const last = twins.at(-1);
    if (!first || !last) return TOP;
    const f = fit(topIn(first, sheet) - 10, topIn(last, sheet) + last.offsetHeight + 10, 0.9);
    if (f.s >= 0.55) return f;
    // a short window (phones): the three twins would be unreadably small, so show § 573c and its cut leaves instead
    const sec = sheet.querySelector<HTMLElement>('.s[data-s="573c"]');
    return sec ? { s: 1, ty: clamp(-topIn(sec, sheet) + 8, wh - h, 0), tx: 0 } : f;
  }
  const mark = sheet.querySelector<HTMLElement>('.s[data-s="573c"] .a[data-a="1"]');
  if (!mark) return TOP;
  const centre = topIn(mark, sheet) + mark.offsetHeight / 2;
  return { s: 1, ty: clamp(wh * 0.44 - centre, wh - h, 0), tx: 0 };
}

/** Recomputes the frame when the step changes, the window resizes or the fonts arrive. */
export function useSheetFrame(id: StepId, win: RefObject<HTMLElement | null>, sheet: RefObject<HTMLElement | null>): Frame {
  const [frame, setFrame] = useState<Frame>(TOP);
  useLayoutEffect(() => {
    const w = win.current;
    const s = sheet.current;
    if (!w || !s) return;
    const update = () => setFrame(frameFor(id, w, s));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(w);
    ro.observe(s);
    let live = true;
    void document.fonts?.ready.then(() => live && update());
    return () => {
      live = false;
      ro.disconnect();
    };
  }, [id, win, sheet]);
  return frame;
}
