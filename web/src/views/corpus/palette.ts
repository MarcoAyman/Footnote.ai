/* eslint-disable @typescript-eslint/no-non-null-assertion -- typed-array and fixed-table indexing in hot loops; bounds are guaranteed by the loop headers */
/**
 * Categorical palette for the Paragraph Atlas families. Colour is never the only cue: the legend names every family
 * and the marker shape cycles through four shapes once the eight colours are used up. Every colour is at least 3:1
 * (WCAG 1.4.11, graphical objects) against both papers of its theme; palette.test.ts checks that.
 */
export type Shape = 'circle' | 'square' | 'triangle' | 'diamond';
export const SHAPES: Shape[] = ['circle', 'square', 'triangle', 'diamond'];

const LIGHT = ['#a8231b', '#1e6b47', '#2b5f9e', '#8a5a00', '#7b3a8f', '#0d6a75', '#b03a6b', '#55595f'];
const DARK = ['#f08a7e', '#6cc39a', '#7fb0ee', '#e0b25c', '#c79be0', '#5fcad6', '#ee8fb4', '#b6b9bf'];

export const PAPERS = { light: ['#f5f2ea', '#ece7da'], dark: ['#14161a', '#1b1e23'] } as const;
export const PALETTE = { light: LIGHT, dark: DARK } as const;

export function familyColour(theme: 'light' | 'dark', family: number): string {
  const list = PALETTE[theme];
  return list[family % list.length]!;
}

export function familyShape(family: number): Shape {
  return SHAPES[Math.floor(family / PALETTE.light.length) % SHAPES.length]!;
}

function channel(v: number): number {
  const s = v / 255;
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

export function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16);
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (hi! + 0.05) / (lo! + 0.05);
}
