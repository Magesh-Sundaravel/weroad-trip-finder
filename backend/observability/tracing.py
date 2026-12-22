"""The Langfuse client factory: tracing is on only outside tests, with both keys."""

from langfuse import Langfuse

from config import Settings


def langfuse_keys_set(settings: Settings) -> bool:
    """Both Langfuse keys are set and non-empty."""
    secret = settings.langfuse_secret_key
    return (
        bool(settings.langfuse_public_key)
        and secret is not None
        and bool(secret.get_secret_value())
    )


def langfuse_enabled(settings: Settings) -> bool:
    """Tracing is on only with both keys set and a trace source other than `test`."""
    return langfuse_keys_set(settings) and settings.trace_source != "test"


def build_langfuse(settings: Settings) -> Langfuse | None:
    """Build the Langfuse client, or None (no tracing) when tracing is off.

    The trace source is sent as the Langfuse environment.
    """
    secret = settings.langfuse_secret_key
    if secret is None or not langfuse_enabled(settings):
        return None
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=secret.get_secret_value(),
        base_url=settings.langfuse_base_url,
        environment=settings.trace_source,
        tracing_enabled=True,
    )
