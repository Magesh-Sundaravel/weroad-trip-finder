"""HTTP client for the backend. The only module that calls the API."""

from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict

TIMEOUT_SECONDS = 30.0


class ApiError(Exception):
    """The backend call failed, timed out or returned an error status."""


class TripOut(BaseModel):
    """The fields of a returned trip that the page shows."""

    model_config = ConfigDict(extra="ignore")

    title: str
    destination: str


class SearchOut(BaseModel):
    """A `/search` response; `state` is kept as the backend sent it.

    Attributes:
        state: The searched SearchState, as a plain dict.
        results: Returned trips (up to 10).
        total_trips: Matching trips before the cut.
    """

    model_config = ConfigDict(extra="ignore")

    state: dict[str, Any]
    results: list[TripOut]
    total_trips: int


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
