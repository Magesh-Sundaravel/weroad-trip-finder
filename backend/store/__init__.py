"""Postgres store: the ingested catalog and the hybrid text index (ADR-0025)."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg
from psycopg_pool import ConnectionPool

from catalog import Catalog, load_catalog
from config import Settings
from search import TextMatcher, match_in_memory

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Store:
    """Where trips come from and how their text is matched."""

    catalog: Catalog
    text_matcher: TextMatcher


def open_pool(url: str) -> ConnectionPool:
    """Open the connection pool shared by all searches.

    Each connection is checked before use: Neon closes idle ones when it sleeps.
    """
    return ConnectionPool(
        url, min_size=1, open=True, check=ConnectionPool.check_connection
    )


@contextmanager
def open_store(settings: Settings) -> Iterator[Store]:
    """Open Postgres, or the JSON files when it is not configured or not reachable.

    Args:
        settings: `database_url` selects Postgres.

    Yields:
        The store; its connections close on exit.
    """
    if not settings.database_url:
        yield Store(load_catalog(settings.data_dir), match_in_memory)
        return
    # Imported here so the JSON path does not load the embedding runtime.
    from store.catalog import load_catalog_from_db
    from store.embedder import Embedder
    from store.text_index import TextIndex

    url = settings.database_url.get_secret_value()
    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            catalog = load_catalog_from_db(conn)
    except psycopg.Error:
        logger.exception("Postgres unavailable; using the JSON files")
        yield Store(load_catalog(settings.data_dir), match_in_memory)
        return
    embedder = Embedder(settings.embedding_cache_dir)
    with open_pool(url) as pool:
        yield Store(catalog, TextIndex(pool, embedder).scores)
