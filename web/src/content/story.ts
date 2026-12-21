/**
 * Story page copy (route `/`). The page text, quotes, anchors and page number are real: A01_bgb.pdf, PDF page 178
 * (born-digital, published by the Federal Ministry of Justice; statutes carry no copyright, § 5 UrhG).
 * Proof pointers name where each claim is checked; measured numbers only ever come from `results/latest.json` and
 * read "—" until a run is exported. `**…**` in a step text marks the phrase set in bold.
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
  scroll: 'Follow one sentence',
} as const;

/** "Vorbemerkung": the preliminary remark a commentary puts before the sections. Answers "why German law?". */
export const preface = {
  label: 'Vorbemerkung',
  title: { lead: 'Why German law?', em: 'A citation there can be checked to the sentence.' },
  points: [
    {
      title: 'A source can point at one sentence',
      text: 'German statutes are numbered down to §, Absatz, Satz and Nummer, and lawyers cite them that precisely. An answer can be held to the same standard: this sentence, on this page.',
    },
    {
      title: 'The text is public and quotable',
      text: 'Federal statutes are published by the Federal Ministry of Justice at gesetze-im-internet.de, and statutes carry no copyright in Germany (§ 5 UrhG). The BGB can be indexed in full and quoted on this page.',
    },
    {
      title: 'It is a hard test',
      text: 'The same sentence stands in three sections of one page (you will see it below), long compound words defeat plain keyword search, and the reader checks every source. A system that holds up there has earned its footnotes.',
    },
  ],
};

export const storySection = {
  title: { lead: 'From a 490-page statute to', em: 'one verified sentence' },
  intro: 'One question, followed through the real text of BGB page 178: from the PDF as it arrives to the footnote that is printed, and to the question that gets none. Scroll: the page changes as each margin number comes into view.',
  note: 'The page text, anchors and page number are real. Ranks, scores and timings are left out here: the glass box in the workspace shows them, measured, for every question.',
  question: {
    label: 'The question',
    de: 'Bis wann muss die Kündigung einer Mietwohnung spätestens erklärt werden?',
    en: 'By when, at the latest, must notice to end a residential lease be given?',
  },
  stageLabel: 'BGB page 178 as the pipeline sees it at the current step',
};

export type StepId = 'triage' | 'furniture' | 'tree' | 'leaves' | 'arms' | 'write' | 'verify' | 'refuse';

export interface StoryStep {
  id: StepId;
  /** The pipeline stage(s) the step shows (plan 5.1, 5.2). */
  code: string;
  title: string;
  text: string;
  crumb: [string, string];
}

export const steps: StoryStep[] = [
  {
    id: 'triage',
    code: 'I1',
    title: 'Triage: how should this page be read?',
    text: 'Before anything is parsed, every page is measured: characters, printable share, whether the words read as words, image cover, columns, rotation. Each page then takes one of four lanes. A born-digital statute page like this one has a complete text layer, so it takes the **text lane, and every character keeps its own box** on the page.',
    crumb: ['A01_bgb.pdf · PDF page 178 of 490', 'I1 · triage'],
  },
  {
    id: 'furniture',
    code: 'I3',
    title: 'Page furniture is struck, positions are kept',
    text: 'The ministry header and the “Seite 178 von 490” line repeat on every page. Normalisation strikes them, so **they can never be retrieved or quoted**. Every edit goes into a ledger with its source offsets: that is how a quote found later still maps back to its exact place on the page.',
    crumb: ['A01_bgb.pdf · page 178', 'I3 · normalise'],
  },
  {
    id: 'tree',
    code: 'I4',
    title: 'The § tree grows',
    text: 'Headings become a tree, from Buch down to § and Abs. Four sections touch this page: the tail of § 573b, then § 573c, § 573d and § 574. The question is about notice periods, so **§ 573c is the branch that matters**. A page map ties every character offset to its PDF page.',
    crumb: ['BGB › Buch 2 › … › § 573c', 'I4 · tree'],
  },
  {
    id: 'leaves',
    code: 'I5',
    title: 'Cut at the Absatz, not at a character count',
    text: 'Each Abs. becomes one leaf, the unit search finds, and carries its path as a header; the whole § stays as its parent for context. Look at the dotted lines: the same sentence stands **word for word in § 573b Abs. 2, § 573c Abs. 1 and at the start of § 573d Abs. 2**. A cutter that slices by size cannot tell which rule it is quoting. The § anchor can.',
    crumb: ['BGB › … › § 573c › Abs. 1', 'I5 · leaf'],
  },
  {
    id: 'arms',
    code: 'Q3 · Q4',
    title: 'Three arms search, one ranking comes back',
    text: 'The question names no §, so the anchor arm stays silent. BM25 finds the words that are on the page, “Kündigung” and “spätestens”. Only the dense arm knows that a Mietwohnung is Wohnraum. **Each arm fails alone; fused, they cover each other.** Weighted reciprocal-rank fusion makes one list in which every hit keeps the evidence of the arms that found it. If the best evidence grades none, the question is refused right here, by code.',
    crumb: ['three arms → one ranking', 'Q3 · Q4 · search, fuse'],
  },
  {
    id: 'write',
    code: 'Q5 – Q7',
    title: 'The model writes [S1]',
    text: 'The selected passages go to the model as numbered blocks, [S1] to [Sn], inside a fixed token budget. The model must answer in JSON: **every claim names its block and quotes it**. Its reasoning is kept apart from the answer. In a Local session this is qwen3.5:9b-16k on Ollama, and nothing has left the machine.',
    crumb: ['context [S1] → reply', 'Q5 – Q7 · select, prompt, generate'],
  },
  {
    id: 'verify',
    code: 'Q8',
    title: 'Verified letter by letter',
    text: 'Code, not the model, compares the quote with the stored leaf, one character at a time after normalising spaces and line-break hyphens. The quote must be six words or more, or the whole leaf, and its offset gives the page. **One mismatch and the footnote is not printed:** the sentence moves to “not from your documents”.',
    crumb: ['BGB › … › § 573c › Abs. 1 › Satz 1', 'Q8 · verify'],
  },
  {
    id: 'refuse',
    code: 'Q2 → Q9',
    title: 'When the documents are silent, so is the answer',
    text: 'The next question names § 242 StGB. Before any search, code checks the scope: no document in this session holds the StGB or cites it, so no page could carry a quote. **It is refused by code: no search runs and no answer is generated**, Local or Cloud (on a follow-up, only the short Q1 rewrite ran before the check). A wrong, confident answer costs a lawyer more than “not found”.',
    crumb: ['Welche Strafe droht …?', 'Q2 → Q9 · refused'],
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
      { kind: 'a', abs: 2, text: '(2) {t}Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig.{/t}' },
      { kind: 'a', abs: 3, text: '(3) Verzögert sich der Beginn der Bauarbeiten, so kann der Mieter eine Verlängerung des Mietverhältnisses um einen entsprechenden Zeitraum verlangen.' },
      { kind: 'a', abs: 4, text: '(4) Der Mieter kann eine angemessene Senkung der Miete verlangen.' },
      { kind: 'a', abs: 5, text: '(5) Eine zum Nachteil des Mieters abweichende Vereinbarung ist unwirksam.' },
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
      { kind: 'a', abs: 1, text: '(1) Kann ein Mietverhältnis außerordentlich mit der gesetzlichen Frist gekündigt werden, so gelten mit Ausnahme der Kündigung gegenüber Erben des Mieters nach § 564 die §§ 573 und 573a entsprechend.' },
      {
        kind: 'a',
        abs: 2,
        text: '(2) {t}Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig{/t}, bei Wohnraum nach § 549 Abs. 2 Nr. 2 spätestens am 15. eines Monats zum Ablauf dieses Monats (gesetzliche Frist). § 573a Abs. 1 Satz 2 findet keine Anwendung.',
      },
      { kind: 'a', abs: 3, text: '(3) Eine zum Nachteil des Mieters abweichende Vereinbarung ist unwirksam.' },
      { kind: 'note', text: 'Fußnote (+++ § 573d: Zur Anwendung vgl. § 578 Abs. 3 Satz 1 +++)' },
    ],
  },
  {
    kind: 'section',
    id: '574',
    label: '§ 574',
    items: [
      { kind: 'h', text: '§ 574 Widerspruch des Mieters gegen die Kündigung' },
      {
        kind: 'a',
        abs: 1,
        text: '(1) Der Mieter kann der Kündigung des Vermieters widersprechen und von ihm die Fortsetzung des Mietverhältnisses verlangen, wenn die Beendigung des Mietverhältnisses für den Mieter, seine Familie oder einen anderen Angehörigen seines Haushalts eine Härte bedeuten würde, die auch unter Würdigung der berechtigten Interessen des Vermieters nicht zu rechtfertigen ist. Dies gilt nicht, wenn ein Grund vorliegt, der den Vermieter zur außerordentlichen fristlosen Kündigung berechtigt.',
      },
      { kind: 'a', abs: 2, text: '(2) Eine Härte liegt auch vor, wenn angemessener Ersatzwohnraum zu zumutbaren Bedingungen nicht beschafft werden kann.' },
    ],
  },
  { kind: 'furniture', text: '- Seite 178 von 490 -', foot: true },
];

/** Step 1: the four lanes (plan 5.1, I1) and the signals measured per page. */
export const triage = {
  title: 'triage lanes',
  lanes: [
    { id: 'text', text: 'text layer complete: character boxes' },
    { id: 'layout', text: 'columns, tables: layout model' },
    { id: 'ocr', text: 'scans: OCR, German and English' },
    { id: 'skip', text: 'blank or unreadable: listed' },
  ],
  chosen: 'text',
  signals: ['characters', 'printable share', 'word-likeness', 'image cover', 'columns'],
  signalsNote: 'Measured per page at ingest. The values come from the recorded trace once a run is exported.',
};

/** Step 3: the path of § 573c in the BGB tree (A01_bgb.pdf, headings above page 178). */
export const trail = [
  'BGB',
  'Buch 2 · Recht der Schuldverhältnisse',
  'Abschnitt 8 · Einzelne Schuldverhältnisse',
  'Titel 5 · Mietvertrag, Pachtvertrag',
  'Untertitel 2 · Mietverhältnisse über Wohnraum',
  'Kapitel 5 · Beendigung des Mietverhältnisses',
  'Unterkapitel 2 · auf unbestimmte Zeit',
  '§ 573c · Fristen der ordentlichen Kündigung',
];

/** Margin notes on the sheet (step 4). */
export const leafNotes = { leaf: 'leaf', parent: 'parent § 573c', twin: 'same sentence', then: 'Then I6–I8: anchors and pages, a vector made on this machine, one encrypted write.' };

/** Step 5: the three arms (plan 5.2, Q3) and the fusion (Q4). */
export const arms = {
  list: [
    { id: 'anchor', name: 'anchor arm', how: 'SQL on the anchor columns', sees: 'no § in the question: silent', silent: true },
    { id: 'bm25', name: 'BM25 arm', how: 'keywords, German stemming, in RAM', sees: '„Kündigung“ · „spätestens“' },
    { id: 'dense', name: 'dense arm', how: 'meaning, exact pgvector search', sees: '„Mietwohnung“ ≈ Wohnraum' },
  ],
  fuse: { name: 'fuse', how: 'weighted reciprocal-rank fusion' },
  grade: 'evidence grade ok · low · none → refused',
  out: { label: '[S1]', anchor: '§ 573c Abs. 1 BGB', page: 'S. 178', found: 'evidence kept: BM25 + dense' },
};

/** Step 6: what the model receives and what it writes back (abridged). */
export const reply = {
  contextLabel: 'context · verbatim',
  contextTrail: '[S1] BGB › … › § 573c › Abs. 1',
  contextText: '(1) Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig. Die Kündigungsfrist für den Vermieter verlängert sich …',
  replyLabel: 'reply · raw JSON, abridged',
  model: 'qwen3.5:9b-16k · Ollama · this machine',
};

/** Step 7: the verifier. The counts are computed from the strings, never typed in. */
export const verifier = {
  wrote: 'model wrote · [S1]',
  compared: 'characters identical',
  verdict: 'identical → footnote printed · § 573c Abs. 1 S. 1 BGB · S. 178',
  marginNote: '§ 573c Abs. 1 S. 1 BGB · S. 178',
  marginSub: 'Zitat geprüft',
  counter: {
    label: 'A paraphrase would be cut',
    quote: 'Die Kündigung ist spätestens am dritten Werktag eines Monats zum Ablauf des übernächsten Monats zulässig.',
    verdict: 'not on the page → cut, never printed as a footnote',
  },
};

/** Step 8: the refused question, where the pipeline stopped, and the four refusal reasons (Q9). */
export const refusal = {
  question: 'Welche Strafe droht nach §\u00a0242 StGB für einen Diebstahl?',
  stampReason: 'refused by code · before search · no answer generated',
  halt: [
    { code: 'Q0', name: 'Ask', text: 'language de · two documents in scope', state: 'ok' },
    { code: 'Q2', name: 'Filters', text: '§ 242 StGB: not held, not cited → refused', state: 'stop' },
    { code: 'Q3', name: 'Search', text: 'not run', state: 'skip' },
    { code: 'Q4', name: 'Fuse', text: 'not run', state: 'skip' },
    { code: 'Q7', name: 'Model', text: 'not called', state: 'skip' },
  ],
  kindsTitle: 'Every refusal says which of four reasons it is',
  kinds: [
    { code: 'code:law_not_in_scope', title: 'By code, before search', text: 'The question names a law that no document in scope holds or cites.' },
    { code: 'code:no_evidence', title: 'By code, after fusion', text: 'The best passages grade none, so nothing is sent on.' },
    { code: 'model', title: 'By the model', text: 'The passages were read and do not answer the question; the model says so.' },
    { code: 'verify:none_backed', title: 'By the verifier', text: 'No quote in the reply survived the letter-by-letter check.' },
  ],
};

export type MetricKind = 'rate' | 'score';

export interface Why {
  question: string;
  answer: string;
  /** Where the claim is checked. */
  proof: string;
  /** The place on this site where it can be checked. */
  link: { to: string; label: string };
  /** Measured values behind the claim (metric keys of results/latest.json); "—" until a run is exported. */
  metrics?: Array<{ key: string; label: string; kind: MetricKind }>;
  /** Show the run facts of results/latest.json (runs per provider, test-set lock). */
  runFacts?: boolean;
}

export const whysSection = {
  title: { lead: 'Nine questions a careful reader asks,', em: 'each answered with its proof' },
  intro: 'Set the way a commentary sets its argument: margin number, the proposition, and the source in the margin. No claim on this page stands without a place to check it.',
  measured: 'measured',
  local: 'Local',
  cloud: 'Cloud',
  pending: 'Values read “—” until the evaluation has run and its results are exported. None are typed in by hand.',
  runs: 'test runs of the headline provider',
  lock: 'test-split sha256',
};

export const whys: Why[] = [
  {
    question: 'Why local-first?',
    answer: 'Client files should not leave the machine. Sessions default to Local, a Local session never falls back to the cloud, and the whole system runs on one 12 GB laptop GPU.',
    proof: 'the provider panel; VRAM measured in the run and written to its manifest',
    link: { to: '/architecture', label: 'What leaves the machine' },
  },
  {
    question: 'Why verbatim quotes, checked by code?',
    answer: 'A lawyer must be able to check a source in seconds, and a paraphrase cannot be checked. So the model must quote, and code, not the model, decides whether the quote is really on the page.',
    proof: 'correctly-cited answers and the fabricated-quote rate on the proof page',
    link: { to: '/proof', label: 'The proof page' },
    metrics: [
      { key: 'correctly_cited', label: 'correctly cited', kind: 'rate' },
      { key: 'fabricated_quote_rate', label: 'fabricated quotes', kind: 'rate' },
    ],
  },
  {
    question: 'Why §-aware chunking?',
    answer: 'Laws are cited by § and Abs. Cutting by size splits a rule from its exception, and the same sentence can stand in three sections of one page.',
    proof: 'section probe hit rate; § 573c → page 178, shown in the story above',
    link: { to: '/corpus', label: 'The 100 documents' },
  },
  {
    question: 'Why three search arms and fusion?',
    answer: 'Exact § lookups, rare words and paraphrases each fail alone. Fused, they cover each other, and every hit keeps the evidence of each arm that found it.',
    proof: 'per-arm against fused MRR on the dev set (dev_arms.json)',
    link: { to: '/app', label: 'The arms in the glass box' },
    metrics: [{ key: 'mrr_at_10', label: 'quote-level MRR@10, fused', kind: 'score' }],
  },
  {
    question: 'Why does it refuse?',
    answer: 'A wrong, confident answer costs more than “not found”. A refusal is a result with a reason, not an error.',
    proof: 'refusal accuracy split by reason, and the false refusal rate',
    link: { to: '/proof', label: 'Refusals by reason' },
    metrics: [
      { key: 'refusal_accuracy', label: 'refusal accuracy', kind: 'rate' },
      { key: 'false_refusal_rate', label: 'false refusals', kind: 'rate' },
    ],
  },
  {
    question: 'Why memory per session?',
    answer: 'One matter, one memory. Notes and turns are keyed by session and encrypted with its key, so nothing crosses between client matters.',
    proof: 'the Memory tab and its compaction log; the scope test',
    link: { to: '/app', label: 'The Memory tab' },
  },
  {
    question: 'Why encryption, with a key per session?',
    answer: 'A stolen database dump should be useless, and “delete” should mean gone: destroying a session’s key makes every row it encrypted unreadable.',
    proof: 'the architecture view and its table of honest limits',
    link: { to: '/architecture#encryption', label: 'The key chain and its limits' },
  },
  {
    question: 'Why a glass box?',
    answer: 'Trust comes from seeing each step, not from a claim: the three arms, the exact request, the reply as it came back, the checks, the memory.',
    proof: 'the workspace itself: Pipeline, Request, Memory',
    link: { to: '/app', label: 'Open the workspace' },
  },
  {
    question: 'Why trust these numbers?',
    answer: 'The test set was frozen and tagged before tuning, is scored by a kit that shares no code with the system, and was run three times.',
    proof: 'the proof page: lock hash, ledger and reproducibility table',
    link: { to: '/proof', label: 'Lock hash and runs' },
    runFacts: true,
  },
];

export const tryIt = {
  title: 'Open the workspace',
  text: 'Attach the BGB and a sample lease, ask in German or English, and follow every step in the glass box.',
  cta: 'Try it',
  more: [
    { to: '/architecture', label: 'Architecture' },
    { to: '/proof', label: 'Proof' },
  ],
};
