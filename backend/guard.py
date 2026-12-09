"""Cost guard and kill switch for `/chat`: checks before any LLM call.

Counters live in memory, so they reset when the process restarts and are per
instance: deploy with max instances = 1 (ADR-0013). A per-IP rate limit and
shared counters (e.g. Redis) are known next steps. Checks happen before a turn
and counts after it, so concurrent turns can overshoot a limit slightly.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel

from config import Settings

Reason = Literal[
    "assistant_disabled", "session_limit", "daily_turn_limit", "daily_cost_limit"
]


class AssistantUnavailable(BaseModel):
    """Body of a blocked `/chat` (503 or 429).

    Attributes:
        message: Short text for the user.
        assistant_available: Always False.
        reason: Which guard blocked the turn.
    """

    message: str
    assistant_available: bool = False
    reason: Reason


@dataclass(frozen=True)
class Block:
    """A guard that stopped a turn: the HTTP status and the body to send."""

    status: int
    body: AssistantUnavailable


def _block(status: int, reason: Reason, message: str) -> Block:
    return Block(status, AssistantUnavailable(message=message, reason=reason))


class CostGuard:
    """Kill switch plus session and daily turn and cost limits.

    Args:
        settings: The limits.
        now: The clock (UTC); tests pass their own.
    """

    def __init__(
        self,
        settings: Settings,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._settings = settings
        self._now = now
        self._day: date = now().date()
        self._session_turns: dict[str, int] = {}
        self._daily_turns = 0
        self._daily_cost = 0.0

    def _roll_day(self) -> None:
        """Reset the daily counters (and the session ones) at UTC midnight."""
        today = self._now().date()
        if today != self._day:
            self._day = today
            self._session_turns.clear()
            self._daily_turns = 0
            self._daily_cost = 0.0

    def check(self, session_id: str | None) -> Block | None:
        """Return the first guard that blocks a turn, or None to go ahead.

        Order: kill switch, session limit, daily turns, daily cost.
        """
        self._roll_day()
        s = self._settings
        if not s.assistant_enabled:
            return _block(
                503,
                "assistant_disabled",
                "The assistant is switched off for now.",
            )
        if (
            session_id is not None
            and self._session_turns.get(session_id, 0) >= s.max_turns_per_session
        ):
            return _block(
                429,
                "session_limit",
                "You've reached the message limit for this conversation.",
            )
        if self._daily_turns >= s.daily_turn_limit:
            return _block(
                429, "daily_turn_limit", "The assistant is at capacity for today."
            )
        if self._daily_cost >= s.daily_cost_limit_usd:
            return _block(
                429, "daily_cost_limit", "The assistant is at capacity for today."
            )
        return None

    def record(self, session_id: str | None, cost_usd: float) -> None:
        """Count one completed turn and its cost."""
        self._roll_day()
        if session_id is not None:
            self._session_turns[session_id] = self._session_turns.get(session_id, 0) + 1
        self._daily_turns += 1
        self._daily_cost += cost_usd
