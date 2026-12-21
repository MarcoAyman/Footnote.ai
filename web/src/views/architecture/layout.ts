/** Pure geometry for the pipeline diagram (unit-tested): where each stage sits, and the connectors between them. */
import { pipelines, type Stage } from '../../content/architecture';

export type Mode = 'ollama' | 'nvidia';

export interface Placed {
  stage: Stage;
  x: number;
  y: number;
  w: number;
  h: number;
  /** Wide layout: code above a two-line name. Narrow: code and name on one row. */
  wide: boolean;
}

export interface Layout {
  width: number;
  height: number;
  nodes: Placed[];
  labels: Array<{ text: string; x: number; y: number }>;
  rails: string[];
  store: { d: string; text: string; lx: number; ly: number } | null;
  refuse: { paths: string[]; text: string; lx: number; ly: number } | null;
}

/** Split a stage name for the two-line node label: "Fetch + verify" → ["Fetch", "+ verify"], "Search · three arms" → ["Search", "three arms"]. */
export function nameLines(name: string): string[] {
  const at = name.search(/ [·+] /);
  if (at < 0) return [name];
  const rest = name.slice(at + 1);
  return [name.slice(0, at), rest.startsWith('·') ? rest.slice(2) : rest];
}

/** Where a stage runs, in words (never colour alone). */
export function runsText(stage: Stage, mode: Mode): string {
  const r = pipelines.runs;
  if (stage.code === 'I7') return r.embedder;
  if (stage.where === 'store') return r.store;
  if (stage.where === 'model') return mode === 'nvidia' ? r.modelCloud : r.modelLocal;
  return r.local;
}

const cx = (p: Placed) => p.x + p.w / 2;

/** Wide: two rows (ingestion over query), the store link from I8 to the search, and the refusal exits to Q9. Narrow: one column. */
export function layoutPipelines(ing: Stage[], qry: Stage[], narrow: boolean): Layout {
  if (narrow) {
    const W = 360;
    const h = 34;
    const step = 42;
    const nodes: Placed[] = [];
    const rails: string[] = [];
    const col = (list: Stage[], y0: number) => {
      list.forEach((stage, i) => {
        const p = { stage, x: 0, y: y0 + i * step, w: W, h, wide: false };
        if (i > 0) rails.push(`M 24 ${p.y - (step - h)} V ${p.y - 1}`);
        nodes.push(p);
      });
      return y0 + (list.length - 1) * step + h;
    };
    const ingEnd = col(ing, 26);
    const qy = ingEnd + 42;
    const qEnd = col(qry, qy);
    return {
      width: W,
      height: qEnd + 4,
      nodes,
      labels: [
        { text: pipelines.ingestLabel, x: 0, y: 14 },
        { text: pipelines.queryLabel, x: 0, y: qy - 12 },
      ],
      rails,
      store: null,
      refuse: null,
    };
  }

  const W = 1100;
  const h = 52;
  const iy = 28;
  const qy = 186;
  const iw = 96;
  const qw = 88;
  const ingNodes = ing.map((stage, i) => ({ stage, x: i * (W / ing.length) + 1, y: iy, w: iw, h, wide: true }));
  const qNodes = qry.map((stage, i) => ({ stage, x: i * (W / qry.length) + 1, y: qy, w: qw, h, wide: true }));
  const rails: string[] = [];
  for (const row of [ingNodes, qNodes]) {
    for (let i = 1; i < row.length; i++) {
      const a = row[i - 1] as Placed;
      const b = row[i] as Placed;
      rails.push(`M ${a.x + a.w} ${a.y + h / 2} H ${b.x - 2}`);
    }
  }
  const by = (code: string) => [...ingNodes, ...qNodes].find((p) => p.stage.code === code);
  const i8 = by('I8');
  const q3 = by('Q3');
  const q2 = by('Q2');
  const q4 = by('Q4');
  const q9 = by('Q9');
  // the store link enters Q3 near its right edge, clear of the query label
  const sx = q3 ? q3.x + q3.w - 14 : 0;
  const store = i8 && q3 ? { d: `M ${cx(i8)} ${iy + h} V 132 H ${sx} V ${qy - 2}`, text: 'Postgres: ciphertext, vectors, anchors → read by the three arms', lx: sx + 10, ly: 126 } : null;
  const ry = qy + h + 26;
  const refuse =
    q2 && q4 && q9
      ? {
          paths: [`M ${cx(q2)} ${qy + h} V ${ry}`, `M ${cx(q4)} ${qy + h} V ${ry}`, `M ${cx(q2)} ${ry} H ${cx(q9)} V ${qy + h + 2}`],
          text: 'refused by code: no model is called',
          lx: cx(q2) + 8,
          ly: ry + 16,
        }
      : null;
  return {
    width: W,
    height: ry + 24,
    nodes: [...ingNodes, ...qNodes],
    labels: [
      { text: pipelines.ingestLabel, x: 0, y: 14 },
      { text: pipelines.queryLabel, x: 0, y: qy - 20 },
    ],
    rails,
    store,
    refuse,
  };
}
