import dataclasses
import os
from pathlib import Path

import numpy as np

from footnote.runs.fingerprint import ChunkPrint, config_digest, index_fingerprint, max_vector_deviation
from footnote.settings import load_settings

SETTINGS_YAML = Path(__file__).resolve().parents[3] / "config" / "settings.yaml"


def cp(doc="d1", n=0, **kw):
    return ChunkPrint(
        **{
            "document_id": doc,
            "ordinal": n,
            "display_id": f"{doc[:8]}:{n:05d}",
            "text_sha256": "a" * 64,
            "anchors": {"s": "§1", "p": None},
            "page_start": 1,
            "page_end": 1,
            "char_start": 0,
            "char_end": 10,
            "tokens": 5,
            **kw,
        }
    )


def test_order_independent():
    cs = [cp("d1", 0), cp("d1", 1), cp("d2", 0)]
    assert index_fingerprint(cs, "x") == index_fingerprint(list(reversed(cs)), "x")


def test_every_field_changes_it():
    base = index_fingerprint([cp()], "x")
    for field, val in [
        ("display_id", "zz:00000"), ("text_sha256", "b" * 64), ("anchors", {"s": "§2"}), ("page_start", 2),
        ("page_end", 3), ("char_start", 1), ("char_end", 11), ("tokens", 6),
    ]:  # fmt: skip
        assert index_fingerprint([dataclasses.replace(cp(), **{field: val})], "x") != base, field
    assert index_fingerprint([cp()], "y") != base


def test_config_digest_ignores_comments_not_values(make_settings, tmp_path):
    make_settings()  # a temp .env with fake secrets, named by FOOTNOTE_ENV_FILE
    env = os.environ["FOOTNOTE_ENV_FILE"]
    original = SETTINGS_YAML.read_text(encoding="utf-8")
    line = "  float_dp: 6               # canonical JSON rounds floats to 6 dp (repro level 1); frozen"
    assert line in original

    def digest(text: str) -> str:
        path = tmp_path / f"s{len(list(tmp_path.glob('s*.yaml')))}.yaml"
        path.write_text(text, encoding="utf-8")
        return config_digest(load_settings(path, env_file=env, environ={}))

    base = digest(original)
    assert len(base) == 64 and digest(original) == base
    # Comments only: an inline comment rewritten, the header edited, a line added. The digest must not move.
    recommented = (
        original.replace(line, "  float_dp: 6  # a different comment").replace(
            "# Footnote", "# Footnote (edited header)", 1
        )
        + "\n# a trailing comment added by the test\n"
    )
    assert recommented != original
    assert digest(recommented) == base
    # A value: the digest moves.
    assert digest(original.replace(line, "  float_dp: 5")) != base


def test_max_vector_deviation():
    a = np.array([[1.0, 0.0], [0.0, 1.0]])
    assert max_vector_deviation(a, a * 3) < 1e-12
    assert abs(max_vector_deviation(a, np.array([[1.0, 0.0], [1.0, 1.0]])) - (1 - 2**-0.5)) < 1e-9
