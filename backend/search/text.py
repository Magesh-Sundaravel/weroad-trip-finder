import re
import unicodedata

from catalog import Trip
from search.state import SearchState

# Field weights (ADR-0003): title, short description, description, highlights.
_WEIGHTS = (3.0, 2.0, 1.0, 1.0)

# A trip is a text match only at or above this score (ADR-0003 amendment).
MIN_TEXT_SCORE = 0.5


def _tokenize(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(c for c in folded if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", stripped)


def _stem(word: str) -> str:
    """Strip a plural or verb ending so "cooking" and "classes" meet "cook", "class"."""
    for suffix in ("ing", "ed", "es", "s"):
        stem = word[: -len(suffix)]
        if not word.endswith(suffix) or len(stem) < 3:
            continue
        if suffix == "es" and not stem.endswith(("ss", "ch", "sh", "x")):
            continue
        if suffix == "s" and stem.endswith("s"):
            continue
        return stem
    return word


def stems(text: str) -> list[str]:
    """Tokenize `text` and stem each word, as text search does.

    Args:
        text: Any text.

    Returns:
        The stemmed words in order, duplicates kept.
    """
    return [_stem(w) for w in _tokenize(text)]


def search_terms(state: SearchState) -> tuple[str, ...]:
    """Return the distinct text terms: phrase tokens plus synonym tokens.

    Args:
        state: The search state; unset text yields no terms.

    Returns:
        Normalised terms in first-seen order; empty when there is no text.
    """
    if not state.text:
        return ()
    parts = [state.text, *state.text_synonyms]
    return tuple(dict.fromkeys(t for part in parts for t in _tokenize(part)))


def _fields(trip: Trip) -> tuple[list[str], ...]:
    highlights = [h for day in trip.itinerary for h in day.highlights]
    return tuple(
        [_stem(w) for w in _tokenize(" ".join(parts))]
        for parts in (
            [trip.title],
            [trip.short_description or ""],
            [trip.description],
            highlights,
        )
    )


def text_score(trip: Trip, terms: tuple[str, ...]) -> float:
    """Score `trip` against `terms`; 0.0 means no term matches any field.

    A term matches a word when both have the same stem (see `_stem`). The
    score is the sum over fields of weight x (terms matched / total terms).

    Args:
        trip: The trip to score.
        terms: Normalised terms from `search_terms`.

    Returns:
        The text score, 0.0 when there are no terms or no match.
    """
    if not terms:
        return 0.0
    score = 0.0
    stems = [_stem(t) for t in terms]
    for weight, words in zip(_WEIGHTS, _fields(trip), strict=True):
        matched = sum(any(w == stem for w in words) for stem in stems)
        score += weight * matched / len(terms)
    return score
