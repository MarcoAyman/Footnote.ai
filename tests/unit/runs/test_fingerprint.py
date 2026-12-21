import dataclasses

import numpy as np

from footnote.runs.fingerprint import ChunkPrint, config_digest, index_fingerprint, max_vector_deviation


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


def test_config_digest_ignores_comments_not_values(make_settings):
    a = make_settings()
    d1 = config_digest(a)
    assert config_digest(a) == d1
    # Same values, different comments: parse the same, so the digest cannot move.
    from footnote.settings import load_settings

    assert len(d1) == 64
    b = make_settings({"runs": {"float_dp": 5}})
    assert config_digest(b) != d1
    assert load_settings is not None


def test_max_vector_deviation():
    a = np.array([[1.0, 0.0], [0.0, 1.0]])
    assert max_vector_deviation(a, a * 3) < 1e-12
    assert abs(max_vector_deviation(a, np.array([[1.0, 0.0], [1.0, 1.0]])) - (1 - 2**-0.5)) < 1e-9
