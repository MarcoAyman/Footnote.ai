/**
 * The story's scroll motion (GSAP ScrollTrigger, loaded lazily inside the story chunk). It never moves layout and
 * never decides what is shown: `data-step` does that. It only scrubs CSS variables from 0 to 1 while a step scrolls
 * by (`--scan`, `--strike`, `--grow`, `--cut`, `--typed`, `--v`, `--link`, `--rail`), plus the arms' reach and the
 * verifier's character count. Every variable defaults to 1 in CSS, so without this module (reduced motion, or the
 * import failing) each step is drawn in its end state.
 */

/** True when the reader asked for less motion; then this module is never loaded. */
export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

export async function startStoryMotion(root: HTMLElement): Promise<() => void> {
  const [{ gsap }, { ScrollTrigger }] = await Promise.all([import('gsap'), import('gsap/ScrollTrigger')]);
  gsap.registerPlugin(ScrollTrigger);

  const stage = root.querySelector<HTMLElement>('.stage');
  const list = root.querySelector<HTMLElement>('.steps');
  const li = (id: string) => root.querySelector<HTMLElement>(`.steps li[data-id="${id}"]`);
  if (!stage || !list) return () => {};

  /** Scrub one CSS variable on `target` from 0 to 1 while the step's text scrolls through the middle band. */
  const scrubVar = (target: Element, name: string, trigger: Element | null, start = 'top 62%', end = 'center 46%') => {
    if (!trigger) return;
    gsap.fromTo(target, { [name]: 0 }, { [name]: 1, ease: 'none', scrollTrigger: { trigger, start, end, scrub: 0.5 } });
  };

  const ctx = gsap.context(() => {
    // the reading rail in the margin of the step list
    scrubVar(list, '--rail', list, 'top 50%', 'bottom 50%');

    // Rn. 1 – 4: ingestion on the sheet
    scrubVar(stage, '--scan', li('triage'), 'top 90%', 'center 40%');
    scrubVar(stage, '--strike', li('furniture'));
    scrubVar(stage, '--grow', li('tree'));
    scrubVar(stage, '--cut', li('leaves'));

    // Rn. 5: the three arms reach the fusion
    const reach = stage.querySelector('.arms__reach');
    if (reach) {
      gsap.fromTo(reach, { attr: { width: 0 } }, { attr: { width: 100 }, ease: 'none', scrollTrigger: { trigger: li('arms'), start: 'top 62%', end: 'center 46%', scrub: 0.5 } });
    }
    scrubVar(stage, '--fuse', li('arms'), 'top 50%', 'center 40%');

    // Rn. 6: the reply is written line by line
    scrubVar(stage, '--typed', li('write'));

    // Rn. 7: the verifier counts the characters, the mark on the page fills with them
    const verify = li('verify');
    const chars = [...root.querySelectorAll<HTMLElement>('.verify .c')];
    const count = root.querySelector<HTMLElement>('.verify .vnum');
    const box = root.querySelector<HTMLElement>('.verify');
    if (verify && chars.length && count && box) {
      const total = chars.length;
      let shown = -1;
      const paint = (p: number) => {
        const n = Math.round(p * total);
        if (n === shown) return;
        shown = n;
        chars.forEach((c, i) => c.classList.toggle('ok', i < n));
        count.textContent = String(n);
        box.classList.toggle('is-done', n === total);
        stage.style.setProperty('--v', String(p));
      };
      ScrollTrigger.create({ trigger: verify, start: 'top 60%', end: 'center 42%', scrub: 0.4, onUpdate: (self) => paint(self.progress), onRefresh: (self) => paint(self.progress) });
    }

    // the whys: each proof is linked to its claim as it arrives
    for (const why of root.querySelectorAll('.why')) scrubVar(why, '--link', why, 'top 88%', 'top 58%');

    // the preface points and the hero thread need no scrub: they rise once
    gsap.from(root.querySelectorAll('.preface__pt'), { y: 18, autoAlpha: 0, duration: 0.7, ease: 'power3.out', stagger: 0.12, scrollTrigger: { trigger: root.querySelector('.preface'), start: 'top 75%', once: true } });
  }, root);

  let live = true;
  void document.fonts?.ready.then(() => live && ScrollTrigger.refresh());
  return () => {
    live = false;
    ctx.revert();
  };
}
