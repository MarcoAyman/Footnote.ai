/* eslint-disable @typescript-eslint/no-non-null-assertion -- typed-array and fixed-table indexing in hot loops; bounds are guaranteed by the loop headers */
/**
 * DEV-ONLY synthetic fixture for screenshots and layout work (`npm run dev:mock`, then open /corpus?fixture=1).
 * Never bundled in the production build (CorpusView imports it behind `import.meta.env.DEV`). Everything here is
 * generated: it is not the library, not a recorded run, and the page labels it as such.
 */
import type { AtlasQueries, LibraryDocument } from '../../api/schemas';
import { encodeAtlas, type AtlasMeta } from '../../api/atlas-decode';

/** Deterministic pseudo-random numbers (mulberry32) so screenshots do not flicker. */
function rng(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const FAMILIES = ['Fixture A', 'Fixture B', 'Fixture C', 'Fixture D', 'Fixture E', 'Fixture F', 'Fixture G', 'Fixture H', 'Fixture I'];

export function fixtureAtlas() {
  const rand = rng(7);
  const points: { x: number; y: number; family: number; leaf: number }[] = [];
  const centres = FAMILIES.map(() => [0.12 + rand() * 0.76, 0.12 + rand() * 0.76] as const);
  for (let i = 0; i < 6000; i++) {
    const family = i % FAMILIES.length;
    const [cx, cy] = centres[family]!;
    const spread = 0.05 + (family % 3) * 0.025;
    const g = () => (rand() + rand() + rand() - 1.5) * spread * 2;
    points.push({ x: Math.min(1, Math.max(0, cx + g())), y: Math.min(1, Math.max(0, cy + g())), family, leaf: i });
  }
  const meta: AtlasMeta = { version: 1, count: points.length, families: FAMILIES.map((name, id) => ({ id, name })) };
  return { buffer: encodeAtlas(points, FAMILIES.length), meta };
}

export function fixtureQueries(): AtlasQueries {
  return {
    placeholder: false,
    queries: [
      { id: 'fixture-q1', question: 'Synthetic question one, placed near family A.', xy: [0.3, 0.4], neighbours: [] },
      { id: 'fixture-q2', question: 'Synthetic question two, placed between families.', xy: [0.6, 0.55], neighbours: [] },
    ],
  } as AtlasQueries;
}

export function fixtureLibrary(): LibraryDocument[] {
  const rand = rng(3);
  const licences = ['amtliches Werk, § 5 UrhG', 'amtliches Werk, § 5 UrhG', 'CC BY-SA 4.0', 'urheberrechtlich geschützt'];
  return Array.from({ length: 24 }, (_, i) => {
    const licence = licences[i % licences.length]!;
    const fetchOnly = licence.startsWith('urheber');
    const pages = 4 + Math.floor(rand() * 120);
    return {
      id: `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`,
      name: `FIXTURE_${String(i + 1).padStart(2, '0')}.pdf`,
      file: `FIXTURE_${String(i + 1).padStart(2, '0')}.pdf`,
      title: `Synthetic document ${i + 1}`,
      family: FAMILIES[i % FAMILIES.length]!,
      language: 'de',
      licence,
      redistributable: fetchOnly ? 'no' : licence.startsWith('CC') ? 'open-licence' : 'yes',
      source_url: fetchOnly ? 'https://example.org/source' : null,
      pages,
      lanes: { text: pages - (i % 5 === 0 ? 3 : 0), ...(i % 5 === 0 ? { ocr: 3 } : {}) },
      drift: i % 7 === 0 ? 0.012 : null,
      searchable: i % 11 !== 0,
    } as LibraryDocument;
  });
}
