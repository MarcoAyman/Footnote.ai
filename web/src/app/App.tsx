import { createBrowserRouter, RouterProvider } from 'react-router';
import type { Source } from '../api/source';
import { routes } from './routes';
import { SourceProvider } from './source-context';
import { ThemeProvider } from './theme';

const router = createBrowserRouter(routes);

export function App({ source }: { source: Source }) {
  return (
    <ThemeProvider>
      <SourceProvider source={source}>
        <RouterProvider router={router} />
      </SourceProvider>
    </ThemeProvider>
  );
}
