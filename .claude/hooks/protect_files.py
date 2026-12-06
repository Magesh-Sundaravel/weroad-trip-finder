#!/usr/bin/env python3
"""PreToolUse hook (Edit|Write|MultiEdit|NotebookEdit|Bash): protect sensitive files.

Blocks edits to ``.env*`` (``.env.example`` is allowed), ``uv.lock``,
``package-lock.json`` and anything under ``.git/``. For Bash, blocks commands
that reference a ``.env`` file. ``.venv`` and ``.envrc`` are never matched.
Exit code 2 blocks the call; the reason goes to stderr.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

from _shell import read_hook_input, simple_commands

LOCKFILES = {"uv.lock", "package-lock.json"}
ENV_ALLOWED = {".env.example"}
_ENV_RE = re.compile(r"\.env(\..+)?")


def is_env_name(name: str) -> bool:
    """True for ``.env`` and ``.env.<suffix>`` (not ``.envrc``, not ``.env.example``)."""
    return bool(_ENV_RE.fullmatch(name)) and name not in ENV_ALLOWED


def check_path(path: str) -> str | None:
    """Return a block reason if editing ``path`` is not allowed."""
    parts = [p for p in os.path.normpath(path).split(os.sep) if p]
    name = parts[-1] if parts else ""
    if is_env_name(name):
        return f"{name} may contain secrets; edit .env.example instead or ask the user"
    if name in LOCKFILES:
        return f"{name} is generated; change dependencies with uv/npm instead"
    if ".git" in parts:
        return "files inside .git/ must not be edited"
    return None


def check_bash(command: str) -> str | None:
    """Return a block reason if a Bash command references a ``.env`` file."""
    for words in simple_commands(command):
        for word in words:
            for piece in re.split(r"[/=<>]", word):
                if is_env_name(piece):
                    return f"command touches {piece}, which may contain secrets"
    return None


def check(payload: dict[str, Any]) -> str | None:
    """Dispatch on tool name and return a block reason, or None if allowed."""
    tool_input = payload.get("tool_input", {})
    if payload.get("tool_name") == "Bash":
        return check_bash(tool_input.get("command", ""))
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    return check_path(path) if path else None


def main() -> int:
    """Hook entry point."""
    reason = check(read_hook_input())
    if reason:
        print(f"protect_files: {reason}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
