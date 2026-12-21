import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ApiError, isApiError } from './errors';

export type Resource<T> =
  | { status: 'loading'; data?: undefined; error?: undefined; reload: () => void }
  | { status: 'ready'; data: T; error?: undefined; reload: () => void }
  | { status: 'error'; data?: undefined; error: ApiError; reload: () => void };

type Settled<T> = { tag: string; status: 'ready'; data: T } | { tag: string; status: 'error'; error: ApiError };

/**
 * Load once per `key` (and on reload), cancel on unmount or key change. Errors are always ApiError, so views render
 * them with one ErrorState. Pass `key = null` to stay idle (reported as loading).
 */
export function useResource<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Resource<T> {
  const loader = useRef(load);
  useLayoutEffect(() => {
    loader.current = load;
  });
  const [nonce, setNonce] = useState(0);
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const tag = `${key}#${nonce}`;

  useEffect(() => {
    if (key === null) return;
    const ctl = new AbortController();
    loader.current(ctl.signal).then(
      (data) => !ctl.signal.aborted && setSettled({ tag, status: 'ready', data }),
      (e: unknown) => {
        if (ctl.signal.aborted) return;
        setSettled({ tag, status: 'error', error: isApiError(e) ? e : new ApiError('bad_response', 'Something unexpected went wrong.', 0, null, String(e)) });
      },
    );
    return () => ctl.abort();
  }, [key, tag]);

  if (!settled || settled.tag !== tag) return { status: 'loading', reload };
  return settled.status === 'ready' ? { status: 'ready', data: settled.data, reload } : { status: 'error', error: settled.error, reload };
}
