/** Poll until a value is final (a turn, a document's ingest), with gentle backoff, a timeout and abort. */
import { ApiError } from './errors';
import { FINAL_TURN_STATUSES } from './schemas';

export interface PollOptions {
  intervalMs?: number;
  /** Multiplier per attempt (1 = fixed interval). */
  backoff?: number;
  maxIntervalMs?: number;
  timeoutMs?: number;
  signal?: AbortSignal;
  /** Injected for tests. */
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>;
  now?: () => number;
}

const defaultSleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal?.addEventListener(
      'abort',
      () => {
        clearTimeout(t);
        reject(new ApiError('aborted', 'Polling was cancelled.'));
      },
      { once: true },
    );
  });

export async function poll<T>(load: (signal?: AbortSignal) => Promise<T>, isDone: (value: T) => boolean, opts: PollOptions = {}): Promise<T> {
  const { intervalMs = 400, backoff = 1.25, maxIntervalMs = 2000, timeoutMs = 180_000, signal } = opts;
  const sleep = opts.sleep ?? defaultSleep;
  const now = opts.now ?? Date.now;
  const start = now();
  let wait = intervalMs;
  for (;;) {
    if (signal?.aborted) throw new ApiError('aborted', 'Polling was cancelled.');
    const value = await load(signal);
    if (isDone(value)) return value;
    if (now() - start + wait > timeoutMs) throw new ApiError('timeout', 'Still running after the polling time limit.');
    await sleep(wait, signal);
    wait = Math.min(maxIntervalMs, Math.round(wait * backoff));
  }
}

export const isFinalTurn = (t: { status: string }) => (FINAL_TURN_STATUSES as readonly string[]).includes(t.status);
export const isFinalDocument = (d: { status: string }) => d.status === 'ready' || d.status === 'failed';
