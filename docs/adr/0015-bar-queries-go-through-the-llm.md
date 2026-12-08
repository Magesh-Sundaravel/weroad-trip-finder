# 0015. A new query in the search bar goes through the LLM

Superseded by ADR-0016.

## Context
The bar sent its text to the no-LLM `/search` as the literal `text`. A sentence such as "I want to a cooking trip in Italy from october 19 -24" became 12 text terms, with no stopword handling, and matched 46 to 50 of the 50 trips: words like "a", "to" and "in" hit almost every trip. Dates and destination were never extracted, so the user had to repeat them in the filters (rule 3 in spirit). The fast no-LLM call also gave no sign that the search had finished.

## Decision
- Search or Enter in the bar in normal mode sends the typed text to `/chat` as the message when it differs from the stored `text`. The state sent is the stored state with the Page fields applied and `text` cleared, so the LLM sets `text`, `destinations`, dates and `date_mode` from the sentence (prompt rules unchanged: "19-24 October" → the next occurrence on or after Demo today, `fit`).
- The reply state fills the widgets; the mode stays normal.
- Search with unchanged text, an empty bar, filter or date edits, Refine with AI and Back never call the LLM: `/search` is still used for them, so filter tweaks stay fast and free.
- While `/chat` runs, the page shows an `st.status` ("Understanding your search...") that ends as "Search complete" or "Search failed".
- Year resolution stays with Demo today (ADR-0001): with the default 2026-10-16, "19-24 October" is 2026. It becomes 2027 only when Demo today is after 24 October 2026.

## Considered Options
- **Stopword removal in text search**: fixes the 46-of-50 result but still leaves dates and destination unparsed.
- **Every Search click calls the LLM**: re-pays latency and tokens for filter-only changes with no new words.
