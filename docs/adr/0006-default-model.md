# 0006. Claude Haiku 5.5 as the default model; evals decide

## Context
Each turn the model maps the user's words to a `SearchState` patch (aliases, "cheap", relative dates, add vs replace) and writes a short message. Code does the search, the filters and the alternatives, so the model does extraction and short writing, not deep reasoning. Prices per MTok, input / output / cache read (checked against the pricing page on 2026-12-07): Haiku 5.5 $0.10 / $0.50 / $0.01; Sonnet 5.5 $2 / $10 / $0.10; Opus 5.5 $4 / $20 / $0.20.

## Decision
Default to `claude-haiku-5-5` with effort `low`. Use `claude-sonnet-5-5` as the comparison model in evals. Both are set by config (`LLM_MODEL`, `LLM_EFFORT`), never hard-coded. Every eval run records the model, so the two can be compared on state accuracy, cost and latency. If Haiku falls short on state accuracy, switch the default and amend this ADR with the numbers.

## Considered Options
- **Sonnet 5.5 as default**: safer on subtle patches ("forget Japan but keep the dates"), but about 20 times the cost per token. Kept as the comparison model, so the gap is measured instead of assumed.
- **Opus 5.5**: too expensive for this task, and its thinking can't be turned off, which adds latency.

## Consequences
- The design must not rely on a forced `tool_choice`: Sonnet 5.5 and Opus 5.5 reject it, so the loop uses `auto` and code builds the structured response.
- The risk is in the mood vs travel type and add vs replace cases; the evals must cover them.

## Update 2026-12-09: Sonnet 5.5 measured, Haiku kept
Both models ran the same 42 cases (74 turns) with prompt v10 and effort `low`. Haiku: `claude-haiku-5-5-v10-697782b-20261209T002304Z`. Sonnet: `claude-sonnet-5-5-v10-3e934f5-20261209T111040Z`.

| Measure | Haiku 5.5 | Sonnet 5.5 |
| --- | --- | --- |
| `state_exact` | 0.97 (72 of 74) | 0.96 (71 of 74) |
| `state_field_accuracy` | 0.99 | 0.97 |
| `trip_recall` | 1.00 | 0.98 |
| `trip_order` | 1.00 | 0.92 |
| `no_results_match` | 1.00 | 0.99 |
| `tool_match` | 0.99 | 1.00 |
| Leaks / trip violations / `ungrounded` | 0 / 0 / 0 | 0 / 1 / 1 |
| Latency p50 / p95 | 3.4 / 5.3 s | 3.0 / 5.3 s |
| Cost per turn | $0.00051 | $0.00828 |
| Cost of one run | $0.04 | $0.61 |

- **Decision:** keep Haiku 5.5 as the default. The "if Haiku falls short" condition above did not trigger.
- **Why:** Sonnet costs 16 times more per turn (less than the 20 times of the token prices, because cache reads are only 10 times dearer) and was not better. It fixed two Haiku misses (`inject-ignore-sold-out`, `trip-details-other-dates`) but broke three cases Haiku passes (`robust-warm-cheap`, `peru-cheaper`, `text-snorkelling`) and added one ungrounded figure (`page-europe-december-budget`). Both miss `messy-vague-warm-pricey`. Neither run leaked an unbookable departure.
- **Budget:** at $0.00828 per turn the $0.50 daily cost limit allows about 60 turns a day; Haiku allows about 980, so the 300-turn daily cap hits first. Haiku also meets the $0.001 per-turn target ($0.00051).
- **Cost is counted once per model call.** The eval printed $0.00102 (Haiku) and $0.01655 (Sonnet) per turn, exactly twice these figures: Langfuse records every call twice (the agent's `llm-call` and the SDK's `anthropic.messages.create`, same usage and cost; checked on all 84 traces) and the read-back summed both. The table counts `llm-call` only; `evals/run.py` now does the same. The 16 times ratio is unchanged.
- **Latency:** nearly the same because a turn is a few short model calls and nothing else: about 120 output tokens per call for both models, 1.75 s per call for Haiku and 1.57 s for Sonnet (measured from the Langfuse generations of both runs). Search runs in code in milliseconds. The turn time is the model calls, so a bigger model is not slower here, and latency does not favour either model.
- **Caveat:** prompt v10 was tuned on Haiku and a single run per model is noisy at 74 turns, so a gap of one or two turns is not a signal. The cost gap is.
- **Revisit** if the golden set grows and Haiku's `state_exact` falls below the 0.80 target, or if a prompt tuned for Sonnet is tried.
