"""Clear code columns (plan 4.5): only codes, never text, since an exception message can carry document text.

Columns: `documents.error_code`, `jobs.error_code`, `turns.error_code`, and every key (at any depth) of
`documents.warnings` and `traces.summary`. Migration 003 holds the matching CHECK constraints. A rejected value is
never echoed: the error names the column only.
"""

from __future__ import annotations

import re
from typing import Any

CODE_PATTERN = r"^[a-z0-9_:.-]{1,64}$"
_CODE = re.compile(CODE_PATTERN)


class CodeError(ValueError):
    """A clear code column was given something that is not a code. The message never holds the value."""


def _is_code(value: object) -> bool:
    return isinstance(value, str) and _CODE.fullmatch(value) is not None and "\n" not in value


def check_code(value: str | None, column: str) -> str | None:
    """`value` if it is a code (None passes: the column is nullable), else CodeError naming `column`."""
    if value is None or _is_code(value):
        return value
    raise CodeError(f"{column} must be a code matching {CODE_PATTERN}")


def check_code_keys(obj: Any, column: str) -> Any:
    """`obj` if every dict key in it, at any depth (lists included), is a code; else CodeError naming `column`."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if not _is_code(k):
                    raise CodeError(f"{column} keys must be codes matching {CODE_PATTERN}")
                stack.append(v)
        elif isinstance(cur, (list, tuple)):
            stack.extend(cur)
    return obj
