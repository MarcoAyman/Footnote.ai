"""Public copies of the frozen test-set split files, and their check against the lock.

The frozen files `eval/testset/de_v1/{dev,test}.jsonl` stay git-ignored: some gold excerpts quote fetch-only
PDFs, whose text is not redistributed. `make` writes `eval/testset/de_v1_public/{dev,test}.jsonl`: the same lines,
except that every excerpt from a fetch-only document is cut to its first words (below the 12-word window of
`make licence-scan`) and marked `"excerpt_cut": true`.

`verify` needs the fetched corpus. It rebuilds each cut excerpt from the PDF (offsets + quote_sha256, as
`eval.tools.hydrate` does), restores the frozen line byte for byte and checks the sha256 of each file against
`eval/testset/de_v1.lock`. Exit code 0 only when both files match.

    uv run python scripts/split_public.py make
    uv run python scripts/split_public.py verify
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.tools import group_split, items
from eval.tools import text as T

FROZEN = ROOT / "eval" / "testset" / "de_v1"
PUBLIC = ROOT / "eval" / "testset" / "de_v1_public"
LOCK = ROOT / "eval" / "testset" / "de_v1.lock"
SPLITS = ("dev", "test")
GOLD_KEYS = ("gold", "alt_gold")


def cut(item: dict) -> dict:
    out = json.loads(json.dumps(item))
    for key in GOLD_KEYS:
        for g in out.get(key) or []:
            if not T.redistributable(g["file"]):
                g["excerpt"] = group_split.human_excerpt(g)
                g["excerpt_cut"] = True
    return out


def restore(item: dict) -> dict:
    out = json.loads(json.dumps(item))
    for key in GOLD_KEYS:
        for g in out.get(key) or []:
            if g.pop("excerpt_cut", False):
                quote = items.resolve_quote(g)
                if T.sha256_text(quote) != g["quote_sha256"]:
                    raise SystemExit(f"{item['id']}: {g['file']} p{g['pages'][0]} hash mismatch")
                g["excerpt"] = items.excerpt(quote)
    return out


def lines(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def make() -> int:
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        rows = [cut(it) for it in lines(FROZEN / f"{split}.jsonl")]
        (PUBLIC / f"{split}.jsonl").write_text(
            "".join(group_split.canonical_line(r) for r in rows), encoding="utf-8"
        )
        n = sum(1 for r in rows for k in GOLD_KEYS for g in r.get(k) or [] if g.get("excerpt_cut"))
        print(f"{split}: {len(rows)} items, {n} excerpts cut")
    return 0


def verify() -> int:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    ok = True
    for split in SPLITS:
        text = "".join(group_split.canonical_line(restore(it)) for it in lines(PUBLIC / f"{split}.jsonl"))
        got = hashlib.sha256(text.encode("utf-8")).hexdigest()
        want = lock["files"][split]["sha256"]
        print(f"{split}: {'matches the lock' if got == want else 'DIFFERS from the lock'} ({got[:12]})")
        ok = ok and got == want
    return 0 if ok else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("make", "verify"):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(make() if cmd == "make" else verify())
