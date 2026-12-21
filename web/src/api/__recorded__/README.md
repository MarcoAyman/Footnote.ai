# Recorded API bodies (contract check)

Real response bodies from the local API, one file per exchange, parsed by `make contract-check`
(`src/api/contract.test.ts`) with the zod schemas in `src/api/schemas.ts`.

- Written (and refreshed) by `tests/integration/api/test_recorded_bodies.py`; the CI integration job diffs a fresh recording against
  the committed copy, the web job parses every file. Do not hand-edit bodies.
- File name: `<method>_<route-name>[_<case>].json`, e.g. `get_health.json`, `get_turn_refused.json`,
  `post_sessions_turns_409_compaction.json`.
- Shape:

  ```json
  {"method": "GET", "path": "/api/v1/turns/<uuid>", "status": 200, "body": {}}
  ```

  `status` ≥ 400 parses as the error envelope; `204` has no `body`.
- Public-text rule: bodies come from the synthetic lease or redistributable documents only. Quotes from fetch-only
  files never land here.
- When a recording fails the check, the schema follows the API (the API is the source of truth; `docs/api/openapi.json`
  is generated from its pydantic models).
