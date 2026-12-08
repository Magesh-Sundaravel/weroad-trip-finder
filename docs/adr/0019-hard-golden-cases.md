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
No run on the 40-case set yet; add the Langfuse run name and numbers when it is run. Expect some failures; that is the point. Its scores are not comparable with the 30-case runs.
