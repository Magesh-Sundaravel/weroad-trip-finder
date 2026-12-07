# Evals

The golden set (`evals/cases.json`) runs as a Langfuse experiment through `python -m evals.run` (ADR-0012). Each case is one trace; each turn is an `eval-turn` span scored by the code scorers in `evals/scorers.py` (`state_exact`, `state_field_accuracy`, `trip_recall`, `alternatives_match`, `leaks`). Cost and latency are read back from Langfuse after the run.

## Not scored yet

- **Message clarity (Phase 4b candidate).** The scorers judge state, results and Leaks only; nothing judges the reply text the user reads. An LLM judge for message clarity (does the reply explain the results or Alternatives truthfully and briefly?) is a Phase 4b candidate, for example as a Langfuse evaluator. It is left out of Phase 4a because it adds model calls and cost to every run and its scores need calibrating against human ratings first.
