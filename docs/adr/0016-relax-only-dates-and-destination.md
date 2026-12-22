# 0016. Relax only dates, then destination

Superseded by ADR-0023 (every filter is relaxed again, then closest trips).

Amended by ADR-0020 (a place with no trips, such as Brazil, is a destination, so dropping it offers trips near it).

## Context
ADR-0004 offered up to 2 alternatives out of 7 candidates (dates, budget, duration, text, travel types, destination, continent). In practice the options were confusing (e.g. "change travel types"), and the page also showed a "Remove X" button per set filter next to them.

## Decision
- Only two constraints are relaxed, in this order: dates, then destination. Each is still tried alone (never chained, rule 2 unchanged) and shown as a blue button labelled "Keep X, change Y".
- Dates keep their nearest-departure ranking; destination keeps same-continent trips.
- If dropping the dates alone gives no trips, the reply says there are still no trips even without the dates and asks whether to relax the destination (prompt v8). If neither works, it says so and names a filter to remove.
- The "Remove X" suggestion buttons are gone from the page. The backend `suggestions` field is unchanged.
- The other candidates stay in `_CANDIDATES` so `kept` and labels list every set constraint.

## Alternatives rejected
- Chain dates + destination when dates alone fails: breaks "never chained" and hides which constraint caused the empty result.

## Consequences
- Budget, duration, text, travel types and continent are never relaxed; a search blocked only by those gets no alternatives and a "remove a filter" reply.
- Supersedes the candidate list in ADR-0004. Golden cases were regenerated.
- Evals should be re-run (prompt v8 and relaxation changed).
