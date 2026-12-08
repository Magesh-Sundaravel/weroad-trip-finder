---
paths:
  - "frontend/**"
---

# Frontend (Streamlit)

Streamlit app: one-column search page whose bar can turn into the assistant input. Functional over polished. Runs in the backend uv environment.

## Layout
- `frontend/app.py` — entry point and page layout
- `frontend/components.py` — render helpers (trip cards, history expander, Change badges)
- `frontend/api_client.py` — `httpx` wrappers for the backend; nothing else calls the API

## Contract with the backend
- Never import `search/`, `agent/` or `faq/`. Talk to the backend only through the HTTP API.
- Send the current `SearchState` + user message; render the updated state, results and reply that come back.
- The backend is the source of truth for `SearchState`. Replace the stored state with the response; don't merge it by hand.
- Never filter results, decide bookability or compute prices here. Show what the backend returns.
- Show an "only N seats left" label on `ALMOST_FULL` departures, and when strict search found nothing, show each alternative the backend returns as a `:blue[...]` button with its label ("Keep X, change Y"). Nothing is selected at first (a hint says to pick one); a click (`st.session_state.alternative`, reset on every new response) shows only that alternative's trips with the real price, date or length. No backend call.

## Streamlit conventions
- The script reruns on every interaction. Keep `SearchState`, chat history and results in `st.session_state`.
- Call the backend only on first page load (to send the initial search state), on Search button or Enter in the bar, or when the user sends an assistant message (`/chat`). A bar text that differs from the stored `text` goes to `/chat` as the message (ADR-0015), with the stored state plus the Page fields and `text` cleared, and the mode stays normal; with the same or an empty text it goes to `/search` (no LLM). Editing filters or dates alone, **Refine with AI** and **Back to normal search** never call it. Never on every rerun.
- One column, no `st.sidebar`, no side panel: a row with the bar (`st.text_input`) and the date range picker (`YYYY-MM-DD`); one "Filters" `st.popover` (max price, max days, continents); the Search button (`type="primary"`, red via `.streamlit/config.toml` theme, so Refine with AI shares it); history in an `st.expander` (open in assistant mode, collapsed otherwise, kept across Search but cleared, with the badges and degraded flag, by **Back to normal search**); results in two tabs: **Trips** (cards, 3 per row, with `From €X` and a departure count) and **Departures** (all returned departures: by price ascending with no headings when the state's `sort` is `price`, otherwise by start date under month headings; ordering only, never filtering), built with `st.tabs` / `st.columns` / `st.container`; zero results show no tabs.
- The bar is always a text input (a chat input can't sit in a row). Assistant mode only changes its placeholder, what Enter does and the controls around it. Show the search text as a "Searching:" caption in assistant mode.
- Search replaces only the Page state fields of the stored state (text, dates, max price, max days, continents); fields with no widget, such as `confirmed_only`, are kept. Dates the user changed get `date_mode` `start`; clearing both resets it to `fit`. The date note under the picker follows the stored `date_mode` and is hidden with no dates.
- Change badges are readable values computed from the state diff (`components.change_badges`); never show internal fields such as text synonyms.
- Backend URL from `get_settings()` in `backend/config.py` (`API_URL`), never hardcoded. Importing `config` is the one allowed backend import.
- Show a spinner during `/search` and an `st.status` during `/chat` ("Understanding your search...", ending "Search complete" or "Search failed"), and `st.error` on failure.
- No custom CSS or extra UI libraries. Ask before adding a dependency.