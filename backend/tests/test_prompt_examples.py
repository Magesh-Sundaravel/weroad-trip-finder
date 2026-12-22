import json
import re

import pytest

from agent.context import TurnContext
from agent.prompt import PROMPTS_DIR, render_system_prompt
from agent.tools import build_tools
from catalog import Catalog, load_catalog
from config import Settings
from search import SearchState
from tests.test_search import REAL_DATA

VERSIONS = ("v5", "v6")
# "State: `{...}`" then the tool call "→ `name({...})`" of one example.
CALL = re.compile(
    r"State: `(?P<state>\{.*?\})`\n.*?\n→ `(?P<name>\w+)\((?P<args>\{.*\})\)`"
)


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(REAL_DATA)


def _examples_text(version: str) -> str:
    text = (PROMPTS_DIR / f"system_{version}.md").read_text("utf-8")
    return text.split("## Examples", 1)[1]


def _examples(version: str) -> list[tuple[str, str, dict, dict]]:
    return [
        (version, m["name"], json.loads(m["state"]), json.loads(m["args"]))
        for m in CALL.finditer(_examples_text(version))
    ]


ALL_EXAMPLES = [e for v in VERSIONS for e in _examples(v)]


@pytest.mark.parametrize("version", VERSIONS)
def test_prompt_has_six_example_groups_and_seven_calls(version: str) -> None:
    assert len(re.findall(r"^\*\*\d", _examples_text(version), re.M)) == 7
    assert len(_examples(version)) == 7


@pytest.mark.parametrize("version", VERSIONS)
def test_examples_state_the_same_demo_today_as_the_default(version: str) -> None:
    today = Settings(_env_file=None).demo_today.isoformat()

    assert f"Demo today in these examples is {today}" in _examples_text(version)


@pytest.mark.parametrize(("version", "name", "state", "args"), ALL_EXAMPLES)
def test_every_example_tool_call_is_valid_against_the_real_tool(
    catalog: Catalog, version: str, name: str, state: dict, args: dict
) -> None:
    settings = Settings(_env_file=None)
    tools = build_tools(catalog, version)
    ctx = TurnContext(
        state=SearchState.model_validate(state),
        catalog=catalog,
        today=settings.demo_today,
    )

    outcome = tools[name].run(ctx, args)

    assert not outcome.is_error, outcome.content


@pytest.mark.parametrize("version", VERSIONS)
def test_zero_result_example_really_has_the_destination_alternative(
    catalog: Catalog, version: str
) -> None:
    settings = Settings(_env_file=None)
    tools = build_tools(catalog, version)
    ctx = TurnContext(state=SearchState(), catalog=catalog, today=settings.demo_today)
    args = next(
        a
        for _, _, _, a in _examples(version)
        if a.get("set", {}).get("max_price") == 300
    )

    outcome = tools["update_search_state"].run(ctx, args)
    results = json.loads(outcome.content)["results"]

    assert results["total_trips"] == 0
    assert [a["label"] for a in results["alternatives"]] == [
        "Keep Spain, change budget",
        "Keep under €300, change destination",
    ]


@pytest.mark.parametrize("version", VERSIONS)
def test_prompt_renders_with_every_placeholder_filled(
    catalog: Catalog, version: str
) -> None:
    prompt = render_system_prompt(catalog, version)

    assert "$" not in prompt
    assert "- Indonesia (Bali)" in prompt
