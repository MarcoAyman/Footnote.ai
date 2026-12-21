"""/dev/shm/footnote-<job>/ work directories (plan 4.4): clear temp files for uploads live only here. Owner: P2-A.

Built by the P2 spine so the pipeline runs end to end; P2-A owns it from here (e.g. the TMPDIR switch for Docling).
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from footnote.ingest.model import SHM_PREFIX

_JOB_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


@contextmanager
def shm_workdir(job: str, *, shm_dir: Path | None = None) -> Iterator[Path]:
    """mkdir <shm_dir>/footnote-<job>/ (mode 0700), yield it, rmtree in finally (also on error)."""
    if not _JOB_RE.match(job):
        raise ValueError("job must be [a-z0-9-], at most 64 chars")
    if shm_dir is None:
        from footnote.settings import get_settings

        s = get_settings()
        shm_dir = s.resolve(s.paths.shm_dir)
    path = Path(shm_dir) / f"{SHM_PREFIX}{job}"
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(mode=0o700, parents=False)
    os.chmod(path, 0o700)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
