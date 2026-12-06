---
paths:
  - "evals/**"
---

# Evals
- Never change an expected `SearchState` or expected results to make an eval pass. Fix the code, or tell me the expectation looks wrong.
- Each case is a multi-turn conversation with the expected state after each turn.
- New behaviour → add a case before or with the code change.
- Results are timestamped files; never overwrite or delete old results.
- Evals make real model calls. Don't run them in loops; run once and report.