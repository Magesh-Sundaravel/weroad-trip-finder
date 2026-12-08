# 0008. Stateless chat: the LLM proposes patches, code builds the response

## Context
The LLM must turn words into search changes, but it must never decide bookability, filter, rank or produce trip data (rules 1, 5). Sonnet 5.5 and Opus 5.5 reject a forced `tool_choice` (ADR-0006), so we can't force a final "respond" tool. Every LLM round trip adds latency and input tokens.

## Decision
- `/chat` is stateless. Each request carries the **SearchState**, the visible chat history (text only, last 10 turns) and the new message. The frontend replaces its stored state with the one returned.
- The LLM changes the state only through `update_search_state` **Patches** (set / add / remove / clear). The schema is strict, with enums built from the catalog; code then re-validates the merged state. An invalid patch returns a tool error listing the valid options, and the state is unchanged.
- A valid patch is searched at once and the results summary comes back in the same tool result, so a typical turn is 2 LLM calls. `search_trips` takes no state from the LLM: it searches the current validated state.
- The loop ends when the model replies with plain text. Code searches the final state once more and builds `state`, `results`, `alternatives` and **Suggestions**. The model's text becomes `message`, and that is its only free-form output.
- Page filter changes call a no-LLM `POST /search`. Only typed messages cost an LLM call.

## Considered Options
- **Server-side sessions**: need a store, expiry and concurrency handling, with no accounts to tie them to.
- **Separate update and search calls**: one more LLM round trip per turn, for no gain.
- **A forced final tool, or structured output for the whole response**: forced tools 400 on two of the candidate models, and it would let the LLM write trip data.
- **LLM-written suggestions**: would need a fifth tool or a structured-output call, which adds tokens and a failure mode.

## Amendment
ADR-0009 supersedes "The schema is strict" for `update_search_state`: it is sent non-strict, still lists the catalog enums, and code re-validates every Patch. The other tools stay strict.

ADR-0011 removes `search_trips`: an empty Patch to `update_search_state` searches the current state.

ADR-0015 amends "Page filter changes call a no-LLM `POST /search`": a new query typed in the bar also goes to `/chat`.
