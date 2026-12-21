"""GPU lock and busy check (plan 7.5). Reads pids and MB only; never process names or command lines.

Busy rule (process side): nvidia-smi cannot say which pid is the Ollama runner without reading process names, so
the check works on totals. Ollama's `/api/ps` `size_vram` counts the model weights and KV cache but not the runner's
CUDA context and compute buffers, so each loaded model gets `RUNNER_OVERHEAD_MB` on top:

    excess = sum(nvidia-smi MB of all compute pids) - sum(size_vram of loaded models)
             - RUNNER_OVERHEAD_MB * (number of loaded models)
    busy when excess > gpu.busy_vram_mb

Measured on the RTX 5070 Ti Laptop (2026-12-21): one runner with gemma4:12b-it-qat-32k loaded used 8642 MB in
nvidia-smi against 7644 MB size_vram, an overhead of about 1000 MB; 1280 MB leaves headroom for larger contexts.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Self

import httpx

from footnote.settings import Settings, get_settings
from footnote.types import utc_now_iso

# Per loaded Ollama model: VRAM its runner holds beyond /api/ps size_vram (module docstring).
RUNNER_OVERHEAD_MB = 1280


class GpuBusy(Exception):
    """The GPU lock is held by another process."""


class GpuLock:
    """Exclusive flock on gpu.lock_path with a holder note {pid, kind, started_at}.

    The kernel drops a flock when its process dies, so a lock file left behind by a crashed run is stale by
    construction: acquiring simply succeeds and rewrites the holder note.
    """

    def __init__(self, kind: str, path: Path | None = None) -> None:
        self.kind = kind
        if path is None:
            s = get_settings()
            path = s.resolve(s.gpu.lock_path)
        self.path = Path(path)
        self._fd: int | None = None

    def __enter__(self) -> Self:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise GpuBusy("gpu lock is held") from None
        os.ftruncate(fd, 0)
        os.write(
            fd, json.dumps({"pid": os.getpid(), "kind": self.kind, "started_at": utc_now_iso()}).encode()
        )
        self._fd = fd
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._fd is not None:
            os.ftruncate(self._fd, 0)
            fcntl.flock(self._fd, fcntl.LOCK_UN)
            os.close(self._fd)
            self._fd = None


def _lock_held(path: Path) -> bool:
    if not path.exists():
        return False
    fd = os.open(path, os.O_RDWR)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _gpu_processes() -> list[tuple[int, int]] | None:
    """[(pid, used_mb)] from nvidia-smi, or None when nvidia-smi is unavailable."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            rows.append((int(parts[0]), int(parts[1])))
    return rows


def _ollama_loaded(s: Settings) -> list[tuple[str, int]] | None:
    """[(model, vram_mb)] currently loaded in Ollama, or None when unreachable."""
    try:
        r = httpx.get(f"{s.providers.ollama.native_url}/api/ps", timeout=3.0)
        r.raise_for_status()
        return [(m.get("name", "?"), int(m.get("size_vram", 0)) // (1024 * 1024)) for m in r.json()["models"]]
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def _ours(s: Settings) -> set[str]:
    names = {s.providers.ollama.chat_model, s.providers.ollama.base_model, s.embedding.model}
    names.update(getattr(s.eval, "judge_candidates", ()) or ())
    drafter = getattr(s.eval, "drafter_fallback", None)
    if drafter:
        names.add(drafter)
    return names


def gpu_check(threshold_mb: int | None = None, settings: Settings | None = None) -> tuple[bool, list[str]]:
    """(ok, reasons). Busy when the lock is held, the GPU processes hold more than the threshold beyond what Ollama's
    loaded models account for (module docstring), or Ollama holds a model not of ours above the threshold. Without
    nvidia-smi the answer is ok plus a note."""
    s = settings or get_settings()
    limit = s.gpu.busy_vram_mb if threshold_mb is None else threshold_mb
    reasons: list[str] = []
    if _lock_held(s.resolve(s.gpu.lock_path)):
        reasons.append("gpu lock held by another run")
    loaded = _ollama_loaded(s) or []
    procs = _gpu_processes()
    if procs is None:
        reasons.append("note: nvidia-smi not available, process check skipped")
    else:
        total = sum(mb for _, mb in procs)
        accounted = sum(mb for _, mb in loaded) + RUNNER_OVERHEAD_MB * len(loaded)
        excess = total - accounted
        if excess > limit:
            pids = ", ".join(f"{pid} ({mb} MB)" for pid, mb in sorted(procs, key=lambda p: -p[1]))
            reasons.append(f"gpu processes hold {excess} MB beyond Ollama's loaded models: pids {pids}")
    ours = _ours(s)
    for name, mb in loaded:
        if name not in ours and mb > limit:
            reasons.append(f"ollama has {name} loaded ({mb} MB)")
    busy = [r for r in reasons if not r.startswith("note:")]
    return (not busy, reasons)


def cli_gpu_check(args: argparse.Namespace) -> int:
    ok, reasons = gpu_check(getattr(args, "threshold_mb", None))
    for r in reasons:
        print(r, file=sys.stderr if not ok else sys.stdout)
    print("gpu: free" if ok else "gpu: busy")
    return 0 if ok else 1
