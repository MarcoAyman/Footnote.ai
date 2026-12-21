/** The Local/Cloud toggle options from the reported provider status (unit-tested). */
import type { ProviderStatus } from '../../api/schemas';
import { reasons } from '../../content/architecture';
import { workspaceCopy } from '../../content/workspace';
import type { Mode } from './layout';

const MODES: Mode[] = ['ollama', 'nvidia'];

/** Toggle options from the reported provider status: an unavailable provider stays visible, disabled, with its reason. */
export function providerOptions(list: ProviderStatus[]) {
  return MODES.map((value) => {
    const st = list.find((p) => p.provider === value);
    const off = !!st && !st.available;
    return { value, label: workspaceCopy.providerOptions[value], disabled: off, reason: off && st ? (reasons[st.reason] ?? st.reason) : undefined };
  });
}

