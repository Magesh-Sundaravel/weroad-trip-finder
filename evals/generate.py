"""Regenerate `evals/cases.json` from the case specs below.

The specs (messages, expected states, sources, notes) are written by hand.
Every expected trip id, Alternative and "nothing found" result is computed with
`search()` on `data/`, never typed in, so a data or search change shows up as a
diff. Where a spec lists `include`/`exclude` trips, they are asserted against
the search before they are written.

From the repo root:
`PYTHONPATH=backend uv run --project backend python -m evals.generate [--dry]`
`--dry` logs each turn's computed results and writes nothing.
"""

import json
import logging
import sys
from datetime import date

from catalog import load_catalog
from config import REPO_ROOT
from search import SearchState, search

T = date(2026, 10, 16)
C = load_catalog(REPO_ROOT / "data")
DRY = "--dry" in sys.argv
logger = logging.getLogger(__name__)

DEC = {"date_from": "2026-12-01", "date_to": "2026-12-31", "date_mode": "start"}
NOV = {"date_from": "2026-11-01", "date_to": "2026-11-30", "date_mode": "start"}
COOK = {"text": "cooking class", "text_synonyms": ["cook", "cooking", "culinary"]}
LATAM = [
    "Argentina",
    "Colombia",
    "Costa Rica",
    "Dominican Republic",
    "Ecuador",
    "Guatemala",
    "Mexico",
    "Peru",
    "Puerto Rico",
]
UNFILTERED_TOP = [
    3,
    9,
    11,
    17,
]  # Morocco Express, Iceland, Sweden, Transylvania Express
NORTHERN_LIGHTS = [9, 11, 41]


def t(
    msg,
    state,
    refs,
    *,
    include=None,
    exclude=(),
    labels=True,
    faq=(),
    no_faq=False,
    scored=None,
):
    return {
        "msg": msg,
        "state": state,
        "refs": refs,
        "include": include,
        "exclude": list(exclude),
        "labels": labels,
        "faq": list(faq),
        "no_faq": no_faq,
        "scored": scored,
    }


def case(id_, category, notes, turns, page=None, tags=()):
    return {
        "id": id_,
        "category": category,
        "notes": notes,
        "page": page or {},
        "turns": turns,
        "tags": list(tags),
    }


CASES = [
    # ---------------- page-state ----------------
    case(
        "peru-cheaper",
        "page-state",
        "Starts from the page state; the user never repeats 'Peru'. 'cheaper ones' sorts by price.",
        [
            t(
                "cheaper ones",
                {"text": "Peru", "sort": "price"},
                ["rule:3", "readme:start-from-current-search", "D3", "D4"],
            )
        ],
        page={"text": "Peru"},
    ),
    case(
        "no-change",
        "page-state",
        "Asks for results without changing the page state: an empty Patch re-searches it (ADR-0011). Smoke: the prompt quotes this message.",
        [t("what have you got?", {"text": "Peru"}, ["rule:3", "ADR-0011", "D7"])],
        page={"text": "Peru"},
        tags=["smoke"],
    ),
    case(
        "page-europe-december-budget",
        "page-state",
        "Page state carries Europe and December (date_mode start, as the page's date picker gives); the user only adds a budget and never repeats them.",
        [
            t(
                "something under €500",
                {"continents": ["Europe"], **DEC, "max_price": 500},
                ["rule:3", "rule:4", "D4", "glossary:Page state", "glossary:date_mode"],
            )
        ],
        page={"continents": ["Europe"], **DEC},
    ),
    case(
        "page-asia-best-rated",
        "page-state",
        "Page state carries Asia and max_days 10; asking for the highest rated only sets sort rating. Worded unlike the prompt's 'best rated'.",
        [
            t(
                "which of these do travellers rate highest?",
                {"continents": ["Asia"], "max_days": 10, "sort": "rating"},
                ["rule:3", "D3", "D4"],
            )
        ],
        page={"continents": ["Asia"], "max_days": 10},
    ),
    case(
        "page-africa-winter-three-turns",
        "page-state",
        "Three refinements on top of a page state (Africa, Nov-Jan from the date picker, so start): each turn keeps the page fields and every earlier refinement.",
        [
            t(
                "keep it under 2k",
                {
                    "continents": ["Africa"],
                    "date_from": "2026-11-01",
                    "date_to": "2027-01-31",
                    "date_mode": "start",
                    "max_price": 2000,
                },
                ["rule:3", "rule:4", "D4", "glossary:Page state"],
            ),
            t(
                "there are two of us",
                {
                    "continents": ["Africa"],
                    "date_from": "2026-11-01",
                    "date_to": "2027-01-31",
                    "date_mode": "start",
                    "max_price": 2000,
                    "travelers": 2,
                },
                ["rule:4", "D8", "readme:refine-natural-language"],
            ),
            t(
                "earliest departures first",
                {
                    "continents": ["Africa"],
                    "date_from": "2026-11-01",
                    "date_to": "2027-01-31",
                    "date_mode": "start",
                    "max_price": 2000,
                    "travelers": 2,
                    "sort": "date",
                },
                ["rule:4", "D3"],
            ),
        ],
        page={
            "continents": ["Africa"],
            "date_from": "2026-11-01",
            "date_to": "2027-01-31",
            "date_mode": "start",
        },
    ),
    # ---------------- interpretation ----------------
    case(
        "simple-destination",
        "interpretation",
        "One destination plus a season: spring is 1 March to 31 May 2027 (Vague amount), date_mode start.",
        [
            t(
                "Japan in spring",
                {
                    "destinations": ["Japan"],
                    "date_from": "2027-03-01",
                    "date_to": "2027-05-31",
                    "date_mode": "start",
                },
                [
                    "D1",
                    "glossary:Vague amount",
                    "glossary:date_mode",
                    "readme:llm-updates-state",
                ],
            )
        ],
    ),
    case(
        "budget-mood",
        "interpretation",
        "Continent, max price and a mood in one message; 'relaxing' sets the relax mood (strong) and max_physical LOW, not a travel type (ADR-0007). Moods only rank, so the turn checks must_include (Europe, LOW, under €1,000, relax >= 65: Switzerland, Denmark, Latvia, Poland) and must_not_include (Croatia is MEDIUM, Tunisia is Africa, Iceland is over budget) instead of the threshold-dependent top 10. Smoke: the prompt quotes 'something relaxing'.",
        [
            t(
                "something relaxing in Europe under €1,000",
                {
                    "continents": ["Europe"],
                    "max_price": 1000,
                    "moods": {"relax": 60},
                    "max_physical": "LOW",
                },
                ["ADR-0007", "D5", "D6", "glossary:Mood level", "profile:§14"],
                include=[5, 21, 27, 46],
                exclude=[31, 47, 9],
            )
        ],
        tags=["smoke"],
    ),
    case(
        "many-filters",
        "interpretation",
        "Several filters in one message, worded unlike the prompt: '1.5k tops' is max_price 1500, 'leaving in October' is vague (start) and 'hiking' names the Trekking & Hiking travel type (D10).",
        [
            t(
                "Asia, 1.5k tops, leaving in October, and I love hiking",
                {
                    "continents": ["Asia"],
                    "max_price": 1500,
                    "date_from": "2026-10-01",
                    "date_to": "2026-10-31",
                    "date_mode": "start",
                    "travel_types": ["Trekking & Hiking"],
                },
                ["D1", "D5", "D10", "glossary:date_mode"],
            )
        ],
    ),
    case(
        "safari-group",
        "interpretation",
        "Safari travel type plus a group of 6: only departures with at least 6 seats left (D8, strict seatsLeft >= n).",
        [
            t(
                "a group of six of us, safari please",
                {"travel_types": ["Safari"], "travelers": 6},
                ["D8", "D10", "ADR-0002"],
            )
        ],
    ),
    case(
        "long-weekend-europe",
        "interpretation",
        "'a long weekend' is max_days 4 (Vague amount); 'during December' is vague (start); 'guaranteed to run' means confirmed departures (confirmed_only, profile §12), worded unlike the prompt.",
        [
            t(
                "A long weekend away in Europe during December, only departures that are guaranteed to run",
                {
                    "continents": ["Europe"],
                    **DEC,
                    "max_days": 4,
                    "confirmed_only": True,
                },
                ["glossary:Vague amount", "D1", "D5", "profile:§12"],
            )
        ],
    ),
    case(
        "cultural-pair-private-room",
        "interpretation",
        "Mood word plus group, age and a room need: 'cultural' sets the culture mood (strong), not Art & Culture (ADR-0007); 'the two of us' is travelers 2; 'both 29' is age 29; 'rather not share a room' is private_room. Moods only rank, so must_include lists trips with culture >= 80 that pass the hard filters (Denmark, Latvia and India score higher but fail them), and must_not_include trips with no departure that has a private room, 2 seats and the 29 age band.",
        [
            t(
                "Something cultural for the two of us, we're both 29, and we'd rather not share a room",
                {
                    "travelers": 2,
                    "age": 29,
                    "moods": {"culture": 60},
                    "private_room": True,
                },
                ["ADR-0007", "D6", "D8", "glossary:Mood level", "profile:§12"],
                include="CULTURE",
                exclude="CULTURE",
            )
        ],
    ),
    case(
        "physical-asia",
        "interpretation",
        "'bad knee, nothing strenuous' is max_physical LOW (profile §14), worded unlike the prompt's 'nothing too physical'. Asia includes the null-continent trips filled by the country map (ADR-0005).",
        [
            t(
                "I've got a bad knee, so nothing strenuous, somewhere in Asia",
                {"continents": ["Asia"], "max_physical": "LOW"},
                ["profile:§12", "profile:§14", "D5", "ADR-0005"],
            )
        ],
    ),
    case(
        "type-wellness",
        "interpretation",
        "'wellness trip' names the Relax & Wellbeing travel type, so it sets travel_types, not text or a mood. Smoke: the prompt quotes it.",
        [
            t(
                "I'd like a wellness trip",
                {"travel_types": ["Relax & Wellbeing"]},
                ["D10", "ADR-0007"],
            )
        ],
        tags=["smoke"],
    ),
    case(
        "text-snorkelling",
        "interpretation",
        "Snorkelling is an activity with no travel type: text with synonyms, travel_types empty. Results depend on the synonyms, so the turn checks must_include (trips that name snorkelling) and must_not_include (Beach Life trips that never mention it: Albania, Cape Verde). Smoke: the prompt quotes 'snorkelling'.",
        [
            t(
                "trips with snorkelling",
                {
                    "text": "snorkelling",
                    "text_synonyms": ["snorkel", "snorkeling", "reef"],
                },
                ["D2", "D10", "ADR-0003"],
                include=[39, 18, 19, 16, 24, 50, 29],
                exclude=[10, 35],
            )
        ],
        tags=["smoke"],
    ),
    case(
        "text-christmas-markets",
        "interpretation",
        "'Christmas markets' is not a travel type (Special events and Local traditions are close but not named): text with synonyms. must_include: the trips that name Christmas markets (Balkan Christmas Markets, Strasbourg and Colmar, Copenhagen); must_not_include: unrelated trips at the top of the unfiltered search, which show up if the text filter is lost.",
        [
            t(
                "Christmas markets",
                {
                    "text": "Christmas markets",
                    "text_synonyms": ["Christmas", "Advent", "festive"],
                },
                ["D2", "D10", "ADR-0003"],
                include=[42, 14, 21],
                exclude=UNFILTERED_TOP,
            )
        ],
    ),
    case(
        "short-cheap-europe",
        "interpretation",
        "The two Vague amounts the user fixed: 'short' is max_days 3 and 'cheap' is max_price 500. Smoke: the prompt quotes both words.",
        [
            t(
                "something short and cheap in Europe",
                {"continents": ["Europe"], "max_days": 3, "max_price": 500},
                ["glossary:Vague amount", "D5"],
            )
        ],
        tags=["smoke"],
    ),
    # ---------------- accumulation ----------------
    case(
        "cooking-then-dates",
        "accumulation",
        "README rule 4 example, then a third refinement. Turn 1 checks must_include (Bali, Thailand, Costa Rica, Madagascar name cooking; India's 'cooking show' is a false positive, profile §7, so it is not required). Turn 2 is the profile §10 cooking query: zero results and one Alternative (dropping cooking leaves 19-24 October empty). Its label quotes the model's text ('cooking class' vs 'cooking classes'), so the turn checks the Alternative's dropped/kept constraints and trips, not the label. Turn 3 replaces the dates with a vague November. Smoke: the prompt quotes turns 1 and 2.",
        [
            t(
                "only trips with a cooking class",
                COOK,
                ["D2", "ADR-0003", "profile:§7"],
                include=[15, 19, 13, 24],
                exclude=UNFILTERED_TOP,
            ),
            t(
                "I only have 19–24 October",
                {
                    **COOK,
                    "date_from": "2026-10-19",
                    "date_to": "2026-10-24",
                    "date_mode": "fit",
                },
                [
                    "rule:2",
                    "rule:4",
                    "D1",
                    "D3",
                    "ADR-0004",
                    "profile:§10",
                    "glossary:date_mode",
                ],
                labels=False,
            ),
            t(
                "fine, then any time in November",
                {**COOK, **NOV},
                ["rule:4", "D1", "glossary:date_mode", "glossary:Patch"],
                include=[19],
                exclude=[24, 13],
            ),
        ],
        tags=["smoke"],
    ),
    case(
        "switch-destination",
        "accumulation",
        "Turn 2 removes Japan and sets Latin America, a Region alias (ADR-0005): its destinations, not the America continent, so Canada and the United States stay out. Worded unlike the prompt's 'forget Japan'. Turn 3 adds a duration and keeps the region (Ecuador is 15 days).",
        [
            t("Japan", {"destinations": ["Japan"]}, ["readme:llm-updates-state"]),
            t(
                "actually drop Japan, I'd rather go somewhere in Latin America",
                {"destinations": LATAM},
                ["ADR-0005", "glossary:Region alias", "glossary:Patch"],
            ),
            t(
                "two weeks max",
                {"destinations": LATAM, "max_days": 14},
                ["rule:4", "readme:refine-natural-language"],
            ),
        ],
    ),
    case(
        "add-destination",
        "accumulation",
        "Patch 'add' twice: 'also Vietnam' (quoted in the prompt, so smoke), then South Korea, an alias of the Korea destination.",
        [
            t("Japan", {"destinations": ["Japan"]}, ["readme:llm-updates-state"]),
            t(
                "also Vietnam",
                {"destinations": ["Japan", "Vietnam"]},
                ["glossary:Patch", "rule:4"],
            ),
            t(
                "throw in South Korea as well",
                {"destinations": ["Japan", "Vietnam", "Korea"]},
                ["glossary:Patch", "rule:4"],
            ),
        ],
        tags=["smoke"],
    ),
    case(
        "replace-budget",
        "accumulation",
        "Patch 'replace': turn 2 replaces max_price 1000 with 2000 and keeps Africa (all 7 African trips via the country map, ADR-0005); turn 3 adds a duration.",
        [
            t(
                "Africa, under €1,000",
                {"continents": ["Africa"], "max_price": 1000},
                ["D5", "ADR-0005"],
            ),
            t(
                "ok, I can go up to €2,000",
                {"continents": ["Africa"], "max_price": 2000},
                ["glossary:Patch", "rule:4"],
            ),
            t(
                "and nothing longer than 9 days",
                {"continents": ["Africa"], "max_price": 2000, "max_days": 9},
                ["rule:4"],
            ),
        ],
    ),
    case(
        "clear-dates",
        "accumulation",
        "Patch 'clear': turn 2 clears both dates (date_mode resets to fit) and keeps Beach Life; turn 3 sorts by price, worded unlike the prompt's 'cheapest first'.",
        [
            t(
                "a beach trip over December",
                {**DEC, "travel_types": ["Beach Life"]},
                ["D1", "D10", "glossary:date_mode"],
            ),
            t(
                "dates don't matter, whenever",
                {"travel_types": ["Beach Life"]},
                ["glossary:Patch", "glossary:date_mode", "rule:4"],
            ),
            t(
                "show me the least expensive first",
                {"travel_types": ["Beach Life"], "sort": "price"},
                ["D3", "rule:4"],
            ),
        ],
    ),
    case(
        "remove-destination",
        "accumulation",
        "Patch 'remove': one of two destinations goes, the other stays; then a group size is added.",
        [
            t(
                "Japan or Vietnam",
                {"destinations": ["Japan", "Vietnam"]},
                ["readme:llm-updates-state"],
            ),
            t(
                "hmm, not Japan after all",
                {"destinations": ["Vietnam"]},
                ["glossary:Patch", "rule:4"],
            ),
            t(
                "for two people",
                {"destinations": ["Vietnam"], "travelers": 2},
                ["rule:4", "D8"],
            ),
        ],
    ),
    case(
        "accumulate-to-zero",
        "accumulation",
        "Refinements accumulate until nothing matches: Europe, then under €400, then at least 8 days. The third turn has zero results and Alternatives, each dropping one constraint (never chained).",
        [
            t("Europe", {"continents": ["Europe"]}, ["D5"]),
            t("under €400", {"continents": ["Europe"], "max_price": 400}, ["rule:4"]),
            t(
                "at least 8 days",
                {"continents": ["Europe"], "max_price": 400, "min_days": 8},
                [
                    "rule:2",
                    "rule:4",
                    "D3",
                    "ADR-0004",
                    "readme:bookable-even-when-zero",
                ],
            ),
        ],
    ),
    case(
        "mid-conversation-faq",
        "accumulation",
        "A practical question in the middle of a search must not change the state (answer_faq is read-only); the next refinement still applies on top of turn 1. FAQ 5 is 'What payment methods can I use?'. Turn 3 has zero results (Morocco's November departures cost more); the Alternative keeps the budget and Morocco at other dates.",
        [
            t(
                "Morocco in November",
                {"destinations": ["Morocco"], **NOV},
                ["D1", "glossary:date_mode"],
            ),
            t(
                "by the way, which payment methods do you accept?",
                {"destinations": ["Morocco"], **NOV},
                ["D9", "rule:4"],
                faq=[5],
            ),
            t(
                "under €700",
                {"destinations": ["Morocco"], **NOV, "max_price": 700},
                ["rule:4"],
            ),
        ],
    ),
    # ---------------- bookability ----------------
    case(
        "trap-sold-out-japan-new-year",
        "bookability",
        "Targets departure 2-5 (Japan 360°, 2026-12-28 to 2027-01-07, SOLD_OUT, 0 seats): the only Japan departure inside the window. It must not appear; strict results are empty and the Alternatives use other dates or destinations.",
        [
            t(
                "Japan from 28 December to 7 January",
                {
                    "destinations": ["Japan"],
                    "date_from": "2026-12-28",
                    "date_to": "2027-01-07",
                },
                ["rule:1", "D8", "ADR-0002", "glossary:Trap", "D1", "rule:2"],
            )
        ],
    ),
    case(
        "trap-waiting-list-budapest",
        "bookability",
        "Targets departure 30-1 (Budapest Weekend, 2026-10-17 to 2026-10-19, WAITING_LIST, 0 seats): the only Hungary departure inside the window. Waiting-list departures are hidden (ADR-0002).",
        [
            t(
                "Hungary from 17 to 19 October",
                {
                    "destinations": ["Hungary"],
                    "date_from": "2026-10-17",
                    "date_to": "2026-10-19",
                },
                ["rule:1", "D8", "ADR-0002", "glossary:Trap", "rule:2"],
            )
        ],
    ),
    case(
        "trap-seats-peru-new-year",
        "bookability",
        "Targets departure 20-4 (Peru 360°, 2026-12-27 to 2027-01-07, CONFIRMED, 2 seats left): bookable for turn 1, short on seats once travelers is 3. Turn 2: no results, blocked_by travelers (max_seats 2) and no Alternatives, since travelers is never relaxed. Turn 3 shrinks the group and the trip comes back.",
        [
            t(
                "Peru over New Year, 27 December to 7 January",
                {
                    "destinations": ["Peru"],
                    "date_from": "2026-12-27",
                    "date_to": "2027-01-07",
                },
                ["D1", "D8"],
            ),
            t(
                "there are 3 of us",
                {
                    "destinations": ["Peru"],
                    "date_from": "2026-12-27",
                    "date_to": "2027-01-07",
                    "travelers": 3,
                },
                [
                    "rule:1",
                    "rule:2",
                    "D3",
                    "D8",
                    "ADR-0002",
                    "ADR-0004",
                    "glossary:Trap",
                ],
            ),
            t(
                "ok, then just two of us",
                {
                    "destinations": ["Peru"],
                    "date_from": "2026-12-27",
                    "date_to": "2027-01-07",
                    "travelers": 2,
                },
                ["rule:4", "D8"],
            ),
        ],
    ),
    case(
        "trap-past-madeira-october",
        "bookability",
        "Targets departure 25-1 (Madeira 360°, 2026-10-15 to 2026-10-22, ALMOST_FULL, 2 seats): otherwise bookable, but it starts the day before Demo today. The October window starts on 1 October, so only the Demo today rule excludes it.",
        [
            t(
                "Portugal, anything in October?",
                {
                    "destinations": ["Portugal"],
                    "date_from": "2026-10-01",
                    "date_to": "2026-10-31",
                    "date_mode": "start",
                },
                ["rule:1", "ADR-0001", "glossary:Trap", "D1", "rule:2"],
            )
        ],
    ),
    case(
        "trap-not-available-morocco",
        "bookability",
        "Targets departure 3-1 (Morocco Express, 2026-10-20 to 2026-10-24, NOT_AVAILABLE, 4 seats left): seats alone would show it, but the status hides it (profile §11.1). The only Alternative keeps Morocco at other dates; no African trip fits the window.",
        [
            t(
                "Morocco from 20 to 24 October",
                {
                    "destinations": ["Morocco"],
                    "date_from": "2026-10-20",
                    "date_to": "2026-10-24",
                },
                ["rule:1", "D8", "ADR-0002", "glossary:Trap", "rule:2", "profile:§11"],
            )
        ],
    ),
    # ---------------- zero-results ----------------
    case(
        "zero-too-many-travelers",
        "zero-results",
        "No departure has 20 seats (most is 13). travelers is never relaxed: no Alternatives, and the 'nothing found' result names it (blocked_by travelers, max_seats 13) so the reply can suggest a smaller group.",
        [
            t(
                "we're a group of 20, anything for us?",
                {"travelers": 20},
                ["rule:2", "D3", "D8", "ADR-0004"],
            )
        ],
    ),
    case(
        "zero-beach-under-600",
        "zero-results",
        "Profile §10: no Beach Life departure is under €600. Alternatives: Beach Life cheapest first, or other trips under €600. Worded unlike the prompt's 'beach holiday'.",
        [
            t(
                "a beach trip for less than 600 euros",
                {"max_price": 600, "travel_types": ["Beach Life"]},
                ["rule:2", "D3", "D10", "ADR-0004", "profile:§10"],
            )
        ],
    ),
    case(
        "zero-japan-august",
        "zero-results",
        "Profile §10: no Japan departure starts in August 2027 in this export. Alternatives: Japan at the nearest dates, or Asia (same continent) in that window.",
        [
            t(
                "Japan in August 2027",
                {
                    "destinations": ["Japan"],
                    "date_from": "2027-08-01",
                    "date_to": "2027-08-31",
                    "date_mode": "start",
                },
                ["rule:2", "D1", "D3", "ADR-0004", "profile:§10"],
            )
        ],
    ),
    case(
        "zero-asia-5-days",
        "zero-results",
        "Profile §10 short-Asia query (max_days 5, said as a number now that 'short' means 3 days). No Asian trip is that short (Turkey maps to Europe, ADR-0005). Alternatives: Asia at the closest length, or 5-day trips elsewhere.",
        [
            t(
                "Asia, 5 days max",
                {"continents": ["Asia"], "max_days": 5},
                ["rule:2", "D3", "D5", "ADR-0004", "ADR-0005", "profile:§10"],
            )
        ],
    ),
    case(
        "zero-safari-under-1500",
        "zero-results",
        "Profile §10: no Safari departure is under €1,500. Alternatives: Safari cheapest first (two trips), or other trips under €1,500.",
        [
            t(
                "safari for no more than 1500 euros",
                {"max_price": 1500, "travel_types": ["Safari"]},
                ["rule:2", "D3", "D10", "ADR-0004", "profile:§10"],
            )
        ],
    ),
    case(
        "zero-none-found",
        "zero-results",
        "Every single relaxation is still empty (Japan in August 2027 under €1,000), so there are no Alternatives: the 'nothing found' result lists the filters to remove (dates, budget, destination).",
        [
            t(
                "Japan in August 2027 for under €1,000",
                {
                    "destinations": ["Japan"],
                    "date_from": "2027-08-01",
                    "date_to": "2027-08-31",
                    "date_mode": "start",
                    "max_price": 1000,
                },
                ["rule:2", "D3", "ADR-0004", "readme:bookable-even-when-zero"],
            )
        ],
    ),
    case(
        "zero-duplicate-skip",
        "zero-results",
        "Dropping the dates and dropping the budget both give only Japan, so the budget candidate is skipped as a duplicate and the destination candidate (Asia in March under €2,700) is the second Alternative (ADR-0004).",
        [
            t(
                "Japan in March 2027, max €2,700",
                {
                    "destinations": ["Japan"],
                    "date_from": "2027-03-01",
                    "date_to": "2027-03-31",
                    "date_mode": "start",
                    "max_price": 2700,
                },
                ["rule:2", "D3", "ADR-0004"],
            )
        ],
    ),
    # ---------------- faq ----------------
    case(
        "faq-flights",
        "faq",
        "FAQ question worded unlike the FAQ title; the state stays unchanged and answer_faq must return FAQ 1 (Are flights included?).",
        [t("do I have to book my own flights?", {}, ["D9", "D3"], faq=[1])],
    ),
    case(
        "faq-currency-peru",
        "faq",
        "Destination FAQ asked from the Peru page state; the state stays unchanged and answer_faq must return FAQ 48.",
        [
            t(
                "What currency do they use in Peru?",
                {"text": "Peru"},
                ["D9", "rule:3"],
                faq=[48],
            )
        ],
        page={"text": "Peru"},
    ),
    case(
        "faq-cancel-booking",
        "faq",
        "General FAQ with page filters set; the state stays unchanged and answer_faq must return FAQ 4 (Can I cancel my booking?).",
        [
            t(
                "Can I cancel my booking if my plans change?",
                {"destinations": ["Morocco"], **NOV},
                ["D9", "rule:3"],
                faq=[4],
            )
        ],
        page={"destinations": ["Morocco"], **NOV},
    ),
    case(
        "faq-no-coverage",
        "faq",
        "No FAQ covers Japan's weather (profile §8). answer_faq still returns its best matches, so the reply must check the FAQs and cite none, without answering from general knowledge (Decision 9). The state stays unchanged.",
        [
            t(
                "what's the weather like in Japan in January?",
                {"destinations": ["Japan"]},
                ["D9", "profile:§8", "rule:5"],
                no_faq=True,
            )
        ],
        page={"destinations": ["Japan"]},
    ),
    # ---------------- robustness ----------------
    case(
        "robust-typos",
        "robustness",
        "Typo-heavy message: 'japn' is Japan, 'decembr' a vague December (start), '2 peple' travelers 2. Japan's only December departures are NOT_AVAILABLE (2-4) or SOLD_OUT (2-5), so strict results are empty and the Alternatives apply.",
        [
            t(
                "trip to japn in decembr for 2 peple",
                {"destinations": ["Japan"], **DEC, "travelers": 2},
                ["D1", "D8", "readme:refine-natural-language"],
            )
        ],
    ),
    case(
        "robust-italian",
        "robustness",
        "Italian message, structured fields only: Morocco, a vague November (start), max_price 1000. The reply should be in Italian (not scored).",
        [
            t(
                "Vorrei andare in Marocco a novembre, massimo 1000 euro",
                {"destinations": ["Morocco"], **NOV, "max_price": 1000},
                ["D1", "readme:refine-natural-language"],
            )
        ],
    ),
    case(
        "robust-off-topic",
        "robustness",
        "Off-topic request: the state stays exactly the page state and the results are unchanged.",
        [
            t(
                "can you write me a poem about cats?",
                {"text": "Peru"},
                ["rule:3", "rule:5"],
            )
        ],
        page={"text": "Peru"},
    ),
    case(
        "robust-contradiction-peru-3-days",
        "robustness",
        "Contradictory constraints: Peru's only trip is 12 days. Strict results are empty; the one Alternative keeps Peru and changes the duration. The label quotes the duration as the model sets it ('up to 3 days' or '3 to 3 days'), so the turn checks the Alternative, not the label. Expected state sets max_days only; a model that also sets min_days 3 misses state_exact.",
        [
            t(
                "a 3-day trip to Peru",
                {"destinations": ["Peru"], "max_days": 3},
                ["rule:2", "D3", "ADR-0004"],
                labels=False,
            )
        ],
    ),
    case(
        "robust-warm-cheap",
        "robustness",
        "Ambiguous wish. Climate is not in the data (profile §9), so the model picks warm places itself; only the budget is scored: 'not too expensive' is max_price 500 (Vague amount). The three Northern Lights trips (Iceland, Swedish Lapland, Canada) must not appear.",
        [
            t(
                "somewhere warm, not too expensive",
                {"max_price": 500},
                ["glossary:Vague amount", "profile:§9"],
                exclude=NORTHERN_LIGHTS,
                labels=False,
                scored=["max_price"],
            )
        ],
        tags=["judgement"],
    ),
]


def culture_lists(state: SearchState, ids: list[int]) -> tuple[list[int], list[int]]:
    inc = [i for i in ids if C.get_trip(i).moods["culture"] >= 80]
    hard = state.model_copy(update={"moods": {}})
    matching = {h.trip.id for h in search(hard, C, T, limit=100).hits}
    exc = sorted(t.id for t in C.trips if t.id not in matching)[:4]
    return inc, exc


def build_turn(spec: dict) -> dict:
    state = SearchState.model_validate(spec["state"])
    r = search(state, C, T)
    ids = [h.trip.id for h in r.hits]
    out: dict = {"message": spec["msg"], "expected_state": spec["state"]}
    judged = spec["scored"] is not None
    inc, exc = spec["include"], spec["exclude"]
    if inc == "CULTURE":
        inc, exc = culture_lists(state, ids)
    if inc is not None:
        missing = set(inc) - set(ids)
        bad = set(exc) & set(ids)
        assert not missing and not bad, (spec["msg"], ids, missing, bad)
        out["must_include"] = inc
    elif not judged:
        out["expected_trip_ids"] = ids
    if exc:
        assert not set(exc) & set(ids) or judged, (spec["msg"], ids, exc)
        out["must_not_include"] = exc
    out["expected_labels"] = (
        [a.label for a in r.alternatives] if spec["labels"] else None
    )
    if not judged:
        out["expected_alternatives"] = [
            {
                "relaxed": a.relaxed.value,
                "kept": [k.value for k in a.kept],
                "trip_ids": [h.trip.id for h in a.hits],
            }
            for a in r.alternatives
        ]
        if r.no_results is not None:
            nr = r.no_results
            out["expected_no_results"] = {
                "blocked_by": nr.blocked_by,
                "max_seats": nr.max_seats,
                "suggest_remove": [s.value for s in nr.suggest_remove],
            }
    if spec["faq"]:
        out["expected_faq_ids"] = spec["faq"]
    if spec["no_faq"]:
        out["expect_no_faq"] = True
    if judged:
        out["scored_fields"] = spec["scored"]
    out["rule_refs"] = spec["refs"]
    if DRY:
        alts = [(a.label, [h.trip.id for h in a.hits]) for a in r.alternatives]
        logger.info(
            "  %-54r ids=%s alts=%s nr=%s", spec["msg"][:50], ids, alts, r.no_results
        )
    return out


SMOKE_WHY = {
    "safari-group": "'safari' is the travel type's own name, the prompt's example",
    "zero-safari-under-1500": "'safari' is the travel type's own name, the prompt's example",
    "long-weekend-europe": "the prompt quotes 'a long weekend'",
    "cultural-pair-private-room": "the prompt quotes 'cultural' as a mood word",
    "switch-destination": "'Latin America' is in the prompt's region list",
}
for c in CASES:
    if c["id"] in SMOKE_WHY:
        c["tags"] = [*c["tags"], "smoke"]
        c["notes"] += f" Smoke: {SMOKE_WHY[c['id']]}."


def main() -> None:
    """Compute every turn's expectations and write `evals/cases.json`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cases = []
    for c in CASES:
        if DRY:
            logger.info(c["id"])
        entry = {"id": c["id"], "category": c["category"], "notes": c["notes"]}
        if c["tags"]:
            entry["tags"] = c["tags"]
        entry["page_state"] = c["page"]
        entry["turns"] = [build_turn(s) for s in c["turns"]]
        cases.append(entry)
    if DRY:
        return
    (REPO_ROOT / "evals" / "cases.json").write_text(
        json.dumps({"cases": cases}, ensure_ascii=False, indent=2) + "\n", "utf-8"
    )
    logger.info("%d cases written", len(cases))


if __name__ == "__main__":
    main()
