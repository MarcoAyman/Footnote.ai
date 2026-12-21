import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { SourceProvider } from '../../app/source-context';
import { ThemeProvider } from '../../app/theme';
import type { Source } from '../../api/source';
import { axeViolations } from '../../test/axe';
import ProofView from './ProofView';

const empty = { placeholder: true, run_id: null, created_at: null, columns: [], rows: [], notes: [] };
/** SYNTHETIC table rows: the column order comes from `columns`, notes are shown under the table. */
const syntheticTable = {
  placeholder: false,
  run_id: 'SYNTHETIC-RUN',
  created_at: null,
  columns: ['run_id', 'provider', 'correctly_cited'],
  rows: [{ correctly_cited: '5 of 8', provider: 'Cloud (NVIDIA API)', run_id: 'SYNTHETIC-RUN' }],
  notes: ['SYNTHETIC note: Local has no run.'],
};
/** SYNTHETIC values to exercise rendering. They are not results and exist only in this test. */
const synthetic = {
  placeholder: false,
  run_id: 'SYNTHETIC-RUN',
  created_at: null,
  lock_sha256: 'SYNTHETIC-LOCK',
  runs_per_provider: 3,
  metrics: [
    { key: 'correctly_cited', by_provider: { ollama: { value: 0.5, ci_low: 0.25, ci_high: 0.75, n: 8 }, nvidia: { value: 0.75, ci_low: null, ci_high: null, n: 8 } } },
    { key: 'type.U1.refusal_accuracy', by_provider: { ollama: { value: 1, n: 2 } } },
  ],
};

function mount(latest: unknown, table: unknown = empty) {
  const source = { mode: 'snapshot', resultsLatest: async () => latest, resultsTable: async () => table } as unknown as Source;
  return render(
    <ThemeProvider>
      <SourceProvider source={source}>
        <ProofView />
      </SourceProvider>
    </ThemeProvider>,
  );
}

describe('ProofView', () => {
  it('without a recorded run: dashes everywhere and the empty state, never a number', async () => {
    const { container } = mount({ placeholder: true, metrics: [] });
    expect(await screen.findByText('No recorded run yet')).toBeTruthy();
    const cells = Array.from(container.querySelectorAll('table.forest td.v')).map((c) => c.textContent);
    expect(cells.length).toBeGreaterThan(0);
    expect(cells.every((c) => c === '—')).toBe(true);
    expect(container.textContent).not.toMatch(/0\.84|66\/66|13\/13/);
    expect(await axeViolations(container)).toEqual([]);
  });

  it('with a recorded run: values with intervals, per-type cell, run id', async () => {
    const { container } = mount(synthetic);
    const card = await screen.findByLabelText('Answers correctly cited');
    expect(within(card).getByText('50.0%')).toBeTruthy();
    expect(within(card).getByText('95% CI 25.0 to 75.0% · n 8')).toBeTruthy();
    expect(within(card).getByText('75.0%')).toBeTruthy();
    expect(container.textContent).toContain('SYNTHETIC-RUN');
    expect(container.textContent).toContain('100.0%');
    expect(screen.queryByText('No recorded run yet')).toBeNull();
    expect(screen.getByText('No run on the redistributable slice is recorded: the slice index and its eval run are not built yet, so this table shows "—".')).toBeTruthy();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('a provider without values is named as unmeasured; tables keep the exported column order and notes', async () => {
    const cloudOnly = { ...synthetic, metrics: [{ key: 'correctly_cited', by_provider: { nvidia: { value: 0.75, n: 8 } } }] };
    const { container } = mount(cloudOnly, syntheticTable);
    expect(await screen.findByText('Local: no test-split run is recorded, so its cells show "—".')).toBeTruthy();
    const table = await screen.findByRole('region', { name: 'Every test run (the median run is the headline) table' });
    expect(Array.from(table.querySelectorAll('th')).map((t) => t.textContent)).toEqual(['run id', 'provider', 'correctly cited']);
    expect(within(table).getByText('5 of 8')).toBeTruthy();
    expect(screen.getAllByText('SYNTHETIC note: Local has no run.')).toHaveLength(3);
    expect(await axeViolations(container)).toEqual([]);
  });
});
