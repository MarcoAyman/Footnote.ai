-- 003_code_checks: clear code columns hold codes only (plan 4.5), since an exception message can carry document
-- text. Matches footnote.db.repos._codes (CODE_PATTERN ^[a-z0-9_:.-]{1,64}$), which rejects text before it gets
-- here; these constraints are the backstop for any other writer. For the jsonb columns every object key, at any
-- depth (inside arrays too), must be a code; values are counts, timings and codes by convention.
ALTER TABLE documents
    ADD CONSTRAINT documents_error_code_check CHECK (error_code IS NULL OR error_code ~ '^[a-z0-9_:.-]{1,64}$'),
    ADD CONSTRAINT documents_warnings_keys_check CHECK (NOT jsonb_path_exists(warnings,
        'strict $.** ? (@.type() == "object").keyvalue() ? (!(@.key like_regex "^[a-z0-9_:.-]{1,64}$"))'));

ALTER TABLE jobs
    ADD CONSTRAINT jobs_error_code_check CHECK (error_code IS NULL OR error_code ~ '^[a-z0-9_:.-]{1,64}$');

ALTER TABLE turns
    ADD CONSTRAINT turns_error_code_check CHECK (error_code IS NULL OR error_code ~ '^[a-z0-9_:.-]{1,64}$');

ALTER TABLE traces
    ADD CONSTRAINT traces_summary_keys_check CHECK (NOT jsonb_path_exists(summary,
        'strict $.** ? (@.type() == "object").keyvalue() ? (!(@.key like_regex "^[a-z0-9_:.-]{1,64}$"))'));
