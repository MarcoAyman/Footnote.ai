import { describe, expect, it } from 'vitest';
import { QUOTE_573C_1_1, verifier } from '../../content/story';
import { boldParts, firstMismatch, wordAt } from './verify-text';

describe('verifier helpers', () => {
  it('finds no mismatch in an identical quote', () => {
    expect(firstMismatch(QUOTE_573C_1_1, QUOTE_573C_1_1)).toBe(-1);
  });

  it('finds the first differing character of the paraphrase (Kalendermonats → Monats)', () => {
    const at = firstMismatch(QUOTE_573C_1_1, verifier.counter.quote);
    expect(at).toBeGreaterThan(0);
    expect(QUOTE_573C_1_1.slice(0, at)).toBe(verifier.counter.quote.slice(0, at));
    expect(wordAt(verifier.counter.quote, at)[1]).toBe('Monats');
  });

  it('treats a prefix as a mismatch at its end', () => {
    expect(firstMismatch('abc', 'ab')).toBe(2);
  });

  it('splits around a word, and returns the text whole for an index outside it', () => {
    expect(wordAt('eins zwei drei', 6)).toEqual(['eins ', 'zwei', ' drei']);
    expect(wordAt('eins', -1)).toEqual(['eins', '', '']);
  });

  it('marks **bold** phrases at odd indexes', () => {
    expect(boldParts('a **b** c')).toEqual(['a ', 'b', ' c']);
  });
});
