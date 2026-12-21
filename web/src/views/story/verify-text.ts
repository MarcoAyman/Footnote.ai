/** Pure helpers for the story's verifier and counter-example (unit-tested). */

/** Index of the first character where `a` and `b` differ, or -1 when they are identical. */
export function firstMismatch(a: string, b: string): number {
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) if (a[i] !== b[i]) return i;
  return a.length === b.length ? -1 : n;
}

/** Split `text` around the word that contains index `at`: [before, word, after]. */
export function wordAt(text: string, at: number): [string, string, string] {
  if (at < 0 || at >= text.length) return [text, '', ''];
  const start = text.lastIndexOf(' ', at) + 1;
  const space = text.indexOf(' ', at);
  const end = space === -1 ? text.length : space;
  return [text.slice(0, start), text.slice(start, end), text.slice(end)];
}

/** Bold markup used in the step texts: `**phrase**` → alternating plain and bold parts (odd indexes are bold). */
export function boldParts(text: string): string[] {
  return text.split('**');
}
