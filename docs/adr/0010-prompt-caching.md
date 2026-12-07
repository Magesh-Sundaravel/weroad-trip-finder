# 0010. Prompt caching with the 5-minute ephemeral cache

## Context
Every LLM call of a turn resends the same prefix: the tool definitions, then the system prompt (about 6,800 tokens on Haiku 5.5, measured in the trace). A typical turn makes 2 calls (ADR-0008), and a conversation has several turns, so most input tokens are repeats. The Claude API can cache a prompt prefix: a cache write costs 1.25× the base input price for a 5-minute lifetime (2× for 1 hour), and a cache read costs 0.1× on Haiku 5.5 (0.05× on Sonnet 5.5). A hit refreshes the lifetime at no cost. The cache only hits when the prefix is byte-identical, and `ephemeral` is the only cache type (prompt-caching docs, checked 2026-12-07). #18 and #20 ask for caching; this records why and how.

## Decision
- Request layout: tools, then the system prompt, then messages. Both are rendered once per process and byte-stable: catalog values sorted, no timestamps.
- Demo today and the current `SearchState` go at the start of the new user message, never in the system prompt, so the prefix doesn't change between turns.
- Two cache breakpoints, both `{"type": "ephemeral"}` with the default 5-minute lifetime:
  - an explicit one on the system prompt block, which caches tools + system prompt. It still hits when the conversation part changes, for example when the 10-turn history window drops its oldest turn;
  - top-level automatic caching, which moves the breakpoint to the last message, so the second call of a turn reads the first call's prefix plus the history.
- The Langfuse model prices (`observability.prices`) use the 5-minute cache-write price, and every LLM call's generation records cache-read and cache-write tokens, so Langfuse computes the cost (ADR-0012).

## Considered Options
- **No caching**: simpler, but every call pays full price for about 6,800 repeated tokens. In the first real trace (`something under €1,500`), caching cut the turn's input cost from about $0.0016 to $0.0012, before any follow-up turn reuses it.
- **1-hour lifetime (`"ttl": "1h"`)**: writes cost 2× instead of 1.25×. Users of a chat panel usually reply within minutes, and each hit resets the 5 minutes, so the longer lifetime only pays off for users who pause for more than 5 minutes and come back.
- **Only automatic caching**: matches #18 and #20, but loses the tools + system prompt hit whenever the history part of the prefix changes.
- **Only an explicit breakpoint on the system prompt**: the second call of a turn would pay full price for the history and the first tool round.

## Consequences
- A turn with a single LLM call and no follow-up within 5 minutes pays the 1.25× write without reuse (about $0.0002 on Haiku 5.5). Turns with 2+ calls save from the first turn.
- Anything that changes the rendered tools or system prompt (a prompt version, catalog data, tool order) invalidates the cache, and the next call writes it again. `test_prompt_and_tools_are_byte_identical_across_renders` guards that the render is deterministic.
- Caches are per model: switching `LLM_MODEL` starts a cold cache.
- Changing the lifetime means changing the `cache_creation_input_tokens` price in the Langfuse model prices (`observability.prices`), or Langfuse under-reports cost.
- Haiku 5.5 and Sonnet 5.5 cache prompts of 512 tokens or more; our prefix is far above that.
