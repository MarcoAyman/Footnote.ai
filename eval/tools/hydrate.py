"""Refill the git-ignored eval/private/ quotes from the local corpus by offsets (plan 10.7, 12.3).

The public split files hold only `file, pages, char_start, char_end, quote_sha256` (+ a capped excerpt). Anyone
with the same PDF bytes rebuilds every gold quote: offsets index normalise(pdftotext page text) (text.py), and
each slice must hash to `quote_sha256`. Reference answers of fetch-only items cannot be rebuilt from the corpus;
they exist only in the private split files of the machine that drafted them.

CLI: `uv run python -m eval.tools.hydrate [--split dev|test|all]` writes eval/private/de_v1/quotes.jsonl and exits
non-zero on any mismatch (corpus drift or a missing file).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from eval.tools import items
from eval.tools import text as T

SPLIT_DIR = T.ROOT / "eval" / "testset" / "de_v1"
OUT = T.PRIVATE / "de_v1" / "quotes.jsonl"


def hydrate_item(item: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Quotes for one public item, plus a list of problems."""
    rec: dict[str, Any] = {"id": item["id"], "quotes": []}
    problems = []
    for i, g in enumerate(items.all_gold(item)):
        try:
            q = items.resolve_quote(g)
        except FileNotFoundError:
            problems.append(f"{item['id']} gold[{i}]: {g['file']} not fetched")
            continue
        if T.sha256_text(q) != g["quote_sha256"]:
            problems.append(f"{item['id']} gold[{i}]: {g['file']} p{g['pages'][0]} hash mismatch")
            continue
        rec["quotes"].append(
            {"file": g["file"], "pages": g["pages"], "quote_sha256": g["quote_sha256"], "quote": q}
        )
    return rec, problems


def hydrate(paths: list[Path], out: Path = OUT) -> int:
    recs, problems = [], []
    for p in paths:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                rec, probs = hydrate_item(json.loads(ln))
                recs.append(rec)
                problems += probs
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for r in sorted(recs, key=lambda x: x["id"]):
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    n_q = sum(len(r["quotes"]) for r in recs)
    print(f"hydrated {n_q} quotes for {len(recs)} items; problems: {len(problems)}")
    for pr in problems:
        print("  " + pr, file=sys.stderr)
    return 1 if problems else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["dev", "test", "all"], default="all")
    a = ap.parse_args()
    names = ["dev", "test"] if a.split == "all" else [a.split]
    sys.exit(hydrate([SPLIT_DIR / f"{n}.jsonl" for n in names]))


if __name__ == "__main__":
    main()
