# 0007. Mood words rank by mood level; travel types only when named

## Context
Decision 10 (data profile) says a phrase that matches a canonical travel type sets `travel_types`. Some mood words also name a travel type: "relaxing" (Relax & Wellbeing, 1 trip), "culture" (Art & Culture), "history" (History). A travel type is a hard filter and a mood only ranks, so the two readings give very different results: "something relaxing" would filter to a single trip. §14 also gives "named levels → numbers" to code, but `SearchState.moods` holds raw scores.

## Decision
- A mood word sets a mood, never a travel type. "relaxing" → `moods.relax` (plus `max_physical=LOW`, §14). A travel type is set only when the user names the type itself ("wellness trip", "safari", "beach holiday").
- The LLM picks a **Mood level**, not a number. Code maps the level to the minimum score stored in `SearchState.moods`. Moods stay ranking-only (decision 6).

## Considered Options
- **The LLM writes scores directly**: thresholds would drift between turns and models, and a score has a right answer, so it belongs in code.
- **Keep decision 10 literally for mood words**: a vague wish would hard-filter to one trip.
