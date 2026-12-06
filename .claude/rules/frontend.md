---
paths:
  - "frontend/**"
---

# Frontend (Streamlit)

Streamlit app: search page + assistant panel. Functional over polished. Runs in the backend uv environment.

## Layout
- `frontend/app.py` — entry point and page layout
- `frontend/components.py` — render helpers (trip cards, filters, chat)
- `frontend/api_client.py` — `httpx` wrappers for the backend; nothing else calls the API

## Contract with the backend
- Never import `search/`, `agent/` or `faq/`. Talk to the backend only through the HTTP API.
- Send the current `SearchState` + user message; render the updated state, results and reply that come back.
- The backend is the source of truth for `SearchState`. Replace the stored state with the response; don't merge it by hand.
- Never filter results, decide bookability or compute prices here. Show what the backend returns.
- Show an "only N seats left" label on `ALMOST_FULL` departures, and show each alternative the backend returns when strict search found nothing, with its label ("Keep X, change Y") and the real price, date or length.

## Streamlit conventions
- The script reruns on every interaction. Keep `SearchState`, chat history and results in `st.session_state`.
- Call the backend only on first page load (to send the initial search state), when the user sends a message, or when they change a filter. Never on every rerun.
- Filters in `st.sidebar`, chat with `st.chat_message` / `st.chat_input`, results as cards with `st.columns` / `st.container`.
- Backend URL from `get_settings()` in `backend/config.py` (`API_URL`), never hardcoded. Importing `config` is the one allowed backend import.
- Show a spinner during backend calls and `st.error` on failure.
- No custom CSS or extra UI libraries. Ask before adding a dependency.