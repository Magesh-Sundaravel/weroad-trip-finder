from catalog import Faq, FaqScope
from faq import lookup


def faq(id_: int, title: str, destination: str | None = None, body: str = "") -> Faq:
    return Faq(
        id=id_,
        scope=FaqScope.DESTINATION if destination else FaqScope.GENERAL,
        destination=destination,
        title=title,
        body=body,
        url=f"https://faq.example/{id_}",
    )


FAQS = (
    faq(1, "Can I cancel my booking?", body="You can cancel up to 30 days before."),
    faq(2, "Which currency is used in Peru?", "Peru", "The sol."),
    faq(3, "Which currency is used in Japan?", "Japan", "The yen."),
)


def test_destination_limits_candidates_to_general_and_that_destination() -> None:
    answers = lookup(FAQS, "which currency is used", destination="Japan")

    assert [a.url for a in answers] == ["https://faq.example/3"]
    assert answers[0].title == "Which currency is used in Japan?"
    assert answers[0].body == "The yen."


def test_no_destination_searches_every_faq() -> None:
    answers = lookup(FAQS, "which currency is used")

    assert {a.url for a in answers} == {
        "https://faq.example/2",
        "https://faq.example/3",
    }


def test_only_the_top_three_are_returned_best_first() -> None:
    faqs = (
        faq(1, "Rooms", body="room"),
        faq(2, "Shared rooms and bathrooms"),
        faq(3, "Bathrooms"),
        faq(4, "Rooms and meals"),
        faq(5, "Meals"),
    )

    answers = lookup(faqs, "shared room with bathroom")

    assert [a.url for a in answers] == [
        "https://faq.example/2",
        "https://faq.example/1",
        "https://faq.example/3",
    ]


def test_question_and_faq_meet_on_the_search_stemmer() -> None:
    faqs = (faq(15, "Will I be sharing a room?"),)

    assert [a.title for a in lookup(faqs, "shared rooms")] == [
        "Will I be sharing a room?"
    ]


def test_no_coverage_is_an_empty_list() -> None:
    assert lookup(FAQS, "do you sell xylophones?") == []


def test_question_words_alone_are_no_coverage() -> None:
    assert lookup(FAQS, "what can I do?") == []
