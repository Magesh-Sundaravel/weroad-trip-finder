import json

import pytest

from agent import build_agent
from catalog import load_catalog
from config import Settings
from tests.test_search import REAL_DATA


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(REAL_DATA)


def _patch_tool(catalog) -> dict:
    tools = build_agent(catalog, Settings(_env_file=None)).tools
    return next(t for t in tools if t["name"] == "update_search_state")


def _raw_trips() -> list[dict]:
    return json.loads((REAL_DATA / "trips.json").read_text())["travels"]


def test_prompt_and_tools_are_byte_identical_across_renders(catalog) -> None:
    settings = Settings(_env_file=None)

    a = build_agent(catalog, settings)
    b = build_agent(catalog, settings)

    assert a.system_prompt == b.system_prompt
    assert json.dumps(a.tools) == json.dumps(b.tools)


def test_tool_enums_are_the_sorted_catalog_values(catalog) -> None:
    raw = _raw_trips()
    props = _patch_tool(catalog)["input_schema"]["properties"]["set"]["properties"]

    assert props["destinations"]["items"]["enum"] == sorted(
        {t["destination"] for t in raw}
    )
    assert props["travel_types"]["items"]["enum"] == sorted(
        {tt for t in raw for tt in t["travelTypes"]}
    )
    assert props["continents"]["items"]["enum"] == sorted(
        {t.continent for t in catalog.trips}
    )
    assert "Bali" not in props["destinations"]["items"]["enum"]


def test_prompt_lists_destinations_with_their_alias_labels(catalog) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert "- Indonesia (Bali)" in prompt
    assert "- Portugal (Madeira)" in prompt
    assert "- Japan\n" in prompt
    assert "$" not in prompt


def test_update_search_state_is_non_strict_but_closed(catalog) -> None:
    tool = _patch_tool(catalog)
    schema = tool["input_schema"]

    assert tool["strict"] is False
    assert schema["additionalProperties"] is False
    assert schema["properties"]["set"]["additionalProperties"] is False


def test_get_trip_details_is_strict_with_trip_ids_from_the_catalog(catalog) -> None:
    tools = build_agent(catalog, Settings(_env_file=None)).tools
    tool = next(t for t in tools if t["name"] == "get_trip_details")
    schema = tool["input_schema"]

    assert tool["strict"] is True
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["trip_id"]
    assert schema["properties"]["trip_id"]["enum"] == sorted(
        t["id"] for t in _raw_trips()
    )


def test_prompt_says_when_to_get_trip_details(catalog) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert "# Trip details" in prompt
    assert "`get_trip_details`" in prompt
