"""HTTP client for the backend. The only module that calls the API."""

from datetime import date
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict

TIMEOUT_SECONDS = 30.0


class ApiError(Exception):
    """The backend call failed, timed out or returned an error status."""


class RatingOut(BaseModel):
    """A trip's average rating."""

    model_config = ConfigDict(extra="ignore")

    value: float
    count: int


class DepartureOut(BaseModel):
    """A returned bookable departure, as the backend sent it."""

    model_config = ConfigDict(extra="ignore")

    start_date: date
    end_date: date
    price_eur: int
    sales_status: str
    seats_left: int


class TripOut(BaseModel):
    """The fields of a returned trip that the page shows."""

    model_config = ConfigDict(extra="ignore")

    title: str
    url: str
    destination: str
    destination_label: str
    number_of_days: int
    travel_style: str
    physical_rating: str
    rating: RatingOut | None = None
    departures: list[DepartureOut]


class AlternativeOut(BaseModel):
    """A labelled zero-results option with real trips."""

    model_config = ConfigDict(extra="ignore")

    label: str
    results: list[TripOut]


class ClosestTripOut(BaseModel):
    """A closest trip and which filters it doesn't match."""

    model_config = ConfigDict(extra="ignore")

    label: str
    trip: TripOut


class NoResultsOut(BaseModel):
    """Why nothing was found: the filters the user could remove."""

    model_config = ConfigDict(extra="ignore")

    suggest_remove: list[str] = []


class SearchOut(BaseModel):
    """A `/search` response; `state` is kept as the backend sent it.

    Attributes:
        state: The searched SearchState, as a plain dict.
        results: Returned trips (up to 10).
        total_trips: Matching trips before the cut.
        total_departures: Matching bookable departures before the cut.
        alternatives: Labelled options when strict search found nothing.
        closest: Closest trips when no single change finds anything.
        no_results: The removable filters when nothing at all was found.
        suggestions: Clickable follow-ups.
    """

    model_config = ConfigDict(extra="ignore")

    state: dict[str, Any]
    results: list[TripOut]
    total_trips: int
    total_departures: int
    alternatives: list[AlternativeOut] = []
    closest: list[ClosestTripOut] = []
    no_results: NoResultsOut | None = None
    suggestions: list[str] = []


class ChatOut(SearchOut):
    """A `/chat` response: the search output plus the reply.

    Attributes:
        message: The assistant's reply text.
        degraded: True when the turn failed and the message is the fixed fallback.
    """

    message: str
    degraded: bool


class Unavailable(BaseModel):
    """`/chat` refused the turn (kill switch, session or daily limit).

    Attributes:
        message: Why, for the user.
        reason: Which guard blocked it.
    """

    model_config = ConfigDict(extra="ignore")

    message: str
    reason: str


class ApiClient:
    """Calls the backend over HTTP.

    Args:
        base_url: Backend address, from settings.
    """

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def search(self, state: dict[str, Any]) -> SearchOut:
        """Search `state` with no LLM call.

        Args:
            state: The SearchState to search, JSON-ready.

        Returns:
            The backend's results and the searched state.

        Raises:
            ApiError: The call failed, timed out or the backend returned an error.
        """
        try:
            response = httpx.post(
                f"{self._base_url}/search",
                json={"state": state},
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            return SearchOut.model_validate(response.json())
        except (httpx.HTTPError, ValueError) as exc:
            raise ApiError(f"Search failed: {exc}") from exc

    def chat(
        self,
        state: dict[str, Any],
        history: list[dict[str, str]],
        message: str,
        session_id: str | None = None,
    ) -> ChatOut | Unavailable:
        """Send one chat message with the stored state and the visible history.

        Args:
            state: The stored SearchState, JSON-ready.
            history: Visible messages before this one, as role/text dicts.
            message: The new user message.
            session_id: Id of this browser session, for the per-session cap.

        Returns:
            The reply, the new state and the results; or `Unavailable` when the
            backend's cost guard refused the turn (503 or 429).

        Raises:
            ApiError: The call failed, timed out or the backend returned an error.
        """
        try:
            response = httpx.post(
                f"{self._base_url}/chat",
                json={
                    "state": state,
                    "history": history,
                    "message": message,
                    "session_id": session_id,
                },
                timeout=TIMEOUT_SECONDS,
            )
            if response.status_code in (429, 503):
                return Unavailable.model_validate(response.json())
            response.raise_for_status()
            return ChatOut.model_validate(response.json())
        except (httpx.HTTPError, ValueError) as exc:
            raise ApiError(f"Chat failed: {exc}") from exc
