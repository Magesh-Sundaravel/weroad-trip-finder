# 0025. Hybrid search in Postgres

Replaces ADR-0003 as the main text search. ADR-0003 still describes the fallback.

## Context
Text search compared word stems in memory. One shared word was enough ("northern lights" found Hungary and France), typos found nothing ("thialand"), and meaning was missed ("wildlife" found 5 of 13 trips). The LLM's synonyms hid part of this, but the search bar calls no LLM (ADR-0024). Reviewers found the search and data part too simple.

## Decision
- **Postgres with pgvector** holds trips, departures, FAQs and the search index. `python -m store.ingest` validates `data/` with the existing loader, then rebuilds every table in one transaction.
- **Chunks**: each title, sentence, day title and highlight is one row (about 1,500), so a match needs one passage about the query, not words scattered over a page.
- **Three steps per query**: replace words the catalog doesn't know with the closest one it does (edit distance 1, or 2 from 6 letters, same first letter); match by full text (all words of the query in one chunk, or a synonym outside the long description) and by embedding (cosine similarity of at least 0.72); merge both rankings with reciprocal rank fusion.
- **Embeddings** come from `BAAI/bge-small-en-v1.5`, run locally and baked into the image: no API key, no cost per search.
- **`search()` stays pure.** It receives the text scores and applies rule 1, every filter and the relaxation itself, so the text index can never show an unbookable trip.
- **Hosting**: Neon's free plan ($0; 1 GB and 100 compute-hours per project, and it stops at the limit instead of billing). It sleeps when idle and closes connections, so the pool checks each one before use.
- **Fallback**: with no `DATABASE_URL`, or Postgres unreachable, the app uses the JSON files and the ADR-0003 keyword match.

## Alternatives rejected
- **Embeddings alone**: "thialand" gave Iceland, and no cutoff separates "party" from "car insurance" well.
- **Filters in SQL**: a second copy of rule 1 and of the relaxation, for 500 departures that fit in memory.
- **`paraphrase-multilingual-MiniLM-L12-v2`**: larger, and worse on "wildlife" (R-precision 0.54 against 0.77).
- **Cloud SQL**: always on, but about $10 a month or more for a demo that is rarely used. **Supabase free**: pauses after about a week without activity.
- **An approximate vector index**: an exact scan of 1,500 rows is fast and misses nothing.

## Consequences
- Departures are read at startup; new data needs an ingest and a restart.
- With Postgres down, each text search waits up to 3 s before it falls back.
- The first search after Neon sleeps is slower while it wakes up; past 3 s it uses the fallback.
- Still missed: "dog sledding" (Sweden says "husky sledding") and "honeymoon" (nothing in the data says it; rule 2's alternatives are shown).
- A correction can pick a wrong but similar word ("japn" also finds Korea by meaning).

## Evidence
`evals/search_quality.py`, no LLM. 30 search-bar queries labelled by reading the data, half held out; the cutoff was chosen on `tune` only. R-precision: share of right trips in the first N, where N is the number of right trips.

| Queries | Search | Recall | Precision | R-precision |
| --- | --- | --- | --- | --- |
| Holdout (18) | keyword | 0.77 | 0.43 | 0.50 |
| Holdout (18) | hybrid | 0.82 | 0.65 | 0.73 |
| Probes with synonyms (8) | keyword | 0.74 | 0.62 | 0.50 |
| Probes with synonyms (8) | hybrid | 0.84 | 0.84 | 0.79 |

- The set is small: a few hundredths are not a signal.
- The 10 golden turns with text keep every wanted trip, no forbidden one, and the same alternatives.
- Backend memory 368 MB (limit 512 MB); 50 to 170 ms per search locally.
- The LLM golden set has not been run with hybrid search yet.
