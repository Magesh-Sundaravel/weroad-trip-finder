"""Load `data/` into Postgres, replacing what is there.

From the repo root: `PYTHONPATH=backend uv run python -m store.ingest`
"""

import logging
import re
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from catalog import Catalog, Trip, load_catalog
from config import get_settings
from store.embedder import Embedder

logger = logging.getLogger(__name__)

SCHEMA = Path(__file__).with_name("schema.sql")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def trip_chunks(trip: Trip) -> list[tuple[str, str]]:
    """Split a trip into (kind, text) search chunks, one idea each."""
    chunks = [
        ("title", trip.title),
        ("place", f"{trip.destination}, {trip.destination_label}"),
        ("type", ", ".join(trip.travel_types)),
    ]
    chunks += [("short", s) for s in _SENTENCE_END.split(trip.short_description or "")]
    chunks += [("description", s) for s in _SENTENCE_END.split(trip.description)]
    for day in trip.itinerary:
        chunks += [("itinerary", text) for text in (day.title, *day.highlights)]
    return [(kind, text.strip()) for kind, text in chunks if text.strip()]


def _row(model: BaseModel, **extra: object) -> dict[str, object]:
    row = model.model_dump(mode="json") | extra
    return {
        k: Jsonb(v) if isinstance(v, dict | list) else v
        for k, v in row.items()
        if k != "departures"
    }


def _insert(cur: psycopg.Cursor, table: str, rows: list[dict[str, object]]) -> None:
    columns = list(rows[0])
    cur.executemany(
        sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, columns)),
            sql.SQL(", ").join(map(sql.Placeholder, columns)),
        ),
        rows,
    )


def ingest(conn: psycopg.Connection, catalog: Catalog, embedder: Embedder) -> int:
    """Rebuild every table from `catalog` in one transaction.

    Args:
        conn: An open connection; readers keep the old data until this commits.
        catalog: The validated catalog.
        embedder: Embeds the search chunks.

    Returns:
        The number of search chunks written.
    """
    chunks = [
        (t.id, kind, text) for t in catalog.trips for kind, text in trip_chunks(t)
    ]
    vectors = embedder.embed_documents([text for _, _, text in chunks])
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(SCHEMA.read_text("utf-8"))
        _insert(cur, "trips", [_row(t) for t in catalog.trips])
        _insert(
            cur,
            "departures",
            [
                _row(d, trip_id=t.id, position=n)
                for t in catalog.trips
                for n, d in enumerate(t.departures)
            ],
        )
        _insert(cur, "faqs", [_row(f) for f in catalog.faqs])
        cur.executemany(
            "INSERT INTO search_chunks VALUES"
            " (%s, %s, %s, to_tsvector('english', unaccent(%s)), %s)",
            [(i, kind, text, text, v) for (i, kind, text), v in zip(chunks, vectors)],
        )
        cur.execute(
            """
            INSERT INTO search_words
            SELECT word, (ts_lexize('english_stem', word))[1], count(*)
            FROM search_chunks,
                 regexp_split_to_table(lower(unaccent(content)), '[^a-z]+') AS word
            WHERE length(word) >= 4
              AND (ts_lexize('english_stem', word))[1] IS NOT NULL
            GROUP BY word
            """
        )
    return len(chunks)


def main() -> None:
    """Ingest the configured data directory into `DATABASE_URL`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = get_settings()
    if not settings.database_url:
        raise SystemExit("Set DATABASE_URL first (see .env.example).")
    catalog = load_catalog(settings.data_dir)
    with psycopg.connect(settings.database_url.get_secret_value()) as conn:
        count = ingest(conn, catalog, Embedder(settings.embedding_cache_dir, threads=4))
    logger.info("Ingested %d trips, %d search chunks", len(catalog.trips), count)


if __name__ == "__main__":
    main()
