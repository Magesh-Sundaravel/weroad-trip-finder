# 0004. Relaxation of zero-result searches

Amended by ADR-0023 (all candidates below are offered, and closest trips are shown when no single relaxation works; ADR-0016 had limited it to dates and destination).

## Context
Rule 2: zero results is never a dead end. When two constraints conflict (e.g. cooking trips are 8–14 days, the user's window is 6), no single relaxed query is right: the user should choose which constraint to keep. A chained relaxation (relax dates, then also budget, and so on) guesses wrong and hides which constraint caused the empty result. Fixed relaxation amounts (+20% budget, ±2 days) are arbitrary and can still return nothing. Each trip carries only 10 departures, so some searches have no near match.

## Decision
Relaxing a constraint means dropping it and ranking by distance to it. Relax one constraint at a time, never chained. Candidates in priority order (dates, budget, duration, text, moods, destination):
- dates → nearest departure to the window
- budget → cheapest first; the label shows the real price
- duration → closest length first
- text, travel types, moods → dropped
- destination → same continent
- continent → dropped

Run them in that order and return the first 2 that produce results, as separate labelled alternatives ("Keep X, change Y"). Skip a candidate if its trip IDs are identical to an earlier alternative's. Rule 1 is never relaxed, and neither is `travelers`: if it causes zero results, the "nothing found" message names it ("no departure has N seats left; try a smaller group"). If nothing produces results, say so and suggest which filter to remove.

Ranking: the state's `sort` if set, otherwise match score, then earliest bookable departure. This applies to strict results and to every alternative, unless the relaxation defines its own ranking (dates, budget, duration above).

## Consequences
- The user sees what each constraint costs and picks which to keep.
- Each alternative is a single-constraint change, so it is deterministic and unit-testable.
- No tuned amounts: an alternative is always non-empty if any bookable departure exists, and shows real dates, prices and lengths.
- A candidate whose constraint is not set is skipped, not counted.
- A group too large for every departure gets a clear message, not a silently smaller group.
- Up to 2 alternatives per search; later candidates are not shown even if they would produce results.
- Replaces two earlier drafts: a chained order with ±7/±14-day date widening, and fixed amounts (+20% budget, ±2 days).
- Moods are never a relaxation candidate: they only rank and never filter (decision 6, #8), so there is nothing to drop.
