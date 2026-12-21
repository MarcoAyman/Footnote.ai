import type { ReactNode } from 'react';
import { useSource } from './source-context';
import { useResource } from '../api/useResource';
import { USE_MOCKS } from './config';

const fmtDate = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : '—');

/**
 * Says where the numbers on screen come from (11.4): a recorded snapshot (run id, date, provider), a placeholder
 * snapshot (no run yet, every number "—"), or placeholder API answers from MSW. Live data shows no banner.
 */
export function ModeBanner() {
  const source = useSource();
  const latest = useResource(source.mode === 'snapshot' ? 'latest' : null, (s) => source.resultsLatest(s));

  let text: ReactNode = null;
  if (source.mode === 'live' && USE_MOCKS) {
    text = (
      <>
        <b>Placeholder data</b> · mock API answers in dev, not a recorded run · numbers show —
      </>
    );
  } else if (source.mode === 'snapshot') {
    if (latest.status === 'ready' && !latest.data.placeholder) {
      const d = latest.data;
      text = (
        <>
          <b>Snapshot</b> of run {d.run_id ?? '—'}, {fmtDate(d.created_at)}, {d.provider ?? '—'} · asking is off
        </>
      );
    } else if (latest.status !== 'loading') {
      text = (
        <>
          <b>Placeholder snapshot</b> · no recorded run yet · every measured number shows — · asking is off
        </>
      );
    }
  }
  if (!text) return null;
  return (
    <div className="fn-banner" role="note" aria-label="Data source">
      <div className="wrap">{text}</div>
    </div>
  );
}
