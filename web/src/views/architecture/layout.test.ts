import { describe, expect, it } from 'vitest';
import { ingestion, query } from '../../content/architecture';
import { layoutPipelines, nameLines, runsText } from './layout';
import { providerOptions } from './providers';

describe('pipeline diagram geometry', () => {
  it('places every stage, I0–I9 and Q0–Q10, in both layouts', () => {
    expect(ingestion.map((s) => s.code)).toEqual(['I0', 'I1', 'I2', 'I3', 'I4', 'I5', 'I6', 'I7', 'I8', 'I9']);
    expect(query.map((s) => s.code)).toEqual(['Q0', 'Q1', 'Q2', 'Q3', 'Q4', 'Q5', 'Q6', 'Q7', 'Q8', 'Q9', 'Q10']);
    for (const narrow of [false, true]) {
      const L = layoutPipelines(ingestion, query, narrow);
      expect(L.nodes).toHaveLength(21);
      expect(L.nodes.every((p) => p.x >= 0 && p.x + p.w <= L.width + 1 && p.y + p.h <= L.height)).toBe(true);
    }
  });

  it('wide: no two nodes overlap; the store link and the refusal exits exist', () => {
    const L = layoutPipelines(ingestion, query, false);
    for (const a of L.nodes)
      for (const b of L.nodes) if (a !== b) expect(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y).toBe(true);
    expect(L.store).not.toBeNull();
    expect(L.refuse?.paths).toHaveLength(3);
  });

  it('splits names for the two-line label', () => {
    expect(nameLines('Fetch + verify')).toEqual(['Fetch', '+ verify']);
    expect(nameLines('Search · three arms')).toEqual(['Search', 'three arms']);
    expect(nameLines('Chunk')).toEqual(['Chunk']);
  });

  it('says where a stage runs: model stages follow the switch, the embedder never does', () => {
    const q7 = query.find((s) => s.code === 'Q7');
    const i7 = ingestion.find((s) => s.code === 'I7');
    expect(q7 && runsText(q7, 'nvidia')).toMatch(/NVIDIA/);
    expect(q7 && runsText(q7, 'ollama')).toMatch(/this machine/);
    expect(i7 && runsText(i7, 'nvidia')).toMatch(/both modes/);
  });
});

describe('provider toggle options', () => {
  const base = { chat_model: null, context_tokens: 0, assumed: true, retired: [], probed_at: null, full: false };
  it('keeps both choices enabled without a status, and disables an unavailable one with its reason', () => {
    expect(providerOptions([]).every((o) => !o.disabled)).toBe(true);
    const opts = providerOptions([
      { ...base, provider: 'ollama', available: true, reason: 'ok' },
      { ...base, provider: 'nvidia', available: false, reason: 'no_key' },
    ]);
    expect(opts.find((o) => o.value === 'ollama')?.disabled).toBe(false);
    expect(opts.find((o) => o.value === 'nvidia')).toMatchObject({ disabled: true, reason: 'no API key is set' });
  });
});
