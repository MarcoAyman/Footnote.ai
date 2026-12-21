import type { DataMode } from '../api/source';

function readMode(raw: string | undefined): DataMode {
  if (raw === 'live' || raw === 'snapshot') return raw;
  return import.meta.env.DEV ? 'live' : 'snapshot';
}

/** Where the views read from. `VITE_DATA_MODE=live|snapshot`; default live in dev, snapshot in a static build. */
export const DATA_MODE: DataMode = readMode(import.meta.env.VITE_DATA_MODE);
/** Placeholder API answers from MSW (dev only, `npm run dev:mock`). */
export const USE_MOCKS = import.meta.env.DEV && import.meta.env.VITE_MOCKS === 'on';
export const SNAPSHOT_SESSION = import.meta.env.VITE_SNAPSHOT_SESSION || null;
export const DATA_BASE = `${import.meta.env.BASE_URL}data/`;
