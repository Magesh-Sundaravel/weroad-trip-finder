import re
import unicodedata

from catalog import Trip
from search.state import SearchState

# Field weights (ADR-0003): title, short description, description, highlights.
_WEIGHTS = (3.0, 2.0, 1.0, 1.0)

_TITLE, _SHORT, _DESCRIPTION, _HIGHLIGHTS = range(4)

# A trip matching only in its description needs this share of the terms to match.
MIN_DESCRIPTION_SHARE = 0.5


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


def _matched_stems(trip: Trip, terms: tuple[str, ...]) -> list[set[str]]:
    """Per field (title, short, description, highlights): the term stems found in it."""
    term_stems = {_stem(t) for t in terms}
    return [term_stems & set(words) for words in _fields(trip)]


def text_score(trip: Trip, terms: tuple[str, ...]) -> float:
    """Score `trip` against `terms`; 0.0 means no term matches any field.

    A term matches a word when both have the same stem (see `_stem`). The
    score is the sum of the weights of the fields with at least one match, so
    the number of synonyms never dilutes it.

    Args:
        trip: The trip to score.
        terms: Normalised terms from `search_terms`.

    Returns:
        The text score, 0.0 when there are no terms or no match.
    """
    return sum(
        w for w, hit in zip(_WEIGHTS, _matched_stems(trip, terms), strict=True) if hit
    )


def is_text_match(trip: Trip, terms: tuple[str, ...]) -> bool:
    """Return whether `trip` passes the text gate (ADR-0003 amendment 2026-12-08).

    A hit in the title, short description or an itinerary highlight is enough,
    however many synonyms the query has. A description-only match needs at
    least `MIN_DESCRIPTION_SHARE` of the terms to match.

    Args:
        trip: The trip to test.
        terms: Normalised terms from `search_terms`.

    Returns:
        True when there are no terms or the trip matches.
    """
    if not terms:
        return True
    matched = _matched_stems(trip, terms)
    if matched[_TITLE] or matched[_SHORT] or matched[_HIGHLIGHTS]:
        return True
    in_description = sum(_stem(t) in matched[_DESCRIPTION] for t in terms)
    return in_description / len(terms) >= MIN_DESCRIPTION_SHARE
