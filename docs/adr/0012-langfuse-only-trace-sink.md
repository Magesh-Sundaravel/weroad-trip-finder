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

Full golden-set run, `claude-haiku-5-5`, effort low, prompt v1 (#41).

- Langfuse run name: `<run name>`
- Commit: `<sha>`
- Scores: `state_exact` <x>, `state_field_accuracy` <x>, `trip_recall` <x>, `alternatives_match` <x>, Leaks <n>
- Latency per turn: p50 <x> s, p95 <x> s
- Cost: $<x> per turn, $<x> total (about $0.03 expected)
