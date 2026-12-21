/** Architecture page copy (route `/architecture`). */
export const archHead = {
  title: { lead: 'What leaves the machine,', em: 'and what never does' },
  intro: 'Flip the switch. It is the same switch as in the workspace.',
  machine: 'This machine · one 12 GB laptop GPU',
};

export const nodes = [
  { id: 'console', title: 'Console', text: 'React + Vite. Story, workspace, proof, architecture, corpus.', code: 'browser' },
  { id: 'api', title: 'API', text: 'Intake, three search arms, fusion, quote verifier, memory.', code: 'FastAPI · BM25 built in RAM' },
  { id: 'db', title: 'PostgreSQL 17 + pgvector', text: 'Text, answers, notes and traces stored as ciphertext.', code: 'AES-256-GCM · one key per session', encrypted: true },
  { id: 'embedder', title: 'Embedder', text: 'Always local, in both modes.', code: 'qwen3-embedding:0.6b · 1024 dims' },
  { id: 'llm', title: 'Chat model', text: 'Writes the answer from the selected passages only.', code: 'qwen3.5:9b-16k · Ollama', llm: true },
  { id: 'keystore', title: 'Keystore', text: 'Kept outside Postgres, so a database dump alone is unreadable.', code: 'delete session → key destroyed', encrypted: true },
] as const;

export const neverLeaves = { title: 'Never leaves, in either mode', items: ['your PDFs', 'the index and vectors', 'the keys', 'other sessions'] };

export const wire = {
  local: { title: 'Nothing crosses this line.', text: 'A Local session never falls back to cloud.' },
  cloud: { title: 'One request per turn crosses.', text: 'System prompt, memory notes, earlier turns, the selected passages, the question.' },
};

export const outside = {
  title: 'NVIDIA API',
  local: 'Not contacted.',
  cloud: 'Receives this turn’s request and returns the reply. Meant for public or non-confidential documents.',
};

export const limits = [
  { title: 'Why app-level encryption', text: 'Plaintext and keys never pass through SQL, so logs and dumps hold only ciphertext.' },
  { title: 'Why “delete” means gone', text: 'Each session has its own key. Destroying the key makes every stored row of that session unreadable.' },
  { title: 'The honest limit', text: 'While the app runs, text is decrypted in memory to be searched. Encryption protects data at rest, not a compromised running machine.' },
];
