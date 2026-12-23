"""Settings: settings load, reject unknown keys, keep secrets out of repr/dumps."""

import pytest
from pydantic import ValidationError

from footnote.settings import SettingsError, get_settings, load_settings, read_env_file


def test_repo_settings_load(settings):
    assert settings.api.port == 8040 and settings.api.host == "127.0.0.1"
    assert settings.memory.context_budget_tokens.local == 6000
    assert settings.memory.context_budget_tokens.cloud == 12000
    assert settings.memory.trigger_share == 0.70
    assert settings.chunking.parent_cap_tokens == 900
    assert settings.sessions.default_provider == "ollama"
    assert get_settings() is get_settings()


def test_unknown_key_rejected(make_settings):
    with pytest.raises(ValidationError):
        make_settings({"retrieval": {"rrf_kk": 30}})
    with pytest.raises(ValidationError):
        make_settings({"nonsense": 1})


def test_override_applies(make_settings):
    s = make_settings({"retrieval": {"rrf_k": 30}})
    assert s.retrieval.rrf_k == 30


def test_secret_repr_and_dump(make_settings):
    s = make_settings(env={"NVIDIA_API_KEY": "nvapi-TESTVALUE"})
    blob = repr(s) + str(s) + repr(s.secrets) + str(s.public_dump())
    assert "nvapi-TESTVALUE" not in blob
    assert "not-a-real-password" not in blob
    assert "secrets" not in s.public_dump()
    assert s.secrets.nvidia_api_key.get_secret_value() == "nvapi-TESTVALUE"
    assert len(s.secrets.master_key_bytes()) == 32


def test_bad_master_key(make_settings):
    s = make_settings(env={"FOOTNOTE_MASTER_KEY": "dG9vLXNob3J0"})
    with pytest.raises(SettingsError) as e:
        s.secrets.master_key_bytes()
    assert "dG9v" not in str(e.value)


def test_secrets_in_yaml_rejected(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("secrets: {}\n")
    with pytest.raises(SettingsError):
        load_settings(p, env_file=tmp_path / "none.env", environ={})


def test_env_parser(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# c\nA=1\nexport B='two'\nC=\"3\"\n\nbad line\nD=\n")
    assert read_env_file(p) == {"A": "1", "B": "two", "C": "3", "D": ""}


def test_environment_beats_env_file(tmp_path, settings):
    from footnote.settings import DEFAULT_SETTINGS_PATH

    p = tmp_path / ".env"
    p.write_text("POSTGRES_USER=fromfile\n")
    s = load_settings(DEFAULT_SETTINGS_PATH, env_file=p, environ={"POSTGRES_USER": "fromenv"})
    assert s.secrets.postgres_user == "fromenv"


def test_conninfo_uses_override_db(make_settings):
    s = make_settings({"db": {"database": "footnote_test_x"}})
    info = s.db_conninfo()
    assert "dbname=footnote_test_x" in info and "port=54121" in info
