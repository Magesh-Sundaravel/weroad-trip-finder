# WeRoad Trip Finder

Conversational search assistant for WeRoad's trip search page: the user refines a search in natural language and always ends up with bookable trips.

## Language

**date_mode**:
A `SearchState` field set by the LLM that says how the date window applies to a departure: `fit` (the whole departure lies inside the window; default for exact days) or `start` (only the starting date lies inside it; for vague dates).
_Avoid_: date type, date match

**Alternative**:
A labelled zero-results option ("Keep X, change Y") that drops one constraint of the **SearchState** and ranks the remaining trips by distance to it. A search returns at most 2.
_Avoid_: fallback, suggestion, relaxed result

**Departure**:
One dated run of a trip, with its own dates, price, sales status and seats. Each trip has several. The source data calls it a `tour`.
_Avoid_: tour, date, session

**Relaxation**:
Dropping one constraint of the **SearchState** and ranking the remaining trips by their distance to it, so a zero-results search can still produce an **Alternative**. One constraint at a time, never chained.
_Avoid_: widening, loosening, fallback

**Match score**:
How well a trip fits the soft parts of a search: its text match plus how far its mood scores reach the requested minimums. Used to rank when the user set no explicit sort.
_Avoid_: relevance, rank
