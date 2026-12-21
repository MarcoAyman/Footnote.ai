"""Live: `ollama show` reports exactly providers.ollama.modelfile_params (7.1); and the Modelfile file matches."""

import re
from pathlib import Path

import httpx

from footnote.settings import get_settings


def test_ollama_show_parameters_equal_settings():
    s = get_settings()
    o = s.providers.ollama
    r = httpx.post(o.native_url + "/api/show", json={"model": o.chat_model}, timeout=10)
    r.raise_for_status()
    got = {}
    for line in r.json()["parameters"].splitlines():
        k, _, v = line.partition(" ")
        got[k] = float(v.strip())
    for k, v in o.modelfile_params.items():
        assert got.get(k) == float(v), (k, got.get(k), v)


def test_modelfile_text_matches_settings():
    s = get_settings()
    text = Path(s.resolve(s.providers.ollama.modelfile)).read_text(encoding="utf-8")
    assert re.search(rf"^FROM {re.escape(s.providers.ollama.base_model)}$", text, re.MULTILINE)
    for k, v in s.providers.ollama.modelfile_params.items():
        assert re.search(rf"^PARAMETER {k} {v}$", text, re.MULTILINE), k
