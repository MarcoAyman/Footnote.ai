"""Lazy bridges to modules other phases own. A module that is not merged yet reports "not_built"."""

from __future__ import annotations

import importlib
import logging

from footnote.settings import Settings, get_settings
from footnote.types import ProviderStatus

log = logging.getLogger("footnote.api")


def get_settings_dep() -> Settings:
    return get_settings()


def db_status() -> str:
    """'ok' | 'down' | 'not_built' via footnote.db.pool.ping()."""
    try:
        pool = importlib.import_module("footnote.db.pool")
    except ModuleNotFoundError:
        return "not_built"
    ping = getattr(pool, "ping", None)
    if ping is None:
        return "not_built"
    try:
        return "ok" if ping() else "down"
    except Exception as exc:  # noqa: BLE001 - health must not raise; type name only
        log.warning("db ping failed: %s", type(exc).__name__)
        return "down"


def provider_statuses() -> dict[str, ProviderStatus]:
    """Cached probe results (no I/O); empty until footnote.llm.probe exists."""
    try:
        probe = importlib.import_module("footnote.llm.probe")
    except ModuleNotFoundError:
        return {}
    fn = getattr(probe, "cached_status", None)
    if fn is None:
        return {}
    try:
        got = fn()
    except Exception as exc:  # noqa: BLE001
        log.warning("provider status failed: %s", type(exc).__name__)
        return {}
    items = got.items() if isinstance(got, dict) else ((p.provider.value, p) for p in got)
    return {str(getattr(k, "value", k)): v for k, v in items}
