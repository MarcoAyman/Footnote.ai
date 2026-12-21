"""Spine: deterministic ids, run ids, enums and the stage record."""

import uuid
from datetime import UTC, datetime

import pytest

from footnote.types import (
    ERROR_HTTP_STATUS,
    NS_FOOTNOTE,
    ErrorCode,
    ProviderChoice,
    StageRecord,
    chunk_display_id,
    library_document_id,
    make_run_id,
    parse_chunk_display_id,
    parse_provider_choice,
    parse_run_id,
    stage_dir_name,
)


def test_namespace_is_frozen():
    assert uuid.uuid5(uuid.NAMESPACE_DNS, "footnote.ai") == NS_FOOTNOTE


def test_library_id_deterministic():
    h = "ab" * 32
    assert library_document_id(h) == library_document_id(h.upper()) == uuid.uuid5(NS_FOOTNOTE, h)
    with pytest.raises(ValueError):
        library_document_id("xyz")


def test_display_id_round_trip():
    d = uuid.UUID("12345678-9abc-4def-8000-000000000000")
    did = chunk_display_id(d, 42)
    assert did == "12345678:00042"
    assert parse_chunk_display_id(did) == ("12345678", 42)
    with pytest.raises(ValueError):
        parse_chunk_display_id("12345678:42")


def test_run_id_format():
    rid = make_run_id("eval", now=datetime(2026, 12, 21, 1, 2, 3, tzinfo=UTC), suffix="deadbeef")
    assert rid == "20261221-010203_eval_deadbeef"
    assert parse_run_id(rid) == ("20261221-010203", "eval", "deadbeef")
    assert len(parse_run_id(make_run_id("ingest"))[2]) == 8
    with pytest.raises(ValueError):
        make_run_id("Bad Kind")


def test_stage_dir_and_record():
    assert stage_dir_name(3, "generate") == "stage3-generate"
    r = StageRecord(index=0, name="setup", status="ok", started_at="2026-12-21T00:00:00.000Z", ms=5)
    assert r.model_dump()["notes"] == []
    with pytest.raises(ValueError):
        StageRecord(index=0, name="x", status="ok", started_at="t", ms=1, extra=1)


def test_provider_aliases():
    assert parse_provider_choice("Local") is ProviderChoice.OLLAMA
    assert parse_provider_choice("cloud") is ProviderChoice.NVIDIA
    assert parse_provider_choice("auto") is ProviderChoice.AUTO


def test_every_error_code_has_a_status():
    assert set(ERROR_HTTP_STATUS) == set(ErrorCode)
