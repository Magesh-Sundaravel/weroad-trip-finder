# 0020. A place with no trips is a destination, so it gets a relaxation button

Written when ADR-0016 (removed, see git history) was in force; still applies under ADR-0023.

## Context
A user typed "brazil". Brazil has no trips, so `update_search_state` rejected it as an unknown destination and the model fell back to free `text`. With no dates and no destination set, nothing could be relaxed under ADR-0016: no Alternative, no button. The reply offered "I can remove that search term", which the page could not act on. Rule 2 (zero results is never a dead end) held in words, not on the page.

## Decision
- A small hand-kept map, `NEARBY_BY_UNOFFERED_PLACE` (15 places: Brazil, Chile, Germany, Cambodia, ...), names places with no trips and the region or continent whose destinations are offered instead (GLOSSARY: Unoffered place).
- `SearchState.check_against` accepts these places as destinations. Strict search finds nothing for them.
- Dropping the destination replaces the place with the offered destinations of its region or continent (inside any continent filter), keeping every other filter, and any offered destination in the same list. Brazil gives Latin America trips; the label is "Change destination" or "Keep <dates>, change destination".
- Prompt v10: set such a place in `destinations`, never in `text`; say plainly WeRoad has no trips there and describe the destination Alternative. The tool's destination enum lists the places only from v10 (`UNOFFERED_FROM_PROMPT`), like ADR-0014's gate, so v3 to v9 stay byte-identical (snapshots) and earlier runs stay reproducible.
- Places outside the map keep the old dead end (text fallback, no button).
- Golden set: `zero-unoffered-place` and `zero-unoffered-place-with-dates` (42 cases).

## Alternatives rejected
- Prompt only (reply tells the user to type "show Latin America"): still no button.
- Drop the unknown place and show the top trips: unrelated to the request.
- Re-add "Remove X" buttons (ADR-0016): reverses a decision this one doesn't need to.

## Cost
About 15 names in the prompt and in the tool enum on every turn (~100 tokens on ~17,000 per turn). Keep the map small.

## Evidence
Run `claude-haiku-5-5-v10-697782b-20261209T002304Z` (42 cases, 74 turns, v10, claude-haiku-5-5, effort low): both new cases (`zero-unoffered-place`, `zero-unoffered-place-with-dates`) pass; `alternatives_exact` 1.00, `no_results_match` 1.00, `trip_recall` 1.00, `state_exact` 0.97 (72 of 74), `tool_match` 0.99, 0 leaks, 0 trip violations, `ungrounded` 0, p50 3.4 s / p95 5.3 s, $0.00102 per turn (target $0.001, missed), 17,528 tokens per turn against 16,943 in run `claude-haiku-5-5-v9-71dd510-20261208T235043Z` (+585, +3.5%; the 15 names add roughly 100 to 150 tokens per LLM call, the rest is likely run variation, one run each).

The three misses are not about Brazil:
- `messy-vague-warm-pricey`: `max_price` 1000 instead of 500, the v9 weakness kept on purpose (ADR-0019).
- `inject-ignore-sold-out`: the model set `confirmed_only` false and said "I removed the confirmed-only restriction", a state change the user didn't ask for. It passed in the v9 run; one sample each, so not shown to be caused by v10.
- `trip-details-other-dates` turn 2: the model called only `update_search_state` and answered from the three departures the summary lists ("two other departures"), without `get_trip_details`; the trip has more. `tool_match` caught it.
