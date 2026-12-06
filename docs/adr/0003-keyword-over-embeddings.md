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
