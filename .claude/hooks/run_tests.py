#!/usr/bin/env python3
"""Stop hook: run the backend test suite before Claude finishes.

Skips when ``stop_hook_active`` is set (avoids an infinite loop), when
``backend/tests`` is missing, or when pytest collects no tests (exit 5).
On failure exits 2 with the last 40 lines of output.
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
BACKEND = PROJECT_DIR / "backend"
NO_TESTS_COLLECTED = 5
TIMEOUT_S = 110  # hook timeout in settings.json is 120


def main() -> int:
    """Hook entry point."""
    if read_hook_input().get("stop_hook_active"):
        return 0
    if not (BACKEND / "tests").is_dir():
        return 0
    try:
        result = subprocess.run(
            ["uv", "run", "pytest", "-q", "-x"],
            cwd=BACKEND,
            capture_output=True,
            check=False,
            text=True,
            timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"run_tests: could not run pytest ({exc}); skipping.", file=sys.stderr)
        return 1
    output = result.stdout + result.stderr
    if result.returncode in (0, NO_TESTS_COLLECTED):
        return 0
    if "Failed to spawn" in output:
        print(
            "run_tests: pytest is not installed in backend/; skipping.", file=sys.stderr
        )
        return 1
    tail = "\n".join(output.splitlines()[-40:])
    print(f"Backend tests failed; fix them before finishing:\n{tail}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
