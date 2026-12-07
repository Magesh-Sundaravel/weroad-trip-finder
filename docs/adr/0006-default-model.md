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
