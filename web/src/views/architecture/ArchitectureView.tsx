import { useState } from 'react';
import { SegmentedToggle } from '../../design/primitives';
import { archHead, limits, neverLeaves, nodes, outside, wire } from '../../content/architecture';
import { workspaceCopy } from '../../content/workspace';
import { useTitle } from '../../app/useTitle';
import './architecture.css';

type Mode = 'ollama' | 'nvidia';

/** Architecture (route `/architecture`). P5a shell: the machine, the wire, the outside, and the honest limits. */
export default function ArchitectureView() {
  useTitle('Architecture');
  const [mode, setMode] = useState<Mode>('ollama');
  const w = mode === 'ollama' ? wire.local : wire.cloud;
  return (
    <div className="wrap arch-view" data-provider={mode}>
      <div className="view-head view-head__row">
        <div>
          <h1 className="t-h2">
            {archHead.title.lead} <em>{archHead.title.em}</em>
          </h1>
          <p className="t-body">{archHead.intro}</p>
        </div>
        <SegmentedToggle
          className="arch-toggle"
          label="Where the model runs"
          value={mode}
          onChange={setMode}
          options={[
            { value: 'ollama', label: workspaceCopy.providerOptions.ollama },
            { value: 'nvidia', label: workspaceCopy.providerOptions.nvidia },
          ]}
        />
      </div>
      <div className="arch">
        <div className="machine" aria-label={archHead.machine} role="group">
          <span className="machine__label">{archHead.machine}</span>
          {nodes.map((n) => (
            <div key={n.id} className={['node', 'encrypted' in n && n.encrypted ? 'node--enc' : '', 'llm' in n && n.llm ? 'node--llm' : ''].join(' ')}>
              <b>{n.title}</b>
              {n.text}
              <code>{n.code}</code>
            </div>
          ))}
          <div className="node node--wide">
            <b>{neverLeaves.title}</b>
            {neverLeaves.items.map((i) => (
              <span key={i}>{i}</span>
            ))}
          </div>
        </div>
        <div className="wire" aria-live="polite">
          <p>
            <b>{w.title}</b>
            {w.text}
          </p>
        </div>
        <div className="outside">
          <b>{outside.title}</b>
          {mode === 'ollama' ? outside.local : outside.cloud}
        </div>
      </div>
      <div className="arch-foot">
        {limits.map((l) => (
          <p key={l.title}>
            <b>{l.title}</b>
            {l.text}
          </p>
        ))}
      </div>
    </div>
  );
}
