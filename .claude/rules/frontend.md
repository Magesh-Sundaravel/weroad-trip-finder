---
paths:
  - "frontend/**"
---

# Frontend (Streamlit)

Streamlit app: one-column search page whose bar is the assistant input. Functional over polished. Runs in the backend uv environment.

## Layout
- `frontend/app.py` — entry point and page layout
- `frontend/components.py` — render helpers (trip tiles, history expander, Change badges)
- `frontend/api_client.py` — `httpx` wrappers for the backend; nothing else calls the API

## Contract with the backend
- Never import `search/`, `agent/` or `faq/`. Talk to the backend only through the HTTP API.
- Send the current `SearchState` + user message; render the updated state, results and reply that come back.
- The backend is the source of truth for `SearchState`. Replace the stored state with the response; don't merge it by hand.
- Never filter results, decide bookability or compute prices here. Show what the backend returns.
- Show an "only N seats left" label on `ALMOST_FULL` departures, and when strict search found nothing, show each alternative the backend returns as a `:blue[...]` button with its label ("Keep X, change Y"). The first is selected at first; a click (`st.session_state.alternative`, reset on every new response) shows only that alternative's trips with the real price, date or length. No backend call. With no alternatives, show the closest trips as tiles with their "Doesn't match: ..." label (ADR-0023).

## Streamlit conventions
- The script reruns on every interaction. Keep `SearchState`, chat history and results in `st.session_state`.
- Call the backend only on first page load (to send the initial search state), on Search button or Enter in the bar, or when the user sends a message (`/chat`). A non-empty bar text, on Enter or Search, goes to `/chat` as the message (ADR-0015) with the stored state, the Page fields and the history; an empty bar on Search goes to `/search` (no LLM). Editing filters or dates alone never calls it. There are no modes: no **Refine with AI**, no **Back to normal search**. Never on every rerun.
- One column, no `st.sidebar`, no side panel: a row with the bar (`st.text_input`) and the date range picker (`YYYY-MM-DD`); one "Filters" `st.popover` (max price, max days, continents); the Search button (`type="primary"`, red via `.streamlit/config.toml` theme); history in an `st.expander` (always open, kept across Search, with the badges and degraded flag); results in two tabs: **Trips** (tiles, 3 per row: title, destination, days, rating, travel style, effort, next departure with seats, `From €X`, a red `See trip` link button to the trip `url`, and an expander "See N departure dates") and **Departures** (all returned departures: by price ascending with no headings when the state's `sort` is `price`, otherwise by start date under month headings; ordering only, never filtering), built with `st.tabs` / `st.columns` / `st.container`; on zero results the selected alternative's trips get the same two tabs.
- The bar is a text input (a chat input can't sit in a row), emptied after each reply. Its placeholder hint changes with each follow-up (`HINTS` in `app.py`, cycling). Zero results show the alternatives' blue buttons and trips, or the closest trips: no "Remove X" buttons. Show the stored search text as a "Searching:" caption under it.
- Search replaces only the Page state fields of the stored state (dates, max price, max days, continents; `text` is kept as stored); fields with no widget, such as `confirmed_only`, are kept. Dates the user changed get `date_mode` `start`; clearing both resets it to `fit`. The date note under the picker follows the stored `date_mode` and is hidden with no dates.
- Change badges are readable values computed from the state diff (`components.change_badges`); never show internal fields such as text synonyms.
- Backend URL from `get_settings()` in `backend/config.py` (`API_URL`), never hardcoded. Importing `config` is the one allowed backend import.
- Show a spinner during `/search` and an `st.status` during `/chat` ("Understanding your search...", ending "Search complete" or "Search failed"), and `st.error` on failure.
- No custom CSS or extra UI libraries. Ask before adding a dependency.