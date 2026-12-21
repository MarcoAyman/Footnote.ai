"""Fetch the pinned chat tokenizer (memory.tokenizer_*) used for chunk token counts and memory estimates.

Stdlib only. Downloads tokenizer.json at the pinned revision, checks its sha256 and writes it to
memory.tokenizer_path. Exits 0 when the file is already present with the right hash.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

import yaml  # pyyaml is a core dependency

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    mem = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))["memory"]
    dest = ROOT / mem["tokenizer_path"]
    want = mem["tokenizer_sha256"]
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == want:
        print(f"tokenizer ok: {mem['tokenizer_path']}")
        return 0
    url = f"https://huggingface.co/{mem['tokenizer_repo']}/resolve/{mem['tokenizer_revision']}/tokenizer.json"
    with urllib.request.urlopen(url, timeout=60) as resp:
        data = resp.read()
    got = hashlib.sha256(data).hexdigest()
    if want and got != want:
        print(f"tokenizer sha256 mismatch: got {got}", file=sys.stderr)
        return 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    print(f"tokenizer written: {mem['tokenizer_path']} sha256 {got}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
