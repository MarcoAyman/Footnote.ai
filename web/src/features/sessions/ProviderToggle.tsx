import { useState } from 'react';
import type { ProviderStatus } from '../../api/schemas';
import { Button, SegmentedToggle, Switch } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { unavailableReason, type ProviderChoice } from './providers';

export interface ProviderToggleProps {
  value: ProviderChoice;
  providers: ProviderStatus[];
  /** The session holds uploads: switching to Cloud asks first. */
  confirmCloud: boolean;
  onChange: (p: ProviderChoice) => void;
}

/** Local · Ollama / Cloud · NVIDIA. An unavailable choice stays visible, disabled, with its reason from `/providers`. */
export function ProviderToggle({ value, providers, confirmCloud, onChange }: ProviderToggleProps) {
  const [asking, setAsking] = useState(false);
  const status = (p: ProviderChoice) => providers.find((x) => x.provider === p);
  const pick = (p: ProviderChoice) => {
    if (p === value) return;
    if (p === 'nvidia' && confirmCloud) return setAsking(true);
    onChange(p);
  };
  const options = (['ollama', 'nvidia'] as const).map((p) => {
    const reason = p === value ? undefined : unavailableReason(status(p));
    return { value: p, label: copy.providerOptions[p], disabled: reason !== undefined, reason };
  });
  return (
    <div>
      <h2 className="t-label">{copy.provider}</h2>
      <SegmentedToggle className="ws-seg" label={copy.provider} value={value} onChange={pick} hint={copy.providerHint[value]} options={options} />
      {asking && (
        <div className="ws-confirm" role="group" aria-label={copy.cloudYes}>
          <p>{copy.cloudConfirm}</p>
          <div className="ws-confirm__row">
            <Button
              variant="seal"
              size="sm"
              autoFocus
              onClick={() => {
                setAsking(false);
                onChange('nvidia');
              }}
            >
              {copy.cloudYes}
            </Button>
            <Button variant="quiet" size="sm" onClick={() => setAsking(false)}>
              {copy.cancel}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The session's thinking switch (reasoning tokens kept apart, never re-sent). */
export function ThinkingSwitch({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return <Switch checked={checked} onChange={onChange} label={copy.thinking} />;
}
