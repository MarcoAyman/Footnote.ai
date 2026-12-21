import { describe, expect, it } from 'vitest';
import * as D from '../../mocks/data';
import { germanQuote, parseAnswer, printedFootnotes } from './answer-model';

const cites = D.turnAnswered.citations;

describe('answer model', () => {
  it('splits the rendered answer at each run of markers and prints first-use quotes', () => {
    const paras = parseAnswer(D.turnAnswered.answer, cites);
    expect(paras.map((p) => p.marks)).toEqual([[1], [2]]);
    expect(paras[0]?.text).toMatch(/^The tenant can terminate/);
    expect(paras[0]?.firstQuotes.map((c) => c.n)).toEqual([1]);
  });

  it('keeps several markers together, quotes each citation once, and keeps trailing text', () => {
    const paras = parseAnswer('A. [1][2] B. [1] C.', cites);
    expect(paras.map((p) => [p.text, p.marks])).toEqual([
      ['A.', [1, 2]],
      ['B.', [1]],
      ['C.', []],
    ]);
    expect(paras[1]?.firstQuotes).toEqual([]);
  });

  it('never quotes or prints an unverified citation', () => {
    const struck = [{ ...cites[0]!, verified: false }, cites[1]!];
    expect(parseAnswer('A. [1] B. [2]', struck)[0]?.firstQuotes).toEqual([]);
    expect(printedFootnotes(struck).map((c) => c.n)).toEqual([2]);
  });

  it('handles empty answers and German quotation marks', () => {
    expect(parseAnswer(null, cites)).toEqual([]);
    expect(parseAnswer('   ', cites)).toEqual([]);
    expect(germanQuote('Jede Kündigung')).toBe('„Jede Kündigung“');
    expect(germanQuote('„schon“')).toBe('„schon“');
  });
});
