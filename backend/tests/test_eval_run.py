import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from agent import Agent, build_agent
from agent.turn import LLM_CALL_SPAN, DegradedReason
from catalog import load_catalog
from config import Settings
from evals.cases import Case, load_cases
from evals.run import (
    TurnOutcome,
    _read_back,
    parse_args,
    run_case,
    run_settings,
    select_cases,
    summarize,
)
from evals.scorers import TurnScores
from tests.fake_llm import ScriptedClient, reply, text, tool_use
from tests.test_search import REAL_DATA, TODAY


@pytest.fixture(scope="module")
def agent() -> Agent:
    return build_agent(load_catalog(REAL_DATA), Settings(_env_file=None))


TWO_TURNS = Case.model_validate(
    {
        "id": "japan-then-budget",
        "category": "accumulation",
        "notes": "test case",
        "page_state": {},
        "turns": [
            {
                "message": "Japan please",
                "expected_state": {"destinations": ["Japan"]},
                "expected_trip_ids": [],
                "expected_labels": [],
            },
            {
                "message": "under 2000",
                "expected_state": {"destinations": ["Japan"], "max_price": 2000},
                "expected_trip_ids": [],
                "expected_labels": [],
            },
        ],
    }
)


def test_a_case_carries_state_and_history_into_the_next_turn(agent: Agent) -> None:
    client = ScriptedClient(
        reply(tool_use("update_search_state", {"set": {"destinations": ["Japan"]}})),
        reply(text("Here are trips to Japan.")),
        reply(tool_use("update_search_state", {"set": {"max_price": 2000}})),
        reply(text("Japan under 2000.")),
    )

    outcomes = asyncio.run(run_case(TWO_TURNS, agent, client=client, today=TODAY))

    turn2_messages = client.requests[2]["messages"]
    assert turn2_messages[0] == {"role": "user", "content": "Japan please"}
    assert turn2_messages[1] == {
        "role": "assistant",
        "content": "Here are trips to Japan.",
    }
    assert '"destinations":["Japan"]' in turn2_messages[2]["content"]
    assert [o.scores.state_exact for o in outcomes] == [1, 1]
    assert [o.degraded_reason for o in outcomes] == [None, None]


def test_a_faq_turn_is_scored_from_the_returned_faq_ids(agent: Agent) -> None:
    case = Case.model_validate(
        {
            "id": "faq",
            "category": "faq",
            "notes": "test case",
            "page_state": {"text": "Peru"},
            "turns": [
                {
                    "message": "What currency do they use in Peru?",
                    "expected_state": {"text": "Peru"},
                    "expected_trip_ids": [20],
                    "expected_labels": [],
                    "expected_faq_ids": [48],
                }
            ],
        }
    )
    client = ScriptedClient(
        reply(tool_use("answer_faq", {"question": "currency", "destination": "Peru"})),
        reply(text("Peru uses the sol.")),
    )

    [outcome] = asyncio.run(run_case(case, agent, client=client, today=TODAY))

    assert outcome.scores.faq_match == 1
    assert outcome.scores.trip_order is None


def test_subset_selects_by_category_and_case_id() -> None:
    picked = select_cases(load_cases(), ["faq", "cooking-then-dates"])
    assert [c.id for c in picked] == [
        "cooking-then-dates",
        "faq-flights",
        "faq-currency-peru",
        "faq-no-coverage",
        "lead-fresh-weather-question",
    ]


def test_flags_override_model_effort_and_prompt_for_the_run() -> None:
    settings = run_settings(
        parse_args(["--model", "m-x", "--effort", "high", "--prompt-version", "v9"])
    )
    assert (settings.llm_model, settings.llm_effort, settings.prompt_version) == (
        "m-x",
        "high",
        "v9",
    )
    assert settings.trace_source == "eval"


def test_prompt_version_help_names_the_settings_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Settings.model_fields["prompt_version"], "default", "v7")
    with pytest.raises(SystemExit):
        parse_args(["--help"])
    assert "Prompt version (default: v7)" in capsys.readouterr().out


def test_an_unknown_subset_token_is_an_error() -> None:
    with pytest.raises(ValueError, match="nope"):
        select_cases(load_cases(), ["faq", "nope"])


def _outcome(leaks: int = 0, reason: DegradedReason | None = None) -> TurnOutcome:
    scores = TurnScores(
        state_exact=1,
        state_field_accuracy=1,
        trip_recall=1,
        trip_violations=0,
        alternatives_match=1,
        alternatives_exact=1,
        no_results_match=1,
        leaks=leaks,
        ungrounded=0,
    )
    return TurnOutcome(scores=scores, degraded_reason=reason, llm_calls=2)


@pytest.mark.parametrize(
    ("outcomes", "code", "verdict"),
    [
        ({"a": [_outcome()], "b": [_outcome()]}, 0, "Verdict: PASS"),
        ({"a": [_outcome()], "b": [_outcome(leaks=1)]}, 1, "Verdict: FAIL"),
        ({"a": [_outcome()], "b": [_outcome(reason="api_error")]}, 2, "INVALID"),
        ({"a": [_outcome()]}, 2, "did not run: b"),
    ],
)
def test_verdict_fails_on_leaks_and_is_invalid_on_api_errors_or_missing_cases(
    outcomes: dict, code: int, verdict: str
) -> None:
    text, exit_code = summarize("run", outcomes, ["a", "b"], [1.0, 9.0], 0.003)
    assert exit_code == code
    assert verdict in text
    assert "p50 1.0 s / p95 9.0 s" in text


def test_summary_flags_missed_targets_without_failing() -> None:
    low = _outcome().scores.model_copy(update={"state_exact": 0})
    outcomes = {"a": [TurnOutcome(low, None, 1), _outcome(), _outcome(), _outcome()]}
    summary, code = summarize("run", outcomes, ["a"], [1.0, 2.0, 3.0, 9.0], 0.002)
    assert code == 0
    assert "state_exact             0.75  target >= 0.80  MISSED" in summary
    assert "p50 2.0 s / p95 9.0 s" in summary
    assert "$0.00050" in summary


def test_summary_shows_n_a_when_no_turn_scores_trip_recall() -> None:
    judged = _outcome().scores.model_copy(update={"trip_recall": None})

    summary, code = summarize("run", {"a": [TurnOutcome(judged, None, 1)]}, ["a"])

    assert code == 0
    assert "trip_recall              n/a" in summary


def test_summary_shows_violations_order_and_faq_scores() -> None:
    bad = _outcome().scores.model_copy(update={"trip_violations": 2, "trip_order": 0.0})
    outcomes = {"a": [TurnOutcome(bad, None, 1), _outcome()]}

    summary, code = summarize("run", outcomes, ["a"])

    assert code == 0
    assert "trip_violations            2  target 0      MISSED" in summary
    assert "trip_order              0.00" in summary
    assert "faq_match                n/a" in summary


def test_summary_shows_tokens_per_turn_when_read_back() -> None:
    outcomes = {"a": [_outcome(), _outcome()]}

    summary, _ = summarize("run", outcomes, ["a"], [1.0, 2.0], 0.002, 5000)
    unread, _ = summarize("run", outcomes, ["a"], [1.0, 2.0], 0.002)

    assert "tokens per turn       2500" in summary
    assert "tokens per turn       n/a (not read back from Langfuse)" in unread


def test_read_back_sums_only_the_disjoint_usage_keys() -> None:
    start = datetime(2026, 12, 8, tzinfo=UTC)
    span = SimpleNamespace(
        name="chat-turn",
        type="SPAN",
        level="DEFAULT",
        start_time=start,
        end_time=start + timedelta(seconds=2),
        usage_details=None,
        total_cost=None,
    )
    generation = SimpleNamespace(
        name=LLM_CALL_SPAN,
        type="GENERATION",
        level="DEFAULT",
        start_time=start,
        end_time=start,
        usage_details={
            "input": 200,
            "output": 30,
            "cache_read_input_tokens": 3_500,
            "cache_creation_input_tokens": 100,
            "total": 3_830,
            "input_cache_read": 3_500,
            "input_usage": 200,
        },
        total_cost=0.01,
    )

    class FakeLangfuse:
        def iter_observation_pages(self, **_: object) -> list[SimpleNamespace]:
            return [SimpleNamespace(data=[span, generation])]

    result = _read_back(FakeLangfuse(), ["t"], 1, 1, start)  # type: ignore[arg-type]

    assert result is not None
    assert result[2] == 3_830


def test_read_back_counts_each_model_call_once() -> None:
    """Langfuse also records each call as `anthropic.messages.create`."""
    start = datetime(2026, 12, 8, tzinfo=UTC)

    def observation(name: str, type_: str, cost: float | None) -> SimpleNamespace:
        return SimpleNamespace(
            name=name,
            type=type_,
            level="DEFAULT",
            start_time=start,
            end_time=start + timedelta(seconds=2),
            usage_details={"input": 10, "output": 20} if cost else None,
            total_cost=cost,
        )

    class FakeLangfuse:
        def iter_observation_pages(self, **_: object) -> list[SimpleNamespace]:
            return [
                SimpleNamespace(
                    data=[
                        observation("chat-turn", "SPAN", None),
                        observation(LLM_CALL_SPAN, "GENERATION", 0.01),
                        observation("anthropic.messages.create", "GENERATION", 0.01),
                    ]
                )
            ]

    result = _read_back(FakeLangfuse(), ["t"], 1, 1, start)  # type: ignore[arg-type]

    assert result is not None
    assert result[1] == pytest.approx(0.01)
    assert result[2] == 30
