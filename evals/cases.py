"""The golden set: multi-turn eval cases loaded from `evals/cases.json`."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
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

    Attributes:
        message: The user's message.
        expected_state: The full SearchState after the turn; unset fields must
            stay unset.
        expected_trip_ids: Trip IDs search returns for `expected_state`, in order.
        expected_labels: Alternative labels search returns, in order.
    """

    model_config = ConfigDict(extra="forbid")

    message: str
    expected_state: SearchState
    expected_trip_ids: list[int]
    expected_labels: list[str]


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
