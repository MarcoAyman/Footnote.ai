import { describe, expect, it } from 'vitest';
import type { ResultsLatest } from '../../api/schemas';
import { measured, runFacts } from './metrics';

/** SYNTHETIC values to exercise formatting. They are not results and exist only in this test. */
const synthetic = {
  placeholder: false,
  run_id: 'SYNTHETIC-RUN',
  created_at: null,
  lock_sha256: 'abcdef0123456789abcdef',
  runs_per_provider: 3,
  metrics: [{ key: 'correctly_cited', by_provider: { ollama: { value: 0.5, n: 8 } } }],
} as unknown as ResultsLatest;

describe('whys: measured values', () => {
  it('reads "—" without a run, for a placeholder, and for a missing key or provider', () => {
    expect(measured(null, 'correctly_cited', 'ollama', 'rate')).toBe('—');
    expect(measured({ ...synthetic, placeholder: true }, 'correctly_cited', 'ollama', 'rate')).toBe('—');
    expect(measured(synthetic, 'mrr_at_10', 'ollama', 'score')).toBe('—');
    expect(measured(synthetic, 'correctly_cited', 'nvidia', 'rate')).toBe('—');
    expect(runFacts({ ...synthetic, placeholder: true })).toEqual({ runs: '—', lock: '—' });
  });

  it('formats a recorded value as a rate or a score', () => {
    expect(measured(synthetic, 'correctly_cited', 'ollama', 'rate')).toBe('50.0\u00a0%');
    expect(measured(synthetic, 'correctly_cited', 'ollama', 'score')).toBe('0.50');
    expect(runFacts(synthetic)).toEqual({ runs: '3', lock: 'abcdef012345…' });
  });
});
