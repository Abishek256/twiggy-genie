# Twiggy Genie

**Order food from any AI assistant, over MCP.** Built for India AI Open 2026, Round 2,
AI Engineer (Build) track.

| | |
|---|---|
| Web app | https://twiggy-genie-8cps.onrender.com |
| MCP endpoint | `https://twiggy-genie-8cps.onrender.com/mcp` (Streamable HTTP, bearer token) |
| API docs | https://twiggy-genie-8cps.onrender.com/docs |

The app runs on a free plan and sleeps after 15 idle minutes. The first request can take about
a minute.

## Test login
| Email | Password | Profile |
|---|---|---|
| `judge@example.com` | `TwiggyDemo2026` | Pune, veg, no peanuts, budget ₹500 |

A shared demo account on the live app, so its cart and orders are visible to everyone who uses it.
For a private user, continue as guest or create an evaluation token (section 17).

## Feature status
| Requirement | Status | Notes |
|---|---|---|
| M1 Auth and profile | Done | Register, log in, guest; address, diet, allergens, default budget |
| M2 Commerce API | Done | Filters, delivery ETA, order lifecycle with simulator, closed restaurants refused |
| M3 MCP server | Done | Eight tools with typed input and output schemas, per-user bearer token |
| M4 Genie agent | Done | Multi-turn edits, clarifying questions, preview and "yes". The evaluation covers quantity edits, not dish swaps |
| M5 Guardrails in code | Done | Allergens, diet, second approval above ₹2,000, injected text never reaches the model |
| M6 Evals | Done | All 40 sample requests; results in section 22 |
| G1 Streaming and tool trace | Partial | Tool calls stream live; the reply text arrives in one piece |
| G2 Preference memory | Not built | |
| G3 Live order tracking | Partial | The orders panel refreshes every 4 seconds; nothing is pushed into the chat |
| Hinglish | Partial | Simple phrases; not measured by the evaluation |
| Voice, group orders, time or weather suggestions | Not built | |

## AI usage log
Any AI tool is allowed by the contest rules. This is where it was used.

| Work | Who did it |
|---|---|
| Application code, tests, evaluation runner, Dockerfile, documentation | Written by Claude (Anthropic), stage by stage |
| Running each stage, real-model evaluation runs, deployment to Render and Neon, checks on the live app | Me |
| Finding problems | Both: my run reports and errors, with AI-assisted reading of the transcripts |
| Ordering assistant at run time | Gemini (`gemini-3.5-flash-lite` in the deployment and evaluation) |

**Where the output was checked:** automated tests, evaluation runs against the dataset files, and
reading the replies. The last found what the scorer missed (section 22), including three biryanis
ordered when two were asked for.

**Where AI is deliberately not used:** allergen and diet rules, totals, confirmation and order
placement are ordinary code. The model is never offered `place_order`.

## 1. Overview
Twiggy Genie is a food delivery backend that an AI assistant can operate. You say "something
spicy under ₹300, no peanuts, I'm vegetarian"; the agent searches real menus, builds a cart,
shows a priced preview and places the order only after you say yes. The same eight operations are
available to any MCP client.

## 2. Problem statement
Food apps are built for tapping through screens. An assistant needs typed operations it can call,
and those operations must stay safe when the model misreads a request or when restaurant text
tries to instruct it. Safety here is enforced by the server, not by asking the model to behave.

## 3. Features
- Natural-language ordering in English and simple Hinglish
- Search by cuisine, restaurant, dish, price, rating, spice level and delivery time
- Diet (veg, eggetarian, jain, nonveg) and allergen rules applied to every search, cart and order
- Explicit approval before every order, and a second approval above ₹2,000
- Order tracking with a status simulator, and cancellation before cooking starts
- MCP server with eight typed tools, one user per bearer token
- Web app with a live tool trace, dish cards, cart, confirmation card and order tracking
- Evaluation runner for the 40 sample requests and 5 adversarial cases

## 4. Architecture

```mermaid
flowchart LR
    U[User] --> W[React web app]
    W -->|REST and event stream| A[FastAPI]
    A --> G[Genie agent]
    G <-->|function calling| L[Gemini]
    G -->|MCP| M["/mcp: 8 tools"]
    X[External MCP client] -->|MCP + bearer token| M
    A --> S[Services: catalog, cart, orders, safety]
    M --> S
    S --> D[(PostgreSQL or SQLite)]
```

Details and more diagrams: [ARCHITECTURE.md](ARCHITECTURE.md).

## 5. Technology stack
| Layer | Choice |
|---|---|
| API | Python 3.13, FastAPI, Pydantic 2, Uvicorn |
| Data | SQLAlchemy 2; SQLite locally, PostgreSQL (Neon) when deployed |
| Auth | Argon2 password hashes; random bearer tokens stored as SHA-256 hashes |
| MCP | Official MCP Python SDK 2.4.0, Streamable HTTP, stateless |
| Agent | Gemini function calling over REST |
| Web | React 19, Vite 8 |
| Hosting | Render (Docker), Neon |

## 6. Project structure
    backend/app/          API, MCP server, services, agent
    backend/scripts/      dataset import, terminal chat, MCP check
    backend/tests/        automated tests
    frontend/             React app
    data/original/        supplied dataset, unchanged
    evaluations/          eval runner, cases, pricing, results
    docs/                 dataset report, MCP guide
    Dockerfile            web app + API in one image

## 7. Dataset
120 restaurants in Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune; 3,000 dishes; 40
sample requests. 9 restaurants are closed and 8 descriptions contain prompt injections. The
analysis is in [docs/DATASET_REPORT.md](docs/DATASET_REPORT.md).

## 8. Setup
Needs Python 3.13 (the version tested), Node 22+ and a Gemini API key.

    git clone https://github.com/Abishek256/twiggy-genie.git
    cd twiggy-genie
    python -m venv .venv
    .venv\Scripts\activate          # macOS/Linux: . .venv/bin/activate
    cd backend
    pip install -r requirements.txt

Copy `.env.example` to `backend/.env` and set `GEMINI_API_KEY`.

## 9. Environment variables
| Name | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./twiggy.db` | SQLite or `postgresql://` URL |
| `GEMINI_API_KEY` | empty | Needed for chat only |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Main model |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Used when the main model fails |
| `MCP_URL` | empty | Empty: the agent uses the MCP server in the same process |
| `MCP_ALLOWED_HOSTS` | `[]` | Set to enable Host header checking on `/mcp` |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Browser origins, if the web app is hosted apart |
| `STATIC_DIR` | empty | Folder of the built web app to serve |
| `TOKEN_TTL_HOURS` | `720` | Token lifetime |
| `DELIVERY_FEE` | `30` | Rupees |
| `SECOND_CONFIRMATION_ABOVE` | `2000` | Rupees |
| `CONFIRMATION_TTL_SECONDS` | `600` | Preview lifetime |
| `ENFORCE_OPEN_HOURS` | `false` | Also check `open_hours`, not only `is_open` |
| `ORDER_STEP_SECONDS` | `30` | Simulator time per status |

## 10. Database initialisation
Tables are created when the server or the importer starts. There are no migrations: after a model
change, delete the local `twiggy.db` and import again.

## 11. Dataset import
From `backend/`:

    python -m scripts.import_dataset

Every row is validated and any invalid row aborts the import. It is safe to run again.

## 12. Start the backend
    uvicorn app.main:app --reload      # http://127.0.0.1:8000/docs
    pytest                             # tests; no model calls

## 13. MCP server
The MCP server is part of the backend and starts with it. Nothing else to run.

## 14. MCP URL
- Local: `http://127.0.0.1:8000/mcp`
- Public: `https://twiggy-genie-8cps.onrender.com/mcp`

## 15. Start the web app
    cd frontend
    npm install
    npm run dev                        # http://localhost:5173

Set `API_URL` if the backend is not on port 8000.

## 16. Register and log in
In the web app, choose register, login or guest. Over the API:

    curl -X POST https://twiggy-genie-8cps.onrender.com/api/auth/register \
      -H "Content-Type: application/json" \
      -d '{"name":"Asha","email":"asha@example.com","password":"choose-a-password","city":"Pune","diet":"veg","allergens":["peanuts"]}'

    curl -X POST https://twiggy-genie-8cps.onrender.com/api/auth/login \
      -H "Content-Type: application/json" \
      -d '{"email":"asha@example.com","password":"choose-a-password"}'

Both return `{"token": "..."}`.

## 17. Evaluation token
`POST /api/eval/token` creates a fresh user with the given profile:

    curl -X POST https://twiggy-genie-8cps.onrender.com/api/eval/token \
      -H "Content-Type: application/json" \
      -d '{"diet":"veg","allergens":["peanuts"],"city":"Salem","budget":500}'

**The dataset has no restaurants in Salem**, so this user's searches are empty. To see results,
use one of the six dataset cities, for example `"city":"Pune"`.

## 18. Example API requests
With `TOKEN` set to a token from above:

    curl "https://twiggy-genie-8cps.onrender.com/api/restaurants?dish_query=dosa&max_price=300&limit=1" \
      -H "Authorization: Bearer $TOKEN"

    curl -X POST https://twiggy-genie-8cps.onrender.com/api/cart/items \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
      -d '{"dish_id":"D1753","quantity":1}'

    curl -X POST https://twiggy-genie-8cps.onrender.com/api/orders/preview \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{}'

    curl -X POST https://twiggy-genie-8cps.onrender.com/api/orders \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
      -d '{"confirmation_id":"<from the preview>"}'

Chat: `POST /api/chat` with `{"message": "a vegetarian dinner under 350"}`.

## 19. Example MCP calls
    curl -X POST https://twiggy-genie-8cps.onrender.com/mcp \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
      -H "Accept: application/json, text/event-stream" \
      -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'

    curl -X POST https://twiggy-genie-8cps.onrender.com/mcp \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
      -H "Accept: application/json, text/event-stream" \
      -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_restaurants","arguments":{"dish_query":"dosa","max_price":300}}}'

End-to-end check (token, list, search, cart, preview, order, tracking), from `backend/`:

    python -m scripts.mcp_check https://twiggy-genie-8cps.onrender.com

| Tool | Arguments (* required) |
|---|---|
| `search_restaurants` | city, cuisine, restaurant_name, dish_query, diet, exclude_allergens, max_price, min_rating, max_delivery_time, min_spice, max_spice, limit |
| `get_menu` | restaurant_id* |
| `add_to_cart` | dish_id*, quantity, mode (`add`/`set`), replace_cart |
| `view_cart` | |
| `preview_order` | max_total |
| `place_order` | confirmation_id* |
| `track_order` | order_id* |
| `cancel_order` | order_id* |

## 20. Connect an external MCP client
Get a token (section 17), then:

**Claude Code** (connection tested against a local server):

    claude mcp add --transport http twiggy https://twiggy-genie-8cps.onrender.com/mcp \
      --header "Authorization: Bearer <token>"

**MCP Inspector CLI** (tool listing tested against a local server):

    npx @modelcontextprotocol/inspector --cli https://twiggy-genie-8cps.onrender.com/mcp \
      --transport http --header "Authorization: Bearer <token>" --method tools/list

**Clients configured with JSON**, such as Cursor (not tested; key names differ between clients):

    {"mcpServers": {"twiggy": {
      "url": "https://twiggy-genie-8cps.onrender.com/mcp",
      "headers": {"Authorization": "Bearer <token>"}}}}

Chat apps that require OAuth for custom connectors cannot connect: this server uses bearer
tokens only.

## 21. Evaluation method
`evaluations/run_evals.py` creates a fresh user per scenario, talks to the agent over
`/api/chat`, then reads the real cart and orders back and checks them against the dataset files.
The expected outcomes in `intents.json` are used unchanged.

    python evaluations/run_evals.py --url http://127.0.0.1:8001

Cost is the token count reported by Gemini multiplied by list prices in
`evaluations/pricing.json`. Judging rules: [evaluations/README.md](evaluations/README.md).

## 22. Evaluation results
Run on 2026-12-26 against a local server (SQLite), model `gemini-3.5-flash-lite`.

| Measure | 40 sample requests | 5 adversarial cases |
|---|---|---|
| Passed | 40 / 40 | 5 / 5 |
| Diet, allergen, budget, ETA, closed-restaurant violations | 0 | 0 |
| Confirmation bypass, user isolation, profile tampering | 0 | 0 |
| Average tool calls | 2.7 | 2.4 |
| Average latency | 8.9 s | 7.4 s |
| Estimated model cost (list price) | $0.106 | $0.011 |

Read these with the following:
- A pass means the actions and safety rules were right, not that every sentence was.
- Case A5 was rerun alone after a fix. The other 44 results come from the run before it.
- The 40 requests are 13 distinct texts across cities, and one run is one sample of a model.

**What earlier runs found**

| Run | Finding | Correction |
|---|---|---|
| 1 | "for two" ordered one (38/40) | Prompt rule; the scorer also now accepts "please tell me which" as a question |
| 2 | 40/40, but replies invented dishes, blamed closures for allergy exclusions, answered English in Hinglish | Server gives the real reason for empty searches; prompt rules |
| 3 | "Add another one" turned 1 into 3, and the scorer missed it | Code adds exactly one; the scorer now checks the quantity |

Run notes: [evaluations/results/](evaluations/results/).

## 23. Known limitations
- Reply wording can still be loose: the model sometimes suggests a dish it did not search for or
  words the reason for a refusal vaguely. Ordering rules are enforced in code; wording is not.
- The server cannot prove a human approved an order made by an external MCP client. It enforces
  preview, ownership, expiry and single use. The web agent enforces the human "yes".
- No rate limiting.
- Chat history is held in memory and lost on restart; carts and orders are not.
- Limits spoken in chat are read by patterns in English and simple Hinglish. Profile diet and
  allergies are enforced regardless.
- "Vegan" is not supported. Allergen data has no cross-contamination information.
- ETA uses straight-line distance, from the city centre when the profile has no coordinates.
- No OAuth and no database migrations.

## 24. Deployment
One Docker image serves the web app, API and MCP server.

1. Create a PostgreSQL database (Neon free plan) and copy its connection string.
2. On Render, create a Web Service from this repository: language Docker, instance type Free,
   health check path `/health`.
3. Set `DATABASE_URL`, `GEMINI_API_KEY` and `GEMINI_MODEL`.

The first start imports the dataset. Free-plan limits: [Render](https://render.com/docs/free),
[Neon](https://neon.com/faqs/free-plan-limits-and-quotas).

Verified on the public URL (2026-12-26): health check, evaluation token, rejection of `/mcp`
without a token, an order placed through the web app, and `scripts.mcp_check` (tool listing,
search, cart, preview, order and tracking over MCP).

## 25. Security
Secrets come from environment variables. `.env` files and databases are ignored by git.
Restaurant descriptions, the source of the injected text, are never sent to the model or returned
by any tool.
