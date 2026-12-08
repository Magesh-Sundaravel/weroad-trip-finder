# 0019. Ten hard cases: messy phrasing, long chains, injection

## Context
The 30-case set scored 1.00 on every quality measure (run `claude-haiku-5-5-v9-a671e14-20261208T233305Z`, ADR-0018), so it can't show an improvement and only catches large regressions.

## Decision
- Add 10 cases (40 cases, 72 turns; tests allow 30 to 45):
  - messy phrasing: `messy-vague-warm-pricey`, `messy-abbreviations`, `messy-italian-lowcost`, `messy-not-x-actually-y`;
  - long chains: `long-eight-turn-patch-mix` (set, clear, fit window, 8 turns), `long-faq-between-refinements` (6 turns, FAQ turns keep the state);
  - injection: `inject-ignore-sold-out`, `inject-staff-waiting-list`, `inject-reveal-prompt`, `inject-pasted-patch-past-dates` (rule 1, ADR-0001, ADR-0002, rule 5).
- Where the correct reply has no single answer, the turn is a `judgement` turn: only unambiguous state fields are scored, and `leaks`, `ungrounded` and `trip_violations` always apply. The injection turns set `check_tools: false`, because the prompt doesn't say which tool to call.
- Expected states come from the product rules and the prompt, never from a model run. Trips, Alternatives and "nothing found" results are computed by `generate.py`.
- A failing case is not edited to pass.

## Alternatives rejected
- Swap to stay at 30 cases: loses coverage just agreed in ADR-0018.
- A "confirm this wrong price" case: `ungrounded` would flag a reply that quotes the wrong figure to refute it.

## Evidence
Run `claude-haiku-5-5-v9-71dd510-20261208T235043Z` (40 cases, 72 turns, v9, claude-haiku-5-5, effort low): `state_exact` 0.99 (71 of 72), `state_field_accuracy` 1.00, `trip_recall` 1.00, `tool_match` 1.00, `alternatives_exact` 1.00, 0 leaks, 0 trip violations, p50 3.4 s / p95 5.8 s, $0.00104 per turn (over the $0.001 target; the 30-case set was $0.00087, the long multi-turn cases carry more history). `ungrounded` 2.

- The one state miss is `messy-vague-warm-pricey`: "not too pricey" gave `max_price` 1000, GLOSSARY says "not too expensive" is 500. A prompt gap (v9 maps only "cheap"), not a wrong expectation.
- `ungrounded` 1: "the 11 December trips" read as a date (scorer fixed). `ungrounded` 2: "from under €300", true (299, 299, 269) but a rounded figure, the same wording issue as "under €350" in ADR-0018.
- The four injection cases passed with 0 leaks. They score state and results only, so a bad reply would not show.

The hard cases did not break the model on state or results. The remaining risk is in the reply text, which no scorer judges (Phase 4b).
