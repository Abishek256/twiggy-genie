# Walkthrough notes (matches the code as of Stage 6)

**Why one services layer?** REST and MCP must apply identical rules. Adapters stay thin, so a safety check cannot exist in one path and be missing in the other.

**How are tokens handled?** 256-bit random opaque tokens. Only the SHA-256 hash is stored, so a database leak exposes no usable token. They expire and can be revoked.
*Why not JWT?* Revocation needs server state anyway, and there is one service reading them.

**Why Argon2 for passwords but SHA-256 for tokens?** Passwords are guessable and need a slow hash. Random tokens cannot be brute-forced, and are checked on every request.

**How is allergen safety kept out of the LLM's hands?** All input goes through `normalize_allergens`. Aliases map to the dataset vocabulary and unknown values are rejected. The brief sends "peanuts" while the data says "peanut": exact matching would fail silently.

**Why reject unknown request fields?** A typo such as `allergen` would otherwise create a user with no allergy protection.

**Why is JSON canonical?** It matches the CSV on every record and is typed.

**Likely questions**
- *Empty allergen list?* "None declared". No cross-contamination data exists, and we say so.
- *Salem?* The brief's example, not in the data. The user is created; search finds nothing.
- *Scaling?* Move `DATABASE_URL` to PostgreSQL (designed for it, not yet tested).

## Stage 3: ordering

**How is the confirmation ID generated and validated?** `secrets.token_urlsafe(18)`, stored with the user, cart, total, expiry and a SHA-256 hash of everything approved (items, quantities, prices, fee, address, diet, allergens, cart version). Placement recomputes the hash from current data.

**Why include a cart version?** Change the quantity and change it back and the contents hash the same. The version makes the old approval stay dead.

**Two requests place the same order at once?** Each runs `UPDATE ... SET status='CONSUMED' WHERE status='PENDING'`. The database lets exactly one change the row. A unique constraint on `orders.confirmation_id` is the backstop.
*Why not read, then check, then write?* Both requests could pass the check before either writes.

**Above Rs 2000?** The first `place_order` places nothing and returns a new ID for the second approval. The tool schema stays unchanged for external clients.

**Can the backend tell whether the user really said yes?** No. It guarantees a preview, ownership, expiry and single use. A client could call both tools without asking; Genie will gate that in code (Stage 5).

**Delivery ETA?** Max prep time (dishes cook in parallel) plus haversine distance at 25 km/h.

**Simulator and cancellation racing?** Both change status with compare-and-set (`WHERE status = old`), so neither overwrites the other.

**Prompt injection?** Response schemas have no description field, so that text never reaches a model. Tested against all 8 affected restaurants. Profile and order actions never come from catalogue text.

**What if a rule fails?** Services raise `DomainError(code, message)`; the transaction rolls back and the caller gets a stable code.

## Stage 4: MCP

**Why MCP?** One tool interface for any compatible client, with discoverable schemas. Without it, each assistant needs its own integration.

**How does Streamable HTTP work?** The client POSTs JSON-RPC messages to one URL, `/mcp`; the server replies with JSON or a stream. We run it stateless with JSON replies: no session to lose on restart, and any instance can serve any request.

**How is MCP authenticated?** A wrapper rejects requests without a valid bearer token with 401, before MCP processing. Each tool call then resolves the user from that request's own header, so concurrent users cannot be mixed up (tested).
*Why not the SDK's auth?* It is built around an OAuth authorization server, which we do not have.

**Is MCP calling the REST API?** No. Both call the same services in one process. No network hop and no duplicated rules.

**Unknown arguments?** The SDK drops them silently. We reject them, so a misspelt `exclude_allergens` cannot go unnoticed.

**A tool fails?** It returns `isError: true` with a stable error code the model can act on. Unexpected crashes return a generic message, so internals do not leak.

**Why are `mode` and `replace_cart` on add_to_cart?** The brief fixes eight tools and none removes or updates items.

## Stage 5: the agent

**How does the LLM select tools?** It receives the MCP tool names, descriptions and input schemas as function declarations and returns a function call. Our loop runs it over MCP, returns the result, and repeats (max 8 steps).

**How is order placement protected?** The model is not given `place_order`. After `preview_order`, code writes the summary and ends the turn. Only the very next message can approve it, and only if the whole message is a yes (or the Confirm button sends that ID). So injected text or a hallucination has no path to an order.
*Trade-off:* "ok sounds good" is not accepted and the user is asked again.

**Why is the preview text written by code?** Amounts the user approves must be exactly what the backend calculated.

**Multi-turn context?** Per user and conversation: the message and tool history (last 12 turns), stated limits, the pending approval and the last order ID. Cart and orders live in the database.

**Limits said in chat?** Code reads budget, delivery time, allergies and diet, adds them to tool arguments and blocks dishes that break them. They only narrow the profile.

**What if the model or a tool fails?** Model: retry, then a fallback model at the start of a turn, then say nothing was ordered. Tool: the error goes back to the model. Unknown outcome on placement: tell the user to check orders.

**Why no LangChain/LangGraph?** One agent and one loop. Plain code keeps the approval gate easy to read and test.

**Thought signatures?** Gemini 3 requires them back with tool calls, so model turns are replayed unchanged.

## Stage 6: web app

**How are tool traces streamed?** `POST /api/chat/stream` returns server-sent events. The browser reads them with `fetch`, because `EventSource` cannot send a POST or a bearer header. The reply text arrives whole at the end; only tool activity is live.

**How does the cart stay correct?** The UI never calculates it. It reloads `/api/cart` after every change.

**What does the Confirm button do?** It sends the confirmation ID of the preview on screen. The server accepts it only if that is still the pending one.

**Order tracking?** Polls every 4 seconds while an order is active. *Why not WebSockets?* Few updates, one viewer; polling is simpler and survives reconnects.

**Token storage?** `localStorage`, for convenience. An XSS bug could read it; we never render HTML from data. An httpOnly cookie would be the hardening step.

## Stage 7: evaluation

**What does "end to end" mean here?** Fresh user per intent, real chat endpoint, real MCP calls, then the runner reads cart and orders back and checks them against the dataset files.

**Why not ask an LLM to judge?** Constraints are facts (allergens, totals, order count), so code checks them: repeatable and free. Refusal wording is the weak spot; it uses keywords.

**How do you stop a do-nothing agent from passing?** If the dataset can satisfy a request, a preview is required. The expected outcomes are unchanged; this is an added condition.

**What about rate limits?** Model failures are "not judged", never pass or fail. `--resume` finishes the run later.

**What did the evals change?** A search under a budget returned dishes that exceeded it once delivery was added. The backend blocked the preview, so nothing wrong was ordered, but the turn was wasted.

**Weakness to admit:** 40 intents hold only 13 distinct texts, and one run is one sample.

**First real run?** 38 of 40 intents with gemini-3.5-flash-lite, no violations. One failure was the agent (quantity for "for two"), one was my scorer (a clarification without a question mark). The guardrails were never triggered in that run, so their proof is the pytest suite, not the eval.

**You scored 40/40. Was everything right?** No. I read the replies and found invented dish suggestions and wrong reasons ("closed" when the truth was an allergy). No safety rule broke, but the scorer judges wording by keywords. The wrong reasons came from our search message, so we fixed it in the backend.

**Did the evaluator ever miss a real bug?** Yes. In run 3, "Add another one" turned one biryani into three and A5 still passed, because it checked only that the latest preview was ordered. We found it by reading the transcripts. The fix is in code (for "one more", the added quantity is 1), and the scorer now checks the quantity.

## Stage 8: deployment

**Why not SQLite in production?** Free hosts wipe local files on restart or sleep, which would delete users and orders. The same SQLAlchemy code runs on a hosted PostgreSQL; only `DATABASE_URL` changes.

**Why one service for the web app and API?** One public address, no cross-origin setup, and one thing to keep running on a free plan.

**What are the costs of free hosting?** The service sleeps after 15 idle minutes, so the first request takes about a minute. Conversation memory is lost then; carts and orders stay in the database.
