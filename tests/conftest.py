"""Shared fixtures: throwaway git repos for exercising the repo-level gate scripts."""

import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


@pytest.fixture
def repo(tmp_path):
    """Empty git repo; returns a helper object."""

    class Repo:
        path = tmp_path

        def write(self, rel: str, content: str) -> None:
            p = tmp_path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")

        def commit(self, msg: str = "init") -> None:
            subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", msg],
                cwd=tmp_path,
                check=True,
            )

        def run(self, cmd: list[str], env: dict | None = None):
            import os

            e = {
                k: v
                for k, v in os.environ.items()
                if k not in ("FORBIDDEN_PATTERNS", "PATTERNS_FILE", "FORBIDDEN_SKIP_REASON")
            }
            e.update(env or {})
            return subprocess.run(cmd, cwd=tmp_path, check=False, capture_output=True, text=True, env=e)

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return Repo()


@pytest.fixture
def scripts():
    return SCRIPTS
