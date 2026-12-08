"""Evaluate the keyword text search: recall on golden text cases and paraphrase probes.

No LLM calls, no Langfuse. Golden text turns run `search()` on their expected
state and are scored with the eval scorers; `evals/text_probes.json` holds
paraphrase queries whose expected trips were checked against the data. Every
miss gets a cause: FIELD, THRESHOLD, SYNONYM or MEANING (OTHER_FILTER when a
non-text filter dropped the trip, UNCLASSIFIED when no evidence is annotated).

From the repo root:
`PYTHONPATH=backend uv run --project backend python -m evals.text_search_report`
"""

import json
import logging
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from catalog import Catalog, Trip, load_catalog
from config import REPO_ROOT, Settings
from pydantic import BaseModel, ConfigDict
from search import SearchState, search
from search.text import MIN_DESCRIPTION_SHARE, search_terms, stems, text_score

from evals.cases import load_cases
from evals.scorers import trip_recall, trip_violations

logger = logging.getLogger(__name__)

PROBES_PATH = Path(__file__).resolve().parent / "text_probes.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
READ_FIELDS = {"title", "short_description", "description", "highlights"}
Cause = Literal[
    "FIELD",
    "THRESHOLD",
    "SYNONYM",
    "MEANING",
    "OTHER_FILTER",
    "UNCLASSIFIED",
]


class Evidence(BaseModel):
    """Why a trip matches a probe: a verbatim quote from one field."""

    model_config = ConfigDict(extra="forbid")

    trip_id: int
    field: Literal[
        "title", "short_description", "description", "highlights", "day_title"
    ]
    quote: str
    synonym: str | None


class Probe(BaseModel):
    """A paraphrase query with the trips it should find."""

    model_config = ConfigDict(extra="forbid")

    id: str
    text: str
    text_synonyms: list[str]
    expected: list[Evidence]
    excluded: dict[str, str]


class _ProbeFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: str
    probes: list[Probe]


def _field_text(trip: Trip, field: str) -> str:
    match field:
        case "title":
            return trip.title
        case "short_description":
            return trip.short_description or ""
        case "description":
            return trip.description
        case "highlights":
            return " | ".join(h for d in trip.itinerary for h in d.highlights)
        case "day_title":
            return " | ".join(d.title for d in trip.itinerary)
    raise ValueError(field)


def _unread_text(trip: Trip) -> str:
    """Text of fields search never reads."""
    parts = [
        _field_text(trip, "day_title"),
        *(d.nights or "" for d in trip.itinerary),
        trip.destination,
        trip.destination_label,
        trip.starting_place,
        trip.ending_place,
        trip.travel_style,
        *trip.travel_types,
    ]
    return " ".join(parts)


def _read_stems(trip: Trip) -> set[str]:
    return {s for f in READ_FIELDS for s in stems(_field_text(trip, f))}


def _verify(evidence: Evidence, catalog: Catalog) -> None:
    trip = catalog.get_trip(evidence.trip_id)
    if trip is None:
        raise ValueError(f"trip {evidence.trip_id} not in catalog")
    if evidence.quote.lower() not in _field_text(trip, evidence.field).lower():
        raise ValueError(f"trip {trip.id}: quote not in {evidence.field}: {evidence}")
    if evidence.synonym and not set(stems(evidence.synonym)) <= _read_stems(trip):
        raise ValueError(f"trip {trip.id}: synonym not in a read field: {evidence}")


def classify(
    trip: Trip, state: SearchState, today: date, catalog: Catalog, ev: Evidence | None
) -> tuple[Cause, str]:
    """Return the cause of a text miss and a short explanation.

    Args:
        trip: The expected trip search did not return.
        state: The searched state.
        today: Demo today.
        catalog: The catalog.
        ev: Annotated evidence for the trip, if any.

    Returns:
        The cause and a one-line detail.
    """
    no_text = state.model_copy(update={"text": None, "text_synonyms": []})
    without_text = {h.trip.id for h in search(no_text, catalog, today).hits}
    if trip.id not in without_text and state.text:
        full = search(no_text, catalog, today, limit=len(catalog.trips))
        if trip.id not in {h.trip.id for h in full.hits}:
            return "OTHER_FILTER", "dropped by a non-text filter"
    terms = search_terms(state)
    score = text_score(trip, terms)
    if score > 0:
        return (
            "THRESHOLD",
            f"description-only match under {MIN_DESCRIPTION_SHARE} of {len(terms)} terms",
        )
    term_stems = set(stems(" ".join(terms)))
    unread_hit = sorted(term_stems & set(stems(_unread_text(trip))))
    if unread_hit and (ev is None or ev.field not in READ_FIELDS):
        return "FIELD", f"terms {unread_hit} only in unread fields"
    if ev is None:
        return "UNCLASSIFIED", "no evidence annotated"
    if ev.synonym and not set(stems(ev.synonym)) <= term_stems:
        return "SYNONYM", f"'{ev.synonym}' in {ev.field} was not a term"
    return "MEANING", f"'{ev.quote}' in {ev.field}; no reasonable synonym"


class Miss(BaseModel):
    """An expected trip that search did not return."""

    trip_id: int
    title: str
    cause: Cause
    detail: str


class Row(BaseModel):
    """Recall of one golden turn or probe."""

    id: str
    text: str
    synonyms: list[str]
    expected: list[int]
    returned_expected: list[int]
    recall: float | None
    recall_top10: float | None
    violations: int
    returned_total: int
    misses: list[Miss]


def _run(
    row_id: str,
    state: SearchState,
    expected: list[int],
    must_not: list[int],
    evidence: dict[int, Evidence],
    catalog: Catalog,
    today: date,
) -> Row:
    result = search(state, catalog, today, limit=len(catalog.trips))
    ids = [h.trip.id for h in result.hits]
    misses = []
    for trip_id in expected:
        if trip_id in ids:
            continue
        trip = catalog.get_trip(trip_id)
        assert trip is not None
        cause, detail = classify(trip, state, today, catalog, evidence.get(trip_id))
        misses.append(
            Miss(trip_id=trip_id, title=trip.title, cause=cause, detail=detail)
        )
    return Row(
        id=row_id,
        text=state.text or "",
        synonyms=state.text_synonyms,
        expected=expected,
        returned_expected=[i for i in expected if i in ids],
        recall=trip_recall(expected, ids) if expected else None,
        recall_top10=trip_recall(expected, ids[:10]) if expected else None,
        violations=trip_violations(must_not, ids),
        returned_total=len(ids),
        misses=misses,
    )


def golden_rows(catalog: Catalog, today: date) -> list[Row]:
    """Run every golden turn whose expected state has text.

    Args:
        catalog: The catalog.
        today: Demo today.

    Returns:
        One row per turn; recall over `wanted_trip_ids`, violations over `must_not_include`.
    """
    rows = []
    for case in load_cases():
        for n, turn in enumerate(case.turns, 1):
            if not turn.expected_state.text:
                continue
            rows.append(
                _run(
                    f"{case.id}#{n}",
                    turn.expected_state,
                    turn.wanted_trip_ids,
                    turn.must_not_include,
                    {},
                    catalog,
                    today,
                )
            )
    return rows


def probe_rows(catalog: Catalog, today: date) -> tuple[list[Row], dict[str, list[int]]]:
    """Run the paraphrase probes.

    Expected trips with no bookable departure are dropped from recall, since
    rule 1 hides them whatever the text says.

    Args:
        catalog: The catalog.
        today: Demo today.

    Returns:
        The rows and, per probe id, the expected trips dropped as unbookable.
    """
    probes = _ProbeFile.model_validate_json(PROBES_PATH.read_text("utf-8")).probes
    bookable = {
        h.trip.id for h in search(SearchState(), catalog, today, limit=999).hits
    }
    rows, dropped = [], {}
    for p in probes:
        for ev in p.expected:
            _verify(ev, catalog)
        dropped[p.id] = [e.trip_id for e in p.expected if e.trip_id not in bookable]
        kept = [e for e in p.expected if e.trip_id in bookable]
        state = SearchState(text=p.text, text_synonyms=p.text_synonyms)
        rows.append(
            _run(
                p.id,
                state,
                [e.trip_id for e in kept],
                [],
                {e.trip_id: e for e in kept},
                catalog,
                today,
            )
        )
    return rows, dropped


def _mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) / len(present) if present else None


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def _lines(title: str, rows: list[Row]) -> list[str]:
    out = [f"\n== {title} ==", f"{'id':32} recall  top10  viol  returned  expected"]
    for r in rows:
        out.append(
            f"{r.id:32} {_fmt(r.recall):>6} {_fmt(r.recall_top10):>6} "
            f"{r.violations:>5} {r.returned_total:>9}  "
            f"{len(r.returned_expected)}/{len(r.expected)}"
        )
        out += [
            f"    miss #{m.trip_id} {m.title[:34]!r}: {m.cause} ({m.detail})"
            for m in r.misses
        ]
    out.append(
        f"mean recall {_fmt(_mean([r.recall for r in rows]))}, "
        f"top10 {_fmt(_mean([r.recall_top10 for r in rows]))}, "
        f"violations {sum(r.violations for r in rows)}"
    )
    return out


def _causes(rows: list[Row]) -> dict[str, int]:
    return dict(Counter(m.cause for r in rows for m in r.misses))


def main() -> int:
    """Build the report, print it and write `report.json`.

    Returns:
        0.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings()
    today = settings.demo_today
    catalog = load_catalog(REPO_ROOT / "data")
    golden = golden_rows(catalog, today)
    probes, dropped = probe_rows(catalog, today)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RESULTS_DIR / f"text-search-{stamp}"
    out_dir.mkdir(parents=True)
    causes = {
        "golden": _causes(golden),
        "probes": _causes(probes),
        "all": _causes(golden + probes),
    }
    report = {
        "generated_at": stamp,
        "demo_today": today.isoformat(),
        "min_description_share": MIN_DESCRIPTION_SHARE,
        "golden": {
            "mean_recall": _mean([r.recall for r in golden]),
            "violations": sum(r.violations for r in golden),
            "rows": [r.model_dump() for r in golden],
        },
        "probes": {
            "mean_recall": _mean([r.recall for r in probes]),
            "unbookable_expected_dropped": dropped,
            "rows": [r.model_dump() for r in probes],
        },
        "cause_counts": causes,
    }
    (out_dir / "report.json").write_text(json.dumps(report, indent=2), "utf-8")
    text = [
        *_lines("Golden text turns (recall over must_include / expected ids)", golden),
        *_lines("Paraphrase probes", probes),
        "\n== Miss causes ==",
        *(f"{k:8} {v}" for k, v in causes.items()),
        f"\nunbookable expected dropped: {dropped}",
        f"report: {out_dir / 'report.json'}",
    ]
    logger.info("\n".join(text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
