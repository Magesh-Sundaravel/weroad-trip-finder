# 0012. Langfuse Cloud is the only trace sink and computes cost

## Context
Each `/chat` turn was written as one JSON line to a local daily file, with a cost computed from a price table kept by hand in `agent/trace.py`; `evals/run_baseline.py` wrote its runs to `evals/results/`. Nobody could browse or compare those files, and the price table had to be kept in step with the pricing page. Phase 4a (#34) adds Langfuse Cloud tracing (#39), golden-set scores and runs side by side, so the local files became a second, worse copy.

## Decision
- Langfuse Cloud is the only trace sink. Each `/chat` turn is one trace: a generation per LLM call, a tool observation per tool call (#39). Nothing is written locally; the turn keeps its LLM and tool calls in memory only to build those observations.
- Langfuse computes cost from the model and the usage details. Prices it doesn't manage for our models are created by `observability.prices` and reviewed in a PR. There is no local price table, and an unpriced model is no longer a startup error.
- Eval runs live in Langfuse as experiments, not in the repo. `evals/results/` and the temporary `run_baseline` runner are removed.

## Considered Options
- **Keep the JSONL files alongside Langfuse**: an offline record, but two sinks to keep in step, and the files were never read.
- **Self-host Langfuse**: no retention limit and no third party, but a server and a database to run for a demo project.
- **Keep the local price table**: cost known without Langfuse, but a second price list that can drift from the one Langfuse uses.

## Consequences
- No offline record: with Langfuse down or keys missing, turns are not traced at all (tracing never fails a turn).
- Data access window: the Hobby plan shows 30 days of history ("Access to historical data: 30 days"; older data is still stored and visible again after an upgrade; langfuse.com/pricing, checked 2026-12-07). Anything older than 30 days can't be looked up on Hobby.
- So ADRs quote the numbers behind a decision inline, with the Langfuse run name; they never point at a run alone.
- Cost depends on the Langfuse model prices being right: a model with no price shows $0. `observability.prices` must be rerun when a model or a cache lifetime (ADR-0010) changes.
- Eval traffic is in the `sdk-experiment` environment, not `eval`. Inside `run_experiment` the Langfuse SDK (5.3.0) forces `sdk-experiment` on every span of the item trace, including the turn spans, generations and tool observations, and there is no override (a propagated environment is replaced). The `eval` trace source therefore never shows on eval traces; it is kept in the run metadata (`trace_source`). Filter eval traffic by environment `sdk-experiment` or by the `trip-finder-golden` dataset; `/chat` traffic stays in `dev`.

## Baseline

Full golden-set run, `claude-haiku-5-5`, effort low, prompt v2 (#41), 30 cases / 37 turns, 2026-12-07. Verdict: PASS.

- Langfuse run name: `claude-haiku-5-5-v2-7dfd95c-20261207T210250Z`
- Commit: `7dfd95c` (clean tree)
- Scores: `state_exact` 0.95 (target >= 0.80), `state_field_accuracy` 0.99 (target >= 0.90), `trip_recall` 0.99 (target >= 0.90), `alternatives_match` 0.97, `trip_order` 1.00, `faq_match` 1.00, trip violations 0, Leaks 0
- Latency per turn: p50 4.3 s, p95 5.6 s (target p95 <= 8 s)
- Cost: $0.00093 per turn (target <= $0.001), $0.0343 total
- Smoke run on the same commit: `smoke-20261207`, 2 cases / 3 turns, all scores 1.00, 0 Leaks, $0.00086 per turn, $0.0026 total

Cost per turn ($0.00093) is close to the $0.001 target and higher than ADR-0011's $0.00052, but this run used different conditions (prompt v2 with the region list, a different case set), so it is not a like-for-like comparison; cost is the first target to watch in Phase 4b.

## Correction 2026-12-09: recorded costs and token counts are 2x
Langfuse records each model call twice: the agent's `llm-call` generation and the Anthropic SDK's `anthropic.messages.create`, with the same usage and cost. The eval read-back summed both, so every cost and tokens-per-turn figure it printed was twice the real one. Checked on runs `claude-haiku-5-5-v10-697782b-20261209T002304Z` and `claude-sonnet-5-5-v10-3e934f5-20261209T111040Z` (all 84 traces): real cost is $0.00051 per turn (printed $0.00102) and about 8,800 tokens per turn (printed 17,528). The same applies to the other cost and token figures quoted in ADR-0012, 0017, 0018 and 0020 (same code path; not re-checked run by run). The $0.00093 above is probably about $0.00047, which also explains why it looked twice ADR-0011's $0.00052, and the target of $0.001 is met. Latency and scores are not affected. The read-back counts `llm-call` only since this date. The Langfuse dashboard's cost totals still include both unless filtered by observation name.
