from collections.abc import Awaitable, Callable
from typing import Protocol

from anthropic import AsyncAnthropic
from anthropic.types import Message

from config import Settings

TIMEOUT_S = 30.0
MAX_RETRIES = 2


class Messages(Protocol):
    """The part of `client.messages` the loop uses."""

    @property
    def create(self) -> Callable[..., Awaitable[Message]]:
        """Send one Messages API request."""
        ...


class LLMClient(Protocol):
    """What `run_turn` needs: the real AsyncAnthropic or a scripted fake."""

    @property
    def messages(self) -> Messages:
        """The Messages API."""
        ...


def build_client(settings: Settings) -> AsyncAnthropic:
    """Build the real client: 30 s timeout per attempt, the SDK's 2 retries."""
    key = settings.anthropic_api_key
    return AsyncAnthropic(
        api_key=key.get_secret_value() if key else None,
        timeout=TIMEOUT_S,
        max_retries=MAX_RETRIES,
    )
