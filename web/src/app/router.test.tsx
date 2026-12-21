import { render, screen, within } from '@testing-library/react';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { describe, expect, it } from 'vitest';
import { createSource } from '../api/source';
import { fakeFetch } from '../test/fakeFetch';
import { routes } from './routes';
import { SourceProvider } from './source-context';
import { ThemeProvider } from './theme';

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const source = createSource({ mode: 'snapshot', fetch: fakeFetch().fetch });
  render(
    <ThemeProvider>
      <SourceProvider source={source}>
        <RouterProvider router={router} />
      </SourceProvider>
    </ThemeProvider>,
  );
  return router;
}

describe('router', () => {
  it.each([
    ['/', /Nothing without/],
    ['/app', /Workspace/],
    ['/proof', /The proof page/],
    ['/architecture', /What leaves the machine/],
    ['/corpus', /The library/],
    ['/no-such-view', /Not in/],
  ])('%s renders its view', async (path, heading) => {
    renderAt(path);
    expect(await screen.findByRole('heading', { level: 1, name: heading })).toBeTruthy();
  });

  it('marks the current view in the navigation', async () => {
    renderAt('/proof');
    await screen.findByRole('heading', { level: 1, name: /proof page/ });
    const nav = screen.getByRole('navigation', { name: 'Views' });
    expect(within(nav).getAllByRole('link')).toHaveLength(5);
    expect(within(nav).getByRole('link', { name: 'Proof' }).getAttribute('aria-current')).toBe('page');
  });

  it('shows the placeholder-snapshot banner and dashes, never a number', async () => {
    renderAt('/proof');
    expect(await screen.findByText(/Placeholder snapshot/)).toBeTruthy();
    const table = await screen.findByRole('table', { name: /Each row carries/ });
    const values = within(table).getAllByRole('cell').map((c) => c.textContent?.trim()).filter(Boolean);
    expect(values.length).toBeGreaterThan(0);
    expect(values.every((v) => v === '—')).toBe(true);
  });

  it('the workspace turns asking off in snapshot mode', async () => {
    renderAt('/app');
    expect(await screen.findByText(/Asking is off/)).toBeTruthy();
  });
});
