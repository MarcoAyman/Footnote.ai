SHELL := /bin/bash
COMPOSE = docker compose -f infra/docker-compose.yml --env-file .env

.PHONY: help env sync hooks models tokenizer docling-models up down migrate fetch-data verify-data mirror lexicon ingest-library demo dev web-dev probe ask eval tune rescore ingest-repro retrieval-repro eval-repro gpu-check readme export test test-integration test-live lint fmt web-test web-check web-live-check contract-check secret-scan forbidden-strings licence-scan public-text honesty prepush

.DEFAULT_GOAL := help

help:
	@echo 'Footnote.ai make targets:'
	@printf '  %-18s %s\n' 'env' 'create/top up .env (never prints values)'
	@printf '  %-18s %s\n' 'sync' 'uv sync --frozen (core + ingest + dev)'
	@printf '  %-18s %s\n' 'hooks' 'set core.hooksPath to .githooks'
	@printf '  %-18s %s\n' 'models' 'pull and create Ollama models'
	@printf '  %-18s %s\n' 'tokenizer' 'fetch the pinned chat tokenizer (chunk tokens, memory)'
	@printf '  %-18s %s\n' 'docling-models' 'download the pinned Docling models to data/models/docling'
	@printf '  %-18s %s\n' 'up' 'start Postgres and wait until healthy'
	@printf '  %-18s %s\n' 'down' 'stop Postgres (volume kept)'
	@printf '  %-18s %s\n' 'migrate' 'apply DB migrations'
	@printf '  %-18s %s\n' 'fetch-data' 'download the corpus (DATASET_SRC=... optional)'
	@printf '  %-18s %s\n' 'verify-data' 'verify corpus hashes (DATASET_SRC=, REMOTE=1)'
	@printf '  %-18s %s\n' 'mirror' 'build the data mirror tarball'
	@printf '  %-18s %s\n' 'lexicon' 'rebuild config/lexicon.yaml from the cached index (REFRESH=1: download again)'
	@printf '  %-18s %s\n' 'ingest-library' 'build the index'
	@printf '  %-18s %s\n' 'demo' 'load demo session'
	@printf '  %-18s %s\n' 'dev' 'API (127.0.0.1:8040) + worker'
	@printf '  %-18s %s\n' 'web-dev' 'Vite dev server on 127.0.0.1:5184 (MOCKS=1: placeholder API)'
	@printf '  %-18s %s\n' 'probe' 'provider probe'
	@printf '  %-18s %s\n' 'ask' 'stateless ask'
	@printf '  %-18s %s\n' 'eval' 'eval run'
	@printf '  %-18s %s\n' 'tune' 'dev grid'
	@printf '  %-18s %s\n' 'rescore' 'recompute metrics'
	@printf '  %-18s %s\n' 'ingest-repro' 'repro level 3'
	@printf '  %-18s %s\n' 'retrieval-repro' 'repro level 2'
	@printf '  %-18s %s\n' 'eval-repro' 'repro level 4'
	@printf '  %-18s %s\n' 'gpu-check' 'refuse if GPU busy'
	@printf '  %-18s %s\n' 'readme' 'generate README numbers'
	@printf '  %-18s %s\n' 'export' 'write web snapshot files'
	@printf '  %-18s %s\n' 'test' 'unit tests'
	@printf '  %-18s %s\n' 'test-integration' 'integration tests'
	@printf '  %-18s %s\n' 'test-live' 'live provider tests'
	@printf '  %-18s %s\n' 'lint' 'ruff check + format check'
	@printf '  %-18s %s\n' 'fmt' 'ruff format + fix'
	@printf '  %-18s %s\n' 'web-test' 'tsc + eslint + vitest + build + bundle budget'
	@printf '  %-18s %s\n' 'web-check' 'Playwright + axe on the static build'
	@printf '  %-18s %s\n' 'web-live-check' 'opt-in: one real question via the dev server'
	@printf '  %-18s %s\n' 'contract-check' 'zod parses the recorded API bodies'
	@printf '  %-18s %s\n' 'secret-scan' 'gitleaks + token-prefix grep'
	@printf '  %-18s %s\n' 'forbidden-strings' 'private-name gate'
	@printf '  %-18s %s\n' 'licence-scan' '12-word-window licence gate'
	@printf '  %-18s %s\n' 'public-text' 'public JSON text gate'
	@printf '  %-18s %s\n' 'honesty' 'README claim gate'
	@printf '  %-18s %s\n' 'prepush' 'all pre-push gates'

env:
	uv run --no-project python infra/make_env.py

sync:
	uv sync --frozen --extra ingest --group dev

hooks:
	git config core.hooksPath .githooks

models:
	@test -f scripts/ollama_models.sh || { echo "make models: not built yet (phase P1b)" >&2; exit 1; }
	bash scripts/ollama_models.sh

tokenizer:
	uv run python scripts/fetch_tokenizer.py

docling-models:
	@test -f scripts/docling_models.py || { echo "make docling-models: not built yet (phase P2-A)" >&2; exit 1; }
	uv run python scripts/docling_models.py

up:
	$(COMPOSE) up -d --wait

down:
	$(COMPOSE) down

migrate:
	uv run python -m footnote db migrate

fetch-data:
	uv run --no-project python scripts/data_fetch.py fetch $(if $(DATASET_SRC),--src "$(DATASET_SRC)")

verify-data:
	uv run --no-project python scripts/data_fetch.py verify $(if $(DATASET_SRC),--src "$(DATASET_SRC)") $(if $(REMOTE),--remote)

mirror:
	uv run scripts/mirror.py

lexicon:
	uv run python scripts/build_lexicon.py $(if $(REFRESH),--refresh)

ingest-library:
	uv run python -m footnote ingest library --index $(or $(INDEX),all)

demo:
	uv run python -m footnote demo

# API (uvicorn on 127.0.0.1:8040, one worker process; host/port from config/settings.yaml) + job worker.
# Ctrl-C stops both.
dev:
	@trap 'kill $$(jobs -p) 2>/dev/null' INT TERM EXIT; \
	uv run python -m footnote serve & \
	uv run python -m footnote worker & \
	wait

# Web console (web/). npm ci reruns only when package-lock.json changes.
WEB_DEPS = web/node_modules/.package-lock.json

$(WEB_DEPS): web/package-lock.json
	cd web && npm ci --no-audit --no-fund
	@touch $@

web-dev: $(WEB_DEPS)
	cd web && $(if $(MOCKS),npm run dev:mock,npm run dev)

probe:
	uv run python -m footnote llm probe

ask:
	@test -n "$(Q)" || { echo 'usage: make ask Q="..." [PROVIDER=auto|ollama|nvidia]' >&2; exit 2; }
	uv run python -m footnote ask "$(Q)" $(if $(PROVIDER),--provider $(PROVIDER))

eval:
	@test -n "$(SPLIT)" || { echo 'usage: make eval SPLIT=dev|test [PROVIDER=ollama|nvidia]' >&2; exit 2; }
	uv run python -m footnote eval run --split $(SPLIT) $(if $(PROVIDER),--provider $(PROVIDER))

tune:
	uv run python -m footnote eval tune

rescore:
	@test -n "$(RUN)" || { echo 'usage: make rescore RUN=<run id or dir>' >&2; exit 2; }
	uv run python -m footnote eval rescore --run $(RUN)

ingest-repro:
	uv run python -m footnote eval repro --level ingest

retrieval-repro:
	uv run python -m footnote eval repro --level retrieval

eval-repro:
	uv run python -m footnote eval repro --level eval $(if $(PROVIDER),--provider $(PROVIDER))

gpu-check:
	uv run python -m footnote gpu check

readme:
	uv run python scripts/readme_numbers.py

export:
	uv run python -m footnote export

# Everything except integration and live tests (markers are applied by directory in tests/conftest.py).
test:
	uv run pytest -q -m "not integration and not live"

# Needs `make up`; skips (does not fail) when Postgres is unreachable.
test-integration:
	uv run pytest -q -m integration $$(for d in tests/integration tests/crypto tests/security; do [ -d $$d ] && echo $$d; done)

test-live:
	@test -d tests/live || { echo "make test-live: no live tests yet" >&2; exit 1; }
	FOOTNOTE_LIVE=1 uv run pytest -q -m live tests/live

lint:
	uv run ruff check . && uv run ruff format --check .

fmt:
	uv run ruff format . && uv run ruff check --fix .

web-test: $(WEB_DEPS)
	cd web && npm run typecheck && npm run lint && npm test && npm run build && npm run budget

# Needs Playwright Chromium once: cd web && npx playwright install chromium
web-check: $(WEB_DEPS)
	cd web && npm run check

# Opt-in, never in CI: needs `make dev` (API + worker) and Ollama running.
web-live-check: $(WEB_DEPS)
	cd web && npm run check:live

contract-check: $(WEB_DEPS)
	cd web && npm run contract

secret-scan:
	bash scripts/secret_scan.sh

forbidden-strings:
	bash scripts/forbidden_strings.sh

licence-scan:
	python3 scripts/licence_scan.py

public-text:
	python3 scripts/public_text.py

honesty:
	bash scripts/honesty.sh

prepush: secret-scan forbidden-strings licence-scan public-text
