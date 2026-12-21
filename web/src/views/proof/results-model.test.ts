import { describe, expect, it } from 'vitest';
import type { ResultsLatest } from '../../api/schemas';
import { cell, cellText, fmt, fmtCi, sliceKey, typeKey } from './results-model';

/** SYNTHETIC test values, only to exercise the formatting; they are not results. */
const synthetic = {
  placeholder: false,
  metrics: [{ key: 'correctly_cited', by_provider: { ollama: { value: 0.5, ci_low: 0.25, ci_high: 0.75, n: 8 }, nvidia: null } }],
} as unknown as ResultsLatest;

describe('proof results model', () => {
  it('shows an em dash for anything missing', () => {
    expect(fmt(null, 'rate')).toBe('—');
    expect(cell(null, 'correctly_cited', 'ollama')).toBeNull();
    expect(cell({ ...synthetic, placeholder: true } as ResultsLatest, 'correctly_cited', 'ollama')).toBeNull();
    expect(cell(synthetic, 'nope', 'ollama')).toBeNull();
    expect(cell(synthetic, 'correctly_cited', 'nvidia')).toBeNull();
  });
  it('formats rates as percentages and scores to three decimals', () => {
    const v = cell(synthetic, 'correctly_cited', 'ollama');
    expect(fmt(v, 'rate')).toBe('50.0%');
    expect(fmt(v, 'score')).toBe('0.500');
    expect(fmtCi(v, 'rate')).toBe('95% CI 25.0 to 75.0% · n 8');
    expect(fmtCi({ value: 0.4 }, 'rate')).toBeNull();
  });
  it('builds the key convention', () => {
    expect(typeKey('U1', 'refusal_accuracy')).toBe('type.U1.refusal_accuracy');
    expect(sliceKey('mrr_at_10')).toBe('slice.redistributable.mrr_at_10');
  });
  it('prints table cells', () => {
    expect(cellText(null)).toBe('—');
    expect(cellText('qwen')).toBe('qwen');
    expect(cellText({ a: 1 })).toBe('{"a":1}');
  });
});
