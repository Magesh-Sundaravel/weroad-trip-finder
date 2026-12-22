---
paths:
  - "**/*.py"
---

# Python conventions

- Python 3.12, managed with uv. Never use pip.
- Type hints on every function, including return types.
- Google-style docstrings on public functions and classes.
- async/await for all I/O in the backend. No blocking calls (`requests`, `time.sleep`) in async code. Exception: the Streamlit frontend is sync; use `httpx.Client` there.
- Pydantic models for structured data, not raw dicts.
- Env vars only through the pydantic-settings `Settings` class in `backend/config.py` (`get_settings()`). Never use `os.getenv` / `os.environ` elsewhere. New env var → add it to `Settings` and `.env.example`.
- Use `logging`, never `print`.
- Raise specific exceptions; never bare `except:`.

## Tooling

- Commands: `uv run ruff check --fix`, `uv run ruff format`, `uv run mypy`, `uv run pytest`.
- Tests go in `tests/`, named `test_*.py`.
- Hooks enforce these automatically:
  - Every `.py` file you edit is linted and formatted. Don't hand-format.
  - Before you finish, the Stop hooks run mypy and pytest and block you if either fails.
- Run pytest yourself only when you need the feedback mid-task (e.g. the TDD loop).
- Fix errors at the source. Don't silence them with `# noqa` or `# type: ignore` unless I say so.