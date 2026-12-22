import json
import re

import pytest

from agent import build_agent
from agent.context import TurnContext
from agent.tools import build_tools
from catalog import Catalog, load_catalog
from catalog.continents import NEARBY_BY_UNOFFERED_PLACE
from config import Settings
from search import SearchState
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

    # Places with no trips are valid destinations too (ADR-0020).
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
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert (
        "- Latin America → destinations Argentina, Colombia, Costa Rica, "
        "Dominican Republic, Ecuador, Guatemala, Mexico, Peru, Puerto Rico"
    ) in prompt


def test_default_prompt_version_is_v14() -> None:
    assert Settings(_env_file=None).prompt_version == "v14"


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


@pytest.mark.parametrize(
    "rule",
    [
        "is the only way to unset a field",
        "never takes null",
        "ONE Patch",
        'quote `no_results.max_seats` as "N seats"',
        "never broader or related concepts",
        "sets `max_days` only, not `min_days`",
        "never move the start to Demo today",
        "Places with no trips",
        "Brazil",
        "Never put such a place in `text`",
        "`closest` (only when no single change is enough)",
        "both must come from the same departure",
        "name only its first trip",
        "always search first",
        "ONE short, concrete question",
        "is not a trip request: call only `answer_faq`",
    ],
)
def test_prompt_keeps_the_rules_the_evals_led_to(catalog: Catalog, rule: str) -> None:
    prompt = build_agent(catalog, Settings(_env_file=None)).system_prompt

    assert rule in prompt


def test_every_patch_the_prompt_shows_is_valid_against_the_real_tool(
    catalog: Catalog,
) -> None:
    settings = Settings(_env_file=None)
    prompt = build_agent(catalog, settings).system_prompt
    patches = re.findall(r"→ `(\{.*?\})`", prompt)
    tool = build_tools(catalog)["update_search_state"]

    assert len(patches) >= 8
    for patch in patches:
        ctx = TurnContext(
            state=SearchState(destinations=["Japan", "Vietnam"]),
            catalog=catalog,
            today=settings.demo_today,
        )
        outcome = tool.run(ctx, json.loads(patch))
        assert not outcome.is_error, outcome.content
