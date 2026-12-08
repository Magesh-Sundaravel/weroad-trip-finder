# Deferred: stream the reply after the results (Phase5-Frontend +deploy)

Not built. Phase 5 shows a spinner, then renders results and reply together. A turn takes p50 4.3 s, p95 5.6 s (ADR-0012).

## Idea

Show the results as soon as call 1 (the `update_search_state` patch) and the search finish, then stream the reply text (call 2). Results would appear about 2 s earlier.

## What it needs

- A `POST /chat/stream` SSE endpoint. `run_turn` (ADR-0008) becomes an async generator that yields `state + results + alternatives + suggestions` after the last patch, then the reply tokens, then `degraded` and `turn_id`.
- The Langfuse `chat-turn` span and its generations must still close correctly, and the eval runner must keep using the non-streaming `run_turn`.
- Frontend: `st.write_stream` for the reply, and rendering the results before the stream starts.

## Rejected for this

A two-step `/chat` plus `/chat/message` needs server-side turn state, which ADR-0008 rejected.

## Do it if

Time is left after the deploy works and the README is done.
