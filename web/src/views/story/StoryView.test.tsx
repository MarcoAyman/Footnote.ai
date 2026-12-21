import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';
import { SourceProvider } from '../../app/source-context';
import { ThemeProvider } from '../../app/theme';
import type { Source } from '../../api/source';
import { QUOTE_573C_1_1, steps, whys } from '../../content/story';
import { axeViolations } from '../../test/axe';
import StoryView from './StoryView';

function mount() {
  const source = { mode: 'snapshot', resultsLatest: async () => ({ placeholder: true, run_id: null, created_at: null, metrics: [] }) } as unknown as Source;
  return render(
    <ThemeProvider>
      <SourceProvider source={source}>
        <MemoryRouter>
          <StoryView />
        </MemoryRouter>
      </SourceProvider>
    </ThemeProvider>,
  );
}

describe('StoryView', () => {
  it('renders the hero, eight steps on the stage, the verifier end state and the stamp', async () => {
    const { container } = mount();
    expect(screen.getByRole('heading', { level: 1, name: /Nothing without/ })).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Footnote 1: § 573c Abs. 1 Satz 1 BGB, page 178, verified' })).toBeTruthy();
    expect(container.querySelectorAll('.steps li')).toHaveLength(steps.length);
    expect(container.querySelector('.stage')?.getAttribute('data-step')).toBe('triage');
    // the count is computed from the real quote, never typed in
    const n = [...QUOTE_573C_1_1].length;
    expect(container.querySelector('.vnum')?.textContent).toBe(String(n));
    expect(screen.getByText(`${n} of ${n} characters identical.`)).toBeTruthy();
    expect(container.querySelectorAll('.verify .c.ok')).toHaveLength(n);
    expect(screen.getByRole('img', { name: /Stamp: Nicht in Ihren Dokumenten/ })).toBeTruthy();
  });

  it('shows the nine whys with dashes until a run is exported, and is axe clean', async () => {
    const { container } = mount();
    expect(container.querySelectorAll('.why')).toHaveLength(whys.length);
    await screen.findAllByText(/Local — · Cloud —/);
    const values = [...container.querySelectorAll('.why__m dd')].map((d) => d.textContent ?? '');
    expect(values.length).toBeGreaterThan(0);
    expect(values.every((v) => !/\d/.test(v))).toBe(true);
    expect(container.textContent).not.toMatch(/0\.84|66\/66|13\/13/);
    expect(await axeViolations(container)).toEqual([]);
  });
});
