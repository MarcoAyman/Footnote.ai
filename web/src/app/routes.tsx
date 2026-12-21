import type { RouteObject } from 'react-router';
import { AppShell } from './AppShell';
import { NotFound, RouteError, RouteLoading } from './RouteStates';

/** The five views, each in its own lazy chunk (the story route stays inside its JS budget). */
export const routes: RouteObject[] = [
  {
    path: '/',
    Component: AppShell,
    HydrateFallback: RouteLoading,
    ErrorBoundary: RouteError,
    children: [
      { index: true, lazy: async () => ({ Component: (await import('../views/story/StoryView')).default }) },
      { path: 'app', lazy: async () => ({ Component: (await import('../views/workspace/WorkspaceView')).default }) },
      { path: 'proof', lazy: async () => ({ Component: (await import('../views/proof/ProofView')).default }) },
      { path: 'architecture', lazy: async () => ({ Component: (await import('../views/architecture/ArchitectureView')).default }) },
      { path: 'corpus', lazy: async () => ({ Component: (await import('../views/corpus/CorpusView')).default }) },
      { path: '*', Component: NotFound },
    ],
  },
];
