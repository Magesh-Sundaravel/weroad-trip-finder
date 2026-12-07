# 0011. Three tools: no `search_trips`; an empty Patch re-searches

## Context
ADR-0008 gave the model `search_trips` to search the current state without changing it ("what have you got?"). But `update_search_state` already searches after every valid **Patch** and returns the results summary, so the second tool overlaps with it. Every extra tool is one more choice for the model, and more tokens in every request. We measured both setups with `evals/run_baseline.py` (removed in `bd02ef6`, in git history; 9 cases, 11 turns, `claude-haiku-5-5`, effort low, prompt v1), one run each:

| Metric | 4 tools | 3 tools |
|---|---|---|
| LLM calls per turn | mean 2.0, max 2 | mean 2.0, max 2 |
| Latency per turn | p50 3.6 s, p95 4.5 s | p50 4.6 s, p95 6.7 s |
| Cost | $0.0059 total | $0.0057 total |
| `search_trips` calls | 1, alone, on "what have you got?"; never after `update_search_state` | — |
| Same state and same trips per turn | — | 11 of 11 |

With 4 tools the model called `search_trips` only on the no-change turn, and never redundantly. With 3 tools it sent an empty Patch on that turn: 2 LLM calls, the state unchanged, and the model still saw the results summary before replying (rule 5). The latency gap is run-to-run noise: an earlier 4-tools run of the same agent gave p50 4.6 s, p95 5.9 s.

## Decision
- The agent has three tools: `update_search_state`, `get_trip_details`, `answer_faq`.
- For a request for results with no change, the prompt asks for `update_search_state` with an empty Patch `{}`, which re-validates and searches the unchanged state.

## Considered Options
- **Keep `search_trips`** (ADR-0008): same behaviour, calls and cost in the benchmark, for one more tool and its definition in every request.

## Consequences
- The evidence is one run per setup over 11 turns; it covers only what the cases test. Results: `evals/results/4-tools-20261207T180923Z/` and `evals/results/3-tools-20261207T181848Z/`, removed in `bd02ef6`, in git history; the numbers above are quoted from them.
