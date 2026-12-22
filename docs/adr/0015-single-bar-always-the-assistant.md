# 0015. One bar, always the assistant

Superseded by ADR-0024 (a keyword search bar, and the assistant in its own panel).

## Context
An earlier design sent a new bar text through the LLM, but kept a second mode behind **Refine with AI**: in normal mode the bar was a replacement query (it cleared `text`), in assistant mode a refinement message. Both ran the same LLM call. Typing "I only have 19-24 October" in normal mode wiped "cooking class" instead of adding to it (rule 4), and the button was redundant once the bar already used the LLM.

## Decision
- No modes. Enter in the bar, or Search with a non-empty bar, sends the text to `/chat` with the stored state, the Page fields (dates, filters) and the history. The LLM decides if it is a refinement, a change or a new search.
- The bar is emptied after a reply; the stored search text shows as a "Searching:" caption.
- Search with an empty bar calls `/search` with the Page fields (no LLM), so date and filter edits stay fast and free.
- **Refine with AI** and **Back to normal search** are removed. The history expander is always open.
- Bar text goes to the LLM; raw keyword search is the fallback only when the assistant is unavailable (cost guard: kill switch or a limit), with a notice.
- The bar keeps its place in the top row, beside the date picker; no sidebar.

## Considered Options
- **Prefilled bar, changed text treated as a refinement**: ambiguous whether "Japan" replaces or adds to "cooking class".
- **Keep both modes**: two paths to the same agent and a button that only flips a flag.
