# 0017. A month named alone stays the whole month

## Context
Eval run `claude-haiku-5-5-v8-1ddc18c-20261208T225239Z` (45 cases, 65 turns) had one case, `trap-past-madeira-october`, fail on "Portugal, anything in October?": the model wrote `date_from` 2026-10-16 (Demo today) where the case expects 2026-10-01. Prompt v8 did not say what to do when a month starts before Demo today.

## Decision
- A month named alone ("in October") is written as the whole month, 1st to last day, `date_mode` `start`. The state records what the user said and is never clamped to Demo today (prompt v9).
- Rule 1 already drops departures that started before Demo today, so the trips shown are the same either way.
- The expectation in `evals/generate.py` is unchanged.

## Alternatives rejected
- Clamp to Demo today: a second place for a date bug, and the state no longer mirrors the user's words.

## Evidence
- v8, full set, run `claude-haiku-5-5-v8-1ddc18c-20261208T225239Z`: `state_exact` 0.97, `ungrounded` 1, 0 leaks; `trap-past-madeira-october` failed on `date_from`.
- v9, subset of 3 turns (`trap-past-madeira-october`, `text-christmas-markets`, `page-europe-december-budget`), run `claude-haiku-5-5-v9-1ddc18c-20261208T231005Z`: `state_exact` 1.00, `trip_recall` 1.00, `alternatives_exact` 1.00, `ungrounded` 0, 0 leaks; p95 5.0 s, $0.00113 per turn (over the $0.001 target on 3 turns).
- v9, full 30-case set, run `claude-haiku-5-5-v9-a671e14-20261208T233305Z`: 49 turns, `state_exact` 1.00, `state_field_accuracy` 1.00, `trip_recall` 1.00, 0 leaks, 0 trip violations, p50 3.3 s / p95 5.6 s, $0.00087 per turn. `trap-past-madeira-october` passes. The set differs from the v8 run (45 cases), so the two are not directly comparable.
