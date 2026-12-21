// Bundle budget (plan 11.4): the story route may load at most 180 KB of gzipped JS.
// Reads the Vite manifest, follows static imports from the entry and the story view chunk, gzips each file once.
// `lazy` chunks also count what they load with dynamic import() (the story's GSAP and ScrollTrigger chunks), since the
// route fetches them on first paint; the entry's own dynamic imports (the other routes) are not followed.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { gzipSync } from 'node:zlib';

const DIST = resolve(import.meta.dirname, '..', 'dist');
const BUDGETS = [{ route: '/ (story)', chunks: ['index.html', 'src/views/story/StoryView.tsx'], lazy: ['src/views/story/StoryView.tsx'], limit: 180_000 }];

const manifest = JSON.parse(readFileSync(resolve(DIST, '.vite', 'manifest.json'), 'utf8'));

// Static imports always; with `dynamic`, also this chunk's import() targets (and theirs), never the entry's routes.
function collect(key, seen, dynamic = false, visited = new Set()) {
  const mark = `${dynamic}:${key}`;
  if (visited.has(mark)) return seen;
  visited.add(mark);
  const entry = manifest[key];
  if (!entry) throw new Error(`budget: ${key} is not in the Vite manifest`);
  if (entry.file.endsWith('.js')) seen.add(entry.file);
  for (const imp of entry.imports ?? []) collect(imp, seen, false, visited);
  if (dynamic && !entry.isEntry) for (const imp of entry.dynamicImports ?? []) collect(imp, seen, true, visited);
  return seen;
}

let failed = false;
for (const b of BUDGETS) {
  const files = new Set();
  for (const c of b.chunks) collect(c, files);
  for (const c of b.lazy ?? []) collect(c, files, true);
  let total = 0;
  const rows = [...files].map((f) => {
    const gz = gzipSync(readFileSync(resolve(DIST, f)), { level: 9 }).length;
    total += gz;
    return [f, gz];
  });
  rows.sort((x, y) => y[1] - x[1]);
  for (const [f, gz] of rows) console.log(`  ${(gz / 1000).toFixed(1).padStart(7)} kB  ${f}`);
  const ok = total <= b.limit;
  failed ||= !ok;
  console.log(`budget ${b.route}: ${(total / 1000).toFixed(1)} kB of ${(b.limit / 1000).toFixed(0)} kB gzipped JS ${ok ? 'OK' : 'OVER'}`);
}
process.exit(failed ? 1 : 0);
