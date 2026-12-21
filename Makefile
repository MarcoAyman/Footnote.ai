SHELL := /bin/bash
COMPOSE = docker compose -f infra/docker-compose.yml --env-file .env

.PHONY: help env sync hooks models up down migrate fetch-data verify-data mirror lexicon ingest-library demo dev web-dev probe ask eval tune rescore ingest-repro retrieval-repro eval-repro gpu-check readme export test test-integration test-live lint fmt web-test web-check web-live-check contract-check secret-scan forbidden-strings licence-scan public-text honesty prepush

.DEFAULT_GOAL := help

help:
	@echo 'Footnote.ai make targets:'
	@printf '  %-18s %s\n' 'env' 'create/top up .env (never prints values)'
	@printf '  %-18s %s\n' 'sync' 'uv sync --frozen (core + ingest + dev)'
	@printf '  %-18s %s\n' 'hooks' 'set core.hooksPath to .githooks'
	@printf '  %-18s %s\n' 'models' 'pull and create Ollama models'
	@printf '  %-18s %s\n' 'up' 'start Postgres and wait until healthy'
	@printf '  %-18s %s\n' 'down' 'stop Postgres (volume kept)'
	@printf '  %-18s %s\n' 'migrate' 'apply DB migrations'
	@printf '  %-18s %s\n' 'fetch-data' 'download the corpus (DATASET_SRC=... optional)'
	@printf '  %-18s %s\n' 'verify-data' 'verify corpus hashes (DATASET_SRC=, REMOTE=1)'
	@printf '  %-18s %s\n' 'mirror' 'build the data mirror tarball'
	@printf '  %-18s %s\n' 'lexicon' 'rebuild config/lexicon.yaml'
	@printf '  %-18s %s\n' 'ingest-library' 'build the index'
	@printf '  %-18s %s\n' 'demo' 'load demo session'
	@printf '  %-18s %s\n' 'dev' 'API + worker'
	@printf '  %-18s %s\n' 'web-dev' 'Vite dev server'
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
	@printf '  %-18s %s\n' 'web-test' 'web tests'
	@printf '  %-18s %s\n' 'web-check' 'web e2e + axe'
	@printf '  %-18s %s\n' 'web-live-check' 'web live check'
	@printf '  %-18s %s\n' 'contract-check' 'API contract check'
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
	@echo "make models: not built yet (phase P2)" >&2; exit 1

up:
	$(COMPOSE) up -d --wait

down:
	$(COMPOSE) down

migrate:
	@echo "make migrate: not built yet (phase P1a)" >&2; exit 1

fetch-data:
	uv run --no-project python scripts/data_fetch.py fetch $(if $(DATASET_SRC),--src "$(DATASET_SRC)")

verify-data:
	uv run --no-project python scripts/data_fetch.py verify $(if $(DATASET_SRC),--src "$(DATASET_SRC)") $(if $(REMOTE),--remote)

mirror:
	uv run scripts/mirror.py

lexicon:
	@echo "make lexicon: not built yet (phase P2)" >&2; exit 1

ingest-library:
	@echo "make ingest-library: not built yet (phase P2)" >&2; exit 1

demo:
	@echo "make demo: not built yet (phase P4)" >&2; exit 1

dev:
	@echo "make dev: not built yet (phase P1b)" >&2; exit 1

web-dev:
	@echo "make web-dev: not built yet (phase P5)" >&2; exit 1

probe:
	@echo "make probe: not built yet (phase P1b)" >&2; exit 1

ask:
	@echo "make ask: not built yet (phase P4)" >&2; exit 1

eval:
	@echo "make eval: not built yet (phase P7)" >&2; exit 1

tune:
	@echo "make tune: not built yet (phase P7)" >&2; exit 1

rescore:
	@echo "make rescore: not built yet (phase P7)" >&2; exit 1

ingest-repro:
	@echo "make ingest-repro: not built yet (phase P8)" >&2; exit 1

retrieval-repro:
	@echo "make retrieval-repro: not built yet (phase P8)" >&2; exit 1

eval-repro:
	@echo "make eval-repro: not built yet (phase P8)" >&2; exit 1

gpu-check:
	@echo "make gpu-check: not built yet (phase P7)" >&2; exit 1

readme:
	@echo "make readme: not built yet (phase P9)" >&2; exit 1

export:
	@echo "make export: not built yet (phase P5)" >&2; exit 1

test:
	uv run pytest tests/unit -q

test-integration:
	@echo "make test-integration: not built yet (phase P1a)" >&2; exit 1

test-live:
	@echo "make test-live: not built yet (phase P4)" >&2; exit 1

lint:
	uv run ruff check . && uv run ruff format --check .

fmt:
	uv run ruff format . && uv run ruff check --fix .

web-test:
	@echo "make web-test: not built yet (phase P5)" >&2; exit 1

web-check:
	@echo "make web-check: not built yet (phase P5)" >&2; exit 1

web-live-check:
	@echo "make web-live-check: not built yet (phase P5)" >&2; exit 1

contract-check:
	@echo "make contract-check: not built yet (phase P5)" >&2; exit 1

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
