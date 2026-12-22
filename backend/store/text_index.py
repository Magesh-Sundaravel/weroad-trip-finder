import logging
import re

import psycopg
from psycopg_pool import ConnectionPool

from search.state import SearchState
from store.embedder import Embedder

logger = logging.getLogger(__name__)

# Lowest cosine similarity that counts as a match; tuned on the "tune" half of
# evals/search_queries.json (ADR-0025).
MIN_SIMILARITY = 0.72

# Reciprocal rank fusion constant (the usual 60).
_RRF_K = 60

_CORRECT = """
SELECT q.word, fix.word
FROM unnest(%s::text[]) AS q (word)
CROSS JOIN LATERAL (
    SELECT w.word
    FROM search_words w
    WHERE left(w.word, 1) = left(q.word, 1)
      AND levenshtein_less_equal(w.word, q.word, 2)
          <= CASE WHEN length(q.word) >= 6 THEN 2 ELSE 1 END
    ORDER BY levenshtein(w.word, q.word), w.uses DESC, w.word
    LIMIT 1
) AS fix
WHERE NOT EXISTS (
    SELECT FROM search_words w
    WHERE w.word = q.word OR w.stem = (ts_lexize('english_stem', q.word))[1]
)
"""

_MATCH = """
WITH query AS (
    SELECT plainto_tsquery('english', unaccent(%(text)s)) AS main,
           (SELECT string_agg('(' || p::text || ')', ' | ')::tsquery
            FROM unnest(%(synonyms)s::text[]) AS s,
                 plainto_tsquery('english', unaccent(s)) AS p
            WHERE numnode(p) > 0) AS synonyms
),
keyword_kinds AS (
    SELECT DISTINCT c.trip_id, c.kind
    FROM search_chunks c, query q
    WHERE c.words @@ q.main
       OR (c.kind <> 'description' AND c.words @@ q.synonyms)
),
keyword AS (
    SELECT trip_id,
           rank() OVER (ORDER BY sum(CASE kind WHEN 'title' THEN 3 WHEN 'place' THEN 3
                                     WHEN 'short' THEN 2 ELSE 1 END) DESC) AS place
    FROM keyword_kinds
    GROUP BY trip_id
),
semantic AS (
    SELECT trip_id, rank() OVER (ORDER BY max(similarity) DESC) AS place
    FROM (SELECT trip_id, 1 - (embedding <=> %(vector)s::vector) AS similarity
          FROM search_chunks) AS s
    WHERE similarity >= %(min_similarity)s
    GROUP BY trip_id
)
SELECT trip_id,
       (coalesce(1.0 / (%(k)s + keyword.place), 0)
        + coalesce(1.0 / (%(k)s + semantic.place), 0)) * (%(k)s + 1) / 2
FROM keyword FULL JOIN semantic USING (trip_id)
"""


class TextIndex:
    """Hybrid text search in Postgres: full text, typo correction and embeddings."""

    def __init__(self, pool: ConnectionPool, embedder: Embedder) -> None:
        """Keep the shared pool and embedding model."""
        self._pool = pool
        self._embedder = embedder

    def scores(self, state: SearchState) -> dict[int, float] | None:
        """Return the matching trips for the state's text, scored 0 to 1.

        Args:
            state: The search state; only `text` and `text_synonyms` are read.

        Returns:
            Trip id to score. None when there is no text or Postgres fails, so
            `search()` falls back to its in-memory keyword match.
        """
        if not state.text:
            return None
        try:
            with self._pool.connection(timeout=3) as conn:
                text = self._correct(conn, state.text)
                rows = conn.execute(
                    _MATCH,
                    {
                        "text": text,
                        "synonyms": state.text_synonyms,
                        "vector": self._embedder.embed_query(text),
                        "min_similarity": MIN_SIMILARITY,
                        "k": _RRF_K,
                    },
                ).fetchall()
        except psycopg.Error:
            logger.exception("Text index failed; using keyword search")
            return None
        return {trip_id: float(score) for trip_id, score in rows}

    def _correct(self, conn: psycopg.Connection, text: str) -> str:
        """Replace words the catalog doesn't know with the closest one it does."""
        words = re.findall(r"[a-z]{4,}", text.lower())
        fixes: dict[str, str] = (
            dict(conn.execute(_CORRECT, (words,)).fetchall()) if words else {}
        )
        return re.sub(
            r"[a-z]{4,}", lambda m: fixes.get(m[0].lower(), m[0]), text, flags=re.I
        )
