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
No run on the 30-case set yet; numbers to be added with its Langfuse run name. Scores before and after the cut are not comparable.
