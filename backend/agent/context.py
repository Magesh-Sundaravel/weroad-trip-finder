from dataclasses import dataclass
from datetime import date

from catalog import Catalog
from search import SearchState


@dataclass
class TurnContext:
    """What tools read and change during one turn.

    Attributes:
        state: The current validated state; tools replace it only with a
            state that passed validation.
        catalog: The catalog to search and validate against.
        today: Demo today.
    """

    state: SearchState
    catalog: Catalog
    today: date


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
