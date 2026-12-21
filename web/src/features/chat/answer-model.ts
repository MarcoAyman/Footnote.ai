/**
 * Pure helpers for the commentary: split a rendered answer into cited paragraphs and decide which quotes and
 * footnotes print. The API renders backed sentences joined by spaces, each followed by its cites as "[n]" (answer/
 * render.py), so a paragraph is the text up to and including one run of markers.
 */
import type { Citation } from '../../api/schemas';

export interface AnswerParagraph {
  text: string;
  /** Footnote numbers in the order they follow this paragraph. */
  marks: number[];
  /** Verified citations cited here for the first time: their quotes print under the paragraph. */
  firstQuotes: Citation[];
}

const MARK_RUN = /((?:\s*\[\d+\])+)/;

export function parseAnswer(answer: string | null | undefined, citations: Citation[]): AnswerParagraph[] {
  if (!answer?.trim()) return [];
  const byN = new Map(citations.map((c) => [c.n, c]));
  const seen = new Set<number>();
  const out: AnswerParagraph[] = [];
  const parts = answer.split(MARK_RUN);
  for (let i = 0; i < parts.length; i += 2) {
    const text = (parts[i] ?? '').trim();
    const marks = [...(parts[i + 1] ?? '').matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1]));
    if (!text && !marks.length) continue;
    const firstQuotes: Citation[] = [];
    for (const n of marks) {
      const c = byN.get(n);
      if (c?.verified && !seen.has(n)) firstQuotes.push(c);
      seen.add(n);
    }
    const prev = out.at(-1);
    if (!text && prev) {
      prev.marks.push(...marks);
      prev.firstQuotes.push(...firstQuotes);
    } else out.push({ text, marks, firstQuotes });
  }
  return out;
}

/** Only verified citations print as footnotes; unverified ones are struck in the text and never printed. */
export const printedFootnotes = (citations: Citation[]) => citations.filter((c) => c.verified).sort((a, b) => a.n - b.n);

/** German quotes in German quotation marks, unless the quote already carries them. */
export const germanQuote = (q: string) => (/^[„"]/.test(q) ? q : `„${q}“`);
