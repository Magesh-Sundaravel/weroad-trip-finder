# 0023. Relax every filter, then show the closest trips

Supersedes ADR-0016 (removed, see git history). Amends ADR-0004 (its candidate list and order are back; when no single relaxation works there is now a second step).

## Context
ADR-0016 relaxed only dates and destination, because options such as "change travel types" had confused people. The cost was larger than it looked: a search blocked by budget, trip length, text, travel type or continent showed "No exact match" and no trips. "A cheap trip in Asia" (`max_price` 500) was one of them. Reviewers of the project named this as an unmet requirement. Even with alternatives, their trips stayed hidden until the user clicked a button.

Over 1,134 filter combinations with zero strict results, 1,010 (89%) showed no trips. Relaxing all 7 constraints one at a time leaves 627 (55%): those need two or more filters dropped.

## Decision
- All 7 constraints are relaxed again, one at a time, in ADR-0004's order: dates, budget, duration, text, travel types, destination, continent. The first 2 with results are returned.
- Only if that finds nothing, return up to 3 **Closest trips**: the bookable departures that miss the fewest of those constraints. Ties go to the asked destination, then one near it, then the distance to the dates, budget and duration. Each says what it misses ("Doesn't match: dates, budget").
- Rule 1 and the hard filters (travelers, age, effort, confirmed only, private room) are never relaxed in either step.
- When the group size is the cause, `no_results` still names it, and alternatives or closest trips with enough seats are now shown too.
- The page shows the first alternative's trips at once; the buttons switch between them. The dropped text is labelled "search words".
- Prompt v12: explain the alternatives or closest trips, naming one trip each with the price and dates of the same departure, and end with a question. (v11 let the reply list several trips and once paired a price with another departure's date.)

## Alternatives rejected
- **Only relax all 7, never more than one**: leaves 55% of those searches empty.
- **Always show closest trips, no alternatives**: loses the clear choice of which filter to give up when one change is enough.
- **Chain relaxations in a fixed order**: hides what caused the empty result, ADR-0004's objection. Closest trips name every filter they miss.

## Consequences
- A search shows no trips only when the hard filters exclude every bookable departure, or none of the 7 constraints is set.
- With text alone ("honeymoon"), dropping it leaves the default ranking, so those trips are not related to the text.
- The golden set gains `zero-cheap-asia` and `zero-closest-trips` (44 cases), and the Alternatives of the zero-results turns were regenerated for the new rule; no expected state changed.

## Evidence
- Of the same 1,134 combinations, 0 now show no trips.
- Run `claude-haiku-5-5-v12-616ec75-20261222T104432Z` (44 cases, 76 turns, uncommitted working tree on top of 616ec75): `state_exact` 0.99, `trip_recall`, `alternatives_exact`, `no_results_match` and `tool_match` 1.00, 0 leaks, 0 trip violations, `ungrounded` 0, p50 3.3 s / p95 5.5 s, $0.00053 per turn, 18,080 tokens per turn.
- Same search code, one run each: v11 (`claude-haiku-5-5-v11-616ec75-20261222T104057Z`) `state_exact` 1.00, `ungrounded` 1; v10 (`claude-haiku-5-5-v10-616ec75-20261222T103233Z`) `state_exact` 0.97, `ungrounded` 1. Gaps of one or two turns are not a signal.
- 20 zero-results replies with v12: 25 of 26 price and date pairs matched one departure; the other had a start date one day off.
