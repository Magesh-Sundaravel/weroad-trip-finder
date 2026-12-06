# Data profile: `data/trips.json` and `data/faqs.json`

Profiled read-only with throwaway Python. "Bookable" = product rule 1 as of Demo today (2026-10-16). Prices, dates, seats, ratings and moods are synthetic (export notes). **Each trip carries only its 10 nearest upcoming departures** (export notes), so "no departures after date X" describes this export, not what WeRoad runs.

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
| WAITING_LIST | 4 | 4 | all `seatsLeft = 0`, shown and labelled |
| SOLD_OUT | 10 | 0 | |
| NOT_AVAILABLE | 155 | 0 | 129 have `seatsLeft > 0` (125 in the future) |
| **Total** | **500** | **334 (67%)** | 166 hidden |

- Every trip keeps at least 1 bookable departure (Italy only 1; 31 trips have 7+). Of the 334, 218 are not `isConfirmed` (PLANNED, ALMOST_CONFIRMED) and 116 are.
- `seatsLeft` by status: PLANNED 8–13, ALMOST_CONFIRMED 5–9, CONFIRMED 2–7, ALMOST_FULL 1–3. Waiting list: Japan 10-30, Peru 10-26, Hungary 10-17 (€299), Australia 10-27.

## 3. Dates
Starts run 2026-10-12 to 2027-09-29 (last end date 2027-10-07). **5 start before Demo today** (4 NOT_AVAILABLE, 1 ALMOST_FULL); none start on it. Bookable starts per month: Oct 13, Nov 34, Dec 78, Jan 74, Feb 29, Mar 30, Apr 16, May 19, Jun 26, Jul 9, **Aug 4, Sep 2**. The thin tail is mostly the 10-departure cap in the export, not real supply.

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

| Query | Why 0 | Closest real options |
|---|---|---|
| Cooking class, 19–24 Oct | No cooking trip starts in the window. Only Iceland (10-20, €1,599) and Denmark (10-24, €339) start then | Madagascar 10-30 €1,799 (ALMOST_FULL); Thailand 11-14 €1,519; India 12-03 €1,209; Bali 2027-01-03 €939 |
| Beach holiday under €600 | Cheapest Beach Life departure is €1,059 | Albania €1,059, Cabo Verde €1,089, Dominican Rep. €1,229. Under €600 exists only as city weekends (Tunisia €239) |
| Japan in August 2027 | No Japan departure after 2027-03-15 in this export (cap of 10 per trip) | Japan 2027-03-15 CONFIRMED, Jan–Feb departures. The agent must say "none in our data", not "Japan doesn't run in August" |
| Short trip (≤5 days) in Asia | Shortest `continent=Asia` trip is 7 days (Maldives). The null-`continent` Asian trips are 8–13 days (Vietnam, Thailand, Bali, Philippines) | Maldives 7d; Istanbul Express 5d (Turkey, continent null, borderline Asia) |
| Safari under €1,500 | Cheapest safari departure is €2,979 (South Africa 2027-05-14); Tanzania €3,329 | The same trips; relax budget (about 2× the ask) |

## 11. Data quality and surprises
1. **`seatsLeft > 0` is not enough**: 129 NOT_AVAILABLE departures have seats. Status must be checked (rule 1).
2. **Seat arithmetic broken**: `maxPax − paxBooked ≠ seatsLeft` in 315 of 500 departures. Trust `seatsLeft`; don't derive seats.
3. `continent` null for 15 trips; `shortDescription` null for 11; `rating` null for 5. All ratings are 4.5–5.0, so they barely discriminate.
4. **Same-date departures**: 13 (trip, start date) pairs occur twice with different `ageBand`, status and price. Key on the departure `id`, never the date.
5. **Destination ≠ what users say**: Bali → Indonesia, Madeira → Portugal, Patagonia → Argentina, Galápagos → Ecuador, Budapest → Hungary, Dublin → Ireland. Also "Cape Verde" vs `Cabo Verde`, "South Korea" vs `Korea`. `destinationLabel` helps but is not canonical.
6. **Multi-city and multi-country**: 9 trips end elsewhere than they start. Guatemala covers Belize, Slovenia ends in Zagreb, and the "Switzerland" trip is Geneva & Annecy (France).
7. Source typos ("Bioluminiscent", "Edmont", "Cayo Caulker"); `travelStyle` has no signal; Dec–Jan holds 152 of 334 bookable departures.

## 12. Proposed `SearchState` (supported by the data)
**Page** = initial value from the search page; **LLM** = filled from user text; `Page?` = if the page offers it. Both can refine later.

| Field | Type | Maps to | Source |
|---|---|---|---|
| `text` | str \| null | keyword/semantic over title, descriptions, itinerary | Page, LLM |
| `destinations` | list[str] | `destination` (alias resolved) | Page, LLM |
| `continents` | list[str] | `continent`, filled from a country map | LLM |
| `date_from`, `date_to` | date | departure `startingDate` | Page, LLM |
| `min_days`, `max_days` | int | `numberOfDays` | Page?, LLM |
| `min_price`, `max_price` | int | `priceEur` | Page?, LLM |
| `travelers` | int | `seatsLeft ≥ n` (waiting-list departures exempt, they have 0; see Q8) | LLM |
| `travel_types` | list[str] | `travelTypes` (17 values) | Page?, LLM |
| `age_bands` | list[str] | departure `ageBand` (age → bands in code; "25" fits two bands) | LLM |
| `max_physical` | enum | `physicalRating` | LLM |
| `moods` | dict[mood → min score] | `moods` | LLM |
| `confirmed_only`, `private_room` | bool | `isConfirmed`, `privateRoomBookable` | LLM |
| `sort` | enum (price, date, rating) | derived | LLM |

Rule 1 and Demo today are always on, never in the state. Relaxations applied are output, not input. The page's filter set isn't in the repo (Q4).

## 13. Tools
| Tool | Inputs | Returns |
|---|---|---|
| `update_search_state` | `patch` (partial `SearchState`, plus fields to clear) | the new full state |
| `search_trips` | `state`, `limit` | trips with bookable departures, relaxation log, count |
| `get_trip_details` | `trip_id` | description, itinerary, moods, rating, all bookable departures |
| `answer_faq` | `question`, optional `destination` | up to 3 FAQs (title, body, url), or "no coverage" |

Destinations and types (50 and 17 values) fit in the system prompt, so no `list_facets`. No booking tool.

## 14. Who interprets what
| LLM (intent) | Code (deterministic) |
|---|---|
| "relaxing" → `moods.relax` + `max_physical=LOW` (only 7 trips ≥ 60); "adventurous" → types Active/Trekking/Expedition/Safari, `nature` | Rule 1; date, price, duration, seats, age-band filters; ordering |
| Activity phrases → `text` ("cooking class" → cook/cooking/show) | Alias resolution against the canonical destination list, then validation |
| Place aliases (Bali, Madeira) → destination | Relaxation order and log |
| Relative dates ("next weekend") → ISO, given Demo today | Mood thresholds (named levels → numbers) |
| "cheap", "short" → numbers | Continent from a country map; age → `ageBand` |
| Add vs replace ("forget Japan"); FAQ intent; explaining relaxations | FAQ retrieval and the "no coverage" case |

## Open questions (decide before design)
1. **Date semantics**: must the departure *start* in the window, or the whole trip fit? (Changes Q1 in §10.) Which year for "19–24 October"? I assume 2026.
2. **Text matching**: keyword plus LLM synonyms over title, description and itinerary (50 docs), or embeddings? I recommend the former, with no extra dependency.
3. **Relaxation order** (rule 2). Suggested: dates (widen) → budget → duration → interests/text → moods → destination or continent last. How far forward may dates relax, given the 10-departure cap? Never rule 1.
4. **Which filters does the search page offer**, in what shape? Needed for the initial `SearchState`.
5. **Continent nulls**: derive from a static country map (recommended, record in an ADR), or treat as unknown?
6. **Moods**: hard threshold or ranking signal? Given the noise, I recommend ranking plus a loose threshold.
7. **Result unit**: one card per trip with its next departures nested (recommended, 50 trips), or per departure?
8. **Thin departures**: rank waiting list last? Does `travelers` exclude low-seat (ALMOST_FULL, 1–3) and waiting-list (0) departures, or show them with a warning?
9. **FAQ scope**: answer only from the 50 FAQs and say "no coverage" otherwise (fits rule 5), or allow general knowledge (e.g. weather)?
