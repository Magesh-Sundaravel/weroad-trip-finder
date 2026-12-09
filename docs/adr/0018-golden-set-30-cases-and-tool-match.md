# 0018. Golden set cut to 30 cases; `tool_match` score

## Context
The 45-case set (65 turns) cost about $0.06 and 6.5 minutes per run, and 12 cases were smoke-tagged phrasings the prompt quotes, which carry little signal. Nothing checked which tool the model called except `answer_faq` on FAQ turns, and `get_trip_details` had no case at all. Evidence from run `claude-haiku-5-5-v8-1ddc18c-20261208T225239Z` (Langfuse tool spans): 58 turns called `update_search_state` once, 5 FAQ turns called only `answer_faq`, 1 turn called no tool, 1 turn called `update_search_state` twice.

## Decision
- New score `tool_match`: the set of tools called in a turn must equal the expected set. Derived: `answer_faq` for FAQ turns, else `update_search_state`; a turn sets `expected_tools` when the prompt asks for more, and `check_tools: false` skips it. The off-topic turn is skipped: the prompt says what to reply, not which tool to call, so one run's behaviour is not encoded as an expectation.
- Two cases for `get_trip_details` (`trip-details-itinerary`, `trip-details-other-dates`). Their expected tools are `update_search_state` and `get_trip_details`: the history holds text only, so the model has no trip id until a search runs this turn.
- The set is 30 cases (28 kept, 2 new), still every category, every product rule and README requirement, at least 8 multi-turn and 8 zero-result cases (enforced by `test_golden_cases.py`).
- Run metadata records `cases` and `cases_hash`; `eval-runner` compares only runs with the same hash.

Dropped (17): `page-asia-best-rated`, `many-filters`, `long-weekend-europe`, `physical-asia`, `short-cheap-europe`, `type-wellness`, `cultural-pair-private-room`, `safari-group`, `simple-destination`, `replace-budget`, `remove-destination`, `zero-beach-under-600`, `zero-asia-5-days`, `zero-none-found`, `zero-duplicate-skip`, `faq-cancel-booking`, `robust-contradiction-peru-3-days`. They stay in git history (`evals/generate.py`, commit `1ddc18c`). Chosen because another case cites the same sources, or ADR-0016 made the relaxation they exercised redundant (budget and duration are no longer relaxed). Cases that had just failed were kept on purpose.

## Alternatives rejected
- Hand-write `expected_tools` on all turns: 65 entries that can drift from intent.
- "At least the expected tools": misses unneeded calls, which cost money and latency.

## Evidence
Run `claude-haiku-5-5-v9-a671e14-20261208T233305Z` (30 cases, 49 turns, v9, claude-haiku-5-5, effort low): `tool_match` 1.00 (both `get_trip_details` turns called `update_search_state` then `get_trip_details`), `state_exact` 1.00, `trip_recall` 1.00, `alternatives_exact` 1.00, `faq_match` 1.00, 0 leaks, p50 3.3 s / p95 5.6 s, $0.00087 per turn (total $0.0429; the 45-case set cost about $0.06). `ungrounded` 2, both scorer or wording issues, not invented trips: "19 European trips" read as a €19 price (regex fixed), and "also under €350" (a rounded threshold the model chose; true, since the three trips cost 299 to 339, but not a data value).

Caveat: every quality score is 1.00, so this set can't show an improvement and will only catch large regressions. Scores before and after the cut are not comparable. The next step to get signal is harder cases, not more of the same.
