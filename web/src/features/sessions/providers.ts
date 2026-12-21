import type { ProviderStatus } from '../../api/schemas';
import { workspaceCopy as copy } from '../../content/workspace';

export type ProviderChoice = 'ollama' | 'nvidia';

/** Reasons that make a provider unusable now. `paused` (no probe while an ingest runs) and `throttled` do not. */
const HARD: ReadonlySet<string> = new Set(['no_key', 'key_invalid', 'retired', 'model_missing', 'digest_mismatch', 'unavailable', 'bad_request']);

/** Why a provider cannot be chosen now, in words; undefined when it can. */
export function unavailableReason(p: ProviderStatus | undefined): string | undefined {
  if (!p || p.available || !HARD.has(p.reason)) return undefined;
  return copy.providerReason[p.reason];
}
