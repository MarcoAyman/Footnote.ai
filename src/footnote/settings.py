"""Typed settings: `config/settings.yaml` plus secrets from the environment / `.env`.

- Every group is a pydantic model with ``extra="forbid"``: an unknown or misspelt key fails at load.
- Models are frozen; change values in the YAML (tests: the ``make_settings`` fixture), never at runtime.
- Secrets come only from the process environment, then the repo-root ``.env`` (env wins). They are
  ``SecretStr``: repr, str and ``model_dump`` never show the value. ``public_dump()`` leaves them out entirely.
- ``FOOTNOTE_SETTINGS`` overrides the YAML path, ``FOOTNOTE_ENV_FILE`` the ``.env`` path.
"""

from __future__ import annotations

import base64
import binascii
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS_PATH = REPO_ROOT / "config" / "settings.yaml"
DEFAULT_ENV_PATH = REPO_ROOT / ".env"


class SettingsError(RuntimeError):
    """Raised for a missing or invalid settings file or a required secret that is absent."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PathsSettings(_Model):
    data_dir: str
    corpus_dir: str
    blobs_dir: str
    models_dir: str
    manifest_path: str
    profile_path: str
    runs_dir: str
    atlas_dir: str
    migrations_dir: str
    prompts_dir: str
    lexicon_path: str
    chunking_path: str
    normalise_path: str
    answer_schema_path: str
    note_schema_path: str
    results_dir: str
    headline_path: str
    web_data_dir: str
    web_dist_dir: str
    shm_dir: str
    recorded_dir: str


class DbSettings(_Model):
    host: str
    port: int
    database: str | None = None
    pool_min: int = Field(ge=0)
    pool_max: int = Field(ge=1)
    connect_timeout_s: int = Field(ge=1)
    application_name: str


class ApiSettings(_Model):
    host: str
    port: int
    workers: Literal[1]
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    csrf_header: str
    csrf_value: str
    no_store_markers: tuple[str, ...]
    max_upload_bytes: int = Field(gt=0)
    pdf_magic: str
    version: str
    turn_workers: int = Field(default=2, gt=0)


class SessionSettings(_Model):
    default_provider: Literal["ollama", "nvidia"]
    thinking_default: bool
    max_turns: int = Field(gt=0)
    max_message_chars: int = Field(gt=0)


class RequestParams(_Model):
    temperature: float
    seed: int
    presence_penalty: float


class OllamaProfile(_Model):
    base_url: str
    native_url: str
    chat_model: str
    chat_model_digest: str | None = None
    base_model: str
    base_model_digest: str
    modelfile: str
    modelfile_params: dict[str, float | int]
    context_tokens: int = Field(gt=0)
    context_assumed: bool
    max_tokens: int = Field(gt=0)
    thinking_reserve: int = Field(ge=0)


class NvidiaProfile(_Model):
    base_url: str
    api_key_env: str
    chat_models: tuple[str, ...] = Field(min_length=1)
    context_tokens: int = Field(gt=0)
    context_assumed: bool
    max_tokens: int = Field(gt=0)
    thinking_reserve: int = Field(ge=0)


class ProvidersSettings(_Model):
    cli_provider: Literal["auto", "ollama", "nvidia"]
    fallback_product: Literal["cloud_to_local"]
    local_concurrency: int = Field(ge=1)
    timeout_s: float = Field(gt=0)
    max_attempts: int = Field(ge=1)
    request_params: RequestParams
    reasoning_effort_off: str
    reasoning_effort_on: str
    ollama: OllamaProfile
    nvidia: NvidiaProfile


class ProbeSettings(_Model):
    interval_s: int = Field(gt=0)
    nvidia_cache_s: int = Field(gt=0)
    full_probe_max_tokens: int = Field(ge=1)
    ingest_lock_path: str


class EmbeddingSettings(_Model):
    model: str
    digest: str
    dims: int
    endpoint: str
    num_ctx: int
    truncate: bool
    batch_size: int = Field(ge=1)
    query_one_at_a_time: bool


class IngestSettings(_Model):
    max_pages: int = Field(gt=0)
    doc_time_limit_s: int = Field(gt=0)
    docling_device: Literal["cpu"]
    ocr_languages: tuple[str, ...]
    docling_artifacts_dir: str
    ocr_engine: Literal["rapidocr"]
    triage_skip_max_chars: int = Field(ge=0)
    triage_text_min_chars: int = Field(ge=0)
    triage_min_printable: float = Field(ge=0, le=1)
    triage_min_wordlike: float = Field(ge=0, le=1)
    triage_ocr_min_image_cover: float = Field(ge=0, le=1)
    probe_min_share: float = Field(ge=0, le=1)
    locator_min_share: float = Field(ge=0, le=1)
    coverage_gap_warn: float = Field(ge=0, le=1)
    atlas_random_state: int
    atlas_n_jobs: int = Field(ge=1)
    atlas_n_neighbors: int = Field(ge=2)
    atlas_min_dist: float = Field(ge=0)
    atlas_metric: Literal["cosine"]


class ChunkingSettings(_Model):
    parent_cap_tokens: int = Field(gt=0)
    generic_words: int = Field(gt=0)
    generic_overlap_words: int = Field(ge=0)
    leaf_split_tokens: int = Field(gt=0)
    leaf_hard_max_tokens: int = Field(gt=0)
    header_plus_leaf_max_tokens: int = Field(gt=0)


class ArmWeights(_Model):
    anchor: float = Field(ge=0)
    bm25: float = Field(ge=0)
    dense: float = Field(ge=0)


class RetrievalSettings(_Model):
    top_k_per_arm: int = Field(gt=0)
    rrf_k: int = Field(gt=0)
    weights: ArmWeights
    fused_top_k: int = Field(gt=0)
    grade_ok_min: float = Field(ge=-1, le=1)
    grade_low_min: float = Field(ge=-1, le=1)
    bm25_k1: float
    bm25_b: float
    stemmer_languages: tuple[str, ...]
    dense_exact: Literal[True]


class AnswerSettings(_Model):
    min_quote_words: int = Field(gt=0)
    schema_repair_calls: int = Field(ge=0)
    max_passages: int = Field(gt=0)


class ContextBudgets(_Model):
    local: int = Field(gt=0)
    local_thinking: int = Field(gt=0)
    cloud: int = Field(gt=0)


class MemorySettings(_Model):
    trigger_share: float = Field(gt=0, lt=1)
    keep_last_answered: int = Field(ge=0)
    rewrite_turns: int = Field(gt=0)
    context_budget_tokens: ContextBudgets
    trigger_override_tokens: int | None = None
    note_provider: Literal["ollama"]
    note_reply_max_words: int = Field(gt=0)
    tokenizer_path: str
    tokenizer_repo: str
    tokenizer_revision: str
    tokenizer_sha256: str
    estimate_factor: float = Field(ge=1)


class CryptoSettings(_Model):
    master_key_env: str
    keystore_path: str
    version_byte: int = Field(ge=0, le=255)
    nonce_bytes: Literal[12]
    dek_bytes: Literal[32]
    hmac_info: str
    library_key_id: str
    dek_cache_size: int = Field(ge=1)


class WorkerSettings(_Model):
    poll_interval_s: float = Field(gt=0)
    stale_lock_minutes: int = Field(gt=0)
    max_attempts: int = Field(ge=1)
    janitor_interval_s: int = Field(ge=0)


class RunsSettings(_Model):
    float_dp: int = Field(ge=0)
    run_id_hex: int = Field(ge=4)


class GpuSettings(_Model):
    lock_path: str
    busy_vram_mb: int = Field(ge=0)


class EvalSettings(_Model):
    fallback: Literal["none"]
    model_walk: Literal[False]
    concurrency: Literal[1]
    max_failed_share: float = Field(ge=0, le=1)
    headline_provider: Literal["ollama", "nvidia"]
    cloud_answerer: str
    judge_candidates: tuple[str, ...]
    drafter_fallback: str
    judge_correct_min: int
    nvidia_stop_after: int = Field(ge=1)
    repro_runs: int = Field(ge=1)
    vector_tolerance: float = Field(gt=0)
    bootstrap_resamples: int = Field(gt=0)
    bootstrap_seed: int


class Secrets(_Model):
    """Values from the environment / `.env`. Missing ones are None; consumers raise when they need them."""

    postgres_user: str | None = None
    postgres_db: str | None = None
    postgres_password: SecretStr | None = None
    master_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None

    def master_key_bytes(self) -> bytes:
        """The decoded 32-byte KEK. Raises SettingsError (without the value) when absent or malformed."""
        if self.master_key is None:
            raise SettingsError("FOOTNOTE_MASTER_KEY is not set (run `make env`)")
        try:
            raw = base64.b64decode(self.master_key.get_secret_value(), validate=True)
        except (binascii.Error, ValueError):
            raise SettingsError("FOOTNOTE_MASTER_KEY is not valid base64") from None
        if len(raw) != 32:
            raise SettingsError("FOOTNOTE_MASTER_KEY must decode to 32 bytes")
        return raw


class Settings(_Model):
    paths: PathsSettings
    db: DbSettings
    api: ApiSettings
    sessions: SessionSettings
    providers: ProvidersSettings
    probe: ProbeSettings
    families: dict[str, str]
    embedding: EmbeddingSettings
    ingest: IngestSettings
    chunking: ChunkingSettings
    retrieval: RetrievalSettings
    answer: AnswerSettings
    memory: MemorySettings
    crypto: CryptoSettings
    worker: WorkerSettings
    runs: RunsSettings
    gpu: GpuSettings
    eval: EvalSettings
    secrets: Secrets = Field(default_factory=Secrets, repr=False)

    def resolve(self, path: str | Path) -> Path:
        """Absolute path for a settings path (relative ones resolve against the repo root)."""
        p = Path(path)
        return p if p.is_absolute() else REPO_ROOT / p

    def public_dump(self) -> dict[str, Any]:
        """Everything except secrets, JSON-ready. Input to the config digest (runs/fingerprint.py)."""
        return self.model_dump(mode="json", exclude={"secrets"})

    def db_name(self) -> str:
        name = self.db.database or self.secrets.postgres_db
        if not name:
            raise SettingsError("no database name: set POSTGRES_DB in .env or db.database in settings")
        return name

    def db_conninfo(self, dbname: str | None = None) -> str:
        """libpq conninfo for the configured Postgres. Contains the password: never log or print it."""
        from psycopg.conninfo import make_conninfo

        s = self.secrets
        if not s.postgres_user or s.postgres_password is None:
            raise SettingsError("POSTGRES_USER / POSTGRES_PASSWORD are not set (run `make env`)")
        return make_conninfo(
            host=self.db.host,
            port=self.db.port,
            dbname=dbname or self.db_name(),
            user=s.postgres_user,
            password=s.postgres_password.get_secret_value(),
            connect_timeout=self.db.connect_timeout_s,
            application_name=self.db.application_name,
        )


# --- loading -------------------------------------------------------------------------------------


def read_env_file(path: Path) -> dict[str, str]:
    """Tiny stdlib `.env` parser: KEY=VALUE lines, `#` comments, optional `export ` and matching quotes."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key:
            out[key] = value
    return out


def _secrets_from(env: dict[str, str], crypto_env: str, nvidia_env: str) -> Secrets:
    def val(name: str) -> str | None:
        v = env.get(name)
        return v if v else None

    def sec(name: str) -> SecretStr | None:
        v = val(name)
        return SecretStr(v) if v is not None else None

    return Secrets(
        postgres_user=val("POSTGRES_USER"),
        postgres_db=val("POSTGRES_DB"),
        postgres_password=sec("POSTGRES_PASSWORD"),
        master_key=sec(crypto_env),
        nvidia_api_key=sec(nvidia_env),
    )


def load_settings(
    settings_path: str | Path | None = None,
    env_file: str | Path | None = None,
    environ: dict[str, str] | None = None,
) -> Settings:
    """Build Settings without caching. Defaults follow FOOTNOTE_SETTINGS / FOOTNOTE_ENV_FILE."""
    environ = dict(os.environ if environ is None else environ)
    path = Path(settings_path or environ.get("FOOTNOTE_SETTINGS") or DEFAULT_SETTINGS_PATH)
    if not path.is_file():
        raise SettingsError(f"settings file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise SettingsError("settings file must hold a mapping")
    if "secrets" in data:
        raise SettingsError("secrets never live in settings.yaml; put them in .env")
    env_path = Path(env_file or environ.get("FOOTNOTE_ENV_FILE") or DEFAULT_ENV_PATH)
    merged = {**read_env_file(env_path), **{k: v for k, v in environ.items() if v}}
    crypto_env = (data.get("crypto") or {}).get("master_key_env", "FOOTNOTE_MASTER_KEY")
    nvidia_env = ((data.get("providers") or {}).get("nvidia") or {}).get("api_key_env", "NVIDIA_API_KEY")
    return Settings(**data, secrets=_secrets_from(merged, crypto_env, nvidia_env))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings (cached). Tests call reset_settings() after changing the env."""
    return load_settings()


def reset_settings() -> None:
    get_settings.cache_clear()
