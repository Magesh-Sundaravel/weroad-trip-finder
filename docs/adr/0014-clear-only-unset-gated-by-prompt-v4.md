# 0014. Prompt v4 unsets fields with `clear` only; gated by prompt version

## Context
Issue #60 reviewed the tool design. In a **Patch**, `set` with `null` or `[]` and `clear` both unset a field, which gives the model two ways to say one thing, and the nullable types in the `set` schema add noise. ADR-0009 designed the `set` schema as nullable (`null` unsets) and added a check for `add`/`remove` after `set` made a list field a non-list.

## Decision
- From prompt v4, `clear` is the only way to unset a field. `set` rejects `null`, `[]` and `{}` with an error that points to `clear`; the `set` wire schema has no `null`, and the `set`/`clear` descriptions say so. The `add`/`remove` non-list check cannot trigger there, so v4 doesn't run it.
- Prompt v3 and older keep the old behaviour: null/`[]` in `set` unsets, the schema is nullable, the old descriptions and the non-list check stay. The gate is the prompt version (`build_tools(catalog, prompt_version)`), because the prompt text and the tool schema must agree.
- The Use when / Don't use when tool descriptions, `price_from` and the actionable error texts apply to all versions.
- Default is v4. Evals on the golden set (45 cases), Langfuse runs `v3-after` and `v4-after`: state_exact 0.97 (v3) vs 0.95 (v4), one case; trip recall 0.99 both; 0 Leaks both; ungrounded 2 vs 0; tokens per turn 15,895 vs 15,804; latency p50 3.7 s vs 3.3 s. Within the one-case margin, so v4 was adopted. v3 stays selectable via `PROMPT_VERSION=v3`.

## Considered Options
- **Apply the new rules to every version**: simplest code, but it changes v3 behaviour before any eval shows v4 is better, and v3 prompt text still tells the model that null unsets.
- **Accept both in v4 too**: keeps the two ways to unset a field.

## Consequences
- Two schema snapshots for `update_search_state` (`update_search_state.json` for v3, `update_search_state_v4.json`) and tests for both variants.
- Supersedes the nullable `set` part of the ADR-0009 design for v4 only. If v4 is adopted, drop the v3 branch and the non-list check.
