"""Connector secrets (API tokens, OAuth tokens) in ~/.broucode/secrets.json, readable only by you.

Secrets never go into a repository or the config file, are never sent to the web page (it only learns which
names are set), and reach a connector only as the environment variable or HTTP header that connector declares.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .session import broucode_home


def _file() -> Path:
    return broucode_home() / "secrets.json"


def load() -> dict[str, dict[str, str]]:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    # shortcut: 0600 file permissions protect it on macOS/Linux; on Windows it relies on your user profile's ACLs, use the OS keychain if that is not enough
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)


def get_secret(owner: str, key: str) -> str | None:
    return load().get(owner, {}).get(key) or None


def set_secret(owner: str, key: str, value: str) -> None:
    data = load()
    if value:
        data.setdefault(owner, {})[key] = value
    else:
        data.get(owner, {}).pop(key, None)
    _save({k: v for k, v in data.items() if v})


def set_many(owner: str, values: dict) -> None:
    data = load()
    data[owner] = {**data.get(owner, {}), **{k: str(v) for k, v in values.items() if v is not None}}
    _save(data)


def forget(owner: str) -> None:
    data = load()
    if data.pop(owner, None) is not None:
        _save(data)


def names(owner: str) -> list[str]:
    """Which secrets are set (never their values)."""
    return sorted(load().get(owner, {}))
