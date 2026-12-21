"""Leakage-controlled group split and the lock for de_v1 (plan 10.1 counts, 10.3), frozen with the test set.

Groups (union-find over items):
- an item's keys are every `(file, page)` of its gold and alt_gold (pages of near-duplicate pages merged, below),
  every `(law, unit)` of its gold anchors and of anchors with an explicit law in its question, and `law:<abbr>` for
  U1 items;
- twins and versions are one group each: an item touching A01/A14, A11/A19 or B06/B07 gets the pair's key
  (literal reading of plan 10.3, LABELLING.md);
- near-duplicate pages: MinHash (64 hashes over 5-token shingles of content tokens, LSH 16 bands x 4 rows) over every
  page of every searchable document; page pairs from different documents with estimated Jaccard >= 0.5 share a key.
Split: groups holding an A5 item go to test; groups larger than 3 items go to test; the remaining groups are
shuffled (seed 20261221) and added to dev while the dev quota of a type they hold is open (items of full types in
a dev group are discarded, never moved to test); everything else goes to test; test is trimmed to its quotas
(spares first, then seeded random). Items only ever leave the pool; no group straddles the splits.

CLI: `uv run python -m eval.tools.group_split build` (writes the split files, private copies and the lock),
`uv run python -m eval.tools.group_split verify` (lock hashes, counts, disjoint groups and keys) and
`uv run python -m eval.tools.group_split human-subset` (writes `eval/labels/human_subset.csv`: 40 test items,
stratified by type with largest-remainder allocation, seeded sample; plan 10.2 step 7).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from eval.tools import anchor_regex, items
from eval.tools import text as T

SEED = 20261221
TESTSET = T.ROOT / "eval" / "testset"
SPLIT_DIR = TESTSET / "de_v1"
LOCK = TESTSET / "de_v1.lock"
PRIVATE = T.PRIVATE / "de_v1"
REVIEWED = PRIVATE / "reviewed.jsonl"

QUOTA = {
    "dev": {"A1": 11, "A2": 19, "A3": 6, "A4": 6, "A5": 0, "A6": 6, "U1": 4, "U2": 6, "U3": 2},
    "test": {"A1": 23, "A2": 41, "A3": 14, "A4": 14, "A5": 6, "A6": 14, "U1": 10, "U2": 14, "U3": 4},
}
TWINS = {
    "A01": "A01+A14",
    "A14": "A01+A14",
    "A11": "A11+A19",
    "A19": "A11+A19",
    "B06": "B06+B07",
    "B07": "B06+B07",
}
LAW = {"A01": "BGB", "A14": "BGB", "A03": "AO", "A04": "EStG", "A06": "GmbHG", "A07": "KSchG", "A10": "RDG"}
LAW.update(
    {"A12": "StBVV", "A15": "HGB", "A16": "DSGVO", "A17": "KI-VO", "A18": "MwStSystRL", "B02": "UStAE"}
)
BIG_GROUP = 3
N_HASH, BANDS, ROWS, SHINGLE = 64, 16, 4, 5
NEAR_DUP = 0.5


# ------------------------------------------------------------------------------------------ near duplicates


def _minhash(tokens: list[str]) -> tuple[int, ...] | None:
    sh = {" ".join(tokens[i : i + SHINGLE]) for i in range(len(tokens) - SHINGLE + 1)}
    if len(sh) < 5:
        return None
    hs = [int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big") for s in sh]
    mask = (1 << 64) - 1
    out = []
    for k in range(N_HASH):
        a = (0x9E3779B97F4A7C15 * (k + 1)) & mask | 1
        b = (0xC2B2AE3D27D4EB4F * (k + 7)) & mask
        out.append(min(((a * h + b) & mask) for h in hs))
    return tuple(out)


@lru_cache(maxsize=1)
def near_dup_pages() -> dict[tuple[str, int], tuple[str, int]]:
    """Map each page that has a cross-document near duplicate to a representative page (union-find root)."""
    sigs: dict[tuple[str, int], tuple[int, ...]] = {}
    for f, r in sorted(T.manifest().items()):
        if r["searchable"].strip() != "yes":
            continue
        for p, txt in enumerate(T.pages(f), 1):
            s = _minhash(T.content_tokens(txt))
            if s:
                sigs[(f, p)] = s
    buckets: dict[tuple[int, tuple[int, ...]], list[tuple[str, int]]] = defaultdict(list)
    for key, s in sigs.items():
        for b in range(BANDS):
            buckets[(b, s[b * ROWS : (b + 1) * ROWS])].append(key)
    uf = _UF()
    for members in buckets.values():
        if len(members) < 2 or len(members) > 50:
            continue
        for i, x in enumerate(members):
            for y in members[i + 1 :]:
                if (
                    x[0] != y[0]
                    and sum(a == b for a, b in zip(sigs[x], sigs[y], strict=True)) / N_HASH >= NEAR_DUP
                ):
                    uf.union(x, y)
    return {k: uf.find(k) for k in list(uf.parent)}


class _UF:
    def __init__(self) -> None:
        self.parent: dict[Any, Any] = {}

    def find(self, x: Any) -> Any:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: Any, b: Any) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


# ------------------------------------------------------------------------------------------ keys and groups


def item_keys(item: dict[str, Any], dup: dict[tuple[str, int], tuple[str, int]] | None = None) -> set[str]:
    dup = dup or {}
    keys: set[str] = set()
    for g in items.all_gold(item):
        doc = T.doc_id(g["file"])
        if doc in TWINS:
            keys.add(f"twin:{TWINS[doc]}")
        for p in g["pages"]:
            f, pp = dup.get((g["file"], p), (g["file"], p))
            keys.add(f"page:{f}:{pp}")
        if g.get("anchor"):
            a = anchor_regex.parse(g["anchor"])
            if a and a.kind != "Az.":
                law = a.law or (
                    LAW.get(doc) if a.kind in {"§", "Art.", "Section", "Abschnitt"} else TWINS.get(doc, doc)
                )
                keys.add("unit:" + "|".join(a.key(law)))
    for a in anchor_regex.find_all(item["question"]):
        if a.law and a.kind in {"§", "Art."}:
            keys.add("unit:" + "|".join(a.key()))
    if item.get("law"):
        keys.add(f"law:{item['law']}")
    if not keys:
        keys.add(f"solo:{item['id']}")
    return keys


def build_groups(pool: list[dict[str, Any]], dup: dict | None = None) -> list[list[dict[str, Any]]]:
    uf = _UF()
    owner: dict[str, str] = {}
    for it in pool:
        uf.find(it["id"])
        for k in item_keys(it, dup):
            if k in owner:
                uf.union(it["id"], owner[k])
            else:
                owner[k] = it["id"]
    comp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for it in pool:
        comp[uf.find(it["id"])].append(it)
    return sorted((sorted(c, key=lambda x: x["id"]) for c in comp.values()), key=lambda c: c[0]["id"])


def assign(groups: list[list[dict[str, Any]]], quota: dict[str, dict[str, int]] = QUOTA) -> dict[str, list]:
    """Deterministic split (module docstring). Returns {"dev": [...], "test": [...]} of items."""
    rng = random.Random(SEED)
    forced, rest = [], []
    for g in groups:
        (forced if any(it["type"] == "A5" for it in g) or len(g) > BIG_GROUP else rest).append(g)
    rng.shuffle(rest)
    need = dict(quota["dev"])
    dev, test_groups = [], list(forced)
    for g in rest:
        if any(need.get(it["type"], 0) > 0 for it in g):
            for it in g:
                if need.get(it["type"], 0) > 0:
                    dev.append(it)
                    need[it["type"]] -= 1
        else:
            test_groups.append(g)
    test_pool = [it for g in test_groups for it in g]
    test = []
    for typ, n in quota["test"].items():
        cands = sorted((it for it in test_pool if it["type"] == typ), key=lambda x: x["id"])
        rng_t = random.Random(f"{SEED}:{typ}")
        rng_t.shuffle(cands)
        cands.sort(key=lambda x: x.get("spare", False))
        test += cands[:n]
    short = {s: {t: quota[s][t] - sum(1 for it in got if it["type"] == t) for t in quota[s]} for s, got in
             (("dev", dev), ("test", test))}  # fmt: skip
    if any(v for s in short.values() for v in s.values()):
        raise RuntimeError(f"pool too small for the quotas: {short}")
    return {"dev": sorted(dev, key=lambda x: x["id"]), "test": sorted(test, key=lambda x: x["id"])}


# ------------------------------------------------------------------------------------------ files and lock


def canonical_line(obj: dict[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def counts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_type: dict[str, int] = defaultdict(int)
    for r in rows:
        by_type[r["type"]] += 1
    return {
        "items": len(rows),
        "answerable": sum(1 for r in rows if r["answerable"]),
        "unanswerable": sum(1 for r in rows if not r["answerable"]),
        "by_type": dict(sorted(by_type.items())),
    }


def build() -> None:
    pool = [json.loads(ln) for ln in REVIEWED.read_text(encoding="utf-8").splitlines() if ln.strip()]
    dup = near_dup_pages()
    groups = build_groups(pool, dup)
    split = assign(groups)
    final_ids = {it["id"] for s in split.values() for it in s}
    final_groups = build_groups([it for it in pool if it["id"] in final_ids], dup)
    gid = {it["id"]: f"g{n:03d}" for n, g in enumerate(final_groups, 1) for it in g}
    SPLIT_DIR.mkdir(parents=True, exist_ok=True)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    lock: dict[str, Any] = {"testset": "de_v1", "seed": SEED, "files": {}, "groups": {}}
    for name, rows in split.items():
        for it in rows:
            it["group"] = gid[it["id"]]
        pub = [items.to_public(it) for it in rows]
        bad = {it["id"]: e for it in pub if (e := items.validate(it))}
        if bad:
            raise RuntimeError(f"schema errors: {bad}")
        path = SPLIT_DIR / f"{name}.jsonl"
        path.write_text("".join(canonical_line(p) for p in pub), encoding="utf-8")
        priv = PRIVATE / f"{name}.private.jsonl"
        priv.write_text("".join(canonical_line(it) for it in rows), encoding="utf-8")
        lock["files"][name] = {
            "path": str(path.relative_to(T.ROOT)),
            "sha256": sha256_file(path),
            **counts(rows),
        }
        grp: dict[str, list[str]] = defaultdict(list)
        for it in rows:
            grp[it["group"]].append(it["id"])
        lock["groups"][name] = dict(sorted(grp.items()))
    LOCK.write_text(json.dumps(lock, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    problems = verify()
    print(
        f"dev {lock['files']['dev']['items']}, test {lock['files']['test']['items']}; lock {sha256_file(LOCK)[:16]}"
    )
    if problems:
        sys.exit(1)


def verify(with_corpus: bool = True) -> list[str]:
    """Lock check: split hashes and counts, group ids disjoint, no shared key across splits."""
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    problems = []
    rows: dict[str, list[dict[str, Any]]] = {}
    for name, meta in lock["files"].items():
        path = T.ROOT / meta["path"]
        if not path.exists():
            problems.append(f"{name}: split file missing")
            continue
        if sha256_file(path) != meta["sha256"]:
            problems.append(f"{name}: sha256 differs from the lock")
        rows[name] = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if counts(rows[name]) != {k: meta[k] for k in ("items", "answerable", "unanswerable", "by_type")}:
            problems.append(f"{name}: counts differ from the lock")
    if len(rows) == 2:
        gd = {it["group"] for it in rows["dev"]}
        gt = {it["group"] for it in rows["test"]}
        if gd & gt:
            problems.append(f"groups in both splits: {sorted(gd & gt)}")
        if any(it["type"] == "A5" for it in rows["dev"]):
            problems.append("A5 item in dev")
        dup = near_dup_pages() if with_corpus else None
        kd = set().union(*(item_keys(it, dup) for it in rows["dev"]))
        kt = set().union(*(item_keys(it, dup) for it in rows["test"]))
        if kd & kt:
            problems.append(f"keys in both splits: {sorted(kd & kt)[:5]}")
    for p in problems:
        print("  " + p, file=sys.stderr)
    if not problems:
        print("lock verified: hashes, counts, disjoint groups and keys")
    return problems


HUMAN_SUBSET = T.ROOT / "eval" / "labels" / "human_subset.csv"
HUMAN_N = 40
HUMAN_COLUMNS = ["item_id", "question", "gold_file", "gold_page", "gold_quote_excerpt", "verdict", "note"]
SHORT_EXCERPT_WORDS = 10  # fetch-only documents: stays below the 12-word licence-scan window
_SCAN_TOKEN = re.compile(
    r"[^\W_]+|§"
)  # the licence scan's word rule: "e.g." and "non-profit" are 2 words each


def stratified_counts(by_type: dict[str, int], n: int) -> dict[str, int]:
    """Largest-remainder allocation of n over the types, proportional to their counts (ties by type name)."""
    total = sum(by_type.values())
    exact = {t: c * n / total for t, c in by_type.items()}
    out = {t: int(v) for t, v in exact.items()}
    rest = sorted(by_type, key=lambda t: (-(exact[t] - out[t]), t))
    for t in rest[: n - sum(out.values())]:
        out[t] += 1
    return out


def human_excerpt(gold: dict[str, Any]) -> str:
    """The public excerpt; for fetch-only documents only its first words, so no licensed text is tracked."""
    text = gold.get("excerpt", "")
    if T.redistributable(gold["file"]):
        return text
    ws = text.split()
    keep: list[str] = []
    for w in ws:
        if len(_SCAN_TOKEN.findall(" ".join([*keep, w]).lower())) > SHORT_EXCERPT_WORDS:
            break
        keep.append(w)
    return " ".join(keep) + (" …" if len(keep) < len(ws) else "")


def human_subset() -> list[dict[str, str]]:
    test = [
        json.loads(ln) for ln in (SPLIT_DIR / "test.jsonl").read_text(encoding="utf-8").splitlines() if ln
    ]
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for it in test:
        by_type[it["type"]].append(it)
    quota = stratified_counts({t: len(v) for t, v in by_type.items()}, HUMAN_N)
    rng = random.Random(f"{SEED}:human")
    picked: list[dict[str, Any]] = []
    for t in sorted(by_type):
        pool = sorted(by_type[t], key=lambda it: it["id"])
        picked += rng.sample(pool, quota[t])
    rows = []
    for it in sorted(picked, key=lambda it: it["id"]):
        g = it["gold"][0] if it.get("gold") else None
        rows.append(
            {
                "item_id": it["id"],
                "question": it["question"],
                "gold_file": g["file"] if g else "",
                "gold_page": str(g["pages"][0]) if g else "",
                "gold_quote_excerpt": human_excerpt(g) if g else "",
                "verdict": "",
                "note": "",
            }
        )
    HUMAN_SUBSET.parent.mkdir(parents=True, exist_ok=True)
    with HUMAN_SUBSET.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=HUMAN_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"human subset: {len(rows)} items", dict(sorted(quota.items())))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("human-subset")
    v = sub.add_parser("verify")
    v.add_argument(
        "--no-corpus", action="store_true", help="skip the near-duplicate page keys (no local corpus)"
    )
    a = ap.parse_args()
    if a.cmd == "build":
        build()
    elif a.cmd == "human-subset":
        human_subset()
    else:
        sys.exit(1 if verify(with_corpus=not a.no_corpus) else 0)


if __name__ == "__main__":
    main()
