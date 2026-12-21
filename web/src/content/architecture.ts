/**
 * Architecture page copy (route `/architecture`). Every fact here is the design as built (plan sections 4, 5, 6, 9):
 * services, the two pipelines stage by stage, the trust boundary, the key chain and its honest limits. No measured
 * numbers live here; the proof page reads those from the exported results.
 */
export const archHead = {
  title: { lead: 'What leaves the machine,', em: 'and what never does' },
  intro: 'Flip the switch. It is the same switch as in the workspace: it lights what crosses the wire, here and in the pipeline below.',
  machine: 'This machine · one 12 GB laptop GPU',
  toggle: 'Where the model runs',
  providersPending: 'Provider status comes from the running app; this snapshot has none, so both choices are shown.',
};

export const nodes = [
  { id: 'console', title: 'Console', text: 'React + Vite. Story, workspace, proof, architecture, corpus.', code: 'browser · 127.0.0.1:8040' },
  { id: 'api', title: 'API + worker', text: 'Intake, three search arms, fusion, quote verifier, memory; the worker ingests PDFs from a job queue.', code: 'FastAPI · BM25 built in RAM' },
  { id: 'db', title: 'PostgreSQL 17 + pgvector', text: 'Text, answers, notes and traces stored as ciphertext. It never sees a question or an answer in clear.', code: 'AES-256-GCM · one key per session', encrypted: true },
  { id: 'embedder', title: 'Embedder', text: 'Always local, in both modes: documents and questions are embedded here.', code: 'qwen3-embedding:0.6b · 1024 dims' },
  { id: 'llm', title: 'Chat model', text: 'Writes the answer from the selected passages only.', code: 'qwen3.5:9b-16k · Ollama', llm: true },
  { id: 'keystore', title: 'Keystore', text: 'Wrapped keys, kept outside Postgres, so a database dump alone is unreadable.', code: 'SQLite · delete session → key destroyed', encrypted: true },
] as const;

export const neverLeaves = { title: 'Never leaves, in either mode', items: ['your PDFs', 'the index and vectors', 'the keys', 'memory notes', 'other sessions'] };

export const wire = {
  local: { title: 'Nothing crosses this line.', text: 'A Local session never falls back to the cloud. Ollama listens on 127.0.0.1 only.' },
  cloud: {
    title: 'This turn’s model requests cross.',
    text: 'Q7: system prompt, memory notes, earlier turns, the selected passages, the question. On a follow-up, also the Q1 rewrite (message and last two answers).',
  },
};

export const outside = {
  title: 'NVIDIA API',
  local: 'Not contacted.',
  cloud: 'Receives this turn’s requests and returns the replies. Meant for public or non-confidential documents; sessions default to Local for this reason.',
};

export const reasons: Record<string, string> = {
  no_key: 'no API key is set',
  key_invalid: 'the API key was rejected',
  retired: 'the model was retired by the vendor',
  throttled: 'rate-limited, try again later',
  bad_request: 'the vendor rejected the request shape',
  unavailable: 'not reachable',
  model_missing: 'the model is not pulled',
  digest_mismatch: 'the pulled model differs from the pinned digest',
  partial_offload: 'the model does not fit the GPU',
  paused: 'paused',
};

/* ---------- the two pipelines ---------- */

/** Where a stage runs: on this machine, through the session's model provider, or into the encrypted store. */
export type Where = 'local' | 'model' | 'store';

export interface Stage {
  code: string;
  name: string;
  purpose: string;
  input: string;
  output: string;
  glass: string;
  fails: string;
  where: Where;
  /** A stage that can end the turn with a refusal by code, or that checks quotes. */
  mark?: 'refuse' | 'verify';
}

export const pipelines = {
  title: { lead: 'Two pipelines,', em: 'every stage on the record' },
  intro: 'Each stage writes a record: status, time, input, output and notes. The glass box in the workspace reads the same records. Pick a stage to see what goes in, what comes out, and what the glass box shows.',
  ingestLabel: 'Ingestion · PDF → searchable leaves',
  queryLabel: 'Query · question → cited answer or refusal',
  diagramLabel: 'Pipeline diagram. Choose a stage to read its input, output and glass-box view.',
  legend: { local: 'runs on this machine', model: 'calls the session’s model', store: 'encrypted write', refuse: 'can refuse by code', verify: 'checks every quote' },
  detail: { input: 'Input', output: 'Output', glass: 'Glass box shows', fails: 'When it fails', runs: 'Runs' },
  runs: {
    local: 'on this machine, in both modes',
    store: 'on this machine; Postgres receives ciphertext only',
    modelLocal: 'Local: Ollama on this machine',
    modelCloud: 'Cloud: this request goes to NVIDIA',
    embedder: 'Ollama on this machine, in both modes',
  },
};

export const ingestion: Stage[] = [
  { code: 'I0', name: 'Fetch + verify', purpose: 'The exact bytes the test set was labelled on.', input: 'a manifest row', output: 'the PDF, its size and sha256: ok, drift or missing', glass: 'source, bytes, hash, status', fails: 'drift is indexed and marked; missing is listed', where: 'local' },
  { code: 'I1', name: 'Triage', purpose: 'Decide how each page should be read.', input: 'PDF bytes', output: 'per page: characters, printable share, word-likeness, image cover, columns, rotation, and a lane (text, layout, OCR, skip)', glass: 'per-page signals and lane counts', fails: 'an encrypted or broken PDF fails with a code', where: 'local' },
  { code: 'I2', name: 'Convert', purpose: 'Positioned elements, never loose text.', input: 'pages and their lanes', output: 'elements with page, box and font; character boxes on the text lane, word boxes on layout and OCR', glass: 'pages and seconds per lane, model revisions', fails: 'a lane error falls to the next lane; an empty page is listed, never hidden', where: 'local' },
  { code: 'I3', name: 'Normalise', purpose: 'Clean the text without losing positions.', input: 'elements', output: 'cleaned elements and an edit ledger with source offsets', glass: 'per step: counts and before/after samples', fails: 'a step that changes too much warns', where: 'local' },
  { code: 'I4', name: 'Tree + page map', purpose: 'One source of truth for structure.', input: 'cleaned elements', output: 'Buch › Abschnitt › Titel › § › Abs. › Satz; a map from every offset to its PDF page', glass: 'the tree', fails: 'no numbering: a generic tree by font size, with a warning', where: 'local' },
  { code: 'I5', name: 'Chunk', purpose: 'Cut along the structure, not by size.', input: 'the tree', output: 'leaves (one Abs., what search finds) and parents (the §, for context)', glass: 'counts, token sizes, samples, a coverage audit', fails: 'a coverage gap warns; a leaf over the hard maximum fails', where: 'local' },
  { code: 'I6', name: 'Metadata + probe', purpose: 'Everything a citation needs.', input: 'leaves, parents, text', output: 'law, Stand, anchors (§, Abs., Satz, Rn.), laws cited, pages, heading trail', glass: 'the section probe: every § looked up by its anchor and its page checked', fails: 'a probe under 99 % on a statute warns', where: 'local' },
  { code: 'I7', name: 'Embed', purpose: 'Vectors, made on this machine.', input: 'leaves with their heading path as a header', output: '1024-dimension normalised vectors', glass: 'model and digest, count, seconds, a norm check', fails: 'Ollama down: fails; ingest resumes at the last finished document', where: 'local' },
  { code: 'I8', name: 'Encrypt + store', purpose: 'One document, atomically.', input: 'all of the above', output: 'rows in documents, pages, chunks, text encrypted with the key of its scope', glass: 'rows written and the index fingerprint', fails: 'one transaction: a rollback leaves no partial rows', where: 'store' },
  { code: 'I9', name: 'Atlas', purpose: 'The 2-D map of the library (library only).', input: 'every library leaf vector', output: 'a 2-D layout, stored as atlas.bin', glass: 'points and seconds', fails: 'skips the atlas, never the ingest', where: 'local' },
];

export const query: Stage[] = [
  { code: 'Q0', name: 'Ask', purpose: 'A cheap accept or refuse.', input: 'the message and the session state', output: 'a turn row (encrypted) and its language', glass: 'ASK', fails: 'too long, or the session is busy: refused before anything is stored', where: 'local' },
  { code: 'Q1', name: 'Rewrite', purpose: 'A standalone query for a follow-up.', input: 'the message and the last two answered turns', output: 'the query', glass: 'REWRITE', fails: 'falls back to the raw message', where: 'model' },
  { code: 'Q2', name: 'Anchors + scope', purpose: 'Exact references, and whether the documents can answer at all.', input: 'the query and the documents in scope', output: 'anchors (§, Art., Rn., Az.) and the scope', glass: 'FILTERS', fails: 'a named law that no document holds or cites: refused by code', where: 'local', mark: 'refuse' },
  { code: 'Q3', name: 'Search · three arms', purpose: 'Exact, keywords, meaning.', input: 'query, anchors, searchable documents in scope', output: 'top 50 from each arm: anchor SQL, BM25 in RAM, exact pgvector', glass: 'SEARCH: each arm’s list', fails: 'a failed arm is listed; all failed is an error', where: 'local' },
  { code: 'Q4', name: 'Fuse + grade', purpose: 'One ranking that keeps each arm’s evidence.', input: 'three lists', output: 'weighted reciprocal-rank fusion and an evidence grade: ok, low, none', glass: 'FUSE', fails: 'grade none: refused by code', where: 'local', mark: 'refuse' },
  { code: 'Q5', name: 'Select', purpose: 'Spend the context budget.', input: 'the fused list and parents', output: 'blocks [S1] to [Sn] within the token budget', glass: 'SELECT, CONTEXT', fails: 'not even one block fits: a window error', where: 'local' },
  { code: 'Q6', name: 'Prompt', purpose: 'The exact request, before it is sent.', input: 'system prompt, notes, earlier turns, context, question', output: 'messages, parameters, a token estimate and a budget check', glass: 'WINDOW, REQUEST (key masked)', fails: 'does not fit: rescue, else a window error', where: 'local' },
  { code: 'Q7', name: 'Generate', purpose: 'A schema-valid answer.', input: 'the request', output: 'JSON: every claim names its block and quotes it; reasoning kept apart', glass: 'REPLY, TOKENS', fails: 'one repair call, then failed; Cloud falls back to Local, never the other way', where: 'model' },
  { code: 'Q8', name: 'Verify', purpose: 'Prove every quote, in code.', input: 'the reply, the blocks, the page map', output: 'per citation: verbatim or not, the page from its offset, the boxes to mark', glass: 'CHECKS', fails: 'a quote that is not on the page is cut; its sentence moves to “not from your documents”', where: 'local', mark: 'verify' },
  { code: 'Q9', name: 'Refuse', purpose: 'Never answer from general knowledge.', input: 'the outcome and the checks', output: 'answered, partial or refused, with one of four reasons', glass: 'REFUSED: the stamp', fails: '—', where: 'local', mark: 'refuse' },
  { code: 'Q10', name: 'Store + memory', purpose: 'Persist, then decide on compaction.', input: 'the turn result', output: 'encrypted answer, citations and trace; a memory note when due', glass: 'STORE, TRACKER, COMPACTION', fails: 'a failed note leaves the turn in full', where: 'store' },
];

/* ---------- encryption ---------- */

export const encryption = {
  title: { lead: 'Encrypted in the app,', em: 'one key per session' },
  intro: 'App-level AES-256-GCM with a two-level key chain. Postgres stores ciphertext; the keys never pass through SQL.',
  chain: [
    { title: 'Master key (KEK)', text: '32 random bytes in .env, on this host only.', code: 'FOOTNOTE_MASTER_KEY' },
    { title: 'Data keys (DEK)', text: 'One per session, one for the library. Wrapped under the master key and kept in a separate SQLite keystore, outside Postgres and its dumps.', code: 'keys.sqlite · AES-GCM wrap, AAD key_id|kind' },
    { title: 'Values', text: 'Each value gets a fresh 96-bit nonce and is bound to its table, column and row, so a ciphertext cannot be moved to another row.', code: 'bytea · version | nonce | ciphertext+tag' },
  ],
  whys: [
    { title: 'Why not pgcrypto', text: 'The plaintext and the key would pass through SQL, and could land in logs.' },
    { title: 'Why vectors stay in clear', text: 'pgvector can only compare vectors it can read. This is a stated limit below.' },
    { title: 'Why BM25 lives in RAM', text: 'A stored keyword index holds the words in clear, so it is built in memory at start and never written.' },
  ],
  deleteTitle: 'Deleting a session, in this order',
  deleteSteps: [
    'Mark it deleting: hidden at once, new requests refused.',
    'Evict every cache for its key (the unwrapped key, BM25 postings, page renders) and cancel its jobs.',
    'Delete the wrapped key from the keystore (secure_delete zeroes the freed pages).',
    'Cascade-delete its rows and blobs, then VACUUM.',
    'A janitor finishes any delete a crash interrupted.',
  ],
  schemaTitle: 'The schema, encrypted columns marked',
  schemaNote: 'enc = AES-256-GCM under the row’s session or library key. Anchors, pages, counts and vectors are in clear, by design.',
  schema: [
    { table: 'sessions', cols: ['id', 'title', 'provider', 'thinking', 'key_id', 'status', 'turn_count'], enc: ['title'] },
    { table: 'documents', cols: ['id', 'scope', 'session_id', 'name', 'title', 'file_hmac', 'law_abbr', 'stand', 'case_no', 'pages', 'status', 'searchable'], enc: ['name', 'title', 'case_no'] },
    { table: 'pages', cols: ['document_id', 'page', 'printed_page', 'lane', 'text'], enc: ['text'] },
    { table: 'chunks', cols: ['document_id', 'ordinal', 'level', 'text', 'trail', 'page_start', 'char_start', 'anchor_*', 'ref_laws', 'embedding'], enc: ['text', 'trail'] },
    { table: 'turns', cols: ['id', 'session_id', 'seq', 'question', 'rewrite', 'status', 'refusal_reason', 'answer', 'citations', 'reasoning', 'prompt_tokens'], enc: ['question', 'rewrite', 'answer', 'citations', 'reasoning'] },
    { table: 'notes', cols: ['turn_id', 'session_id', 'note', 'why_null_code'], enc: ['note'] },
    { table: 'traces', cols: ['id', 'session_id', 'subject', 'stage', 'status', 'ms', 'summary', 'payload'], enc: ['payload'] },
  ],
};

/* ---------- honest limits (plan 9.5) ---------- */

export const limits = {
  title: { lead: 'The honest limits', em: 'of that design' },
  intro: 'Encryption protects data at rest. It does not protect a running, compromised machine, and some structure is in clear on purpose.',
  protectedLabel: 'Protected against',
  notLabel: 'Not protected against',
  rows: [
    { yes: 'a stolen Postgres volume, dump or backup', no: 'someone with the running host, its .env and the keystore' },
    { yes: 'reading a deleted session’s data later', no: 'an old copy of the keystore plus the master key: a deleted session is unrecoverable only once no such copy exists (the keystore is kept out of backups by design)' },
    { yes: 'plaintext in Postgres logs (it is never sent there)', no: 'process memory while serving, and swap unless it is disabled' },
    { yes: '—', no: 'the keystore uses SQLite journal_mode = DELETE: during a key delete, the page holding the wrapped key is briefly copied to a journal file that is unlinked, not zeroed' },
    { yes: '—', no: 'embeddings: text can be partly recovered from vectors, and vectors are in clear' },
    { yes: '—', no: 'anchors, page numbers, family, law, sizes and timestamps are in clear and reveal structure' },
    { yes: '—', no: 'Cloud mode sends that turn’s requests to NVIDIA; sessions default to Local for this reason' },
    { yes: '—', no: 'library documents are public: they take the encrypted path for one code path, not for protection' },
  ],
};
