# 0003. Keyword matching over embeddings

## Context
Free text ("cooking class") must match trips with no activity tag. The corpus is 50 trips (title, short description, description, itinerary highlights).

## Decision
Keyword matching plus LLM-supplied synonyms over title, short description, description and itinerary highlights. No embeddings.

## Consequences
- No extra dependency; deterministic and unit-testable.
- Recall depends on the LLM supplying good synonyms (e.g. cooking, cook, show).
- False positives are possible ("cooking show" in India); accepted.
- Revisit if the corpus grows well beyond 50 documents.

## Amendment 2026-12-07: stem matching and a minimum text score
- **What**: a term matches a word when both have the same stem (strip `ing`, `ed`, `es`, `s`), instead of the word starting with the term. A trip counts as a text match only with a text score of at least 0.5 (`MIN_TEXT_SCORE`).
- **Why**: prefix matching let "class" match "classic" (Japan) and "show" match "show you" (Mexico). In the cooking query (19-24 Oct, relaxed dates) they outranked the real cooking trips, because the dates ranking ignores text score. With the stem rule Japan scores 0; the minimum drops Mexico (0.25, one term in the description). Madagascar (0.5: "cooking" and "cook" in a highlight) stays, so the result is Madagascar, Thailand, Costa Rica. "cook" still matches "cooking", not "Facebook".
- **Rejected**: minimum score alone (Japan scores 0.5, the same as Madagascar); exact whole-word matching (loses "cook" -> "cooking" and plurals); requiring most terms to match (punishes synonyms, which are alternatives); a text-score tiebreak in dates relaxation (changes the relaxation order of ADR-0004).
- **Cost**: a description-only hit on one term is dropped once the query has more than 2 terms; recall again depends on good synonyms.
