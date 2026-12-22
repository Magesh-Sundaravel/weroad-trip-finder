---
paths:
  - "frontend/**"
---

# Frontend (Streamlit)

Streamlit app: search page with a keyword search bar, and the assistant in a sidebar panel (ADR-0024). Functional over polished. Uses the repo's one uv environment (`pyproject.toml` at the root).

## Layout
- `frontend/app.py` — entry point and page layout
- `frontend/components.py` — render helpers (trip tiles, chat messages, Change badges)
- `frontend/api_client.py` — `httpx` wrappers for the backend; nothing else calls the API

## Contract with the backend
- Never import `search/`, `agent/` or `faq/`. Talk to the backend only through the HTTP API.
- Send the current `SearchState` + user message; render the updated state, results and reply that come back.
- The backend is the source of truth for `SearchState`. Replace the stored state with the response; don't merge it by hand.
- Never filter results, decide bookability or compute prices here. Show what the backend returns.
- Show an "only N seats left" label on `ALMOST_FULL` departures, and when strict search found nothing, show each alternative the backend returns as a `:blue[...]` button with its label ("Keep X, change Y"). The first is selected at first; a click (`st.session_state.alternative`, reset on every new response) shows only that alternative's trips with the real price, date or length. No backend call. With no alternatives, show the closest trips as tiles with their "Doesn't match: ..." label (ADR-0023).

## Streamlit conventions
- The script reruns on every interaction. Keep `SearchState`, chat history and results in `st.session_state`.
- Call the backend only on first page load (to send the initial search state), on Search button or Enter in the bar, or when the user sends a message (`/chat`). The bar and Search go to `/search` (no LLM); messages in the assistant panel go to `/chat` with the stored state, the Page fields and the history. Editing filters or dates alone never calls it. There are no modes: no **Refine with AI**, no **Back to normal search**. Never on every rerun.
- Sidebar (open on load, rendered before the page widgets because a reply sets their values): the assistant panel with a greeting, example prompts until the first message, the conversation, the last Change badges and an `st.chat_input`. Page: a row with the bar (`st.text_input`) and the date range picker (`YYYY-MM-DD`); one "Filters" `st.popover` (max price, max days, continents); the Search button (`type="primary"`, red via `.streamlit/config.toml` theme); a "Showing trips for: ..." caption with every active filter; results in two tabs: **Trips** (tiles, 3 per row: title, destination, days, rating, travel style, effort, next departure with seats, `From €X`, a red `See trip` link button to the trip `url`, and an expander "See N departure dates") and **Departures** (all returned departures: by price ascending with no headings when the state's `sort` is `price`, otherwise by start date under month headings; ordering only, never filtering), built with `st.tabs` / `st.columns` / `st.container`; on zero results the selected alternative's trips get the same two tabs.
- The bar always shows the stored `text`. A changed bar text is a new subject: drop the stored `TOPIC_FIELDS` (`app.py`), keep every other field. Zero results show the alternatives' blue buttons and trips, or the closest trips: no "Remove X" buttons.
- Search replaces only the Page state fields of the stored state (bar text, dates, max price, max days, continents); fields with no widget, such as `confirmed_only`, are kept. Dates the user changed get `date_mode` `start`; clearing both resets it to `fit`. The date note under the picker follows the stored `date_mode` and is hidden with no dates.
- Change badges are readable values computed from the state diff (`components.change_badges`); never show internal fields such as text synonyms.
- Backend URL from `get_settings()` in `backend/config.py` (`API_URL`), never hardcoded. Importing `config` is the one allowed backend import.
- Show a spinner during `/search` and an `st.status` during `/chat` ("Understanding your search...", ending "Search complete" or "Search failed"), and `st.error` on failure.
- No custom CSS or extra UI libraries. Ask before adding a dependency.