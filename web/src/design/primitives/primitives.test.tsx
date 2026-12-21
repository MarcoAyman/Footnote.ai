import { fireEvent, render, screen } from '@testing-library/react';
import { useRef, useState } from 'react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';
import { axeViolations } from '../../test/axe';
import {
  Button,
  ButtonLink,
  Chip,
  ErrorState,
  FootnoteMark,
  FootnoteNote,
  FootnoteThread,
  Gauge,
  Kbd,
  MarginNumber,
  Panel,
  SegmentedToggle,
  Skeleton,
  Stamp,
  StageRow,
  Switch,
  Tabs,
  footnoteLabel,
  threadPath,
} from './index';

const cite = { n: 1, anchor: 'BGB § 573c Abs. 1', page: 178, verified: true, file: 'A01_bgb.pdf' };

function Gallery() {
  const [prov, setProv] = useState<'ollama' | 'nvidia'>('ollama');
  const [on, setOn] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  return (
    <main>
      <h1>Primitives</h1>
      <Button variant="primary">Ask</Button>
      <MemoryRouter>
        <ButtonLink to="/app" arrow>
          Try it
        </ButtonLink>
      </MemoryRouter>
      <Chip tone="verified" dot>
        quote verified
      </Chip>
      <Stamp reason="refused by code · before search · no model called" />
      <p>
        Claim.
        <FootnoteMark cite={cite} />
      </p>
      <FootnoteNote cite={cite} />
      <MarginNumber n={3} />
      <Panel title="Evidence">body</Panel>
      <StageRow n={1} name="Search · three arms" code="Q3" ms={null} status="skipped">
        not run
      </StageRow>
      <SegmentedToggle
        label="Where the model runs"
        value={prov}
        onChange={setProv}
        options={[
          { value: 'ollama', label: 'Local · Ollama' },
          { value: 'nvidia', label: 'Cloud · NVIDIA' },
        ]}
      />
      <Switch checked={on} onChange={setOn} label="Thinking" />
      <Tabs
        label="Glass box"
        items={[
          { id: 'p', label: 'Pipeline', content: <p>pipeline</p> },
          { id: 'r', label: 'Request', content: <p>request</p> },
          { id: 'm', label: 'Memory', content: <p>memory</p> },
        ]}
      />
      <Skeleton lines={2} />
      <ErrorState title="Did not load" code="network" onRetry={() => undefined} />
      <Gauge value={null} label="History" />
      <Kbd>Enter</Kbd>
      <div ref={box} style={{ position: 'relative' }}>
        <FootnoteThread containerRef={box} from={null} to={null} />
      </div>
    </main>
  );
}

describe('primitives', () => {
  it('render together with no axe violations', async () => {
    const { container } = render(<Gallery />);
    expect(await axeViolations(container)).toEqual([]);
  });

  it('announce footnotes in full (11.4)', () => {
    expect(footnoteLabel(cite)).toBe('Footnote 1: BGB § 573c Abs. 1, page 178, verified');
    render(<FootnoteMark cite={{ ...cite, verified: false }} />);
    expect(screen.getByRole('button', { name: /not verified/ })).toBeTruthy();
  });

  it('footnote marker reports hover, focus and click', () => {
    const on = vi.fn();
    const off = vi.fn();
    render(<FootnoteMark cite={cite} onActivate={on} onDeactivate={off} />);
    const b = screen.getByRole('button');
    fireEvent.focus(b);
    fireEvent.blur(b);
    fireEvent.click(b);
    expect(on).toHaveBeenCalledTimes(2);
    expect(off).toHaveBeenCalledTimes(1);
  });

  it('the stamp is one image with the refusal text and reason', () => {
    render(<Stamp reason="refused by code" />);
    expect(screen.getByRole('img', { name: 'Stamp: Nicht in Ihren Dokumenten. refused by code' })).toBeTruthy();
  });

  it('tabs move with arrow keys, Home and End', () => {
    render(<Gallery />);
    const tabs = screen.getAllByRole('tab');
    expect(tabs[0]?.getAttribute('aria-selected')).toBe('true');
    fireEvent.keyDown(tabs[0]!, { key: 'ArrowRight' });
    expect(tabs[1]?.getAttribute('aria-selected')).toBe('true');
    expect(document.activeElement).toBe(tabs[1]);
    fireEvent.keyDown(tabs[1]!, { key: 'End' });
    expect(tabs[2]?.getAttribute('aria-selected')).toBe('true');
    fireEvent.keyDown(tabs[2]!, { key: 'ArrowRight' });
    expect(tabs[0]?.getAttribute('aria-selected')).toBe('true');
    expect(screen.getByText('pipeline')).toBeTruthy();
  });

  it('segmented toggle selects with arrows and skips a disabled option, showing its reason', () => {
    const change = vi.fn();
    render(
      <SegmentedToggle
        label="Where the model runs"
        value="ollama"
        onChange={change}
        options={[
          { value: 'ollama', label: 'Local' },
          { value: 'nvidia', label: 'Cloud', disabled: true, reason: 'no key' },
          { value: 'auto', label: 'Auto' },
        ]}
      />,
    );
    fireEvent.keyDown(screen.getByRole('radio', { name: 'Local' }), { key: 'ArrowRight' });
    expect(change).toHaveBeenCalledWith('auto');
    expect(screen.getByText('Cloud unavailable: no key')).toBeTruthy();
  });

  it('switch toggles and writes its state', () => {
    render(<Gallery />);
    const sw = screen.getByRole('switch', { name: /Thinking/ });
    expect(sw.getAttribute('aria-checked')).toBe('false');
    fireEvent.click(sw);
    expect(sw.getAttribute('aria-checked')).toBe('true');
  });

  it('stage rows write their status, never colour alone', () => {
    render(<StageRow n={2} name="Fuse" status="failed" ms={12} />);
    expect(screen.getByText('stopped')).toBeTruthy();
    expect(screen.getByText('12 ms')).toBeTruthy();
  });

  it('gauge says when nothing is measured', () => {
    render(<Gauge value={null} label="History" />);
    expect(screen.getByRole('img', { name: 'History: not measured yet; compaction line at 70%' })).toBeTruthy();
  });

  it('error state is an alert with code and retry', () => {
    const retry = vi.fn();
    render(<ErrorState title="Did not load" code="network" requestId="abc" onRetry={retry} />);
    expect(screen.getByRole('alert').textContent).toContain('network · request abc');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalled();
  });

  it('thread path runs out, along the gutter, and into the quote', () => {
    const from = { left: 0, top: 0, right: 10, bottom: 10 };
    const to = { left: 200, top: 100, right: 300, bottom: 110 };
    const { d, start, end } = threadPath(from, to, 100);
    expect(start).toEqual([15, 5]);
    expect(end).toEqual([192, 105]);
    expect(d.startsWith('M15 5H91Q100 5 100 14V96Q100 105 109 105H192')).toBe(true);
    expect(threadPath(from, { ...to, top: 0, bottom: 10 }, 100).d).toBe('M15 5H192');
  });
});
