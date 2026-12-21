import type { ResultsLatest } from '../../api/schemas';
import type { MeasureKind } from '../../content/proof';

export type Value = { value: number; ci_low?: number | null; ci_high?: number | null; n?: number | null } | null | undefined;

/**
 * Key convention for results/latest.json `metrics[].key` (written by `make export`, `src/footnote/export.py`):
 *   `<metric>`                      overall (e.g. `mrr_at_10`)
 *   `type.<A1..U3>.<metric>`        per question type
 *   `slice.redistributable.<metric>` the redistributable slice
 */
export const typeKey = (type: string, metric: string) => `type.${type}.${metric}`;
export const sliceKey = (metric: string) => `slice.redistributable.${metric}`;

/** The value of one metric for one provider, or null while the file is a placeholder or the value is missing. */
export function cell(latest: ResultsLatest | null, key: string, provider: string): Value {
  if (!latest || latest.placeholder) return null;
  return latest.metrics.find((m) => m.key === key)?.by_provider[provider] ?? null;
}

/** A rate is shown as a percentage, a score to three decimals; a missing value is an em dash. */
export function fmt(v: Value, kind: MeasureKind): string {
  if (!v) return '—';
  return kind === 'rate' ? `${(v.value * 100).toFixed(1)}%` : v.value.toFixed(3);
}

/** "95% CI 71.2–83.0% · n 112", or null when the interval or n is missing (nothing is guessed). */
export function fmtCi(v: Value, kind: MeasureKind): string | null {
  if (!v || v.ci_low == null || v.ci_high == null) return null;
  const f = (x: number) => (kind === 'rate' ? (x * 100).toFixed(1) : x.toFixed(3));
  const n = v.n == null ? '' : ` · n ${v.n}`;
  return `95% CI ${f(v.ci_low)} to ${f(v.ci_high)}${kind === 'rate' ? '%' : ''}${n}`;
}

/** A results-table cell: scalars as text, anything nested as compact JSON; null is "—". */
export function cellText(x: unknown): string {
  if (x === null || x === undefined) return '—';
  if (typeof x === 'string') return x;
  if (typeof x === 'number' || typeof x === 'boolean') return String(x);
  return JSON.stringify(x);
}
