from types import SimpleNamespace

import pytest

from observability.prices import ensure_model_prices

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"


class FakeModels:
    """In-memory stand-in for the Langfuse `api.models` resource."""

    def __init__(self, existing: list[SimpleNamespace], page_size: int = 100) -> None:
        self.definitions = list(existing)
        self.page_size = page_size
        self.created: list[dict] = []

    def list(self, *, page: int, limit: int) -> SimpleNamespace:
        start = (page - 1) * self.page_size
        total_pages = max(1, -(-len(self.definitions) // self.page_size))
        return SimpleNamespace(
            data=self.definitions[start : start + self.page_size],
            meta=SimpleNamespace(total_pages=total_pages),
        )

    def create(self, **kwargs) -> SimpleNamespace:
        self.created.append(kwargs)
        model = SimpleNamespace(
            model_name=kwargs["model_name"],
            match_pattern=kwargs["match_pattern"],
            scope="PROJECT",
            is_langfuse_managed=False,
        )
        self.definitions.append(model)
        return model


def _managed(name: str, pattern: str) -> SimpleNamespace:
    return SimpleNamespace(
        model_name=name,
        match_pattern=pattern,
        scope="LANGFUSE",
        is_langfuse_managed=True,
    )


def _names(models: FakeModels) -> list[str]:
    return sorted(d.model_name for d in models.definitions)


def test_creates_one_definition_per_model_and_is_idempotent() -> None:
    models = FakeModels([])

    first = ensure_model_prices(models)
    second = ensure_model_prices(models)

    assert first == {HAIKU: "created", SONNET: "created"}
    assert second == {HAIKU: "exists", SONNET: "exists"}
    assert _names(models) == [HAIKU, SONNET]


def test_created_prices_are_per_token_with_anthropic_usage_keys() -> None:
    models = FakeModels([])

    ensure_model_prices(models)

    prices = {c["model_name"]: c["pricing_tiers"][0].prices for c in models.created}
    # ADR-0006 / ADR-0010, USD per MTok / 1e6; 5-minute cache write.
    assert prices[HAIKU] == pytest.approx(
        {
            "input": 1e-7,
            "output": 5e-7,
            "cache_creation_input_tokens": 1.25e-7,
            "cache_read_input_tokens": 1e-8,
        }
    )
    assert prices[SONNET] == pytest.approx(
        {
            "input": 2e-6,
            "output": 1e-5,
            "cache_creation_input_tokens": 2.5e-6,
            "cache_read_input_tokens": 1e-7,
        }
    )


def test_created_pattern_matches_dated_model_ids() -> None:
    import re

    models = FakeModels([])

    ensure_model_prices(models)

    pattern = next(
        c["match_pattern"] for c in models.created if c["model_name"] == HAIKU
    )
    assert re.match(pattern, "claude-haiku-5-5")
    assert re.match(pattern, "claude-haiku-5-5-20261201")
    assert not re.match(pattern, "claude-haiku-5-5-fast")


def test_skips_a_model_langfuse_already_manages() -> None:
    builtin = _managed(
        HAIKU,
        r"(?i)^((anthropic\/)?claude-haiku-5-5|anthropic\.claude-haiku-5-5(-v1(:0)?)?)$",
    )
    models = FakeModels([builtin])

    result = ensure_model_prices(models)

    assert result == {HAIKU: "managed", SONNET: "created"}
    assert [c["model_name"] for c in models.created] == [SONNET]


def test_finds_managed_definitions_on_later_pages() -> None:
    filler = [_managed(f"other-{i}", f"(?i)^other-{i}$") for i in range(3)]
    builtin = _managed(SONNET, r"(?i)^claude-sonnet-5-5$")
    models = FakeModels([*filler, builtin], page_size=2)

    result = ensure_model_prices(models)

    assert result[SONNET] == "managed"
