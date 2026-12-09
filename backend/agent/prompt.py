from pathlib import Path
from string import Template

from agent import vocab
from catalog import Catalog
from catalog.continents import DESTINATIONS_BY_REGION

PROMPTS_DIR = Path(__file__).parent / "prompts"


def render_system_prompt(catalog: Catalog, version: str) -> str:
    """Render `prompts/system_<version>.md` with the catalog's values.

    Deterministic (sorted values, no dates), so the cached prefix is stable.
    Demo today and the current state go in the user message, never here.

    Args:
        catalog: The catalog whose destinations and types are listed.
        version: Prompt version, e.g. "v1".

    Returns:
        The system prompt text.
    """
    template = Template((PROMPTS_DIR / f"system_{version}.md").read_text("utf-8"))
    destinations = "\n".join(
        f"- {d}" + (f" ({', '.join(labels)})" if labels else "")
        for d, labels in vocab.destination_labels(catalog).items()
    )
    return template.substitute(
        destinations=destinations,
        continents=", ".join(vocab.continents(catalog)),
        regions="\n".join(
            f"- {region} → destinations {', '.join(dests)}"
            for region, dests in DESTINATIONS_BY_REGION.items()
        ),
        unoffered=", ".join(vocab.unoffered_places()),
        travel_types=", ".join(vocab.travel_types(catalog)),
        moods=", ".join(vocab.moods(catalog)),
        mood_levels=", ".join(
            f"`{level}` ({score})" for level, score in vocab.MOOD_LEVELS.items()
        ),
    )
