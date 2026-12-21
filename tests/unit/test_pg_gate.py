"""tests/conftest.py: an unreachable Postgres skips integration tests, unless FOOTNOTE_REQUIRE_PG=1 (CI) fails them."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"
DOWN = "Postgres unreachable (OperationalError); run `make up`"


@pytest.fixture
def gate(monkeypatch):
    """A private copy of tests/conftest.py whose Postgres probe reports `down`."""
    spec = importlib.util.spec_from_file_location("conftest_copy_for_pg_gate", CONFTEST)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, mod)  # its dataclass needs the module registered
    spec.loader.exec_module(mod)
    mod._PG_PROBE["reason"] = DOWN
    monkeypatch.delenv("FOOTNOTE_LIVE", raising=False)
    return mod


def integration_item():
    return SimpleNamespace(keywords={"integration": True})


def outcome(fn, *args) -> tuple[str, str]:
    """("fail" | "skip" | "ok", message): a skip must not hide a missing fail."""
    try:
        fn(*args)
    except pytest.fail.Exception as exc:
        return "fail", str(exc)
    except pytest.skip.Exception as exc:
        return "skip", str(exc)
    return "ok", ""


def test_unreachable_postgres_skips_by_default(gate, monkeypatch):
    monkeypatch.delenv("FOOTNOTE_REQUIRE_PG", raising=False)
    kind, msg = outcome(gate.pytest_runtest_setup, integration_item())
    assert kind == "skip" and "unreachable" in msg


def test_unreachable_postgres_fails_when_required(gate, monkeypatch):
    monkeypatch.setenv("FOOTNOTE_REQUIRE_PG", "1")
    kind, msg = outcome(gate.pytest_runtest_setup, integration_item())
    assert kind == "fail" and "FOOTNOTE_REQUIRE_PG" in msg and "unreachable" in msg


def test_pg_fixture_fails_when_required(gate, monkeypatch):
    monkeypatch.setenv("FOOTNOTE_REQUIRE_PG", "1")
    kind, _ = outcome(lambda: next(gate.pg.__wrapped__()))
    assert kind == "fail"


def test_reachable_postgres_neither_skips_nor_fails(gate, monkeypatch):
    monkeypatch.setenv("FOOTNOTE_REQUIRE_PG", "1")
    gate._PG_PROBE["reason"] = None
    assert outcome(gate.pytest_runtest_setup, integration_item()) == ("ok", "")
