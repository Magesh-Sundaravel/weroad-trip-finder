---
paths:
  - "evals/**"
---

# Evals
- Never change an expected `SearchState` or expected results to make an eval pass. Fix the code, or tell me the expectation looks wrong.
- Each case is a multi-turn conversation with the expected state after each turn.
- New behaviour → add a case before or with the code change.
- Run results live in Langfuse, not in the repo (ADR-0012). An ADR that relies on a run quotes its numbers inline with the Langfuse run name, so the evidence outlives Langfuse's data access window.
- Any prompt change after a recorded run gets a new prompt version: a new `backend/agent/prompts/system_vN.md` and the `prompt_version` default in `backend/config.py` bumped. Never edit a recorded version in place. Only the current version stays in the repo; older ones are in git history.
- Evals make real model calls. Don't run them in loops; run once and report.