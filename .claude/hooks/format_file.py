#!/usr/bin/env python3
"""PostToolUse hook (Edit|Write|MultiEdit): ruff-fix then ruff-format ``.py`` files.

Runs ``ruff check --fix`` and THEN ``ruff format`` through the backend uv
environment. Exit 2 (with ruff's output) only when ruff reports issues it
cannot fix. If ruff/uv is unavailable the hook warns and exits 1 (non-blocking).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from _shell import read_hook_input

PROJECT_DIR = Path(
    os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]
)


def run_ruff(*args: str) -> subprocess.CompletedProcess[str]:
    """Run ruff via the backend uv project and capture its output."""
    return subprocess.run(
        ["uv", "run", "--project", "backend", "ruff", *args],
        cwd=PROJECT_DIR,
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )


def main() -> int:
    """Hook entry point."""
    file_path = read_hook_input().get("tool_input", {}).get("file_path", "")
    if not file_path.endswith(".py") or not Path(file_path).is_file():
        return 0
    try:
        check = run_ruff("check", "--fix", file_path)
        if "Failed to spawn" in check.stderr:
            print(
                "format_file: ruff is not installed in backend/; skipping.",
                file=sys.stderr,
            )
            return 1
        fmt = run_ruff("format", file_path)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"format_file: could not run ruff ({exc}); skipping.", file=sys.stderr)
        return 1
    if check.returncode != 0 or fmt.returncode != 0:
        output = "\n".join(
            s for s in (check.stdout, check.stderr, fmt.stdout, fmt.stderr) if s
        )
        print(
            f"ruff found issues in {file_path} that it cannot fix:\n{output}",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
