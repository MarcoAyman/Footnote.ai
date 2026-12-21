import { describe, expect, it } from 'vitest';
import { isFinalTurn, poll } from './poll';

const noSleep = async () => undefined;

describe('poll', () => {
  it('stops at the first final value', async () => {
    const statuses = ['running', 'running', 'answered'];
    let i = 0;
    const out = await poll(async () => ({ status: statuses[i++] ?? 'answered' }), isFinalTurn, { sleep: noSleep });
    expect(out.status).toBe('answered');
    expect(i).toBe(3);
  });

  it('times out with a timeout ApiError', async () => {
    let t = 0;
    await expect(poll(async () => ({ status: 'running' }), isFinalTurn, { sleep: noSleep, now: () => (t += 1000), timeoutMs: 3000 })).rejects.toMatchObject({ code: 'timeout' });
  });

  it('stops when aborted', async () => {
    const ctl = new AbortController();
    ctl.abort();
    await expect(poll(async () => ({ status: 'running' }), isFinalTurn, { signal: ctl.signal })).rejects.toMatchObject({ code: 'aborted' });
  });

  it('knows the final turn statuses', () => {
    expect(['answered', 'partial', 'refused', 'failed'].every((s) => isFinalTurn({ status: s }))).toBe(true);
    expect(isFinalTurn({ status: 'running' })).toBe(false);
  });
});
