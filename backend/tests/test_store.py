"""Hybrid text search and the Postgres catalog (ADR-0025).

Tests using the `store` fixture need `TEST_DATABASE_URL`, a throwaway database
that the ingest wipes. Embeddings are faked: quality is measured by
`evals/search_quality.py`.
"""

import random
from collections.abc import Iterator
from datetime import date
from typing import cast

import psycopg
import pytest
from psycopg_pool import ConnectionPool

from catalog import Catalog, is_bookable, load_catalog
from config import REPO_ROOT, Settings, get_settings
from search import SearchState, match_in_memory, search
from store import open_pool, open_store
from store.catalog import load_catalog_from_db
from store.embedder import Embedder
from store.ingest import ingest
from store.text_index import TextIndex

TODAY = date(2026, 10, 16)


class FakeEmbedder:
    """Unrelated texts get unrelated vectors; `ALIASES` share their target's."""

    ALIASES = {"honeymoon": "Beach vibes"}

    def embed_query(self, text: str) -> str:
        rng = random.Random(self.ALIASES.get(text, text))
        return "[" + ",".join(f"{rng.gauss(0, 1):.4f}" for _ in range(384)) + "]"

    def embed_documents(self, texts: list[str]) -> list[str]:
        return [self.embed_query(t) for t in texts]


def fake_embedder() -> Embedder:
    return cast(Embedder, FakeEmbedder())


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    """The real catalog, with one known day title for the semantic test."""
    real = load_catalog(REPO_ROOT / "data")
    first = real.trips[0]
    day = first.itinerary[0].model_copy(update={"title": "Beach vibes"})
    changed = first.model_copy(update={"itinerary": [day, *first.itinerary[1:]]})
    return real.model_copy(update={"trips": (changed, *real.trips[1:])})


@pytest.fixture(scope="module")
def store(catalog: Catalog) -> Iterator[ConnectionPool]:
    url = Settings().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    with open_pool(url.get_secret_value()) as pool:
        with pool.connection() as conn:
            ingest(conn, catalog, fake_embedder())
        yield pool


@pytest.fixture
def index(store: ConnectionPool) -> TextIndex:
    return TextIndex(store, fake_embedder())


def destinations(
    catalog: Catalog, index: TextIndex, text: str, *synonyms: str
) -> list[str]:
    scores = index.scores(SearchState(text=text, text_synonyms=list(synonyms)))
    assert scores is not None
    by_id = {t.id: t.destination for t in catalog.trips}
    return [by_id[i] for i in sorted(scores, key=lambda i: -scores[i])]


def test_catalog_round_trips(store: ConnectionPool, catalog: Catalog) -> None:
    with store.connection() as conn:
        assert load_catalog_from_db(conn) == catalog


def test_ingest_twice_gives_the_same_catalog(
    store: ConnectionPool, catalog: Catalog
) -> None:
    with store.connection() as conn:
        ingest(conn, catalog, fake_embedder())
        assert load_catalog_from_db(conn) == catalog


def test_every_word_of_the_text_must_match_together(
    catalog: Catalog, index: TextIndex
) -> None:
    found = destinations(catalog, index, "northern lights")
    assert set(found) == {"Iceland", "Sweden", "Canada"}


@pytest.mark.parametrize(
    ("typed", "destination"),
    [("thialand", "Thailand"), ("japn", "Japan"), ("Morroco", "Morocco")],
)
def test_typos_are_corrected(
    catalog: Catalog, index: TextIndex, typed: str, destination: str
) -> None:
    assert destination in destinations(catalog, index, typed)


def test_known_words_are_not_corrected(catalog: Catalog, index: TextIndex) -> None:
    assert destinations(catalog, index, "Peru") == ["Peru"]


def test_unknown_words_match_nothing(index: TextIndex) -> None:
    assert index.scores(SearchState(text="zzxqv")) == {}


def test_synonyms_widen_the_match(catalog: Catalog, index: TextIndex) -> None:
    assert "Indonesia" in destinations(catalog, index, "zzxqv", "cooking")


def test_meaning_matches_without_shared_words(
    catalog: Catalog, index: TextIndex
) -> None:
    assert destinations(catalog, index, "honeymoon") == ["Italy"]


@pytest.mark.parametrize("text", ["'; DROP TABLE trips; --", "a & | ! (", "%s", "\\"])
def test_punctuation_in_the_text_is_safe(index: TextIndex, text: str) -> None:
    assert index.scores(SearchState(text=text, text_synonyms=[text])) is not None


def test_search_survives_the_server_closing_idle_connections(
    store: ConnectionPool, index: TextIndex
) -> None:
    """Neon does this whenever the database goes to sleep."""
    assert isinstance(store.conninfo, str)
    with psycopg.connect(store.conninfo, autocommit=True) as admin:
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
            " WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
    assert index.scores(SearchState(text="Peru")) is not None


def test_no_text_is_not_a_text_search(index: TextIndex) -> None:
    assert index.scores(SearchState()) is None


def test_a_failing_query_falls_back_to_keywords() -> None:
    pool = ConnectionPool("host=localhost port=1", open=False)
    index = TextIndex(pool, fake_embedder())
    assert index.scores(SearchState(text="Peru")) is None


def test_unreachable_postgres_falls_back_to_the_json_files() -> None:
    settings = Settings(_env_file=None, database_url="postgresql://localhost:1/x")
    with open_store(settings) as opened:
        assert len(opened.catalog.trips) == 50
        assert opened.text_matcher is match_in_memory


def test_without_a_database_url_the_json_files_are_used() -> None:
    assert not get_settings().database_url
    with open_store(get_settings()) as opened:
        assert opened.text_matcher is match_in_memory


def test_text_scores_never_show_an_unbookable_departure(catalog: Catalog) -> None:
    """Rule 1 holds whatever the text index returns."""
    everything = {t.id: 1.0 for t in catalog.trips}
    result = search(
        SearchState(text="x"), catalog, TODAY, limit=50, text_scores=everything
    )
    assert result.hits
    for hit in result.hits:
        assert all(is_bookable(d, TODAY) for d in hit.departures)


def test_no_text_match_still_offers_alternatives(catalog: Catalog) -> None:
    """Rule 2 holds when the text index finds nothing."""
    result = search(SearchState(text="x"), catalog, TODAY, text_scores={})
    assert not result.hits
    assert result.alternatives


def test_hits_follow_the_text_scores(catalog: Catalog) -> None:
    result = search(
        SearchState(text="x"), catalog, TODAY, text_scores={2: 0.4, 20: 0.9}
    )
    assert [h.trip.id for h in result.hits] == [20, 2]
