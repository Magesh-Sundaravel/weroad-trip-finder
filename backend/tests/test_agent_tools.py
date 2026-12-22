"""Agent tools: the wire schema the model receives and argument validation."""

import json
from pathlib import Path
from typing import Any

import pytest

from agent.context import ToolOutcome, TurnContext
from agent.tools import Tool, build_tools, run_tool
from agent.tools.answer_faq import NO_COVERAGE
from catalog import Catalog, load_catalog
from config import Settings
from search import SearchState, search
from tests.test_search import REAL_DATA, TODAY

SNAPSHOTS = Path(__file__).parent / "snapshots"
TOOL_NAMES = ["update_search_state", "get_trip_details", "answer_faq"]


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(REAL_DATA)


@pytest.fixture(scope="module")
def tools(catalog: Catalog) -> dict[str, Tool]:
    return build_tools(catalog)


@pytest.fixture(scope="module")
def tools_v4(catalog: Catalog) -> dict[str, Tool]:
    return build_tools(catalog, prompt_version="v4")


def _run(
    tools: dict[str, Tool],
    catalog: Catalog,
    name: str,
    args: dict[str, Any],
    state: SearchState | None = None,
) -> tuple[ToolOutcome, TurnContext]:
    ctx = TurnContext(state=state or SearchState(), catalog=catalog, today=TODAY)
    return run_tool(tools, ctx, name, args), ctx


@pytest.mark.parametrize(
    ("name", "version", "snapshot"),
    [(n, "v3", n) for n in TOOL_NAMES]
    + [
        ("update_search_state", "v4", "update_search_state_v4"),
        ("update_search_state", "v10", "update_search_state_v10"),
    ],
)
def test_tool_definition_matches_its_snapshot(
    catalog: Catalog, name: str, version: str, snapshot: str
) -> None:
    param = build_tools(catalog, prompt_version=version)[name].param
    path = SNAPSHOTS / f"{snapshot}.json"
    actual = json.dumps(param, indent=2, ensure_ascii=False) + "\n"
    if Settings().update_snapshots:
        path.write_text(actual)

    assert path.read_text() == actual


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_wire_schema_has_no_refs_titles_defaults_or_root_description(
    tools: dict[str, Tool], name: str
) -> None:
    param = tools[name].param
    schema = param["input_schema"]
    text = json.dumps(schema)

    for banned in ('"$defs"', '"$ref"', '"title"', '"default"', '"anyOf"'):
        assert banned not in text
    assert "description" not in schema
    assert param["description"]


@pytest.mark.parametrize(
    ("args", "check"),
    [
        ({"set": {"max_price": 1500}}, lambda s: s.max_price == 1500),
        ({"set": {"destinations": ["Japan"]}}, lambda s: s.destinations == ["Japan"]),
        ({"add": {"destinations": ["Vietnam"]}}, lambda s: "Vietnam" in s.destinations),
        ({"remove": {"destinations": ["Japan"]}}, lambda s: s.destinations == []),
        ({"clear": ["max_price"]}, lambda s: s.max_price is None),
        ({"set": {"max_physical": "LOW"}}, lambda s: s.max_physical == "LOW"),
        ({"set": {"moods": {"relax": "strong"}}}, lambda s: s.moods == {"relax": 60}),
    ],
)
def test_update_search_state_valid_args(
    tools: dict[str, Tool], catalog: Catalog, args: dict, check: Any
) -> None:
    start = SearchState(destinations=["Japan"], max_price=2000)

    outcome, ctx = _run(tools, catalog, "update_search_state", args, start)

    assert outcome.is_error is False
    assert check(ctx.state)


@pytest.mark.parametrize(
    ("args", "field", "reason"),
    [
        ({"set": {"colour": "blue"}}, "set", "Unknown field in set: colour"),
        ({"set": {"date_mode": None}}, "date_mode", "'fit' or 'start'"),
        ({"set": {"moods": "relax"}}, "moods", "map a mood to a level"),
        ({"set": {"max_price": "cheap"}}, "max_price", "integer"),
        ({"set": {"destinations": ["Atlantis"]}}, "destination", "Atlantis"),
        ({"set": {"moods": {"relax": "extreme"}}}, "mood level", "extreme"),
        ({"set": {"date_mode": "around"}}, "date_mode", "Input should be"),
        ({"add": {"max_price": [1]}}, "add", "Unknown field in add: max_price"),
        ({"remove": {"destinations": "Japan"}}, "remove.destinations", "list"),
        ({"clear": ["colour"]}, "clear", "colour"),
        ({"undo": []}, "undo", "Unknown field: undo"),
    ],
)
def test_update_search_state_invalid_args_name_field_and_reason(
    tools: dict[str, Tool], catalog: Catalog, args: dict, field: str, reason: str
) -> None:
    outcome, ctx = _run(tools, catalog, "update_search_state", args)

    assert outcome.is_error is True
    assert outcome.content.startswith("Patch rejected; the state is unchanged. ")
    assert field in outcome.content
    assert reason in outcome.content
    assert ctx.state == SearchState()
    assert "Traceback" not in outcome.content
    assert "instance of" not in outcome.content
    assert "None" not in outcome.content


@pytest.mark.parametrize(
    ("args", "field"),
    [
        ({"set": {"max_price": None}}, "max_price"),
        ({"set": {"destinations": []}}, "destinations"),
        ({"set": {"date_from": None}}, "date_from"),
        ({"set": {"moods": {}}}, "moods"),
    ],
)
def test_v4_set_null_or_empty_is_rejected_and_points_to_clear(
    tools_v4: dict[str, Tool], catalog: Catalog, args: dict, field: str
) -> None:
    start = SearchState(destinations=["Japan"], max_price=2000)

    outcome, ctx = _run(tools_v4, catalog, "update_search_state", args, start)

    assert outcome.is_error is True
    assert f"set.{field} is" in outcome.content
    assert f'use clear: {{"clear": ["{field}"]}}' in outcome.content
    assert ctx.state == start


def test_v4_set_schema_does_not_offer_null(tools_v4: dict[str, Tool]) -> None:
    set_schema = tools_v4["update_search_state"].param["input_schema"]["properties"][
        "set"
    ]

    assert '"null"' not in json.dumps(set_schema["properties"])
    assert "use clear" in set_schema["description"]


def test_v3_set_schema_offers_null_and_describes_it_as_unset(
    tools: dict[str, Tool],
) -> None:
    set_schema = tools["update_search_state"].param["input_schema"]["properties"]["set"]

    assert set_schema["properties"]["max_price"]["type"] == ["integer", "null"]
    assert "null or [] unsets" in set_schema["description"]


@pytest.mark.parametrize(
    ("args", "check"),
    [
        ({"set": {"max_price": None}}, lambda s: s.max_price is None),
        ({"set": {"date_from": None}}, lambda s: s.date_from is None),
        ({"set": {"destinations": []}}, lambda s: s.destinations == []),
    ],
)
def test_v3_set_null_or_empty_unsets_the_field(
    tools: dict[str, Tool], catalog: Catalog, args: dict, check: Any
) -> None:
    start = SearchState(destinations=["Japan"], max_price=2000, date_from="2026-12-20")

    outcome, ctx = _run(tools, catalog, "update_search_state", args, start)

    assert outcome.is_error is False
    assert check(ctx.state)


def test_v3_add_after_set_null_names_the_non_list(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    start = SearchState(destinations=["Japan"])
    args = {"set": {"destinations": None}, "add": {"destinations": ["Vietnam"]}}

    outcome, ctx = _run(tools, catalog, "update_search_state", args, start)

    assert outcome.is_error is True
    assert "set.destinations made it None, not a list" in outcome.content
    assert ctx.state == start


@pytest.mark.parametrize(
    ("start", "args", "expected"),
    [
        (
            SearchState(min_days=5),
            {"set": {"max_days": 3}},
            "min_days must not exceed max_days (5 > 3). Lower min_days or raise "
            "max_days, or clear one of them.",
        ),
        (
            SearchState(date_to="2026-12-01"),
            {"set": {"date_from": "2026-12-10"}},
            "date_from must not be after date_to (2026-12-10 > 2026-12-01). Move "
            "date_from earlier or date_to later, or clear one of them.",
        ),
        (
            SearchState(max_price=500),
            {"set": {"min_price": 900}},
            "min_price must not exceed max_price (900 > 500). Lower min_price or "
            "raise max_price, or clear one of them.",
        ),
    ],
    ids=["days", "dates", "prices"],
)
def test_contradictory_merged_state_error_gives_reason_and_fix(
    tools: dict[str, Tool],
    catalog: Catalog,
    start: SearchState,
    args: dict,
    expected: str,
) -> None:
    outcome, ctx = _run(tools, catalog, "update_search_state", args, start)

    assert outcome.is_error is True
    assert outcome.content == f"Patch rejected; the state is unchanged. {expected}"
    assert ctx.state == start


def test_clear_unsets_a_field_and_resets_date_mode_with_both_dates(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    start = SearchState(
        max_price=900,
        date_from="2026-12-01",
        date_to="2026-12-31",
        date_mode="start",
    )

    outcome, ctx = _run(
        tools,
        catalog,
        "update_search_state",
        {"clear": ["max_price", "date_from", "date_to"]},
        start,
    )

    assert outcome.is_error is False
    assert ctx.state == SearchState()


def test_price_from_is_the_lowest_over_all_matching_departures_not_the_3_shown(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    outcome, ctx = _run(tools, catalog, "update_search_state", {})
    hits = {h.trip.id: h for h in search(ctx.state, catalog, TODAY).hits}
    trips = json.loads(outcome.content)["results"]["trips"]

    for trip in trips:
        prices = [d.price_eur for d in hits[trip["id"]].departures]
        assert trip["price_from"] == min(prices)
        assert trip["price_from_dates"] in {
            f"{d.start_date} to {d.end_date}"
            for d in hits[trip["id"]].departures
            if d.price_eur == trip["price_from"]
        }
        assert len(trip["departures"]) == min(3, len(prices))
    # Trip 17: its cheapest departure is the 5th, beyond the 3 shown.
    trip_17 = next(t for t in trips if t["id"] == 17)
    assert trip_17["price_from"] < min(d["price_eur"] for d in trip_17["departures"])


def test_get_trip_details_never_returns_a_non_bookable_departure(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    for trip in catalog.trips:
        outcome, _ = _run(tools, catalog, "get_trip_details", {"trip_id": trip.id})

        for dep in json.loads(outcome.content)["departures"]:
            assert dep["sales_status"] not in {
                "SOLD_OUT",
                "NOT_AVAILABLE",
                "WAITING_LIST",
            }
            assert dep["seats_left"] > 0
            assert dep["start_date"] >= TODAY.isoformat()


def test_answer_faq_returns_the_no_coverage_text_when_nothing_matches(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    outcome, _ = _run(
        tools, catalog, "answer_faq", {"question": "Do you sell xylophones?"}
    )

    assert outcome.is_error is False
    assert outcome.content == NO_COVERAGE
    assert "don't answer from general knowledge" in outcome.content


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_tool_description_says_when_to_use_and_when_not_to(
    tools: dict[str, Tool], name: str
) -> None:
    description = tools[name].param["description"]

    assert "Use when:" in description
    assert "Don't use when:" in description


def test_update_search_state_description_says_one_patch_and_empty_patch(
    tools: dict[str, Tool],
) -> None:
    description = tools["update_search_state"].param["description"]

    assert "ALL the changes" in description
    assert "ONE Patch" in description
    assert "search runs automatically" in description
    assert "empty Patch {}" in description


def test_update_search_state_error_lists_options_unquoted(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    outcome, _ = _run(
        tools,
        catalog,
        "update_search_state",
        {"set": {"moods": {"relax": "extreme"}}},
    )

    assert "Unknown mood level: extreme. Valid: some, strong" in outcome.content


def test_get_trip_details_valid_and_invalid_args(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    ok, _ = _run(tools, catalog, "get_trip_details", {"trip_id": 2})
    unknown, _ = _run(tools, catalog, "get_trip_details", {"trip_id": 9999})
    wrong_type, _ = _run(tools, catalog, "get_trip_details", {"trip_id": "two"})
    missing, _ = _run(tools, catalog, "get_trip_details", {})

    assert ok.is_error is False
    assert unknown.is_error is True
    assert unknown.content == "Unknown trip_id: 9999. Use an id from a search result."
    assert wrong_type.is_error is True
    assert "Use an id from a search result" in wrong_type.content
    assert "Invalid arguments. trip_id" in missing.content


def test_answer_faq_valid_and_invalid_args(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    ok, _ = _run(tools, catalog, "answer_faq", {"question": "visa?"})
    lower, _ = _run(
        tools, catalog, "answer_faq", {"question": "visa?", "destination": "japan"}
    )
    unknown, _ = _run(
        tools, catalog, "answer_faq", {"question": "x", "destination": "Atlantis"}
    )
    missing, _ = _run(tools, catalog, "answer_faq", {})

    assert ok.is_error is False
    assert lower.is_error is False
    assert unknown.is_error is True
    assert "Unknown destination: Atlantis. Valid: Albania," in unknown.content
    assert "'" not in unknown.content
    assert missing.is_error is True
    assert "question" in missing.content


def test_unknown_tool_is_an_error_outcome(
    tools: dict[str, Tool], catalog: Catalog
) -> None:
    outcome, _ = _run(tools, catalog, "book_trip", {})

    assert outcome.is_error is True
    assert "update_search_state" in outcome.content


def test_v10_accepts_a_place_with_no_trips_as_a_destination_and_v9_does_not(
    catalog: Catalog,
) -> None:
    args = {"set": {"destinations": ["Brazil"]}}
    start = SearchState()

    ok, ctx = _run(
        build_tools(catalog, "v10"), catalog, "update_search_state", args, start
    )
    assert not ok.is_error
    assert ctx.state.destinations == ["Brazil"]

    bad, ctx = _run(
        build_tools(catalog, "v9"), catalog, "update_search_state", args, start
    )
    assert bad.is_error
    assert ctx.state == start
