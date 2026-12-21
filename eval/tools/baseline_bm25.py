"""Independent BM25 baseline over pdftotext pages (plan 10.2 step 6), frozen with the test set.

Plain Okapi BM25 (k1 1.2, b 0.75) over one record per page of every searchable corpus document, tokenized by
`eval.tools.text.content_tokens`. No Footnote code, no embeddings. Used to review unanswerable items (top-20) and
to suggest alt_gold pages.

CLI: `uv run python -m eval.tools.baseline_bm25 "query" [-k 20]` prints `rank file:page score` (no text).
"""

from __future__ import annotations

import argparse
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from eval.tools import text as T

K1 = 1.2
B = 0.75


@dataclass
class Index:
    keys: list[tuple[str, int]] = field(default_factory=list)
    tfs: list[Counter[str]] = field(default_factory=list)
    lens: list[int] = field(default_factory=list)
    df: Counter[str] = field(default_factory=Counter)

    def add(self, key: tuple[str, int], tokens: list[str]) -> None:
        tf = Counter(tokens)
        self.keys.append(key)
        self.tfs.append(tf)
        self.lens.append(len(tokens))
        self.df.update(tf.keys())

    def search(self, query: str, k: int = 20) -> list[tuple[str, int, float]]:
        """Top-k `(file, page, score)`; ties broken by file name, then page (deterministic)."""
        n = len(self.keys)
        if n == 0:
            return []
        avg = sum(self.lens) / n
        q = list(dict.fromkeys(T.content_tokens(query)))
        idf = {t: math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5)) for t in q if self.df[t]}
        scored = []
        for i, tf in enumerate(self.tfs):
            s = 0.0
            for t, w in idf.items():
                f = tf.get(t)
                if f:
                    s += w * f * (K1 + 1) / (f + K1 * (1 - B + B * self.lens[i] / avg))
            if s > 0:
                scored.append((-s, self.keys[i]))
        scored.sort()
        return [(key[0], key[1], round(-neg, 6)) for neg, key in scored[:k]]


def searchable_files() -> list[str]:
    return sorted(f for f, r in T.manifest().items() if r["searchable"].strip() == "yes")


@lru_cache(maxsize=1)
def corpus_index() -> Index:
    """Index of every page of every searchable document (cached per process)."""
    idx = Index()
    for f in searchable_files():
        for p, txt in enumerate(T.pages(f), 1):
            idx.add((f, p), T.content_tokens(txt))
    return idx


def build(pages: dict[tuple[str, int], str]) -> Index:
    """Index over an explicit page map (tests)."""
    idx = Index()
    for key in sorted(pages):
        idx.add(key, T.content_tokens(pages[key]))
    return idx


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("query")
    ap.add_argument("-k", type=int, default=20)
    a = ap.parse_args()
    for r, (f, p, s) in enumerate(corpus_index().search(a.query, a.k), 1):
        print(f"{r:2d} {f}:{p} {s:.3f}")


if __name__ == "__main__":
    main()
