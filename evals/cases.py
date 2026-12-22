"""The golden set: multi-turn eval cases loaded from `evals/cases.json`."""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from search import Constraint, SearchState
from search.results import Removable

CASES_PATH = Path(__file__).resolve().parent / "cases.json"

Category = Literal[
    "page-state",
    "interpretation",
    "accumulation",
    "bookability",
    "zero-results",
    "faq",
    "robustness",
]
Tag = Literal["smoke", "judgement"]
ToolName = Literal["update_search_state", "answer_faq", "get_trip_details"]


class ExpectedAlternative(BaseModel):
    """An Alternative search must return: what it drops, keeps and shows.

    Attributes:
        relaxed: The dropped constraint.
        kept: The other set relaxable constraints, in priority order.
        trip_ids: The trips it shows, in its own ranking order.
    """

    model_config = ConfigDict(extra="forbid")

    relaxed: Constraint
    kept: list[Constraint]
    trip_ids: list[int]


class ExpectedNoResults(BaseModel):
    """The "nothing found" result search must return (ADR-0004).

    Attributes:
        blocked_by: "travelers" when the group size alone causes zero results.
        max_seats: Largest seats left without `travelers`, when blocked by it.
        suggest_remove: Filters the user could remove, in suggestion order.
    """

    model_config = ConfigDict(extra="forbid")

    blocked_by: Literal["travelers"] | None = None
    max_seats: int | None = None
    suggest_remove: list[Removable] = []


class Turn(BaseModel):
    """One user message and what the assistant should end up with after it.

    Trips are checked one of two ways: `expected_trip_ids` (the exact trips,
    for deterministic states) or `must_include` (trips that clearly match, for
    text cases whose results depend on the model's synonyms).

    Attributes:
        message: The user's message.
        expected_state: The full SearchState after the turn; unset fields must
            stay unset.
        expected_trip_ids: Trip IDs search returns for `expected_state`; their
            order is checked only when `expected_state.sort` is set. Required
            in a sort case.
        must_include: Trips the results must contain; not allowed in a sort
            case.
        must_not_include: Trips the results must not contain.
        expected_labels: Alternative labels search returns, in order; None
            when a label would quote the model's own words (e.g. its `text`).
        expected_alternatives: Alternatives search returns, in order.
        expected_closest_ids: Closest trips search returns, in order (ADR-0023).
        expected_no_results: The "nothing found" result, or None.
        expects_question: Whether the reply must ask the user something (a vague
            request) or must not (a specific one); None leaves it unscored.
        expected_faq_ids: FAQs `answer_faq` must return during the turn.
        expect_no_faq: `answer_faq` must be called and return no coverage.
        expected_tools: The tools the model must call during the turn, as a
            set (order and repeats don't matter). None derives it: `answer_faq`
            for a turn with `expected_faq_ids` or `expect_no_faq`, else
            `update_search_state`. Set it where the prompt asks for more, e.g.
            a trip-details turn also needs a search first: the history has no
            trip ids.
        check_tools: False leaves `tool_match` unscored, for a turn where the
            prompt doesn't say which tool to call (e.g. off-topic).
        scored_fields: State fields the turn scores; None scores them all.
            Set only for `judgement` turns, where the rest is the model's call;
            such a turn may name no trips to include, and its Alternatives and
            "nothing found" result are not scored.
        rule_refs: Sources of the expected values: `rule:N` (product rule),
            `readme:<id>`, `D<N>` (data-profile Decision), `ADR-NNNN` or
            `glossary:<Term>`.
    """

    model_config = ConfigDict(extra="forbid")

    message: str
    expected_state: SearchState
    expected_trip_ids: list[int] | None = None
    must_include: list[int] = []
    must_not_include: list[int] = []
    expected_labels: list[str] | None
    expected_alternatives: list[ExpectedAlternative] = []
    expected_closest_ids: list[int] = []
    expected_no_results: ExpectedNoResults | None = None
    expects_question: bool | None = None
    expected_faq_ids: list[int] = []
    expect_no_faq: bool = False
    expected_tools: list[ToolName] | None = None
    check_tools: bool = True
    scored_fields: list[str] | None = None
    rule_refs: list[str] = []

    @model_validator(mode="after")
    def _one_trip_check(self) -> Self:
        if self.expected_trip_ids is not None and self.must_include:
            raise ValueError("give exactly one of expected_trip_ids or must_include")
        if (
            self.expected_trip_ids is None
            and not self.must_include
            and self.scored_fields is None
        ):
            raise ValueError(
                "give expected_trip_ids or must_include (only a judgement turn "
                "with scored_fields may give neither)"
            )
        if self.expected_state.sort is not None and self.expected_trip_ids is None:
            raise ValueError("a sort case checks order: give expected_trip_ids")
        if self.expected_faq_ids and self.expect_no_faq:
            raise ValueError("give expected_faq_ids or expect_no_faq, not both")
        if self.expected_tools is not None and not self.check_tools:
            raise ValueError("expected_tools and check_tools=False contradict")
        if (
            self.expected_tools is not None
            and (self.expected_faq_ids or self.expect_no_faq)
            and "answer_faq" not in self.expected_tools
        ):
            raise ValueError("a FAQ turn must expect answer_faq")
        unknown = set(self.scored_fields or []) - set(SearchState.model_fields)
        if unknown:
            raise ValueError(f"unknown scored_fields: {sorted(unknown)}")
        return self

    @property
    def wanted_tools(self) -> set[str] | None:
        """The tools the turn must call; None when `tool_match` is unscored."""
        if not self.check_tools:
            return None
        if self.expected_tools is not None:
            return set(self.expected_tools)
        if self.expected_faq_ids or self.expect_no_faq:
            return {"answer_faq"}
        return {"update_search_state"}

    @property
    def wanted_trip_ids(self) -> list[int]:
        """The trips recall is measured over."""
        if self.expected_trip_ids is None:
            return self.must_include
        return self.expected_trip_ids


class Case(BaseModel):
    """A multi-turn conversation starting from a Page state.

    Attributes:
        id: Unique case id.
        category: The behaviour the case targets.
        notes: Why the case exists.
        tags: `smoke` (phrasing the prompt spells out, so it can only pass
            if the plumbing works) and `judgement` (the model's call decides
            part of the state).
        page_state: The search page's state before the first turn (turn 0).
        turns: The user's messages with their expectations, in order.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    category: Category
    notes: str
    tags: list[Tag] = []
    page_state: SearchState
    turns: list[Turn]


class _CasesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cases: list[Case]


def load_cases(path: Path = CASES_PATH) -> list[Case]:
    """Load and validate the golden-set cases.

    Args:
        path: The cases file.

    Returns:
        The cases, in file order.
    """
    return _CasesFile.model_validate_json(path.read_text("utf-8")).cases
