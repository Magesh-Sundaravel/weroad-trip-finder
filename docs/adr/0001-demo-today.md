# 0001. Demo today

## Context
`data/trips.json` was exported on 2026-10-16; prices, dates and seats are synthetic. Departures keep their raw dates, so against the real clock the dataset would go stale and every departure would eventually count as past.

## Decision
Treat the export date (2026-10-16) as today, called **Demo today**. It can be overridden with the `DEMO_TODAY` env var. Departures starting before Demo today are never shown (rule 1).

## Consequences
- The data never goes stale and results are reproducible in tests and evals.
- All "today" logic (past-departure filter, relative dates, "next occurrence" of a date) reads Demo today, never the system clock.
- `DEMO_TODAY` must be listed in `.env.example`.
