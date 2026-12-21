import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react';
import { cx } from './cx';

export interface ToggleOption<V extends string> {
  value: V;
  label: ReactNode;
  /** Unavailable choices stay visible, disabled, with the reason written below (never a silent hide). */
  disabled?: boolean;
  reason?: string;
}

export interface SegmentedToggleProps<V extends string> {
  options: ToggleOption<V>[];
  value: V;
  onChange: (value: V) => void;
  /** Accessible name of the radio group, e.g. "Where the model runs". */
  label: string;
  /** Visible helper line under the control (e.g. what the current choice means). */
  hint?: ReactNode;
  className?: string;
}

/** A segmented radio group (Local · Ollama / Cloud · NVIDIA). Arrow keys move and select; disabled options are skipped. */
export function SegmentedToggle<V extends string>({ options, value, onChange, label, hint, className }: SegmentedToggleProps<V>) {
  const hintId = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const enabled = options.filter((o) => !o.disabled);
  const reasons = options.filter((o) => o.disabled && o.reason);

  const onKey = (e: KeyboardEvent) => {
    const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
    if (!step || enabled.length === 0) return;
    e.preventDefault();
    const at = enabled.findIndex((o) => o.value === value);
    const next = enabled[(at + step + enabled.length) % enabled.length];
    if (next) {
      onChange(next.value);
      refs.current[next.value]?.focus();
    }
  };

  return (
    <div className={className}>
      <div className="fn-seg" role="radiogroup" aria-label={label} aria-describedby={hint || reasons.length ? hintId : undefined}>
        {options.map((o) => (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[o.value] = el;
            }}
            type="button"
            role="radio"
            aria-checked={o.value === value}
            tabIndex={o.value === value ? 0 : -1}
            disabled={o.disabled}
            className="fn-seg__opt"
            onClick={() => onChange(o.value)}
            onKeyDown={onKey}
          >
            {o.label}
          </button>
        ))}
      </div>
      {(hint || reasons.length > 0) && (
        <div id={hintId} className="fn-seg-reason">
          {hint}
          {reasons.map((o) => (
            <p key={o.value}>
              {typeof o.label === 'string' ? o.label : o.value} unavailable: {o.reason}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

export interface SwitchProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: ReactNode;
  disabled?: boolean;
  className?: string;
}

/** An on/off switch (e.g. "Thinking"). Writes its state next to the track: never colour alone. */
export function Switch({ checked, onChange, label, disabled, className }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      className={cx('fn-switch', className)}
      onClick={() => onChange(!checked)}
    >
      <span className="fn-switch__track" aria-hidden="true">
        <span className="fn-switch__thumb" />
      </span>
      <span>{label}</span>
      <span className="fn-switch__state" aria-hidden="true">
        {checked ? 'on' : 'off'}
      </span>
    </button>
  );
}
