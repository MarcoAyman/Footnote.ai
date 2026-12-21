export interface GaugeProps {
  /** Fill, 0..1 of the model window. `null` = not measured yet (shows no fill and says so). */
  value: number | null;
  /** The compaction line, 0..1 (70% by default; a lowered line is labelled by the caller). */
  line?: number;
  lineLabel?: string;
  /** Accessible description of what is measured. */
  label: string;
}

const pct = (x: number) => `${Math.round(Math.min(1, Math.max(0, x)) * 100)}%`;

/** Memory tracker: hatched fill against the model window, dashed seal line where compaction starts. */
export function Gauge({ value, line = 0.7, lineLabel, label }: GaugeProps) {
  const text = `${label}: ${value === null ? 'not measured yet' : pct(value)}; compaction line at ${pct(line)}`;
  return (
    <div className="fn-gauge" role="img" aria-label={text}>
      {value !== null && <i className="fn-gauge__fill" style={{ width: pct(value) }} />}
      <u className="fn-gauge__line" style={{ left: pct(line) }}>
        <span>{lineLabel ?? `${pct(line)} · compact`}</span>
      </u>
    </div>
  );
}
