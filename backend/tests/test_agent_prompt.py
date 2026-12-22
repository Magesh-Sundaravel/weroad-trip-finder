import json

import pytest

from agent import build_agent
from agent.prompt import render_system_prompt
from catalog import Catalog, load_catalog
from catalog.continents import NEARBY_BY_UNOFFERED_PLACE
from config import Settings
from tests.test_search import REAL_DATA


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(REAL_DATA)


def _patch_tool(catalog: Catalog) -> dict:
    tools = build_agent(catalog, Settings(_env_file=None)).tools
    return next(t for t in tools if t["name"] == "update_search_state")


def _raw_trips() -> list[dict]:
    return json.loads((REAL_DATA / "trips.json").read_text())["travels"]


def test_prompt_and_tools_are_byte_identical_across_renders(catalog: Catalog) -> None:
    settings = Settings(_env_file=None)

    a = build_agent(catalog, settings)
    b = build_agent(catalog, settings)

    assert a.system_prompt == b.system_prompt
    assert json.dumps(a.tools) == json.dumps(b.tools)


def test_tool_enums_are_the_sorted_catalog_values(catalog: Catalog) -> None:
    raw = _raw_trips()
    props = _patch_tool(catalog)["input_schema"]["properties"]["set"]["properties"]

    # From prompt v10, places with no trips are valid destinations too.
    assert props["destinations"]["items"]["enum"] == sorted(
        {t["destination"] for t in raw} | set(NEARBY_BY_UNOFFERED_PLACE)
    )
    assert props["travel_types"]["items"]["enum"] == sorted(
        {tt for t in raw for tt in t["travelTypes"]}
    )
    assert props["continents"]["items"]["enum"] == sorted(
        {t.continent for t in catalog.trips}
    )
    assert "Bali" not in props["destinations"]["items"]["enum"]


def test_prompt_lists_destinations_with_their_alias_labels(catalog: Catalog) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert "- Indonesia (Bali)" in prompt
    assert "- Portugal (Madeira)" in prompt
    assert "- Japan\n" in prompt
    assert "$" not in prompt


def test_prompt_maps_latin_america_to_its_destinations(catalog: Catalog) -> None:
    prompt = render_system_prompt(catalog, "v2")

    assert (
        "- Latin America → destinations Argentina, Colombia, Costa Rica, "
        "Dominican Republic, Ecuador, Guatemala, Mexico, Peru, Puerto Rico"
    ) in prompt


def test_default_prompt_version_is_v14() -> None:
    assert Settings(_env_file=None).prompt_version == "v14"


def test_v4_prompt_makes_clear_the_only_unset_and_v3_does_not_say_so(
    catalog: Catalog,
) -> None:
    v4 = render_system_prompt(catalog, "v4")

    assert "is the only way to unset a field" in v4
    assert "never takes null" in v4
    assert "ONE Patch" in v4
    assert "only way to unset" not in render_system_prompt(catalog, "v3")


def test_recorded_v1_prompt_still_renders_without_regions(catalog: Catalog) -> None:
    prompt = render_system_prompt(catalog, "v1")

    assert "- Indonesia (Bali)" in prompt
    assert "$" not in prompt
    assert "Latin America" not in prompt


def test_prompt_lists_destinations_before_mood_levels(catalog: Catalog) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert prompt.index("- Indonesia (Bali)") < prompt.index("# Moods and Mood levels")


def test_patch_schema_has_add_remove_clear_and_mood_levels(catalog: Catalog) -> None:
    props = _patch_tool(catalog)["input_schema"]["properties"]
    list_fields = ["continents", "destinations", "text_synonyms", "travel_types"]

    for op in ("add", "remove"):
        assert sorted(props[op]["properties"]) == list_fields
        assert props[op]["additionalProperties"] is False
    clear = props["clear"]["items"]["enum"]
    assert clear == sorted(clear)
    assert {"max_price", "moods", "destinations"} <= set(clear)
    moods = props["set"]["properties"]["moods"]
    assert moods["additionalProperties"] is False
    assert list(moods["properties"]) == sorted(
        {m for t in _raw_trips() for m in t["moods"]}
    )
    assert all(p["enum"] == ["some", "strong"] for p in moods["properties"].values())


def test_prompt_documents_patch_operations_and_mood_levels(catalog: Catalog) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert '{"add": {"destinations": ["Vietnam"]}}' in prompt
    assert '{"remove": {"destinations": ["Japan"]}}' in prompt
    assert '{"clear": ["max_price"]}' in prompt
    assert '{"set": {"destinations": ["Indonesia"]}}' in prompt
    assert '{"set": {"destinations": ["Japan", "Vietnam"]}}' not in prompt
    assert "`some` (40)" in prompt
    assert "`strong` (60)" in prompt
    assert '"moods": {"relax": "strong"}' in prompt
    assert "Moods: culture, history, nature, party, relax" in prompt
    assert "empty Patch `{}`" in prompt


def test_update_search_state_is_non_strict_but_closed(catalog: Catalog) -> None:
    tool = _patch_tool(catalog)
    schema = tool["input_schema"]

    assert tool["strict"] is False
    assert schema["additionalProperties"] is False
    assert schema["properties"]["set"]["additionalProperties"] is False


def test_get_trip_details_is_strict_with_trip_ids_from_the_catalog(
    catalog: Catalog,
) -> None:
    tools = build_agent(catalog, Settings(_env_file=None)).tools
    tool = next(t for t in tools if t["name"] == "get_trip_details")
    schema = tool["input_schema"]

    assert tool["strict"] is True
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["trip_id"]
    assert schema["properties"]["trip_id"]["enum"] == sorted(
        t["id"] for t in _raw_trips()
    )


def test_prompt_says_when_to_get_trip_details(catalog: Catalog) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert "# Trip details" in prompt
    assert "`get_trip_details`" in prompt


def test_v7_prompt_is_v4_plus_seats_close_synonyms_and_length_rules(
    catalog: Catalog,
) -> None:
    v7 = render_system_prompt(catalog, "v7")

    assert 'quote `no_results.max_seats` as "N seats"' in v7
    assert "never broader or related concepts" in v7
    assert "sets `max_days` only, not `min_days`" in v7
    assert "is the only way to unset a field" in v7
    assert "$" not in v7


def test_v8_prompt_limits_empty_results_to_dates_then_destination(
    catalog: Catalog,
) -> None:
    v8 = render_system_prompt(catalog, "v8")

    assert "drop the dates, then drop the destination" in v8
    assert "still no trips even without the dates" in v8
    assert "$" not in v8


def test_v9_prompt_keeps_a_month_named_alone_whole(catalog: Catalog) -> None:
    v8 = render_system_prompt(catalog, "v8")
    v9 = render_system_prompt(catalog, "v9")

    assert "never move the start to Demo today" in v9
    assert "never move the start to Demo today" not in v8
    assert "$" not in v9


def test_v10_prompt_lists_places_with_no_trips_and_forbids_text_for_them(
    catalog: Catalog,
) -> None:
    v9 = render_system_prompt(catalog, "v9")
    v10 = render_system_prompt(catalog, "v10")

    assert "Places with no trips" in v10
    assert "Brazil" in v10 and "Brazil" not in v9
    assert "Never put such a place in `text`" in v10
    assert "$" not in v10


def test_v11_prompt_explains_alternatives_and_closest_trips(catalog: Catalog) -> None:
    v11 = render_system_prompt(catalog, "v11")

    assert "`closest` (only when no single change is enough)" in v11
    assert "drop the dates, then drop the destination" not in v11
    assert "$" not in v11


def test_v12_prompt_ties_each_price_to_its_own_departure(catalog: Catalog) -> None:
    v12 = render_system_prompt(catalog, "v12")

    assert "both must come from the same departure" in v12
    assert "name only its first trip" in v12
    assert "$" not in v12


def test_v13_prompt_searches_first_then_asks_one_question(catalog: Catalog) -> None:
    v13 = render_system_prompt(catalog, "v13")

    assert "Always search first" in v13
    assert "ONE short, concrete question" in v13
    assert "$" not in v13


def test_v14_prompt_sends_questions_to_the_faqs_not_to_search(
    catalog: Catalog,
) -> None:
    v14 = render_system_prompt(catalog, "v14")

    assert "is not a trip request: call only `answer_faq`" in v14
    assert "$" not in v14
