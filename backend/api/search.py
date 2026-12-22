from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from api.deps import check_state, get_catalog, get_text_matcher, get_today
from catalog import Catalog
from search import SearchState, TextMatcher, search
from search.response import SearchResponse, build_response


class SearchRequest(BaseModel):
    """Body of `POST /search`.

    Attributes:
        state: The Page state, or the stored state with the Page fields applied.
    """

    model_config = ConfigDict(extra="forbid")

    state: SearchState


router = APIRouter()


@router.post("/search", response_model_by_alias=False)
def post_search(
    body: SearchRequest,
    catalog: Annotated[Catalog, Depends(get_catalog)],
    today: Annotated[date, Depends(get_today)],
    text_matcher: Annotated[TextMatcher, Depends(get_text_matcher)],
) -> SearchResponse:
    """Search the given state with no LLM call.

    Raises:
        RequestValidationError: The state names a value not in the catalog (422).
    """
    check_state(body.state, catalog)
    scores = text_matcher(body.state)
    result = search(body.state, catalog, today, text_scores=scores)
    return build_response(body.state, result)
