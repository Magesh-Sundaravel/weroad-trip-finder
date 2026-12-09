# 0020. A place with no trips is a destination, so it gets a relaxation button

Amends ADR-0016 (still only dates, then destination are relaxed).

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
No eval run on v10 yet; add the Langfuse run name and numbers, with tokens per turn against the 16,943 of run `claude-haiku-5-5-v9-71dd510-20261208T235043Z`.
