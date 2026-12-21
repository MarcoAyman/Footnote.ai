import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { SourceProvider } from '../../app/source-context';
import { ThemeProvider } from '../../app/theme';
import type { Source } from '../../api/source';
import type { LibraryDocument } from '../../api/schemas';
import { axeViolations } from '../../test/axe';
import { encodeAtlas } from '../../api/atlas-decode';
import CorpusView from './CorpusView';

/** SYNTHETIC documents for rendering tests only. */
const doc = (o: Partial<LibraryDocument>) =>
  ({ id: 'x', name: 'a.pdf', file: 'a.pdf', title: 'A', family: 'F1', language: 'de', licence: 'L1', redistributable: 'yes', source_url: null, pages: 1, lanes: {}, drift: null, searchable: true, ...o }) as LibraryDocument;
const docs = [doc({ id: '1', title: 'Alpha', pages: 10 }), doc({ id: '2', title: 'Beta', redistributable: 'no', source_url: 'https://example.org/b', pages: 99 })];

function mount(atlas: ArrayBuffer, library = docs) {
  const source = {
    mode: 'snapshot',
    library: async () => library,
    atlas: async () => atlas,
    atlasQueries: async () => ({ placeholder: true, queries: [] }),
  } as unknown as Source;
  return render(
    <ThemeProvider>
      <SourceProvider source={source}>
        <CorpusView />
      </SourceProvider>
    </ThemeProvider>,
  );
}

describe('CorpusView', () => {
  it('shows the not-exported state for an empty atlas and an empty library', async () => {
    const { container } = mount(new ArrayBuffer(0), []);
    expect(await screen.findByText('The library is not in this snapshot yet')).toBeTruthy();
    expect(screen.getAllByText(/not exported yet/).length).toBeGreaterThan(0);
    expect(await axeViolations(container)).toEqual([]);
  });

  it('lists documents with redistributable status, filters and sorts', async () => {
    const atlas = encodeAtlas([{ x: 0.1, y: 0.2, family: 0, leaf: 1 }, { x: 0.8, y: 0.9, family: 1, leaf: 2 }], 2);
    const { container } = mount(atlas);
    expect(await screen.findByText('Alpha')).toBeTruthy();
    expect(screen.getByText('no · fetch-only')).toBeTruthy();
    expect(screen.getByText('2 of 2 documents')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Search documents'), { target: { value: 'beta' } });
    expect(screen.getByText('1 of 2 documents')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    fireEvent.click(screen.getByRole('button', { name: /Pages/ }));
    const first = container.querySelector('tbody tr th .lib__title');
    expect(first?.textContent).toBe('Alpha');
    fireEvent.click(screen.getByRole('button', { name: /Pages/ }));
    await waitFor(() => expect(container.querySelector('tbody tr th .lib__title')?.textContent).toBe('Beta'));
    expect(await axeViolations(container)).toEqual([]);
  });

  it('names families in the legend and the table twin', async () => {
    const atlas = encodeAtlas([{ x: 0.1, y: 0.2, family: 0, leaf: 1 }, { x: 0.8, y: 0.9, family: 1, leaf: 2 }], 2);
    const { container } = mount(atlas);
    expect(await screen.findByRole('button', { name: /Family 1/ })).toBeTruthy();
    expect(container.querySelector('.atlas__twin table')).toBeTruthy();
    const btn = screen.getByRole('button', { name: /Family 2/ });
    fireEvent.click(btn);
    expect(btn.getAttribute('aria-pressed')).toBe('false');
    expect(await axeViolations(container)).toEqual([]);
  });
});
