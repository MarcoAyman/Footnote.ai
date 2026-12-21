"""Licence gate: no tracked text file may contain a 12-word window from a fetch-only PDF.

Needs the local corpus (pdftotext). Prints `file:line ~ <doc file>` only, never the text.
"""

import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
MANIFEST = ROOT / "data" / "manifest" / "corpus_de.csv"
CORPUS = ROOT / "data" / "corpus"
CACHE = CORPUS / ".licence_cache"
WINDOW = 12
TOKEN = re.compile(r"[^\W_]+|§")
# Files built only from official public-domain sources (amtliche Werke, § 5 UrhG).
# A law's official title can also appear in a fetch-only document that cites it.
PUBLIC_SOURCE_FILES = {
    "config/lexicon.yaml": "law titles from the public gesetze-im-internet index",
}


def words(text: str) -> list[str]:
    """Lowercase, join hyphenated line breaks, keep letters/digits/section signs."""
    text = re.sub(r"-[ \t]*\n[ \t]*", "", text.lower())
    return TOKEN.findall(text)


def digest(ws: list[str]) -> bytes:
    return hashlib.blake2b(" ".join(ws).encode(), digest_size=8).digest()


def windows(ws: list[str]):
    for i in range(len(ws) - WINDOW + 1):
        yield i, digest(ws[i : i + WINDOW])


def doc_hashes(pdf: Path) -> set[bytes]:
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    cache = CACHE / f"{sha}.bin"
    if cache.exists():
        raw = cache.read_bytes()
        return {raw[i : i + 8] for i in range(0, len(raw), 8)}
    txt = subprocess.run(
        ["pdftotext", "-q", str(pdf), "-"], capture_output=True, text=True, check=True
    ).stdout
    found = {d for _, d in windows(words(txt))}
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"".join(sorted(found)))
    return found


def strip_excerpts(obj):
    if isinstance(obj, dict):
        return {k: strip_excerpts(v) for k, v in obj.items() if k != "excerpt"}
    if isinstance(obj, list):
        return [strip_excerpts(v) for v in obj]
    return obj


def file_text_lines(path: Path) -> list[str] | None:
    """Return text lines (excerpt values removed for JSON), or None for binary files."""
    data = path.read_bytes()
    if b"\0" in data:
        return None
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return None
    if path.suffix == ".jsonl":
        out = []
        for ln in text.splitlines():
            try:
                out.append(json.dumps(strip_excerpts(json.loads(ln)), ensure_ascii=False))
            except ValueError:
                out.append(ln)
        return out
    if path.suffix == ".json":
        try:
            return json.dumps(strip_excerpts(json.loads(text)), ensure_ascii=False, indent=1).splitlines()
        except ValueError:
            pass
    return text.splitlines()


def main() -> int:
    if not MANIFEST.exists() or not CORPUS.exists():
        print("licence-scan needs the local corpus: run make fetch-data", file=sys.stderr)
        return 1
    index: dict[bytes, str] = {}
    with MANIFEST.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if (row.get("redistributable") or "").strip() != "no":
                continue
            pdf = CORPUS / row["path"]
            if not pdf.exists():
                print(
                    f"licence-scan needs the local corpus: missing {row['path']}; run make fetch-data",
                    file=sys.stderr,
                )
                return 1
            for d in doc_hashes(pdf):
                index.setdefault(d, row["file"])
    fail = 0
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    for rel in filter(None, tracked):
        path = ROOT / rel
        if not path.is_file():
            continue
        if rel in PUBLIC_SOURCE_FILES:
            print(f"licence-scan: skip {rel} ({PUBLIC_SOURCE_FILES[rel]})")
            continue
        lines = file_text_lines(path)
        if lines is None:
            continue
        ws, lno = [], []
        for n, ln in enumerate(lines, 1):
            for w in words(ln):
                ws.append(w)
                lno.append(n)
        seen = set()
        for i, d in windows(ws):
            doc = index.get(d)
            if doc and (lno[i], doc) not in seen:
                seen.add((lno[i], doc))
                print(f"{rel}:{lno[i]} ~ {doc}", file=sys.stderr)
                fail = 1
    if not fail:
        print("licence-scan: clean")
    return fail


if __name__ == "__main__":
    sys.exit(main())
