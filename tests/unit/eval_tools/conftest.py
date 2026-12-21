"""Make the repo root importable so `eval.tools` resolves (pytest runs with --import-mode=importlib)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
