import datetime as dt
import json
import uuid
from enum import Enum
from pathlib import Path

import pytest

from footnote.runs.canonical import canonical_bytes, canonical_json, sha256_canonical, write_json, write_jsonl


def test_key_order_and_float_noise_stable():
    a = {"b": 1.0000001, "a": [1, 2.5], "c": {"y": 1, "x": 2}}
    b = {"c": {"x": 2, "y": 1}, "a": [1, 2.5000000001], "b": 1.0000002}
    assert canonical_json(a) == canonical_json(b)
    assert sha256_canonical(a) == sha256_canonical(b)
    assert canonical_json({"a": 1, "b": 2}) == '{"a":1,"b":2}'


def test_float_rounding_and_neg_zero():
    assert canonical_json([-0.0, 0.1234567891]) == "[0.0,0.123457]"
    assert canonical_json(True) == "true" and canonical_json(3) == "3"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
def test_nan_inf_rejected(bad):
    with pytest.raises(ValueError):
        canonical_json({"x": bad})


def test_types():
    class E(Enum):
        A = "a"

    u = uuid.UUID(int=5)
    when = dt.datetime(2026, 1, 2, 3, 4, 5, 6000, tzinfo=dt.UTC)
    out = json.loads(canonical_json({"t": (1, 2), "u": u, "e": E.A, "p": Path("a/b"), "d": when}))
    assert out == {"t": [1, 2], "u": str(u), "e": "a", "p": "a/b", "d": "2026-01-02T03:04:05.006Z"}
    with pytest.raises(TypeError):
        canonical_json({1, 2})
    with pytest.raises(TypeError):
        canonical_json({1: "x"})
    with pytest.raises(ValueError):
        canonical_json(dt.datetime(2026, 1, 1))


def test_non_ascii_kept():
    assert canonical_bytes({"k": "Straße §"}) == '{"k":"Straße §"}'.encode()


def test_write_json_and_jsonl(tmp_path):
    write_json(tmp_path / "d" / "a.json", {"b": 1, "a": 2})
    assert (tmp_path / "d" / "a.json").read_bytes() == b'{"a":2,"b":1}\n'
    write_jsonl(tmp_path / "r.jsonl", [{"z": 1}, {"y": 2}])
    assert (tmp_path / "r.jsonl").read_bytes() == b'{"z":1}\n{"y":2}\n'
    assert not list(tmp_path.rglob("*.tmp"))
