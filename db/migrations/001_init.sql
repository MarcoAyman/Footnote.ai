-- 001_init: the v1 schema (plan section 6). Forward-only: never edit after it is applied; add 002_*.sql instead.
--
-- *_enc columns are AES-256-GCM bytea: version(1) | nonce(12) | ciphertext+tag(16), AAD = length-prefixed
-- (table, column, primary key). *_hmac / file_hmac / uploaded fingerprints are HMAC-SHA256 hex under a key
-- derived from the row's DEK. Clear columns hold codes, counts, ids, anchors and timestamps only.
-- CHECK values are exactly the enums in footnote.types.

CREATE EXTENSION IF NOT EXISTS vector;

-- Also created by the migration runner before it reads the applied versions.
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now(),
    sha256     text NOT NULL
);

-- AAD pk (id); DEK = the session's key_id.
CREATE TABLE sessions (
    id         uuid PRIMARY KEY,
    title_enc  bytea NOT NULL,
    provider   text NOT NULL DEFAULT 'ollama' CHECK (provider IN ('ollama', 'nvidia')),
    thinking   boolean NOT NULL DEFAULT false,
    key_id     text NOT NULL,
    status     text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'compacting', 'deleting')),
    turn_count integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- AAD pk (id); DEK = documents.key_id (library key or the session's key). sha256 is library-only: an
-- upload's plain hash would let anyone holding the database confirm a guessed file.
CREATE TABLE documents (
    id                  uuid PRIMARY KEY,
    scope               text NOT NULL CHECK (scope IN ('library', 'session')),
    session_id          uuid NULL REFERENCES sessions (id) ON DELETE CASCADE,
    key_id              text NOT NULL,
    name_enc            bytea NOT NULL,
    title_enc           bytea NULL,
    file_hmac           text NOT NULL,
    sha256              text NULL,
    language            text NOT NULL DEFAULT 'de',
    family              text NULL,
    doc_kind            text NULL,
    law_abbr            text NULL,
    stand               text NULL,
    court               text NULL,
    case_no_enc         bytea NULL,
    case_no_hmac        text NULL,
    decided_on          date NULL,
    pages               integer NULL,
    status              text NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'processing', 'ready', 'failed')),
    stage               text NULL,
    error_code          text NULL,
    searchable          boolean NOT NULL DEFAULT false,
    unsearchable_reason text NULL,
    warnings            jsonb NOT NULL DEFAULT '{}'::jsonb,
    ingest_run_id       text NULL,
    fingerprint         text NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT documents_scope_session CHECK ((scope = 'library') = (session_id IS NULL)),
    CONSTRAINT documents_sha256_library_only CHECK (scope = 'library' OR sha256 IS NULL)
);
CREATE INDEX documents_session_id_idx ON documents (session_id);
CREATE INDEX documents_case_no_hmac_idx ON documents (case_no_hmac);

CREATE TABLE session_documents (
    session_id  uuid NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    attached_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, document_id)
);
CREATE INDEX session_documents_document_id_idx ON session_documents (document_id);

-- AAD pk (document_id, page); DEK = the document's key.
CREATE TABLE pages (
    document_id  uuid NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page         integer NOT NULL,
    printed_page text NULL,
    lane         text NOT NULL CHECK (lane IN ('text', 'layout', 'ocr', 'skip')),
    kind         text NULL,
    width        real NULL,
    height       real NULL,
    text_enc     bytea NULL,
    PRIMARY KEY (document_id, page)
);

-- AAD pk (document_id, ordinal); DEK = the document's key. Display id <doc8>:<ordinal5>.
-- No HNSW index in v1 (D2): dense search is exact.
CREATE TABLE chunks (
    document_id     uuid NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    ordinal         integer NOT NULL CHECK (ordinal BETWEEN 0 AND 99999),
    level           text NOT NULL CHECK (level IN ('leaf', 'parent')),
    parent_ordinal  integer NULL,
    kind            text NOT NULL,
    text_enc        bytea NOT NULL,
    trail_enc       bytea NULL,
    page_start      integer NOT NULL,
    page_end        integer NOT NULL,
    printed_page    text NULL,
    char_start      integer NOT NULL,
    char_end        integer NOT NULL,
    anchor_law      text NULL,
    anchor_section  text NULL,
    anchor_para     text NULL,
    anchor_sentence text NULL,
    anchor_rn       text NULL,
    anchor_label    text NULL,
    ref_laws        text[] NOT NULL DEFAULT '{}',
    flags           text[] NOT NULL DEFAULT '{}',
    tokens          integer NOT NULL,
    embedding       vector(1024) NULL,
    PRIMARY KEY (document_id, ordinal)
);
CREATE INDEX chunks_anchor_idx ON chunks (anchor_law, anchor_section, anchor_para);
CREATE INDEX chunks_ref_laws_gin ON chunks USING gin (ref_laws);

-- AAD pk (id); DEK = the session's key.
CREATE TABLE turns (
    id                uuid PRIMARY KEY,
    session_id        uuid NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    seq               integer NOT NULL,
    question_enc      bytea NOT NULL,
    rewrite_enc       bytea NULL,
    think             boolean NOT NULL DEFAULT false,
    status            text NOT NULL DEFAULT 'running'
                      CHECK (status IN ('running', 'answered', 'partial', 'refused', 'failed')),
    refusal_reason    text NULL CHECK (refusal_reason IN
                      ('code:law_not_in_scope', 'code:no_evidence', 'model', 'verify:none_backed')),
    provider          text NOT NULL CHECK (provider IN ('ollama', 'nvidia')),
    model             text NULL,
    fallback          jsonb NULL,
    scope_ids         uuid[] NOT NULL DEFAULT '{}',
    answer_enc        bytea NULL,
    citations_enc     bytea NULL,
    reasoning_enc     bytea NULL,
    prompt_tokens     integer NULL,
    completion_tokens integer NULL,
    est_tokens        integer NULL,
    latency_ms        integer NULL,
    error_code        text NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT turns_session_seq_key UNIQUE (session_id, seq)
);

-- AAD pk (turn_id); DEK = the session's key.
CREATE TABLE notes (
    turn_id       uuid PRIMARY KEY REFERENCES turns (id) ON DELETE CASCADE,
    session_id    uuid NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    note_enc      bytea NULL,
    why_null_code text NULL,
    model         text NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX notes_session_id_idx ON notes (session_id);

-- AAD pk (id); DEK = the session's key (turns, upload ingest) or the library key (library ingest).
CREATE TABLE traces (
    id          uuid PRIMARY KEY,
    session_id  uuid NULL REFERENCES sessions (id) ON DELETE CASCADE,
    subject     text NOT NULL CHECK (subject IN ('turn', 'ingest')),
    subject_id  uuid NOT NULL,
    stage       integer NOT NULL,
    name        text NOT NULL,
    status      text NOT NULL CHECK (status IN ('ok', 'warn', 'failed', 'skipped')),
    ms          integer NOT NULL DEFAULT 0,
    summary     jsonb NOT NULL DEFAULT '{}'::jsonb,
    payload_enc bytea NULL
);
CREATE INDEX traces_subject_idx ON traces (subject, subject_id, stage);
CREATE INDEX traces_session_id_idx ON traces (session_id);

-- Claimed with FOR UPDATE SKIP LOCKED; stale running jobs are requeued by the janitor.
CREATE TABLE jobs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text NOT NULL,
    document_id uuid NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    state       text NOT NULL DEFAULT 'queued'
                CHECK (state IN ('queued', 'running', 'done', 'failed', 'cancelled')),
    attempts    integer NOT NULL DEFAULT 0,
    locked_at   timestamptz NULL,
    error_code  text NULL
);
CREATE INDEX jobs_state_idx ON jobs (state, id);
CREATE INDEX jobs_document_id_idx ON jobs (document_id);

CREATE TABLE runs (
    run_id        text PRIMARY KEY,
    kind          text NOT NULL,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz NULL,
    provider      text NULL CHECK (provider IN ('ollama', 'nvidia')),
    model         text NULL,
    config_digest text NOT NULL,
    fingerprint   text NULL,
    git_sha       text NULL,
    status        text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'failed', 'invalid'))
);
