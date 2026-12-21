/** Measured values for the whys, read from results/latest.json. Pure (unit-tested): nothing here is ever typed in. */
import type { ResultsLatest } from '../../api/schemas';
import type { MetricKind } from '../../content/story';

const DASH = '—';

/** A measured value as printed, or "—". A placeholder snapshot never yields a number, whatever it carries. */
export function measured(latest: ResultsLatest | null | undefined, key: string, provider: string, kind: MetricKind): string {
  if (!latest || latest.placeholder) return DASH;
  const v = latest.metrics.find((m) => m.key === key)?.by_provider[provider];
  if (!v || !Number.isFinite(v.value)) return DASH;
  return kind === 'rate' ? `${(v.value * 100).toFixed(1)}\u00a0%` : v.value.toFixed(2);
}

export function runFacts(latest: ResultsLatest | null | undefined): { runs: string; lock: string } {
  if (!latest || latest.placeholder) return { runs: DASH, lock: DASH };
  return {
    runs: latest.runs_per_provider != null ? String(latest.runs_per_provider) : DASH,
    lock: latest.lock_sha256 ? `${latest.lock_sha256.slice(0, 12)}…` : DASH,
  };
}

