# Evals

The golden set (`evals/cases.json`) runs as a Langfuse experiment through `python -m evals.run` (ADR-0012). Each case is one trace; each turn is an `eval-turn` span scored by the code scorers in `evals/scorers.py` (`state_exact`, `state_field_accuracy`, `trip_recall`, `trip_violations`, `trip_order`, `alternatives_match`, `faq_match`, `leaks`). Cost and latency are read back from Langfuse after the run.

Trips are checked as sets. Deterministic turns list `expected_trip_ids`. Text-driven turns, whose results depend on the synonyms the model picks, list `must_include` (trips that clearly match the keyword) and `must_not_include`. Order is checked (`trip_order`) only when the expected state sets `sort`. FAQ turns list `expected_faq_ids`, which `answer_faq` must return. A Leak is any shown departure that fails the raw-field check or `is_bookable`.

## Phase 4b candidates

- **Message clarity.** The scorers judge state, results, FAQs and Leaks only; nothing judges the reply text the user reads. An LLM judge for message clarity (does the reply explain the results or Alternatives truthfully and briefly?) could run as a Langfuse evaluator. It is left out of Phase 4a because it adds model calls and cost to every run and its scores need calibrating against human ratings first.
- **The reply names the seat limit.** In `trap-seats-peru-new-year` turn 2 (3 travelers, the only departure has 2 seats left), no Alternative is returned because travelers is never relaxed. The reply should name the 2-seat limit and suggest a smaller group. Only a reply check (the clarity judge, or a targeted assertion on the message) can score this.
