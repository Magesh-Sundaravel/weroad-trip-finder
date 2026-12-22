"""Compare the in-memory keyword search with the Postgres hybrid search.

No LLM calls. Queries: `evals/search_queries.json` (search bar, no synonyms) and
`evals/text_probes.json` (with synonyms, as the assistant sends them). Needs an
ingested `DATABASE_URL`. From the repo root:
`uv run python -m evals.search_quality [--sweep]`
"""

import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from catalog import load_catalog
from config import get_settings
from search import SearchState, search
from store import text_index
from store.embedder import Embedder
from store.text_index import TextIndex

logger = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent


class Query(BaseModel):
    """One labelled query; an empty `expected` means nothing should match."""

    text: str
    split: str
    expected: list[int]
    synonyms: list[str] = []


def load_queries() -> list[Query]:
    """Return the search-bar queries plus the probes (split `probe`)."""
    data = json.loads((HERE / "search_queries.json").read_text("utf-8"))
    probes = json.loads((HERE / "text_probes.json").read_text("utf-8"))["probes"]
    return [Query(**q) for q in data["queries"]] + [
        Query(
            text=p["text"],
            split="probe",
            expected=[e["trip_id"] for e in p["expected"]],
            synonyms=p["text_synonyms"],
        )
        for p in probes
    ]


def measure(
    queries: list[Query], run: Callable[[Query], list[int]]
) -> dict[str, float]:
    """Return mean recall, precision, R-precision and matches on `[]` queries."""
    recall, precision, r_precision, false_matches = [], [], [], 0
    for query in queries:
        got, want = run(query), set(query.expected)
        if not want:
            false_matches += len(got)
            continue
        hits = len(want & set(got))
        recall.append(hits / len(want))
        precision.append(hits / len(got) if got else 0.0)
        r_precision.append(len(want & set(got[: len(want)])) / len(want))
    n = len(recall)
    return {
        "recall": sum(recall) / n,
        "precision": sum(precision) / n,
        "r_precision": sum(r_precision) / n,
        "false_matches": false_matches,
    }


def main() -> None:
    """Log both searches per split; `--sweep` also tries other cutoffs on `tune`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = get_settings()
    if settings.database_url is None:
        raise SystemExit("Set DATABASE_URL first.")
    catalog = load_catalog(settings.data_dir)
    queries = load_queries()

    def keyword(q: Query) -> list[int]:
        state = SearchState(text=q.text, text_synonyms=q.synonyms)
        hits = search(state, catalog, settings.demo_today, limit=50).hits
        return [h.trip.id for h in hits]

    with ConnectionPool(settings.database_url.get_secret_value()) as pool:
        index = TextIndex(pool, Embedder(settings.embedding_cache_dir))

        def hybrid(q: Query) -> list[int]:
            state = SearchState(text=q.text, text_synonyms=q.synonyms)
            scores = index.scores(state)
            if scores is None:
                raise SystemExit("Postgres search failed")
            return sorted(scores, key=lambda i: (-scores[i], i))

        def show(label: str, split: str, run: Callable[[Query], list[int]]) -> None:
            m = measure([q for q in queries if q.split == split], run)
            values = "  ".join(f"{k} {v:.2f}" for k, v in m.items())
            logger.info("%-8s %-8s %s", split, label, values)

        for split in ("tune", "holdout", "probe"):
            show("keyword", split, keyword)
            show("hybrid", split, hybrid)
        for q in queries:
            got = hybrid(q)
            logger.info(
                "%-20s missed %s  extra %s",
                q.text,
                sorted(set(q.expected) - set(got)),
                [i for i in got if i not in q.expected],
            )
        if "--sweep" in sys.argv:
            for cut in range(60, 86, 2):
                text_index.MIN_SIMILARITY = cut / 100
                show(f"{cut / 100:.2f}", "tune", hybrid)


if __name__ == "__main__":
    main()
