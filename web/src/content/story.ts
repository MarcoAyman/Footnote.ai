/**
 * Story page copy (route `/`). The page text, quotes, anchors and page number are real: A01_bgb.pdf, PDF page 178.
 * Proof pointers name where each claim is checked; numbers only ever come from `results/latest.json`.
 */

export const QUOTE_573C_1_1 = 'Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig.';

export const hero = {
  title: { lead: 'Nothing without', em: 'a\u00a0source.' },
  lede: {
    before: 'Footnote.ai reads German law PDFs on your own machine and answers ',
    strong: 'only in sentences it can show you on the page',
    after: ': document, PDF page, § anchor, quoted letter by letter. If your documents do not say it, it says so.',
  },
  marginalia: [
    { title: 'Every claim carries a footnote', text: 'The footnote opens the real page with the quote marked.' },
    { title: 'It refuses out loud', text: 'A stamp, and the reason, instead of a confident guess.' },
    { title: 'A glass box, not a black one', text: 'Search, fusion, the exact request, the memory: all readable.' },
  ],
  apparatus: {
    n: 1,
    quote: QUOTE_573C_1_1,
    anchor: '§ 573c Abs. 1 Satz 1 BGB',
    file: 'A01_bgb.pdf',
    page: 178,
    pages: 490,
    verdict: 'found on the page, character for character',
  },
} as const;

export const storySection = {
  title: { lead: 'From a 490-page statute to', em: 'one verified sentence' },
  intro: 'One question, followed through the real text of BGB page 178. Scroll: the page changes as each margin number comes into view.',
};

export interface StoryStep {
  title: string;
  text: string;
  crumb: [string, string];
}

export const steps: StoryStep[] = [
  {
    title: 'The page as it arrives',
    text: 'PDF page 178 of A01_bgb.pdf. The ministry header and the “Seite 178 von 490” line are page furniture. They are recognised and dropped, so they can never be retrieved or quoted.',
    crumb: ['A01_bgb.pdf · page 178', 'as extracted'],
  },
  {
    title: 'The § tree grows',
    text: 'Headings become a tree. Four sections touch this page: the tail of § 573b, then § 573c, § 573d and § 574. The question is about notice periods, so § 573c is the branch that matters.',
    crumb: ['BGB › … › § 573c', 'tree'],
  },
  {
    title: 'Cut at the Absatz, not at a character count',
    text: 'Each Abs. becomes one leaf that carries its path. The same sentence stands word for word in § 573b Abs. 2 and § 573c Abs. 1, and again as the opening of § 573d Abs. 2. Only the § anchor tells them apart.',
    crumb: ['BGB › … › § 573c › Abs. 1', 'leaf'],
  },
  {
    title: 'Verified letter by letter',
    text: 'The model writes a quote and a source marker. Code then compares the quote with the stored leaf, one character at a time. One mismatch and the footnote is not printed.',
    crumb: ['BGB › … › § 573c › Abs. 1 › Satz 1', 'verified'],
  },
];

/** The real text of A01_bgb.pdf, PDF page 178. `{n}` marks cited quotes, `{t}` the same sentence elsewhere. */
export type SheetBlock =
  | { kind: 'furniture'; text: string; foot?: boolean }
  | { kind: 'section'; id: string; label: string; items: Array<{ kind: 'h' | 'a' | 'note'; text: string; abs?: number }> };

export const page178: SheetBlock[] = [
  { kind: 'furniture', text: 'Ein Service des Bundesministerium der Justiz und für Verbraucherschutz sowie des Bundesamts für Justiz ‒ www.gesetze-im-internet.de' },
  {
    kind: 'section',
    id: '573b',
    label: '§ 573b',
    items: [
      { kind: 'a', text: '(2) {t}Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig.{/t}' },
      { kind: 'a', text: '(3) Verzögert sich der Beginn der Bauarbeiten, so kann der Mieter eine Verlängerung des Mietverhältnisses um einen entsprechenden Zeitraum verlangen.' },
      { kind: 'a', text: '(4) Der Mieter kann eine angemessene Senkung der Miete verlangen.' },
      { kind: 'a', text: '(5) Eine zum Nachteil des Mieters abweichende Vereinbarung ist unwirksam.' },
      { kind: 'note', text: 'Fußnote (+++ § 573b: Zur Anwendung vgl. § 578 Abs. 3 Satz 1 +++)' },
    ],
  },
  {
    kind: 'section',
    id: '573c',
    label: '§ 573c',
    items: [
      { kind: 'h', text: '§ 573c Fristen der ordentlichen Kündigung' },
      {
        kind: 'a',
        abs: 1,
        text: '(1) {1}Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig.{/1} {2}Die Kündigungsfrist für den Vermieter verlängert sich nach fünf und acht Jahren seit der Überlassung des Wohnraums um jeweils drei Monate.{/2}',
      },
      { kind: 'a', abs: 2, text: '(2) Bei Wohnraum, der nur zum vorübergehenden Gebrauch vermietet worden ist, kann eine kürzere Kündigungsfrist vereinbart werden.' },
      { kind: 'a', abs: 3, text: '(3) Bei Wohnraum nach § 549 Abs. 2 Nr. 2 ist die Kündigung spätestens am 15. eines Monats zum Ablauf dieses Monats zulässig.' },
      { kind: 'a', abs: 4, text: '(4) {3}Eine zum Nachteil des Mieters von Absatz 1 oder 3 abweichende Vereinbarung ist unwirksam.{/3}' },
      { kind: 'note', text: 'Fußnote (+++ § 573c: Zur Anwendung vgl. § 578 Abs. 3 Satz 1 +++)' },
    ],
  },
  {
    kind: 'section',
    id: '573d',
    label: '§ 573d',
    items: [
      { kind: 'h', text: '§ 573d Außerordentliche Kündigung mit gesetzlicher Frist' },
      { kind: 'a', text: '(1) Kann ein Mietverhältnis außerordentlich mit der gesetzlichen Frist gekündigt werden, so gelten mit Ausnahme der Kündigung gegenüber Erben des Mieters nach § 564 die §§ 573 und 573a entsprechend.' },
      {
        kind: 'a',
        text: '(2) {t}Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig{/t}, bei Wohnraum nach § 549 Abs. 2 Nr. 2 spätestens am 15. eines Monats zum Ablauf dieses Monats (gesetzliche Frist). § 573a Abs. 1 Satz 2 findet keine Anwendung.',
      },
      { kind: 'a', text: '(3) Eine zum Nachteil des Mieters abweichende Vereinbarung ist unwirksam.' },
    ],
  },
  { kind: 'furniture', text: '- Seite 178 von 490 -', foot: true },
];

export interface Why {
  question: string;
  answer: string;
  /** Where the claim is checked. */
  proof: string;
}

export const whysSection = {
  title: { lead: 'Nine questions a careful reader asks,', em: 'each answered with its proof' },
  intro: 'Set the way a commentary sets its argument: margin number, the proposition, and the source in the margin. No claim on this page stands without a place to check it.',
};

export const whys: Why[] = [
  {
    question: 'Why local-first?',
    answer: 'Client files should not leave the machine. Sessions default to Local, and the whole system runs on one 12 GB laptop GPU.',
    proof: 'the provider panel; VRAM measured in the run and written to its manifest',
  },
  {
    question: 'Why verbatim quotes with page numbers?',
    answer: 'A lawyer must be able to check a source in seconds. A paraphrase cannot be checked.',
    proof: 'correctly-cited answers and the fabricated-quote rate on the proof page',
  },
  {
    question: 'Why §-aware chunking?',
    answer: 'Laws are cited by § and Abs. Cutting by size splits a rule from its exception, and the same sentence can stand in three sections.',
    proof: 'section probe hit rate; § 573c → page 178, shown in the story above',
  },
  {
    question: 'Why three search arms?',
    answer: 'Exact § lookups, rare terms and paraphrases each fail alone. Fused, they cover each other.',
    proof: 'per-arm against fused MRR on the dev set (dev_arms.json)',
  },
  {
    question: 'Why does it refuse?',
    answer: 'A wrong, confident answer costs more than “not found”.',
    proof: 'refusal accuracy split by reason, and the false refusal rate',
  },
  {
    question: 'Why memory per session?',
    answer: 'One matter, one memory. Nothing crosses between client matters.',
    proof: 'the Memory tab and its compaction log; the scope test',
  },
  {
    question: 'Why encryption?',
    answer: 'A stolen database dump should be useless, and “delete” should mean gone.',
    proof: 'the architecture view and its table of honest limits',
  },
  {
    question: 'Why a glass box?',
    answer: 'Trust comes from seeing each step, not from a claim.',
    proof: 'the workspace itself: Pipeline, Request, Memory',
  },
  {
    question: 'Why trust these numbers?',
    answer: 'The test set was frozen and tagged before tuning, is scored by a kit that shares no code with the system, and was run three times.',
    proof: 'the proof page: lock hash, ledger and reproducibility table',
  },
];

export const refusal = {
  title: { lead: 'When the documents are silent,', em: 'so is the answer' },
  question: 'Welche Strafe droht nach §\u00a0242 StGB für einen Diebstahl?',
  stampReason: 'refused by code · before search · no model called',
  reason: 'The question names § 242 StGB. No document in this session contains or cites the StGB, so there is no page that could carry a quote. The request never reached a model, in Local or in Cloud.',
};

export const tryIt = {
  title: 'Open the workspace',
  text: 'Attach the BGB and a sample lease, ask in German or English, and follow every step in the glass box.',
  cta: 'Try it',
};
