import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/errors';
import type { Source } from '../../api/source';
import type { Document, Session, Turn } from '../../api/schemas';
import { SourceProvider } from '../../app/source-context';
import * as D from '../../mocks/data';
import { axeViolations } from '../../test/axe';
import WorkspaceView from './WorkspaceView';

/** A stateful in-memory Source over the placeholder bodies (synthetic lease), so writes change what reads return. */
function fakeSource(opts: { mode?: 'live' | 'snapshot'; turns?: Turn[]; documents?: Document[]; sessions?: Session[] } = {}) {
  let sessions = opts.sessions ?? [D.session];
  let turns = opts.turns ?? [D.turnAnswered, D.turnRefused];
  let docs = opts.documents ?? D.documents;
  let polls = 0;
  const live = (opts.mode ?? 'live') === 'live';
  const s = {
    mode: opts.mode ?? 'live',
    canAsk: live,
    providers: async () => D.providers.map((p) => ({ ...p, available: true, reason: 'ok' as const })),
    library: async () => [],
    atlas: async () => new ArrayBuffer(0),
    resultsLatest: async () => ({ placeholder: true, metrics: [] }),
    resultsTable: async () => ({ placeholder: true, rows: [] }),
    atlasQueries: async () => ({ placeholder: true, queries: [] }),
    sessions: async () => sessions,
    session: async (sid: string) => sessions.find((x) => x.id === sid)!,
    documents: async () => docs,
    turns: async () => turns,
    turn: vi.fn(async (tid: string) => {
      polls += 1;
      const known = turns.find((t) => t.id === tid);
      if (known) return known;
      const done = { ...D.turnAnswered, id: tid, seq: turns.length + 1, question: 'Wer trägt Kleinreparaturen?' };
      if (polls > 1) turns = [...turns, done];
      return polls > 1 ? done : { ...done, status: 'running' as const, stage: 'search', stages: done.stages.slice(0, 3), citations: [], answer: null };
    }),
    memory: async () => D.memory,
    trace: async () => D.trace,
    pageMeta: async () => D.pageMeta,
    pageImageUrl: async () => 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg"/%3E',
    chunk: async () => D.chunk,
    createSession: vi.fn(async () => D.session),
    patchSession: vi.fn(async (_sid: string, body: Partial<Session>) => {
      sessions = sessions.map((x) => ({ ...x, ...body }));
      return sessions[0]!;
    }),
    deleteSession: vi.fn(async (sid: string) => {
      sessions = sessions.filter((x) => x.id !== sid);
    }),
    attach: vi.fn(async () => docs),
    upload: vi.fn(async (): Promise<Document> => {
      throw new ApiError('file_too_large', 'The file is larger than the upload limit.', 413);
    }),
    detach: vi.fn(async () => {
      docs = [];
    }),
    startTurn: vi.fn(async (sid: string) => ({ id: '00000000-0000-4000-8000-0000000000e9', session_id: sid, seq: 3, status: 'running' as const })),
    probe: async () => D.providers,
  };
  if (!live) {
    const ro = s as unknown as Record<string, unknown>;
    for (const k of ['createSession', 'patchSession', 'deleteSession', 'attach', 'upload', 'detach', 'startTurn']) ro[k] = vi.fn(() => Promise.reject(new ApiError('snapshot_read_only', 'read only')));
  }
  return s;
}

function mount(source: ReturnType<typeof fakeSource>, url = `/app?s=${D.ids.session}`) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <SourceProvider source={source as unknown as Source}>
        <WorkspaceView />
      </SourceProvider>
    </MemoryRouter>,
  );
}

describe('workspace', () => {
  it('prints turns as commentary: footnotes, German quote, apparatus, and a refusal stamp with its reason', async () => {
    const { container } = mount(fakeSource());
    expect(await screen.findByText(D.turnAnswered.question)).toBeTruthy();
    const mark = screen.getByRole('button', { name: 'Footnote 1: § 4 Abs. 1, page 2, verified' });
    expect(mark.textContent).toBe('1');
    const quote = container.querySelector('blockquote[lang="de"]');
    expect(quote?.textContent).toBe(`„${D.QUOTE_ABS1}“`);
    expect(within(screen.getByRole('group', { name: 'Footnotes' })).getAllByRole('button')).toHaveLength(2);
    expect(screen.getByRole('img', { name: /Nicht in Ihren Dokumenten\. refused by code · the law it names is not in your documents/ })).toBeTruthy();
    expect(screen.getByText(/answered locally · placeholder/)).toBeTruthy();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('a footnote opens its page with the quote marked, the chunk as stored, and the thread', async () => {
    const { container } = mount(fakeSource());
    fireEvent.focus(await screen.findByRole('button', { name: /^Footnote 1:/ }));
    const ev = screen.getByRole('region', { name: 'Evidence' });
    await within(ev).findByText('Mietvertrag_Mueller.pdf');
    expect(within(ev).getByText(/page 2 of 3 · 2 quotes on this page/)).toBeTruthy();
    expect(await within(ev).findByRole('img', { name: 'Mietvertrag_Mueller.pdf, page 2, with the quote marked' })).toBeTruthy();
    expect(ev.querySelectorAll('mark.ws-mark')).toHaveLength(3);
    expect(ev.querySelectorAll('mark.ws-mark--on')).toHaveLength(2);
    expect(within(ev).getByText(/Marked by line/)).toBeTruthy();
    expect(await within(ev).findByText(/Kündigungsfrist des Mieters: sechs Monate/)).toBeTruthy();
    await waitFor(() => expect(container.querySelector('.ws-body .fn-thread path')).toBeTruthy());
    expect(screen.getByRole('button', { name: /^Footnote 1:/ }).getAttribute('aria-pressed')).toBe('true');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('the glass box reads every stage: arms, fusion, context, request body, memory', async () => {
    const { container } = mount(fakeSource(), `/app?s=${D.ids.session}&t=${D.ids.turnAnswered}`);
    const gb = screen.getByRole('region', { name: 'Glass box' });
    const table = await within(gb).findByRole('table', { name: /Rank of each leaf/ });
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(within(gb).getByText(/the anchor arm stays silent/)).toBeTruthy();
    expect(within(gb).getByText(/2 of 2 quotes found on their page/)).toBeTruthy();
    expect(gb.querySelector('pre[lang="de"]')?.textContent).toContain(D.QUOTE_ABS1);
    fireEvent.click(within(gb).getByRole('tab', { name: 'Request' }));
    expect(within(gb).getByText(/Bearer ••••••••/)).toBeTruthy();
    expect(within(gb).getByText(/prompt — · completion —/)).toBeTruthy();
    fireEvent.click(within(gb).getByRole('tab', { name: 'Memory' }));
    expect(await within(gb).findByRole('img', { name: /History the next request would carry: not measured yet; compaction line at 70%/ })).toBeTruthy();
    expect(within(gb).getByText(/turns kept in full: 1, 2/)).toBeTruthy();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('Enter sends, the running turn shows its stage, then the answer replaces it', async () => {
    const source = fakeSource();
    mount(source);
    const box = await screen.findByRole('textbox', { name: 'Question' });
    await waitFor(() => expect(box.getAttribute('aria-disabled')).toBeNull());
    fireEvent.change(box, { target: { value: 'Wer trägt Kleinreparaturen?' } });
    fireEvent.keyDown(box, { key: 'Enter', shiftKey: true });
    expect(source.startTurn).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.keyDown(box, { key: 'Enter' });
    });
    expect(source.startTurn).toHaveBeenCalledWith(D.ids.session, { message: 'Wer trägt Kleinreparaturen?', thinking: false });
    expect(await screen.findAllByText('Working: search')).not.toHaveLength(0);
    await waitFor(() => expect(screen.getAllByText('Wer trägt Kleinreparaturen?')).toHaveLength(1), { timeout: 3000 });
    await waitFor(() => expect(screen.queryByText('Working: search')).toBeNull(), { timeout: 3000 });
  });

  it('snapshot mode: asking is off and says why, writes are hidden', async () => {
    mount(fakeSource({ mode: 'snapshot' }));
    const box = await screen.findByRole('textbox', { name: 'Question' });
    expect(box.getAttribute('aria-disabled')).toBe('true');
    expect(box.hasAttribute('readonly')).toBe(true);
    expect(screen.getAllByText('Asking is off in a recorded snapshot').length).toBeGreaterThan(0);
    expect(screen.queryByText('Upload a PDF')).toBeNull();
    expect(screen.getByRole('button', { name: '+ New' }).hasAttribute('disabled')).toBe(true);
    expect(await screen.findByRole('button', { name: /Replay with recorded timings/ })).toBeTruthy();
  });

  it('upload: a non-PDF is refused here, a 413 shows the API message', async () => {
    const source = fakeSource();
    mount(source);
    const input = (await screen.findByLabelText('Upload a PDF')) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(['x'], 'notes.txt', { type: 'text/plain' })] } });
    expect(await screen.findByText('Only PDF files can be uploaded.')).toBeTruthy();
    expect(source.upload).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.change(input, { target: { files: [new File(['%PDF'], 'big.pdf', { type: 'application/pdf' })] } });
    });
    expect(await screen.findByText('The file is larger than the upload limit.')).toBeTruthy();
  });

  it('switching to Cloud with uploads asks first; delete asks first', async () => {
    const source = fakeSource();
    mount(source);
    await screen.findByText('Mietvertrag_Mueller.pdf');
    fireEvent.click(screen.getByRole('radio', { name: 'Cloud · NVIDIA' }));
    expect(screen.getByText(/sends the selected passages of them to NVIDIA/)).toBeTruthy();
    expect(source.patchSession).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Switch to Cloud' }));
    await waitFor(() => expect(source.patchSession).toHaveBeenCalledWith(D.ids.session, { provider: 'nvidia' }));
    expect(screen.getByText('Cloud · this turn’s request goes to NVIDIA')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /^Delete session/ }));
    expect(screen.getByText(/with its documents, turns and key/)).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Delete for good' }));
    });
    expect(source.deleteSession).toHaveBeenCalledWith(D.ids.session);
  });

  it('a document chip opens its ingest trace in the glass box', async () => {
    mount(fakeSource());
    fireEvent.click(await screen.findByRole('button', { name: /Ingest trace:\s*Mietvertrag_Mueller\.pdf/ }));
    const gb = screen.getByRole('region', { name: 'Glass box' });
    expect(await within(gb).findByText('Ingest · Mietvertrag_Mueller.pdf')).toBeTruthy();
    expect(within(gb).getByText('triage')).toBeTruthy();
  });
});
