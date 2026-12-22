#!/usr/bin/env python3
"""Stop hook: type-check the project before Claude finishes.

Runs next to ``run_tests.py``. Skips when ``stop_hook_active`` is set (avoids an
infinite loop). On type errors exits 2 with the last 40 lines of output.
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
TIMEOUT_S = 110  # hook timeout in settings.json is 120


def main() -> int:
    """Hook entry point."""
    if read_hook_input().get("stop_hook_active"):
        return 0
    try:
        result = subprocess.run(
            ["uv", "run", "mypy"],
            cwd=PROJECT_DIR,
            capture_output=True,
            check=False,
            text=True,
            timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"run_mypy: could not run mypy ({exc}); skipping.", file=sys.stderr)
        return 1
    output = result.stdout + result.stderr
    if result.returncode == 0:
        return 0
    if "Failed to spawn" in output:
        print("run_mypy: mypy is not installed; skipping.", file=sys.stderr)
        return 1
    tail = "\n".join(output.splitlines()[-40:])
    print(f"mypy failed; fix the types before finishing:\n{tail}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
