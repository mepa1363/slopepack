"""Secrets from the environment, falling back to a local .env file (no extra dependency)."""

import os
from collections.abc import Mapping
from pathlib import Path


def get_secret(
    name: str,
    env: Mapping[str, str] | None = None,
    dotenv: Path | None = None,
) -> str | None:
    """Value of ``name`` from the environment, else from ``.env``; empty counts as unset."""
    env = os.environ if env is None else env
    if env.get(name):
        return env[name]
    path = Path(".env") if dotenv is None else dotenv
    if not path.is_file():
        return None
    for line in path.read_text().splitlines():
        text = line.strip().removeprefix("export ").lstrip()
        key, sep, value = text.partition("=")
        if sep and key.strip() == name:
            value = value.strip().strip("'\"")
            return value or None
    return None
