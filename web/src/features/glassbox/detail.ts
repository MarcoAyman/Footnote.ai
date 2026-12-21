/**
 * Safe readers for stage `detail` payloads. The API fixes each query stage's detail shape (retrieve/model.py:
 * IntakeDetail … StoreDetail) but the web schema keeps `detail` an open record, so the glass box reads fields
 * defensively: a missing or unexpected field renders as "—", never as a crash.
 */
import type { Citation, StageRecord, Turn } from '../../api/schemas';
import type { StageRowStatus } from '../../design/primitives';
import { workspaceCopy } from '../../content/workspace';

export type StageSpec = (typeof workspaceCopy.queryStages)[number];

export type Rec = Record<string, unknown>;

export const obj = (x: unknown): Rec | null => (x && typeof x === 'object' && !Array.isArray(x) ? (x as Rec) : null);
export const arr = (x: unknown): unknown[] => (Array.isArray(x) ? x : []);
export const str = (x: unknown): string | null => (typeof x === 'string' ? x : null);
export const num = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null);
export const recs = (x: unknown): Rec[] => arr(x).map(obj).filter((r): r is Rec => r !== null);

/** A number with thousands separators, or the dash when not measured. */
export const fmt = (x: unknown): string => {
  const n = num(x);
  return n === null ? '—' : n.toLocaleString('en-US');
};

export const stageByName = (turn: Turn | null | undefined, name: string): StageRecord | undefined => turn?.stages.find((s) => s.name === name);
export const detailOf = (turn: Turn | null | undefined, name: string): Rec | null => obj(stageByName(turn, name)?.detail);

/** chunk id → a readable label (anchor), from the turn's passages and citations; falls back to the id. */
export function chunkLabels(turn: Turn | null | undefined): Map<string, string> {
  const m = new Map<string, string>();
  for (const p of recs(detailOf(turn, 'select')?.passages)) {
    const label = str(p.anchor_label) ?? str(p.trail);
    const id = str(p.chunk_id);
    if (id && label) m.set(id, label);
    for (const leaf of arr(p.leaf_ids)) if (typeof leaf === 'string' && label && !m.has(leaf)) m.set(leaf, label);
  }
  for (const c of turn?.citations ?? []) if (!m.has(c.chunk_id)) m.set(c.chunk_id, c.anchor);
  return m;
}

/** Chunk ids the answer cites (verified only): the glass box marks them as hits. */
export const citedChunks = (citations: Citation[]) => new Set(citations.filter((c) => c.verified).map((c) => c.chunk_id));

/** Pretty JSON for the REQUEST / REPLY blocks; the API already masks Authorization. */
export const json = (x: unknown) => JSON.stringify(x, null, 2);

/** Status of one stage row: the record's status, `running` for the stage in flight, `idle` before it. */
export function rowStatus(turn: Turn | null | undefined, spec: StageSpec, hidden = false): StageRowStatus {
  const rec = stageByName(turn, spec.stage);
  if (rec && !hidden) return rec.status;
  if (turn?.status === 'running' && turn.stage === spec.stage) return 'running';
  return 'idle';
}


/** The stage spec for an API stage name (the list in content/workspace.ts is complete). */
export function specOf(stage: string): StageSpec {
  const s = workspaceCopy.queryStages.find((x) => x.stage === stage);
  if (!s) throw new Error(`unknown query stage ${stage}`);
  return s;
}
