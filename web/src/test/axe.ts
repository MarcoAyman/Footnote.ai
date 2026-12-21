import axe from 'axe-core';

/**
 * Run axe on a rendered fragment. Contrast is checked in the browser (Playwright), not in jsdom (no layout);
 * `region` is a page-level rule that a lone component cannot satisfy.
 */
export async function axeViolations(node: Element) {
  const res = await axe.run(node, { rules: { 'color-contrast': { enabled: false }, region: { enabled: false } } });
  return res.violations.map((v) => `${v.id}: ${v.nodes.length} node(s)`);
}
