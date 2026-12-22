# 0003. Keyword matching over embeddings

Replaced by ADR-0025 (hybrid search in Postgres) as the main text search. The rules here still apply to the in-memory fallback.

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

## Amendment 2026-12-08: the text gate no longer dilutes with synonyms
- **What**: the text score is the sum of the weights of the fields with at least one matching term (title 3, short description 2, description 1, highlights 1), no longer divided by the number of terms. `MIN_TEXT_SCORE` is replaced by `is_text_match`: a hit in the title, short description or an itinerary highlight is a match, however many synonyms the query has. A description-only hit still needs at least half of the terms (`MIN_DESCRIPTION_SHARE` = 0.5), as before.
- **Why**: synonyms are alternatives, but dividing by all terms made every added synonym lower every trip's score. On the text probes (`evals/text_search_report.py`) 24 of 34 misses were this dilution (e.g. "Snorkeling" in the Ecuador title scored 0.43 on a 7-term query). Mean probe recall went from 0.52 to 0.74; golden recall stays 1.0 with 0 violations; 12 dilution misses remain, all description-only hits.
- **Rejected**: lowering `MIN_TEXT_SCORE` (brings back "show you" in Mexico); dropping every description-only hit (loses single-term matches such as "cooking" in a description); capping the number of synonyms (limits recall).
- **Cost**: description-only hits are still diluted by synonyms. The 7 `MEANING` misses (e.g. "wildlife") remain; they are the price of no embeddings.
