"""Split files, the lock check and the test-split guard (plan 10.3, PREREGISTRATION 5).

- Every run checks its split file against `eval/testset/de_v1.lock` (sha256 of the bytes) before it starts.
- The test split runs only from a clean tree whose config digest equals the one recorded in the annotated tag
  `eval-freeze` (a line `config_digest: <hex>` in the tag message, written when the tag is made).
- Every test execution that passed the guard, whatever its outcome, appends one line to the tracked
  `eval/test_runs.jsonl` (run id, git sha, digest, pins, status). No item text is ever written there.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from footnote.runs.canonical import canonical_json
from footnote.runs.fingerprint import config_digest
from footnote.runs.record import git_sha
from footnote.settings import REPO_ROOT, Settings

LOCK = Path("eval/testset/de_v1.lock")
FREEZE_TAG = "eval-freeze"
TEST_RUNS = Path("eval/test_runs.jsonl")
_DIGEST_RE = re.compile(r"^config_digest:\s*([0-9a-f]{64})\s*$", re.MULTILINE)


class GuardError(Exception):
    """A run must not start; the message is safe to print (no item text, no secrets)."""


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_file(split: str, root: Path = REPO_ROOT) -> tuple[Path, str]:
    """(path of the split file, its locked sha256). GuardError when missing or not matching the lock."""
    lock = json.loads((root / LOCK).read_text(encoding="utf-8"))
    entry = lock["files"].get(split)
    if entry is None:
        raise GuardError(f"split {split!r} is not in the lock")
    path = root / entry["path"]
    if not path.is_file():
        raise GuardError(f"split file missing: {entry['path']}")
    if file_sha256(path) != entry["sha256"]:
        raise GuardError(f"split file {entry['path']} does not match the lock (sha256)")
    return path, entry["sha256"]


def freeze_message(settings: Settings) -> str:
    """Message for `git tag -a eval-freeze`: the guard reads the digest line back."""
    return f"Tuning complete (plan 10.4); test runs must match this config.\n\nconfig_digest: {config_digest(settings)}\n"


def tag_digest(tag: str = FREEZE_TAG, root: Path = REPO_ROOT) -> str | None:
    """The config digest recorded in an annotated tag's message, or None (no tag, lightweight tag, no line)."""
    try:
        out = subprocess.run(
            ["git", "tag", "-l", "--format=%(contents)", tag],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = _DIGEST_RE.search(out)
    return m.group(1) if m else None


def check_test_guard(settings: Settings, root: Path = REPO_ROOT) -> str:
    """Raise GuardError unless the tree is clean and the config digest equals the `eval-freeze` tag's.
    Returns the digest."""
    sha, dirty = git_sha()
    if sha is None:
        raise GuardError("not a git checkout")
    if dirty:
        raise GuardError("the working tree is not clean (commit or stash first)")
    frozen = tag_digest(root=root)
    if frozen is None:
        raise GuardError(f"annotated tag {FREEZE_TAG} is missing or carries no config_digest line")
    digest = config_digest(settings)
    if digest != frozen:
        raise GuardError(f"config digest differs from tag {FREEZE_TAG}")
    return digest


def append_test_run(entry: dict[str, Any], root: Path = REPO_ROOT) -> None:
    path = root / TEST_RUNS
    with path.open("a", encoding="utf-8") as fh:
        fh.write(canonical_json(entry) + "\n")
