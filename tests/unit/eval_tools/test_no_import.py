"""Nothing under eval/tools imports footnote (plan 10.5, 13.2): the test set stays independent of the system."""

import ast
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[3] / "eval" / "tools"


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
        elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "__import__" and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                names.append(arg.value)
    return names


def test_tools_exist():
    found = {p.name for p in TOOLS.glob("*.py")}
    for name in (
        "draft.py",
        "baseline_bm25.py",
        "anchor_regex.py",
        "hydrate.py",
        "group_split.py",
        "metrics.py",
    ):
        assert name in found
    assert "bootstrap.py" in found


def test_no_footnote_imports():
    bad = []
    for path in sorted(TOOLS.rglob("*.py")):
        for name in _imports(path):
            root = name.split(".")[0]
            if root == "footnote" or name.startswith("src.footnote") or root == "src":
                bad.append(f"{path.name}: {name}")
    assert not bad, bad


def test_no_importlib_tricks():
    for path in sorted(TOOLS.rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        assert "importlib" not in src, path.name
