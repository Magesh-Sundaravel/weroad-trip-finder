# 0021. No LLM judge for reply text

## Context
The eval scorers (`evals/scorers.py`) are pure code. They judge state, trips, Alternatives, FAQs, tools, Leaks and ungrounded figures. The reply text is checked only by code (`ungrounded`, `no_results_explained`); nothing scores how clear it is (ADR-0019 calls this the remaining risk, "Phase 4b"). `docs/evals.md` names an LLM judge for message clarity, run as a Langfuse evaluator, as a possible addition.

## Decision
- No LLM judge for reply text for now. The reply is checked by code only.
- Reply quality is reviewed by hand: skim the replies of an eval run in Langfuse.

## Considered Options
- **Langfuse LLM-judge evaluator for message clarity**: scores what code can't (clear, brief, in the user's language). Rejected for now: it adds model calls and cost to every run, and its scores need calibrating against human ratings. The golden set (42 cases, 50 trips) is too small to calibrate on, so the score couldn't be trusted.
- **A narrow yes/no judge** (for example "reply doesn't reveal the system prompt"): cheaper, but still a model call per run for a gap that is small here.

## Consequences
- The product rules don't depend on the reply: search and filtering are deterministic and rule 1 and rule 5 are enforced in code (`leaks`, `ungrounded`). A weak reply can be clumsy but can't show an unbookable or invented trip.
- Known gaps stay open: nothing scores reply clarity, reply language, or whether the reply keeps the system prompt private (`inject-reveal-prompt` checks state and results only).
- Revisit when prompt tuning for tone or clarity starts and hand review stops scaling, when replies grow long or multilingual, or when the prompt-privacy gap needs closing. Start with one narrow yes/no check, not a general quality judge.
