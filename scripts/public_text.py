"""Public-text gate: text-bearing fields in tracked JSON/JSONL must come from redistributable files.

- `quote`, `text`, `context`, `reply`: record's `file`/`doc`/`doc_file` must be redistributable (yes/open-licence)
  per data/manifest/corpus_de.csv, or be the synthetic lease.
- `excerpt`: at most 200 chars and the record must carry `quote_sha256`.
Prints file:line and the field name only.
"""

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
MANIFEST = ROOT / "data" / "manifest" / "corpus_de.csv"
TEXT_FIELDS = {"quote", "text", "context", "reply"}
FILE_KEYS = ("file", "doc", "doc_file")
LEASE = "Mietvertrag_Mueller.pdf"
OK = {"yes", "open-licence"}
EXCERPT_MAX = 200
LEASE_PDF = ROOT / "data" / "samples" / LEASE
_lease_text: str | None = None


def _norm(t: str) -> str:
    return " ".join(t.replace("\u00ad", "").split())


def from_lease(val: str) -> bool:
    """A text field with no file key is fine when it is verbatim text of the synthetic lease (API chunk bodies)."""
    global _lease_text
    if _lease_text is None:
        out = subprocess.run(
            ["pdftotext", "-q", str(LEASE_PDF), "-"], capture_output=True, text=True, check=False
        )
        _lease_text = _norm(out.stdout) if out.returncode == 0 else ""
    v = _norm(val)
    return bool(v) and bool(_lease_text) and v in _lease_text


def load_redistributable() -> set[str]:
    if not MANIFEST.exists():
        return set()
    with MANIFEST.open(newline="", encoding="utf-8") as fh:
        return {r["file"] for r in csv.DictReader(fh) if (r.get("redistributable") or "").strip() in OK}


def walk(node, ok_files, report, line, inherited=None):
    """Visit every dict; a record's own file key wins over the one inherited from its parent."""
    if isinstance(node, dict):
        own = next((node[k] for k in FILE_KEYS if isinstance(node.get(k), str)), inherited)
        for key, val in node.items():
            if key in TEXT_FIELDS and isinstance(val, str):
                if own is None and from_lease(val):
                    continue
                if own is None or (own != LEASE and own not in ok_files):
                    report(line, key, "source file not redistributable or missing")
            elif key == "excerpt" and isinstance(val, str):
                if len(val) > EXCERPT_MAX:
                    report(line, key, f"longer than {EXCERPT_MAX} chars")
                if not node.get("quote_sha256"):
                    report(line, key, "record lacks quote_sha256")
            else:
                walk(val, ok_files, report, line, own)
    elif isinstance(node, list):
        for v in node:
            walk(v, ok_files, report, line, inherited)


def main() -> int:
    ok_files = load_redistributable()
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    fail = 0

    for rel in filter(None, tracked):
        if not rel.endswith((".json", ".jsonl")) or rel.startswith("web/node_modules/"):
            continue
        path = ROOT / rel

        def report(line, field, why, rel=rel):
            nonlocal fail
            print(f"{rel}:{line} field '{field}': {why}", file=sys.stderr)
            fail = 1

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if rel.endswith(".jsonl"):
            for n, ln in enumerate(text.splitlines(), 1):
                if ln.strip():
                    try:
                        walk(json.loads(ln), ok_files, report, n)
                    except ValueError:
                        report(n, "-", "invalid JSON")
        else:
            try:
                walk(json.loads(text), ok_files, report, 1)
            except ValueError:
                report(1, "-", "invalid JSON")
    if not fail:
        print("public-text: clean")
    return fail


if __name__ == "__main__":
    sys.exit(main())
