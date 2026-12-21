"""/dev/shm/footnote-<job>/ work directories (plan 4.4): clear temp files for uploads live only here. Owner: P2-A.

Built by the P2 spine so the pipeline runs end to end; P2-A owns it from here (`tmpdir_env`: the TMPDIR switch for
Docling).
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


_TMP_VARS = ("TMPDIR", "TEMP", "TMP")


@contextmanager
def tmpdir_env(workdir: Path) -> Iterator[Path]:
    """Point TMPDIR/TEMP/TMP and `tempfile.tempdir` at `workdir` (Docling's temp files stay in /dev/shm, P15).

    Process-global: the worker converts one document at a time. Restores the previous values in finally.
    """
    import tempfile

    saved = {k: os.environ.get(k) for k in _TMP_VARS}
    saved_tempdir = tempfile.tempdir
    try:
        for k in _TMP_VARS:
            os.environ[k] = str(workdir)
        tempfile.tempdir = str(workdir)
        yield Path(workdir)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        tempfile.tempdir = saved_tempdir
