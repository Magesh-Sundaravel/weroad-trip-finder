# Data profile: `data/trips.json` and `data/faqs.json`

Profiled read-only with throwaway Python. "Bookable" = product rule 1 as of Demo today (2026-10-16): `salesStatus` not in {SOLD_OUT, NOT_AVAILABLE, WAITING_LIST} AND `seatsLeft > 0` (Decision 8, ADR-0002). Prices, dates, seats, ratings and moods are synthetic (export notes). **Each trip carries only its 10 nearest upcoming departures** (export notes), so "no departures after date X" describes this export, not what WeRoad runs.

## 1. Schema
Top level: `market`, `site`, `language`, `currency` (EUR), `exportedAt` (2026-10-16), `notes`, `travels[]`.

**Trip** (50; nulls noted):

| Field | Type | Example |
|---|---|---|
| `id` / `slug` / `url` / `title` | int / str | `1`, `italy-express-naples-amalfi-coast` |
| `destination` | str, 50 distinct | `Italy` |
| `continent` | str, **null in 15** | `Europe` |
| `destinationLabel` | str | `Naples & Amalfi`, `Bali` |
| `numberOfDays` | int | `5` |
| `startingPlace` / `endingPlace` | str | `Naples` |
| `arrivalAirport` | `{code, city}` | `{NAP, Nápoli}` |
| `travelStyle` | str | `Classic` |
| `travelTypes` | list[str] (1–4) | `["City Escape","Standard"]` |
| `moods` / `physicalRating` | 5 ints / `LOW`,`MEDIUM`,`HIGH` | `{party:30, relax:13, nature:30, culture:48, history:47}` / `LOW` |
| `shortDescription` / `description` | str (short null in 11) / str 319–1650 chars | prose |
| `rating` | `{value, count}`, **null in 5** | `{4.6, 2219}` |
| `itinerary` | list of `{day, title, nights, highlights[]}` | see §7 |
| `tours` | list of 10 departures | |

**Departure** (`tours[]`):

| Field | Type | Example |
|---|---|---|
| `id` | str `"<trip>-<n>"` | `"1-1"` |
| `startingDate` / `endingDate` | ISO date | `2026-10-21` / `2026-10-25` |
| `priceEur` / `basePriceEur` | int / int, **null in 425** | `669` / `749` |
| `salesStatus` | enum, 7 values | `NOT_AVAILABLE` |
| `maxPax` / `paxBooked` / `seatsLeft` | int | `12` / `12` / `0` |
| `isConfirmed` / `privateRoomBookable` / `isWomenOnly` | bool | `true` / `true` / `false` |
| `ageBand` | `18-25`, `25-35`, `25-49` | `25-35` |

## 2. Counts, `salesStatus` and bookability
50 trips, 500 departures, exactly 10 per trip. `endingDate − startingDate + 1 == numberOfDays` for all 500.

| Status | All | Bookable | Why not |
|---|---|---|---|
| PLANNED | 126 | 126 | |
| ALMOST_CONFIRMED | 92 | 92 | |
| CONFIRMED | 87 | 87 | |
| ALMOST_FULL | 26 | 25 | 1 started 2026-10-15 |
| WAITING_LIST | 4 | 0 | hidden (decision 8); all `seatsLeft = 0` |
| SOLD_OUT | 10 | 0 | |
| NOT_AVAILABLE | 155 | 0 | 129 have `seatsLeft > 0` (125 in the future) |
| **Total** | **500** | **330 (66%)** | 170 hidden |

- Every trip keeps at least 1 bookable departure (Italy only 1; 29 trips have 7+). Of the 330, 218 are not `isConfirmed` (PLANNED, ALMOST_CONFIRMED) and 116 are.
- `seatsLeft` by status: PLANNED 8–13, ALMOST_CONFIRMED 5–9, CONFIRMED 2–7, ALMOST_FULL 1–3. Waiting list (hidden): Japan 10-30, Peru 10-26, Hungary 10-17 (€299), Australia 10-27.

## 3. Dates
Starts run 2026-10-12 to 2027-09-29 (last end date 2027-10-07). **5 start before Demo today** (4 NOT_AVAILABLE, 1 ALMOST_FULL); none start on it. Bookable starts per month: Oct 9, Nov 34, Dec 78, Jan 74, Feb 29, Mar 30, Apr 16, May 19, Jun 26, Jul 9, **Aug 4, Sep 2**. The thin tail is mostly the 10-departure cap in the export, not real supply.

## 4. Price and duration
- `priceEur`: €239–4,959 (median €1,309), total trip price, €80–453/day. `basePriceEur` is the pre-discount price: set on 75 departures (37 bookable), always above `priceEur`, discount 6–17%. Null means no discount. Filter and show `priceEur`; `basePriceEur` only as the strikethrough.
- `numberOfDays`: 3–15. By count: 3 days 11 trips (weekends), 5 days 6, 8 days 5, 9 days 6, 12 days 4, 13 days 7.

## 5. Categorical values (trips per value)
- **continent**: Europe 14, America 9, Asia 8, Africa 3, Oceania 1, **null 15** (Denmark, Dominican Rep., Egypt, Iceland, Indonesia, Latvia, Madagascar, Morocco, Philippines, Puerto Rico, Sweden, Thailand, Tunisia, Turkey, Vietnam). A strict "Africa" filter finds 3 of 7 African trips. "America" merges North and South.
- **destination**: 50 values, 1 trip each. **travelStyle**: Classic 49, Backpack 1 (Tanzania). **physicalRating**: MEDIUM 25, LOW 21, HIGH 4.
- **travelTypes** (17; counts add to >50): 360° 22, City Escape 15, Standard 13, Beach Life 5, Active 5, Trekking & Hiking 5, Art & Culture 4, On the road 4, History 3, Expedition 3, Northern Lights 3, Special events 2, Local traditions 2, Safari 2, Relax & Wellbeing 1, Multi country 1, 4x4 1. It mixes formats (360°, City Escape, Standard) with themes; "Standard" means nothing to a user.
- **ageBand** (departures / trips): 25-49 337 / 50, 25-35 148 / 27, 18-25 15 / 9. It varies per departure (28 trips have 2 or 3 bands).
- `isWomenOnly` false 500/500; `privateRoomBookable` true 370; `maxPax` 12–16.

## 6. Moods
Per-trip (not per-departure) integer scores 0–100 for `party`, `relax`, `nature`, `culture`, `history`, on all 50 trips. They are independent, not a distribution. Mean (range): party 33 (2–100), relax 33 (0–94), nature 58 (4–100), culture 60 (11–100), history 45 (1–100).
- Relax ≥ 60 matches only 7 trips: Denmark 94, Switzerland 85, Maldives 83, Cabo Verde 80, Latvia 71, Portugal/Madeira 68, Poland 65. Six are `LOW` physical.
- Scores are noisy: Latvia ("Sauna Rituals", Relax & Wellbeing) has party = 100. They loosely track `travelTypes` (Beach Life: nature 83, relax 57; Trekking: relax 25).

## 7. Itinerary and "cooking class"
392 day entries, each `{day, title, nights (null on the last day), highlights[]}`; highlights are short phrases. The itinerary has fewer entries than `numberOfDays` for 11 trips (Costa Rica: 13 days, 10 entries).

A `cook` keyword search over itinerary, title and descriptions finds 5 trips. It works by text match only; there is no activity tag.

| Trip | Match | Text |
|---|---|---|
| Costa Rica 360° | itinerary only | "Kayaking and a cooking class" |
| Thailand 360° | itinerary only | "Nature and Thai cooking class" |
| Madagascar 360° | itinerary only | "Cooking like the Malagasy" |
| Bali 360° | title + description | title "…& a Balinese Cooking Class"; highlight "Cooking in Bongkasa, free afternoon" has no word "class" |
| India & Rajasthan | description + highlight | "Forts, observatory and a cooking show": a show, not a class (false positive) |

So the itinerary must be searched, not just the title, and "cooking class" needs synonyms (cooking, cook, show).

## 8. FAQs
50 FAQs: 15 general (payments, cancellation, refunds, flights, rooms, accommodation, group, leader, "Open to book" status) and 35 destination-scoped. Fields: `id, scope, destination (null if general), title, body, url` (all Zendesk).

Destination FAQs are **one topic per destination**: currency 18, weather 5, internet/SIM 4, tipping 4, plugs 4. There is no "weather in Japan" FAQ. **15 trip destinations have none**: Portugal, Puerto Rico, Romania, Slovenia, South Africa, Spain, Sweden, Switzerland, Tanzania, Thailand, Tunisia, Turkey, United States, Uzbekistan, Vietnam. Every FAQ destination matches a trip destination exactly.

## 9. What can be filtered and what needs text

| Structured filter | Fuzzy or text only | Not in the data |
|---|---|---|
| destination, `numberOfDays`, `priceEur`, start/end dates, `seatsLeft`, `ageBand`, `travelTypes`, `physicalRating`, `isConfirmed`, `privateRoomBookable`, `rating` | activities (cooking, snorkelling, wine), place aliases (Bali, Madeira, Patagonia), vibe via `moods` (thresholds are judgement), "weekend" (≤3 days), food, events (Christmas markets) | women-only (all false), climate or best season, family/kids, visa, accommodation level |

`continent` is structured but 30% null; derive it in code.

## 10. Five realistic zero-result queries (strict, bookable only)

Dates follow Decision 1: "19–24 October" is `fit` (start ≥ 19 Oct and end ≤ 24 Oct, 2026); "August 2027" is vague, so `start`. "Beach" and "safari" are canonical travel types, so they set `travel_types` (decision 10), not `text`. Alternatives are ranked by the default sort (decision 3) unless the relaxation defines its own ranking.

| Query | Why 0 | Alternatives (Decision 3) |
|---|---|---|
| Cooking class, 19–24 Oct (`fit`) | No departure fits the window at all. Iceland (10-20, €1,599) and Denmark (10-24, €339) start inside it but end 10-27 and 10-26. The cooking trips are 8–14 days, longer than the 6-day window | **A. Keep cooking, change dates** (nearest to the window): Madagascar 10-30 €1,799 (ALMOST_FULL); Japan 11-04 €3,209 (ALMOST_FULL); Mexico 11-08 €2,049. Japan and Mexico are weak text matches: the terms match by prefix, so "class" matches "classic" and "show" matches "show you", and the dates ranking ignores text score. Thailand 11-14 and Costa Rica 12-01, the real cooking trips, come after them. **B. Keep 19–24 Oct, drop cooking**: empty in this export (no bookable departure fits the window), so only A is returned |
| Beach holiday under €600 (`travel_types` = Beach Life, `max_price` = 600) | Cheapest Beach Life departure is €1,059 | **A. Keep beach, change budget** (cheapest first): Albania 2027-06-23 €1,059; Cabo Verde 2027-02-21 €1,089 (ALMOST_FULL); Dominican Rep. 2026-12-19 €1,229 (ALMOST_CONFIRMED). **B. Keep under €600, drop beach** (default sort): Greece 3d 2026-10-17 €299 (ALMOST_FULL); Denmark 3d 2026-10-24 €339 (ALMOST_FULL); Poland 3d 2026-10-31 €299 (CONFIRMED; city weekends; cheapest overall is Tunisia €239) |
| Japan in August 2027 (`start`) | No Japan departure after 2027-03-15 in this export (cap of 10 per trip) | **A. Keep Japan, change dates** (nearest to August 2027): 2027-03-15 €2,799 (CONFIRMED); 2027-02-22 €2,839. **B. Keep August 2027, change destination** (same continent, Asia): Uzbekistan 9d 2027-08-22 €1,479 (PLANNED), the only Asian departure in August 2027. The agent must say "none in our data", not "Japan doesn't run in August" |
| Short trip (≤5 days) in Asia (`max_days` = 5, continent = Asia) | Shortest `continent=Asia` trip is 7 days (Maldives). The null-`continent` Asian trips are 8–13 days (Vietnam, Thailand, Bali, Philippines). Turkey (Istanbul Express, 5d) is mapped to Europe (ADR-0005), so it does not count | **A. Keep Asia, change duration** (closest length first): Maldives 7d 2026-12-29 €1,609; Maldives 7d 2027-01-06 €1,409. **B. Keep ≤5 days, drop the continent** (default sort): Greece 3d 2026-10-17 €299; Denmark 3d 2026-10-24 €339; Romania 5d 2026-10-25 €719 |
| Safari under €1,500 (`travel_types` = Safari, `max_price` = 1500) | Cheapest Safari departure is €2,979 (South Africa 2027-05-14); Tanzania €3,329 | **A. Keep safari, change budget** (cheapest first): South Africa 13d 2027-05-14 €2,979 (then 2027-06-09 €3,049); Tanzania 10d 2027-05-11 €3,329. Only two Safari trips are bookable, so A has two hits. **B. Keep under €1,500, drop safari** (default sort): Greece 3d 2026-10-17 €299; Denmark 3d 2026-10-24 €339; Romania 5d 2026-10-25 €719 (earlier start than Poland 10-31) |

## 11. Data quality and surprises
1. **`seatsLeft > 0` is not enough**: 129 NOT_AVAILABLE departures have seats. Status must be checked (rule 1).
2. **Seat arithmetic broken**: `maxPax − paxBooked ≠ seatsLeft` in 315 of 500 departures. Trust `seatsLeft`; don't derive seats.
3. `continent` null for 15 trips; `shortDescription` null for 11; `rating` null for 5. All ratings are 4.5–5.0, so they barely discriminate.
4. **Same-date departures**: 13 (trip, start date) pairs occur twice with different `ageBand`, status and price. Key on the departure `id`, never the date.
5. **Destination ≠ what users say**: Bali → Indonesia, Madeira → Portugal, Patagonia → Argentina, Galápagos → Ecuador, Budapest → Hungary, Dublin → Ireland. Also "Cape Verde" vs `Cabo Verde`, "South Korea" vs `Korea`. `destinationLabel` helps but is not canonical.
6. **Multi-city and multi-country**: 9 trips end elsewhere than they start. Guatemala covers Belize, Slovenia ends in Zagreb, and the "Switzerland" trip is Geneva & Annecy (France).
7. Source typos ("Bioluminiscent", "Edmont", "Cayo Caulker"); `travelStyle` has no signal; Dec–Jan holds 152 of 330 bookable departures.

## 12. Proposed `SearchState` (supported by the data)
**Page** = initial value from the search page; **LLM** = filled from user text; `Page?` = if the page offers it. Both can refine later.

| Field | Type | Maps to | Source |
|---|---|---|---|
| `text` | str \| null | keyword/semantic over title, descriptions, itinerary | Page, LLM |
| `destinations` | list[str] | `destination` (alias resolved) | Page, LLM |
| `continents` | list[str] | `continent`, filled from a country map | LLM |
| `date_from`, `date_to` | date | per `date_mode`; year = next occurrence on or after Demo today | Page, LLM |
| `date_mode` | enum `fit` \| `start` (default `fit`) | `fit`: `startingDate ≥ date_from` AND `endingDate ≤ date_to`; `start`: only `startingDate` in the window | LLM |
| `min_days`, `max_days` | int | `numberOfDays` | Page?, LLM |
| `min_price`, `max_price` | int | `priceEur` | Page?, LLM |
| `travelers` | int | `seatsLeft >= n` (strict, no exemptions; decision 8; never relaxed, decision 3) | LLM |
| `travel_types` | list[str] | `travelTypes` (17 values) | Page?, LLM |
| `age_bands` | list[str] | departure `ageBand` (age → bands in code; "25" fits two bands) | LLM |
| `max_physical` | enum | `physicalRating` | LLM |
| `moods` | dict[mood → min score] | `moods` | LLM |
| `confirmed_only`, `private_room` | bool | `isConfirmed`, `privateRoomBookable` | LLM |
| `sort` | enum (price, date, rating) | explicit order; if unset, match score then earliest bookable departure (decision 3) | LLM |

Rule 1 and Demo today are always on, never in the state. Alternatives returned are output, not input. The page's filter set isn't in the repo; Decision 4 assumes `text`, `date_from`/`date_to`, `destinations`, `max_price`, `min_days`/`max_days`.

## 13. Tools
| Tool | Inputs | Returns |
|---|---|---|
| `update_search_state` | `patch` (partial `SearchState`, plus fields to clear) | the new full state |
| `search_trips` | `state`, `limit` | trips with bookable departures, `alternatives: [{label, kept, changed, trips}]` (empty unless strict search found nothing), count |
| `get_trip_details` | `trip_id` | description, itinerary, moods, rating, all bookable departures |
| `answer_faq` | `question`, optional `destination` | up to 3 FAQs (title, body, url), or "no coverage" |

`update_search_state` interpretation rule: if a user phrase matches one of the 17 canonical travel types (e.g. "safari" → Safari, "beach" → Beach Life), set `travel_types`; otherwise put it in `text`.

Destinations and types (50 and 17 values) fit in the system prompt, so no `list_facets`. No booking tool.

## 14. Who interprets what
| LLM (intent) | Code (deterministic) |
|---|---|
| "relaxing" → `moods.relax` + `max_physical=LOW` (only 7 trips ≥ 60); "adventurous" → types Active/Trekking/Expedition/Safari, `nature` | Rule 1; date, price, duration, seats, age-band filters; ordering |
| Activity phrases → `text` ("cooking class" → cook/cooking/show) | Alias resolution against the canonical destination list, then validation |
| Place aliases (Bali, Madeira) → destination | Relaxation: alternatives and labels |
| Relative dates ("next weekend") → ISO, given Demo today | Mood thresholds (named levels → numbers) |
| "cheap", "short" → numbers | Continent from a country map; age → `ageBand` |
| Travel types: a phrase that matches one of the 17 canonical types ("safari" → Safari, "beach" → Beach Life) → `travel_types`; anything else → `text` | |
| Add vs replace ("forget Japan"); FAQ intent; explaining alternatives | FAQ retrieval and the "no coverage" case |

## Decisions

1. **Date semantics.** New `SearchState` field `date_mode`, set by the LLM:
   - `fit` (default when the user gives exact days, e.g. "I only have 19–24 October"): departure `startingDate >= date_from` AND `endingDate <= date_to`.
   - `start` (vague dates, e.g. "sometime in October"): only `startingDate` must fall in the window.
   Year: the next occurrence on or after Demo today.
   Why: a trip that runs past the user's free days is useless to them; vague dates shouldn't exclude trips that end a few days later.

2. **Text matching.** Keyword matching plus LLM-supplied synonyms over title, short description, description and itinerary highlights. No embeddings.
   Why: 50 documents, no extra dependency, deterministic and testable.

3. **Relaxation (zero results).** Relaxing a constraint means dropping it and ranking by distance to it. Relax one constraint at a time, never chained. Candidates in priority order (dates, budget, duration, text, moods, destination):
   - dates → nearest departure to the window
   - budget → cheapest first; the label shows the real price
   - duration → closest length first
   - text, travel types, moods → dropped
   - destination → same continent
   - continent → dropped
   Run them in that order and return the first 2 that produce results, as separate labelled alternatives ("Keep X, change Y"). Skip a candidate if its trip IDs are identical to an earlier alternative's. Rule 1 is never relaxed, and neither is `travelers`: if it causes zero results, the "nothing found" message names it ("no departure has N seats left; try a smaller group"). If nothing produces results, say so and suggest which filter to remove.
   Ranking: the state's `sort` if set, otherwise match score, then earliest bookable departure. This applies to strict results and to every alternative, unless the relaxation defines its own ranking (dates, budget, duration above).
   Why: when two constraints conflict (e.g. cooking trips are 8–14 days, the window is 6), the user should choose which one to keep. A chained relaxation guesses wrong. Dropping a constraint and ranking by distance needs no tuned amounts and always shows the real value.

4. **Page filters (assumption).** The page's real filter set is not in the repo. Assume the page sends `text`, `date_from`/`date_to`, `destinations`, `max_price`, `min_days`/`max_days`. Everything else comes from the conversation.
   Why: these are the usual filters on a travel search page; adding a real one later is a single `SearchState` field.

5. **Continent nulls.** Fill them from a static country→continent map at load time. Recorded in ADR-0005.

6. **Moods.** A ranking signal with a loose threshold, not a hard filter.
   Why: mood scores are randomly perturbed (synthetic data note).

7. **Result unit.** One card per trip, with its bookable departures nested under it.

8. **Thin departures.**
   - A departure is bookable only if `salesStatus` is not in {SOLD_OUT, NOT_AVAILABLE, WAITING_LIST} AND `seatsLeft > 0`. Waiting-list departures are hidden.
   - `travelers = n` means a strict `seatsLeft >= n`. No exemptions.
   - ALMOST_FULL departures are shown with an "only N seats left" label and ranked normally.
   Why: the requirement says sold-out is never shown; a waiting-list place is not a seat and shows the user a dead end.

9. **FAQ scope.** Answer only from the 50 FAQs; otherwise return "no coverage". No general knowledge.
   Why: grounded, testable, no hallucinated policy.

10. **Interpretation of travel types.** If a user phrase matches one of the 17 canonical travel types (e.g. "safari" → Safari, "beach" → Beach Life), set `travel_types`; otherwise put it in `text`.
    Why: a travel type is a structured, exact filter; free text also matches itineraries ("safari in Chitwan" in Nepal).
