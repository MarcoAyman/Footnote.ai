/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** `live` (local API) or `snapshot` (static files in /data). Default: live in dev, snapshot in a build. */
  readonly VITE_DATA_MODE?: string;
  /** `on`: start the MSW worker in dev and serve placeholder API answers (`npm run dev:mock`). */
  readonly VITE_MOCKS?: string;
  /** Snapshot mode: id of the recorded session file `session_<id>.json`. */
  readonly VITE_SNAPSHOT_SESSION?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
