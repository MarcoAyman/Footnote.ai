"""db/repos/_codes.py: clear code columns accept `^[a-z0-9_:.-]{1,64}$` only, and never echo a rejected value."""

from __future__ import annotations

import pytest

from footnote.db.repos._codes import CODE_PATTERN, CodeError, check_code, check_code_keys

TEXT = "Some document text"


@pytest.mark.parametrize(
    "code", ["parse_failed", "code:no_evidence", "leaf_over_max", "a.b-c", "x" * 64, "0"]
)
def test_codes_pass(code):
    assert check_code(code, "jobs.error_code") == code


@pytest.mark.parametrize("bad", [TEXT, "Parse_failed", "", "x" * 65, "a/b", "ä", "a\nb", "a b"])
def test_text_is_rejected_without_echo(bad):
    with pytest.raises(CodeError) as e:
        check_code(bad, "jobs.error_code")
    assert "jobs.error_code" in str(e.value)
    if bad:
        assert bad not in str(e.value)
    assert isinstance(e.value, ValueError)


def test_none_passes_where_allowed():
    assert check_code(None, "turns.error_code") is None


def test_keys_checked_at_every_depth():
    ok = {"hits": 3, "input": {"leaves": 2, "lanes": [{"text": 1}]}, "notes": ["exception:RuntimeError"]}
    assert check_code_keys(ok, "traces.summary") is ok
    for bad in ({TEXT: 1}, {"a": {TEXT: 1}}, {"a": [{"ok": 1}, {TEXT: 2}]}, {"": 1}, {1: 2}):
        with pytest.raises(CodeError) as e:
            check_code_keys(bad, "traces.summary")
        assert TEXT not in str(e.value)


def test_pattern_is_the_documented_one():
    assert CODE_PATTERN == r"^[a-z0-9_:.-]{1,64}$"
