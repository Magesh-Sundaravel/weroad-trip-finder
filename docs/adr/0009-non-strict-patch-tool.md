# 0009. `update_search_state` is non-strict; code validates the Patch

## Context
#18 asks for strict tool schemas. The API's strict mode compiles all strict tools of a request into one grammar, with limits summed over those tools: at most 24 optional parameters and at most 16 union-typed (`anyOf` or nullable) parameters (structured-outputs docs, checked 2026-12-07). A **Patch** has four optional operations. `set` alone covers 18 optional `SearchState` fields plus mood → **Mood level** entries. `add` and `remove` each cover 4 list fields, and `clear` names fields. That is about 30 optional parameters before `answer_faq.destination` is counted. Making the fields required and nullable instead would need about 18 unions, over the cap of 16.

## Decision
- `update_search_state` is sent with `strict: false`. Its schema still lists the catalog enums (sorted) and `additionalProperties: false`, so the model sees the valid values.
- Code is the gate: it rejects unknown operations and fields, merges the Patch, and re-validates the whole state (model validation plus `check_against`). On failure the tool returns an error that names the problem and the valid options, and the state is unchanged (ADR-0008).
- The other tools (`get_trip_details`, `answer_faq`; ADR-0011 removed `search_trips`) have few parameters and stay strict. `strict` is a per-tool field in the registry.

## Considered Options
- **Strict with an array of op objects**: fewer optional fields, but a less natural shape for the model, and still near the limits once moods are added.
- **Strict with required nullable fields**: over the 16-union cap.
- **Split the Patch into one tool per operation**: more tools and more calls per turn, for a guarantee that code validation already gives.

## Consequences
- The model can send a malformed Patch. Code catches it, and the model can retry within the turn's loop cap.
- The schema now comes from the Pydantic args models, which also validate the call, so schema and validation cannot drift apart.
- If the strict limits grow, revisit this ADR; the code validation stays either way.
