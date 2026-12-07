"""FAQ lookup: find the FAQs that answer a question (spec #18, FAQ module).

Deterministic: the LLM decides to ask, code picks the FAQs. Scoring reuses the
text-search tokenizer and stemmer, so "sharing" meets "shared" here as in search.
"""

from collections.abc import Sequence

from pydantic import BaseModel, Field

from catalog import Faq
from search.text import stems

TOP_N = 3
# A question stem in the title counts this much more than one in the body.
TITLE_WEIGHT = 3

# Question words that would otherwise match almost every FAQ title.
_STOPWORDS = frozenset(
    stems(
        "a an and are be can do does for get how i if in is it my of on or "
        "the there to use used what when where which who will with you your"
    )
)


class FaqAnswer(BaseModel):
    """One FAQ returned to the model.

    Attributes:
        id: The FAQ's id; kept out of the JSON sent to the model.
        title: The FAQ question.
        body: The answer text.
        url: Link to the FAQ on WeRoad's support site.
    """

    id: int = Field(exclude=True)
    title: str
    body: str
    url: str


def _score(faq: Faq, terms: set[str]) -> int:
    return TITLE_WEIGHT * len(terms & set(stems(faq.title))) + len(
        terms & set(stems(faq.body))
    )


def lookup(
    faqs: Sequence[Faq], question: str, destination: str | None = None
) -> list[FaqAnswer]:
    """Return the FAQs that best match `question`; empty means no coverage.

    Candidates are the general FAQs plus `destination`'s FAQs, or every FAQ
    when no destination is given. The score is the number of distinct
    question stems (stopwords left out) found in the title, times
    TITLE_WEIGHT, plus those found in the body.

    Args:
        faqs: All FAQs.
        question: The user's question.
        destination: Catalog destination to scope to (case-insensitive).

    Returns:
        Up to TOP_N FAQs with a score above 0, best first (ties by id).
    """
    wanted = destination.casefold() if destination else None
    candidates = [
        f
        for f in faqs
        if wanted is None or f.destination is None or f.destination.casefold() == wanted
    ]
    terms = set(stems(question)) - _STOPWORDS
    scored = [(s, f) for f in candidates if (s := _score(f, terms)) > 0]
    scored.sort(key=lambda sf: (-sf[0], sf[1].id))
    return [
        FaqAnswer(id=f.id, title=f.title, body=f.body, url=f.url)
        for _, f in scored[:TOP_N]
    ]
