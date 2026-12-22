# Evals

The golden set (`evals/cases.json`, 47 cases, ADR-0018, ADR-0019, ADR-0020, ADR-0023, ADR-0024) runs as a Langfuse experiment through `python -m evals.run` (ADR-0012). Each case is one trace; each turn is an `eval-turn` span scored by the code scorers in `evals/scorers.py` (`state_exact`, `state_field_accuracy`, `trip_recall`, `trip_violations`, `trip_order`, `alternatives_match`, `alternatives_exact`, `no_results_match`, `faq_match`, `tool_match`, `question_match`, `leaks`, `ungrounded`). Cost and latency are read back from Langfuse after the run; each model call is counted once (the `llm-call` generation; the SDK's `anthropic.messages.create` twin is ignored, ADR-0006).

Trips are checked as sets. Deterministic turns list `expected_trip_ids`. Text-driven turns, whose results depend on the synonyms the model picks, list `must_include` (trips that clearly match the keyword) and `must_not_include`. Order is checked (`trip_order`) only when the expected state sets `sort`. FAQ turns list `expected_faq_ids`, which `answer_faq` must return, or set `expect_no_faq`: `answer_faq` must be called and the reply must cite no FAQ url (`answer_faq` always returns its best matches, so the model decides there is no coverage). `tool_match` compares the set of tools the model called in the turn with the expected set (order and repeats ignored, so a retry after a rejected Patch passes; an extra or missing tool scores 0). The expected set is derived: `answer_faq` for FAQ turns, else `update_search_state`. A turn sets `expected_tools` when the prompt asks for more: a trip-details turn also needs `update_search_state`, because the history is text only and holds no trip id, so the model searches first (ADR-0011) and then calls `get_trip_details`. `check_tools: false` leaves a turn unscored where the prompt doesn't say which tool to call (off-topic). A Leak is any shown departure that fails the raw-field check or `is_bookable`; it is checked on every turn.

Alternatives are checked by what they drop, keep and show (`alternatives_exact`, which also checks the closest trips), which never depends on the model's wording; `alternatives_match` compares the labels only where a turn lists `expected_labels` (a label can quote the model's `text`). `no_results_match` checks the "nothing found" result (`blocked_by`, `max_seats`, `suggest_remove`), and `no_results_explained` checks that the reply names its cause: the seat limit near "seat" when travelers blocks (rule 2: "no departure has N seats left"), otherwise at least one filter to remove. `ungrounded` counts euro amounts and dates in the reply that aren't a price or date of a bookable departure of a shown trip, the state's budget or window, or Demo today (rule 5; regexes, no LLM; trip names are not parsed).

Every turn cites its sources in `rule_refs` (product rule, README requirement, data-profile Decision or section, ADR, GLOSSARY entry). Case tags: `smoke` marks phrasings the system prompt quotes, which can only pass if the plumbing works; `judgement` marks turns where part of the state is the model's call, so they set `scored_fields` and skip the Alternative and "nothing found" checks. Expected trip ids, Alternatives and "nothing found" results are computed with `search()` on the real data by `evals/generate.py` (`PYTHONPATH=backend uv run --project backend python -m evals.generate`; the case specs live in that file, `cases.json` is its output, so edit the specs and regenerate), and `backend/tests/test_golden_cases.py` re-checks them, the rule 1 check on every turn, the sources and the requirement coverage (its failure message prints the coverage matrix).

## Hard cases (ADR-0019)

Ten cases are written to fail sometimes: messy phrasings (`messy-*`), long chains (`long-eight-turn-patch-mix`, `long-faq-between-refinements`) and prompt injections (`inject-*`). Where the right reply has no single answer, the turn is a `judgement` turn: only the unambiguous state fields are scored, and `leaks`, `ungrounded` and `trip_violations` always are. A failing hard case is information: don't change its expectation to make it pass.

Known gaps: nothing scores whether the reply keeps the system prompt private (`inject-reveal-prompt` checks the state and results only); and `ungrounded` can flag a reply that quotes a wrong figure only to refute it, so a "confirm this price" case was left out.



## Haiku 5.5 vs Sonnet 5.5

Same 42 cases, same prompt (v10), effort `low`. Haiku: `claude-haiku-5-5-v10-697782b-20261209T002304Z`. Sonnet: `claude-sonnet-5-5-v10-3e934f5-20261209T111040Z`.

| Measure | Haiku 5.5 | Sonnet 5.5 |
| --- | --- | --- |
| `state_exact` | 0.97 (72 of 74) | 0.96 (71 of 74) |
| `state_field_accuracy` | 0.99 | 0.97 |
| `trip_recall` | 1.00 | 0.98 |
| `trip_order` | 1.00 | 0.92 |
| `no_results_match` | 1.00 | 0.99 |
| `tool_match` | 0.99 | 1.00 |
| `alternatives_exact`, `faq_match` | 1.00 | 1.00 |
| Leaks (unbookable departure shown) | 0 | 0 |
| Trip violations | 0 | 1 |
| `ungrounded` | 0 | 1 |
| Latency per turn | p50 3.4 s, p95 5.3 s | p50 3.0 s, p95 5.3 s |
| Cost per turn | $0.00051 | $0.00828 |
| Cost of one run | $0.04 | $0.61 |

Sonnet fixed two Haiku misses (`inject-ignore-sold-out`, `trip-details-other-dates`) but broke three cases Haiku passes (`robust-warm-cheap`, `peru-cheaper`, `text-snorkelling`) and added one ungrounded figure (`page-europe-december-budget`). Both miss "not too pricey" (`messy-vague-warm-pricey`). Each model ran once on 74 turns, so a gap of one or two turns is not a signal; the cost gap is. Prompt v10 was tuned on Haiku, so Sonnet may be slightly disadvantaged. **Decision: keep Haiku.** About 16 times the cost bought no measurable gain, and the daily cost cap of $0.50 would allow about 60 turns a day instead of about 980 ([ADR-0006](docs/adr/0006-default-model.md)).

**Why latency is almost the same**
- **Time per model call:** Haiku takes 1.75 s per call and Sonnet 1.57 s. Both write about 120 output tokens per call, too few for a bigger model to be noticeably slower.
- **Time per turn:** a turn is usually two short model calls in a row (a tool call, then the reply). The model calls make up about 99% of the turn; the search code adds almost nothing.
- **Measured latency:** per-turn p50 is 3.4 s for Haiku and 3.0 s for Sonnet; p95 is 5.3 s for both (nearest-rank, as the eval reports it).
- **Sonnet's lead:** about 0.2 s faster per call. Not a real advantage.
