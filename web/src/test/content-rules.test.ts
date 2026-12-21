import { describe, expect, it } from 'vitest';
import * as architecture from '../content/architecture';
import * as corpus from '../content/corpus';
import * as proof from '../content/proof';
import * as site from '../content/site';
import * as story from '../content/story';
import * as workspace from '../content/workspace';

/** Lives outside src/content/ so `make honesty` (which greps that folder) does not trip on the banned words listed here. */

/** Every string in a content module, recursively. */
function strings(x: unknown): string[] {
  if (typeof x === 'string') return [x];
  if (Array.isArray(x)) return x.flatMap(strings);
  if (x && typeof x === 'object') return Object.values(x).flatMap(strings);
  return [];
}

const all = [architecture, corpus, proof, site, story, workspace].flatMap(strings);

describe('content rules (mirror of make honesty)', () => {
  it('makes none of the banned claims', () => {
    const banned = [/\bproduction\b/i, /\bdeployed\b/i, /\bcustomers\b/i, /enterprise-grade/i];
    expect(all.filter((s) => banned.some((re) => re.test(s)))).toEqual([]);
  });

  it('never carries the retired numbers of the old prototype', () => {
    const old = ['0.84', '66/66', '13/13'];
    expect(all.filter((s) => old.some((o) => s.includes(o)))).toEqual([]);
  });

  it('has nine whys, each with a proof pointer', () => {
    expect(story.whys).toHaveLength(9);
    expect(story.whys.every((w) => w.proof.length > 10)).toBe(true);
  });

  it('quotes the real § 573c Abs. 1 S. 1 sentence the page carries', () => {
    const page = JSON.stringify(story.page178);
    expect(page).toContain(story.QUOTE_573C_1_1);
  });
});
