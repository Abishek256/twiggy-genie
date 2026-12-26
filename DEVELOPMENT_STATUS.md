# Development status

**Current stage:** 8 (deployment). Free plan: one Render web service (Docker: web app, API, MCP)
plus Neon PostgreSQL. Deployed at
https://twiggy-genie-8cps.onrender.com (health, eval token, 401 on /mcp and a web order checked).
README.md and ARCHITECTURE.md written. Pending: authenticated MCP check on the public URL
(`python -m scripts.mcp_check <url>`), final eval reports committed.

**Stage 7 (evals):** Runner built and checked with scripted models. First Gemini run: 38/40 intents, 5/5 adversarial, 0 violations
(`evaluations/results/run1-analysis.md`). Run 2: 40/40, but reading the replies found
invented suggestions, wrong reasons and wrong language (`run2-review.md`). Run 3: 40/40, but
A5 ordered 3 instead of 2 (`run3-review.md`), so adversarial was really 4/5. Fixed in code; A5
rerun passed (40/40, 5/5, 0 violations). Stage 7 done.

## Done
- Stage 1: dataset inspection and design (`docs/DATASET_REPORT.md`)
- Stage 2: models, validating importer, auth, profile, `POST /api/eval/token`
- Stage 3: search (cuisine, restaurant name, dish, price, rating, spice, ETA), menu, cart,
  preview, single-use confirmation, two-step approval above Rs 2000, placement, tracking,
  cancellation, background status simulator

- Stage 4: `/mcp` (Streamable HTTP, stateless), bearer auth, eight typed tools (`docs/MCP.md`)

- Stage 5: Gemini client (retry, fallback), agent over the MCP tools, code-level approval gate,
  stated limits (budget, ETA, allergies, diet), chat API with event stream, terminal client

- Stage 6: React app (chat with live tool trace, dish cards, cart, confirmation card, order
  tracking by polling, sign-in, profile)
- Stage 7 (part): `evaluations/run_evals.py` (40 intents + 5 adversarial cases, JSON/CSV/text
  reports, failure analysis, cost estimate). Fixed: a search under a budget now leaves room for
  the delivery fee.

## Tests
`pytest`: 138 passed on SQLite (137 also passed on PostgreSQL 16) (includes tests that the evaluator fails bad behaviour). Browser run (Chromium, scripted model): search, confirm, stale preview
hidden after a cart edit, two-step large order, status polling, reload, profile edit, phone width.
Live Gemini terminal chat (user's machine): question for a vague request, order under budget,
quantity change, preview, approval, placement. Tracking with Gemini not yet tried.

## Pending
Authenticated MCP check on the public URL.

## Dataset limits that affect scores
No vegetarian biryani in Pune, no restaurant called "Spice House 7", no soy-free Chinese dish, no
open biryani in Bengaluru, no dessert restaurants in Mumbai, Hyderabad or Chennai.

## Known limitations
- The model sometimes words a reason loosely or suggests a dish it did not search for (run 3:
  12, 19, 26, 33, 34, A2). Ordering rules are enforced in code; reply wording is not.
- The backend cannot prove a human approved; it enforces preview, ownership, expiry and single
  use. The human gate in Genie is built in Stage 5.
- No rate limiting yet.
- Conversation memory is in process: lost on restart (cart and orders are not).
- Stated limits are read with patterns in English and simple Hinglish; other phrasings rely on
  the model. Profile diet and allergies are enforced regardless.
- "Vegan" is not a supported diet.
- No OAuth, so chat apps that require it cannot connect.
- No migrations: delete `twiggy.db` and re-import after a model change.
- PostgreSQL: tested locally and in use on Neon. Two simultaneous first-ever cart adds by one user could error there.
- ETA uses straight-line distance from the city centre when the profile has no coordinates.
- The simulator runs inside the API process.

## Decisions
`docs/DATASET_REPORT.md` section 6. `ENFORCE_OPEN_HOURS=false` by default.

## Next
1. Run the MCP check on the public URL. 2. Commit and push the documents.

## Run
    python -m venv .venv
    . .venv/bin/activate            # Windows: .venv\Scripts\activate
    cd backend
    pip install -r requirements.txt
    python -m scripts.import_dataset
    uvicorn app.main:app --reload   # API docs at http://127.0.0.1:8000/docs
    pytest


Chat (server running, `GEMINI_API_KEY` in `backend/.env`):

    python -m scripts.chat --diet veg --city Bengaluru --allergens peanut

Web app (Node 22+, API running):

    cd frontend
    npm install
    npm run dev        # http://localhost:5173; set API_URL if the API is not on port 8000
