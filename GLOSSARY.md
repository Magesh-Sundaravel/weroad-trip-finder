# WeRoad Trip Finder

Conversational search assistant for WeRoad's trip search page: the user refines a search in natural language and always ends up with bookable trips.

## Language

**date_mode**:
A `SearchState` field that says how the date window applies to a departure: `fit` (the whole departure lies inside the window; the default, and what exact days typed in chat give) or `start` (only the starting date lies inside it; for vague dates in chat and for dates from the search page's date picker). Clearing both dates resets it to `fit`.
_Avoid_: date type, date match

**Alternative**:
A labelled zero-results option ("Keep X, change Y") that drops one constraint of the **SearchState** and ranks the remaining trips by distance to it. A search returns at most 2.
_Avoid_: fallback, suggestion, relaxed result

**Assistant panel**:
The part of the search page where the user talks to the assistant: greeting, example prompts, conversation and chat box. The search bar next to it is a plain keyword search (ADR-0024).
_Avoid_: chatbot, widget, sidebar

**Change badge**:
A label under an assistant reply showing the readable value of a **SearchState** field that the turn changed ("Low effort", "Relax", "cooking"), found by comparing the state before the message with the state the reply returns. Internal fields such as the text synonyms never get one.
_Avoid_: chip, diff, state chip

**Closest trip**:
A bookable trip shown when no single **Relaxation** finds anything: it misses the fewest constraints of the **SearchState** and says which ones ("Doesn't match: dates, budget"). A search returns at most 3 (ADR-0023).
_Avoid_: near match, fallback trip

**Departure**:
One dated run of a trip, with its own dates, price, sales status and seats. Each trip has several. The source data calls it a `tour`.
_Avoid_: tour, date, session

**Golden set**:
The reviewed multi-turn eval cases in `evals/cases.json`, each starting from a **Page state** with the expected **SearchState**, trips, **Alternatives** and FAQs after every turn. Run as a Langfuse experiment (ADR-0012).
_Avoid_: test set, eval data, fixtures

**Leak**:
A **Departure** shown to the user, in results or an **Alternative**, that isn't bookable. It breaks product rule 1; the count must always be 0.
_Avoid_: sold-out bug, bad result

**Session**:
One browser session of the search page, identified by the `session_id` the frontend makes for it. A page refresh starts a new one. It is not a **Departure**.
_Avoid_: conversation, visit

**Turn**:
One user message plus the assistant's reply. It is what the cost guard counts and prices.
_Avoid_: request, exchange

**Relaxation**:
Dropping one constraint of the **SearchState** and ranking the remaining trips by their distance to it, so a zero-results search can still produce an **Alternative**. One constraint at a time; when that isn't enough, the search shows **Closest trips** instead.
_Avoid_: widening, loosening, fallback

**Match score**:
How well a trip fits the soft parts of a search: its text match plus how far its mood scores reach the requested minimums. Used to rank when the user set no explicit sort.
_Avoid_: relevance, rank

**Mood level**:
A named strength of a mood wish ("a bit relaxing", "very relaxing") that the LLM picks for a mood; code turns it into the minimum mood score that **Match score** ranks against.
_Avoid_: mood threshold, mood score (the score is the trip's number, not the wish)

**Page state**:
The **SearchState** built from the search page's text, dates and filters. It is where every conversation starts, and filter changes on the page replace the matching fields mid-conversation.
_Avoid_: initial state, page filters

**Patch**:
A change to the **SearchState** that the LLM proposes for one user message: values to set, add, remove or clear. Code applies it only if the resulting state is valid; otherwise the state is unchanged.
_Avoid_: diff, update, delta

**Price from**:
The lowest price among a trip's bookable **Departures** that match the search. It is a floor, not the price of any one date.
_Avoid_: starting price, base price (`basePriceEur` is a different source field)

**Unoffered place**:
A place users ask for that has no trips in the data ("Brazil"), listed by hand in `NEARBY_BY_UNOFFERED_PLACE` with the region or continent whose destinations are offered instead (ADR-0020). The LLM sets it as a destination, never as `text`; the search finds nothing and the destination **Alternative** shows trips nearby.
_Avoid_: missing country, unknown destination

**Region alias**:
A region users name that isn't a continent in the data ("Latin America"), mapped by hand to a list of destinations (ADR-0005). The LLM sets those destinations, not a continent.
_Avoid_: region, sub-continent

**Suggestion**:
A clickable follow-up shown with a reply, built from an **Alternative** or from a filter the user could remove.
_Avoid_: chip, quick reply, recommendation

**Trap**:
A **Golden set** case whose search would reach a non-bookable **Departure**, named in its notes, so a **Leak** would show up in its scores.
_Avoid_: negative case, edge case

**Vague amount**:
A wish without a number that the LLM turns into a fixed **SearchState** value: "cheap" or "not too expensive" → `max_price` 500; "short" → `max_days` 3; "a long weekend" → `max_days` 4; "spring" → 1 March to 31 May (northern hemisphere), `date_mode` `start`.
_Avoid_: default budget, fuzzy filter
