import { forwardRef, useId, useState, type KeyboardEvent } from 'react';
import { Button, Kbd } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';

export interface AskBarProps {
  /** Why asking is off right now (snapshot, compacting, running, no documents); null when it is on. */
  offReason: string | null;
  value: string;
  onChange: (v: string) => void;
  onSend: (message: string) => Promise<void>;
}

/**
 * The ask bar. Enter sends, Shift+Enter starts a new line. When asking is off it stays focusable (read-only) and
 * says why, so a keyboard user hears the reason instead of meeting a dead control.
 */
export const AskBar = forwardRef<HTMLTextAreaElement, AskBarProps>(function AskBar({ offReason, value, onChange, onSend }, ref) {
  const id = useId();
  const [sending, setSending] = useState(false);
  const off = offReason !== null || sending;
  const send = async () => {
    const msg = value.trim();
    if (off || !msg) return;
    setSending(true);
    try {
      await onSend(msg);
    } finally {
      setSending(false);
    }
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  };
  return (
    <div className="ws-askbar" data-off={off || undefined}>
      <label htmlFor={id} className="sr-only">
        {copy.askLabel}
      </label>
      <textarea
        ref={ref}
        id={id}
        rows={2}
        value={value}
        placeholder={offReason ?? copy.ask}
        readOnly={off}
        aria-disabled={off || undefined}
        aria-describedby={`${id}-hint`}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKey}
      />
      <div className="ws-askbar__row">
        <span id={`${id}-hint`} className="ws-dim">
          {offReason ?? copy.askHint}
        </span>
        <span className="ws-askbar__send">
          <Kbd>Enter</Kbd>
          <Button size="sm" variant="primary" disabled={off || !value.trim()} onClick={() => void send()}>
            {copy.askSend}
          </Button>
        </span>
      </div>
    </div>
  );
});

/** Suggested first questions: a click puts the question in the ask bar. */
export function SuggestedQuestions({ onPick }: { onPick: (q: string) => void }) {
  return (
    <div className="ws-suggest" role="group" aria-label={copy.suggested}>
      <span className="t-label">{copy.suggested}</span>
      {copy.suggestions.map((q) => (
        <button key={q} type="button" className="ws-suggest__q" onClick={() => onPick(q)}>
          {q}
        </button>
      ))}
    </div>
  );
}
