import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './design/fonts';
import './design/tokens.css';
import './design/primitives.css';
import './app/app.css';
import { createSource } from './api/source';
import { App } from './app/App';
import { DATA_BASE, DATA_MODE, SNAPSHOT_SESSION, USE_MOCKS } from './app/config';

async function start() {
  // Dev only: placeholder API answers from MSW. The import is dead code in a build, so MSW never ships.
  if (import.meta.env.DEV && USE_MOCKS) {
    const { startMockWorker } = await import('./mocks/browser');
    await startMockWorker();
  }
  const source = createSource({ mode: DATA_MODE, dataBase: DATA_BASE, snapshotSession: SNAPSHOT_SESSION });
  const el = document.getElementById('root');
  if (!el) throw new Error('#root missing');
  createRoot(el).render(
    <StrictMode>
      <App source={source} />
    </StrictMode>,
  );
}

void start();
