import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { cx } from './cx';

export interface TabItem {
  id: string;
  label: ReactNode;
  content: ReactNode;
}

export interface TabsProps {
  items: TabItem[];
  /** Accessible name of the tab list. */
  label: string;
  selected?: string;
  defaultSelected?: string;
  onSelect?: (id: string) => void;
  className?: string;
  panelClassName?: string;
}

/** WAI-ARIA tabs: roving tabindex, arrow keys, Home and End; selection follows focus. */
export function Tabs({ items, label, selected, defaultSelected, onSelect, className, panelClassName }: TabsProps) {
  const base = useId();
  const [own, setOwn] = useState(defaultSelected ?? items[0]?.id);
  const current = selected ?? own;
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  const choose = (id: string, focus = false) => {
    if (selected === undefined) setOwn(id);
    onSelect?.(id);
    if (focus) refs.current[id]?.focus();
  };

  const onKey = (e: KeyboardEvent, index: number) => {
    const last = items.length - 1;
    const to = { ArrowRight: index === last ? 0 : index + 1, ArrowLeft: index === 0 ? last : index - 1, Home: 0, End: last }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const item = items[to];
    if (item) choose(item.id, true);
  };

  return (
    <div className={cx('fn-tabs', className)}>
      <div className="fn-tabs__list" role="tablist" aria-label={label}>
        {items.map((t, i) => (
          <button
            key={t.id}
            ref={(el) => {
              refs.current[t.id] = el;
            }}
            type="button"
            role="tab"
            id={`${base}-t-${t.id}`}
            aria-controls={`${base}-p-${t.id}`}
            aria-selected={t.id === current}
            tabIndex={t.id === current ? 0 : -1}
            className="fn-tabs__tab"
            onClick={() => choose(t.id)}
            onKeyDown={(e) => onKey(e, i)}
          >
            {t.label}
          </button>
        ))}
      </div>
      {items.map((t) => (
        <div
          key={t.id}
          role="tabpanel"
          id={`${base}-p-${t.id}`}
          aria-labelledby={`${base}-t-${t.id}`}
          tabIndex={0}
          hidden={t.id !== current}
          className={cx('fn-tabs__panel', panelClassName)}
        >
          {t.id === current && t.content}
        </div>
      ))}
    </div>
  );
}
