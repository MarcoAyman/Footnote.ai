import { describe, expect, it } from 'vitest';
import { PALETTE, PAPERS, contrast, familyColour, familyShape } from './palette';

describe('atlas family palette', () => {
  for (const theme of ['light', 'dark'] as const) {
    it(`has at least 3:1 against both ${theme} papers`, () => {
      for (const c of PALETTE[theme]) for (const p of PAPERS[theme]) expect(contrast(c, p), `${c} on ${p}`).toBeGreaterThanOrEqual(3);
    });
    it(`has distinct colours in ${theme}`, () => {
      expect(new Set(PALETTE[theme]).size).toBe(PALETTE[theme].length);
    });
  }
  it('cycles shapes after the colours run out', () => {
    expect(familyShape(0)).toBe('circle');
    expect(familyShape(8)).toBe('square');
    expect(familyColour('light', 8)).toBe(familyColour('light', 0));
  });
});
