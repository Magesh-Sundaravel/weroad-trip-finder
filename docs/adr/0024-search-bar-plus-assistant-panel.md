# 0024. A search bar, and the assistant in its own panel

Supersedes ADR-0015 (removed, see git history).

## Context
ADR-0015 put the assistant inside the search bar. The page then looked like a plain search page: nothing said an assistant was there, the conversation appeared only after the first message, and replies rarely asked anything. Reviewers saw "a search bar that understands sentences" and no real dialogue. ADR-0015 removed an earlier second mode because both modes ran the same LLM call and a click only flipped a flag, so the two inputs here must do clearly different things.

## Decision
- The **search bar** is a plain keyword search: Enter or Search calls `/search`, no LLM. It always shows the state's `text`.
- The **assistant panel** is the sidebar, open on load: a greeting, three example prompts, the whole conversation and a chat box. Every message there goes to `/chat` with the state shown on the page (rule 3), and the reply updates the bar, dates and filters.
- A changed bar text is a new subject: it also drops the destinations, travel types, moods and text synonyms, which have no widget. Dates, budget and practical filters (group size, age, effort, ...) stay. Unchanged text keeps everything.
- "Showing trips for: ..." above the trips lists every active filter, so nothing the assistant set is hidden.
- The assistant leads (prompt v14): it always searches first, then asks one question while two or more of what/where, when and budget are missing, and stops once the request is specific.

## Alternatives rejected
- **Two columns, chat beside the trips, no search bar**: the most visible chat, but it drops the search page the assistant is meant to help with.
- **Chat above the trips**: a long conversation pushes the trips down.
- **Ask before searching**: adds steps before the user sees a trip.
- **A changed bar text keeps every filter**: "Peru" after the assistant set Japan finds nothing.

## Consequences
- Sentences typed in the bar are matched as keywords; the assistant is the place for them.
- Keyword searches in the bar cost nothing.
- On a phone the sidebar starts closed, so the assistant is less visible there.
- New score `question_match` (a "?" in the reply, or none, as expected) and eight `lead-*` cases (52 cases).
- The results summary now gives the dates of `price_from` (`price_from_dates`), because replies kept pairing that price with another departure.

## Evidence
- Run `claude-haiku-5-5-v14-26c3adc-20261222T111247Z` (47 cases, 81 turns, uncommitted working tree on top of 26c3adc): `question_match`, `faq_match`, `tool_match` and `alternatives_exact` 1.00, `state_exact` 0.98, `trip_recall` 0.99, 0 leaks, 0 trip violations, `ungrounded` 0, p50 3.7 s / p95 5.5 s, $0.00056 per turn, 19,198 tokens per turn.
- Local replays of the `faq` and `lead-*` cases, `question_match`: v12 8 of 15, v13 13 of 15, v14 25 of 25.
- v13 (`claude-haiku-5-5-v13-26c3adc-20261222T110350Z`) was dropped: "always search first" made it search on a weather question instead of calling `answer_faq` (`faq_match` 0.83; 0 of 3 in replays, v14 5 of 5).
- Those cases were written while v13 and v14 were being tuned, and the prompt quotes their wording, so they are tagged `smoke` (as is `faq-no-coverage`). Five `lead-fresh-*` cases were then written with wording the prompt does not quote, and v14 was run on them unchanged:
  - Full run `claude-haiku-5-5-v14-dfb2ffc-20261222T114527Z` (52 cases, 87 turns): every quality score 1.00, 0 leaks, 0 trip violations, `ungrounded` 0, p50 3.8 s / p95 6.1 s, $0.00058 per turn.
  - Five local replays: `question_match` 24 of 25, `faq_match` 3 of 5. Both FAQ misses said correctly that no FAQ covers Thailand's weather, but linked an unrelated one.
