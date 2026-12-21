import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';
import { SourceProvider } from '../../app/source-context';
import { ThemeProvider } from '../../app/theme';
import type { Source } from '../../api/source';
import { axeViolations } from '../../test/axe';
import ArchitectureView from './ArchitectureView';

const base = { chat_model: null, context_tokens: 0, assumed: true, retired: [], probed_at: null, full: false };

function mount(providers: unknown[]) {
  const source = { mode: 'live', providers: async () => providers } as unknown as Source;
  return render(
    <ThemeProvider>
      <SourceProvider source={source}>
        <MemoryRouter>
          <ArchitectureView />
        </MemoryRouter>
      </SourceProvider>
    </ThemeProvider>,
  );
}

describe('ArchitectureView', () => {
  it('the switch lights what crosses the wire, in the boundary and in the pipeline', async () => {
    const { container } = mount([]);
    const root = container.querySelector('.arch-view');
    expect(root?.getAttribute('data-provider')).toBe('ollama');
    expect(screen.getByText('Nothing crosses this line.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /^Q7 Generate/ }));
    expect(screen.getByText('Local: Ollama on this machine')).toBeTruthy();
    fireEvent.click(screen.getByRole('radio', { name: 'Cloud · NVIDIA' }));
    expect(root?.getAttribute('data-provider')).toBe('nvidia');
    expect(screen.getByText('This turn’s model requests cross.')).toBeTruthy();
    expect(screen.getByText('Cloud: this request goes to NVIDIA')).toBeTruthy();
  });

  it('every stage is a keyboard button whose detail is written out', () => {
    mount([]);
    const q2 = screen.getByRole('button', { name: 'Q2 Anchors + scope' });
    expect(q2.getAttribute('tabindex')).toBe('0');
    fireEvent.keyDown(q2, { key: 'Enter' });
    expect(q2.getAttribute('aria-pressed')).toBe('true');
    const detail = screen.getByRole('heading', { level: 3, name: 'Anchors + scope' }).closest('.pd') as HTMLElement;
    expect(within(detail).getByText(/refused by code/)).toBeTruthy();
    expect(screen.getAllByRole('button', { name: /^[IQ]\d+ / })).toHaveLength(21);
  });

  it('an unavailable provider stays visible, disabled, with its reason; the page is axe clean', async () => {
    const { container } = mount([
      { ...base, provider: 'ollama', available: true, reason: 'ok' },
      { ...base, provider: 'nvidia', available: false, reason: 'no_key' },
    ]);
    const cloud = await screen.findByRole('radio', { name: 'Cloud · NVIDIA' });
    await screen.findByText(/no API key is set/);
    expect((cloud as HTMLButtonElement).disabled).toBe(true);
    expect(container.querySelector('#encryption')).toBeTruthy();
    expect(container.querySelectorAll('.col--enc').length).toBeGreaterThan(5);
    expect(container.textContent).toContain('journal file that is unlinked, not zeroed');
    expect(await axeViolations(container)).toEqual([]);
  });
});
