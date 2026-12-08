"""Tool registry: the wire schema the model receives and argument validation."""

import json
from pathlib import Path
from typing import Any

import pytest

from agent.context import ToolOutcome, TurnContext
from agent.tools import ToolRegistry, build_registry
from catalog import Catalog, load_catalog
from config import Settings
from search import SearchState
from tests.test_search import REAL_DATA, TODAY

SNAPSHOTS = Path(__file__).parent / "snapshots"
TOOL_NAMES = ["update_search_state", "get_trip_details", "answer_faq"]


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(REAL_DATA)


@pytest.fixture(scope="module")
def registry(catalog: Catalog) -> ToolRegistry:
    return build_registry(catalog)


def _run(
    registry: ToolRegistry,
    catalog: Catalog,
    name: str,
    args: dict[str, Any],
    state: SearchState | None = None,
) -> tuple[ToolOutcome, TurnContext]:
    ctx = TurnContext(state=state or SearchState(), catalog=catalog, today=TODAY)
    return registry.run(ctx, name, args), ctx


def test_registry_lists_the_tools_in_order(registry: ToolRegistry) -> None:
    assert [p["name"] for p in registry.params] == TOOL_NAMES


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_tool_definition_matches_its_snapshot(
    registry: ToolRegistry, name: str
) -> None:
    param = next(p for p in registry.params if p["name"] == name)
    path = SNAPSHOTS / f"{name}.json"
    actual = json.dumps(param, indent=2, ensure_ascii=False) + "\n"
    if Settings().update_snapshots:
        path.write_text(actual)

    assert path.read_text() == actual


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_wire_schema_has_no_refs_titles_defaults_or_root_description(
    registry: ToolRegistry, name: str
) -> None:
    param = next(p for p in registry.params if p["name"] == name)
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
        ({"set": {"max_price": None}}, lambda s: s.max_price is None),
    ],
)
def test_update_search_state_valid_args(
    registry: ToolRegistry, catalog: Catalog, args: dict, check: Any
) -> None:
    start = SearchState(destinations=["Japan"], max_price=2000)

    outcome, ctx = _run(registry, catalog, "update_search_state", args, start)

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
    registry: ToolRegistry, catalog: Catalog, args: dict, field: str, reason: str
) -> None:
    outcome, ctx = _run(registry, catalog, "update_search_state", args)

    assert outcome.is_error is True
    assert outcome.content.startswith("Patch rejected; the state is unchanged. ")
    assert field in outcome.content
    assert reason in outcome.content
    assert ctx.state == SearchState()
    assert "Traceback" not in outcome.content
    assert "instance of" not in outcome.content
    assert "None" not in outcome.content


def test_update_search_state_error_lists_options_unquoted(
    registry: ToolRegistry, catalog: Catalog
) -> None:
    outcome, _ = _run(
        registry,
        catalog,
        "update_search_state",
        {"set": {"moods": {"relax": "extreme"}}},
    )

    assert "Unknown mood level: extreme. Valid: some, strong" in outcome.content


def test_get_trip_details_valid_and_invalid_args(
    registry: ToolRegistry, catalog: Catalog
) -> None:
    ok, _ = _run(registry, catalog, "get_trip_details", {"trip_id": 2})
    unknown, _ = _run(registry, catalog, "get_trip_details", {"trip_id": 9999})
    wrong_type, _ = _run(registry, catalog, "get_trip_details", {"trip_id": "two"})
    missing, _ = _run(registry, catalog, "get_trip_details", {})

    assert ok.is_error is False
    assert unknown.is_error is True
    assert unknown.content == "Unknown trip_id: 9999. Use an id from a search result."
    assert wrong_type.is_error is True
    assert "Use an id from a search result" in wrong_type.content
    assert "Invalid arguments. trip_id" in missing.content


def test_answer_faq_valid_and_invalid_args(
    registry: ToolRegistry, catalog: Catalog
) -> None:
    ok, _ = _run(registry, catalog, "answer_faq", {"question": "visa?"})
    lower, _ = _run(
        registry, catalog, "answer_faq", {"question": "visa?", "destination": "japan"}
    )
    unknown, _ = _run(
        registry, catalog, "answer_faq", {"question": "x", "destination": "Atlantis"}
    )
    missing, _ = _run(registry, catalog, "answer_faq", {})

    assert ok.is_error is False
    assert lower.is_error is False
    assert unknown.is_error is True
    assert "Unknown destination: Atlantis. Valid: Albania," in unknown.content
    assert "'" not in unknown.content
    assert missing.is_error is True
    assert "question" in missing.content


def test_unknown_tool_is_an_error_outcome(
    registry: ToolRegistry, catalog: Catalog
) -> None:
    outcome, _ = _run(registry, catalog, "book_trip", {})

    assert outcome.is_error is True
    assert "update_search_state" in outcome.content
