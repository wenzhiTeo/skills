"""Shared helper for test-cases-to-postman scripts."""

from __future__ import annotations
from pathlib import Path


def resolve_workdir(workdir: str | None) -> Path:
    return Path(workdir).resolve() if workdir else Path.cwd()
