"""The golden set: multi-turn eval cases loaded from `evals/cases.json`."""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator
from search import SearchState

CASES_PATH = Path(__file__).resolve().parent / "cases.json"

Category = Literal[
    "parsing",
    "refinement",
    "page-state",
    "zero-results",
    "traps",
    "text-vs-travel-types",
    "faq",
]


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
        expected_labels: Alternative labels search returns, in order.
        expected_faq_ids: FAQs `answer_faq` must return during the turn.
    """

    model_config = ConfigDict(extra="forbid")

    message: str
    expected_state: SearchState
    expected_trip_ids: list[int] | None = None
    must_include: list[int] = []
    must_not_include: list[int] = []
    expected_labels: list[str]
    expected_faq_ids: list[int] = []

    @model_validator(mode="after")
    def _one_trip_check(self) -> Self:
        if (self.expected_trip_ids is None) == (not self.must_include):
            raise ValueError("give exactly one of expected_trip_ids or must_include")
        if self.expected_state.sort is not None and self.expected_trip_ids is None:
            raise ValueError("a sort case checks order: give expected_trip_ids")
        return self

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
        page_state: The search page's state before the first turn (turn 0).
        turns: The user's messages with their expectations, in order.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    category: Category
    notes: str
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
