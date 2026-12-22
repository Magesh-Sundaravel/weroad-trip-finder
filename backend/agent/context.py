from dataclasses import dataclass
from datetime import date

from catalog import Catalog
from search import SearchState, TextMatcher, match_in_memory


@dataclass
class TurnContext:
    """What tools read and change during one turn.

    Attributes:
        state: The current validated state; tools replace it only with a
            state that passed validation.
        catalog: The catalog to search and validate against.
        today: Demo today.
        text_matcher: Finds the trips matching the state's text (ADR-0025).
    """

    state: SearchState
    catalog: Catalog
    today: date
    text_matcher: TextMatcher = match_in_memory


@dataclass(frozen=True)
class ToolOutcome:
    """The result of one tool call, sent back to the model.

    Attributes:
        content: Text of the tool result.
        is_error: True when the call was rejected; the model may retry.
        faq_ids: IDs of the FAQs returned (answer_faq only); not sent to
            the model, recorded on the turn's tool-call trace for evals.
    """

    content: str
    is_error: bool = False
    faq_ids: tuple[int, ...] = ()
