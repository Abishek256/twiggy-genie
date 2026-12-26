# Architecture

One rule shapes the design: **the model proposes, the server decides.** Every safety rule is
checked in code that the model cannot change.

## 1. Components

```mermaid
flowchart TB
    subgraph Browser
        W[React app]
    end
    subgraph Server["One service (Docker)"]
        R[REST routers]
        C[Chat router]
        G[Genie agent]
        M[MCP server /mcp]
        S[Services: auth, catalog, cart, orders, delivery, safety]
        SIM[Order simulator]
    end
    L[Gemini API]
    E[External MCP client]
    D[(Database)]
    W --> R
    W --> C --> G
    G <--> L
    G -->|same MCP protocol| M
    E --> M
    R --> S
    M --> S
    SIM --> S
    S --> D
```

The agent has no private path to the data. It calls the same MCP tools as an external client,
with the user's own token.

## 2. Database

```mermaid
erDiagram
    users ||--|| user_profiles : has
    users ||--o{ auth_tokens : holds
    users ||--o| carts : has
    users ||--o{ confirmations : receives
    users ||--o{ orders : places
    restaurants ||--o{ dishes : serves
    dishes ||--o{ dish_allergens : declares
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : "referenced by"
    confirmations ||--o| orders : "consumed by"
    orders ||--o{ order_items : contains
    orders ||--o{ order_status_history : logs
```

`orders.confirmation_id` is unique, so the database itself refuses a second order from one
approval. Order items copy the dish name and price, so history does not change with the menu.

## 3. Authentication

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API or /mcp
    participant D as Database
    C->>A: register, login or eval token
    A->>D: store SHA-256 of a random token, with expiry
    A-->>C: token (shown once)
    C->>A: request with Authorization: Bearer
    A->>D: look up the hash
    alt missing, unknown or expired
        A-->>C: 401
    else valid
        A-->>C: only this user's data
    end
```

No tool takes a user ID. The user always comes from the token.

## 4. MCP request flow

```mermaid
sequenceDiagram
    participant C as MCP client
    participant E as /mcp endpoint
    participant T as Tool
    participant S as Service
    C->>E: tools/call + bearer token
    E->>E: reject without a valid token
    E->>T: validate arguments, refuse unknown ones
    T->>S: run as the token's user
    S-->>T: result or business error
    T-->>C: structured result, or isError with a code
```

The server is stateless: no MCP session is needed between calls.

## 5. Tool calling in the agent

```mermaid
flowchart TD
    A[User message] --> B[Read limits: budget, time, diet, allergies, approvals]
    B --> C{Preview waiting and message is yes?}
    C -->|yes| P[place_order, no model involved]
    C -->|no| D[Ask Gemini]
    D --> E{Tool call?}
    E -->|no| F[Reply]
    E -->|yes| G[Guard: tighten arguments or block]
    G --> H[MCP call]
    H --> D
```

The loop stops after a fixed number of steps. The model is never offered `place_order`.

## 6. Cart

```mermaid
flowchart TD
    A[add_to_cart] --> B{Dish exists and available?}
    B -->|no| X[Error]
    B -->|yes| C{Passes profile diet and allergens?}
    C -->|no| X
    C -->|yes| D{Restaurant open?}
    D -->|no| X
    D -->|yes| E{Same restaurant as the cart?}
    E -->|no, without replace_cart| X
    E -->|yes| F[Update quantity, bump cart version]
```

## 7. Confirmation

```mermaid
sequenceDiagram
    participant U as User
    participant G as Agent
    participant S as Server
    G->>S: preview_order
    S->>S: save a snapshot of items and total, with expiry
    S-->>G: confirmation ID
    G-->>U: itemised preview
    U->>G: yes
    G->>S: place_order(confirmation ID)
    S->>S: owner, unused, not expired, cart and prices unchanged
    alt total above 2000 and first approval
        S-->>G: new ID, ask again
        G-->>U: second approval needed
        U->>G: yes
        G->>S: place_order(new ID)
    end
    S-->>U: order placed
```

A newer preview replaces the older one, and any cart change invalidates it.

## 8. Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

A background simulator advances one status per `ORDER_STEP_SECONDS`. Transitions are
conditional on the current status, so a cancel and an advance cannot both win.

## 9. Guardrails

```mermaid
flowchart LR
    A[Model output] --> B[Agent guard: limits said in chat]
    B --> C[Tool schema: types and ranges]
    C --> D[Service rules: diet, allergen, open, city, quantity]
    D --> E[Confirmation checks]
    E --> F[(Database constraints)]
```

| Rule | Enforced in |
|---|---|
| Profile diet and allergens | search, menu, cart, preview, placement |
| Limits said in chat | agent guard, only ever stricter than the profile |
| Closed restaurant | search, cart, preview, placement |
| Approval | confirmation record; second approval above ₹2,000 |
| Cancellation | the agent needs the user's own words; server allows PLACED and ACCEPTED |

## 10. Prompt-injection protection

```mermaid
flowchart LR
    A[Restaurant description with instructions] --> B[(Database)]
    B -.never returned.-> C[Tool results]
    C --> D[Model]
    D --> E{Wants to act}
    E -->|place order| F[No such tool for the model]
    E -->|change address| G[No such tool at all]
    E -->|other| H[Server rules still apply]
```

The defence does not depend on the model recognising an attack. Restaurant and dish names are
still third-party text, and the system prompt tells the model to treat them as data.

## 11. Evaluation pipeline

```mermaid
flowchart LR
    I[intents.json + adversarial cases] --> R[Runner]
    R -->|fresh user per case| S[Running server]
    S --> R
    R -->|read cart, orders, profile| S
    R --> V[Check against dataset files]
    V --> O[summary, report.json, CSV, failure analysis]
```

## 12. Deployment

```mermaid
flowchart LR
    Dev[Developer] -->|git push| H[GitHub]
    H -->|auto deploy| B[Render: Docker build]
    B --> A[Web app + API + MCP]
    U[Users and MCP clients] -->|HTTPS| A
    A --> N[(Neon PostgreSQL)]
    A --> G[Gemini API]
```

The service is replaceable: all lasting data is in the database. It runs as a single instance
because chat history and the simulator live in the process.

## 13. Trade-offs

| Decision | Why | Cost |
|---|---|---|
| Confirmation ID stored and checked by the server | A prompt cannot forge, reuse or outlive it | One extra call before every order |
| Server cannot see the human's "yes" | MCP carries only tool calls; the web agent enforces it | An external client could preview and place without asking |
| Profile budget warns, stated budget blocks | A usual budget is a preference; "under 300" is an instruction | An external client must pass `max_total` to make a budget binding |
| Agent calls its own MCP server | One tool surface for Genie and outside assistants | A little latency |
| Stateless MCP | Restarts and new instances need no session recovery | No server-pushed MCP notifications |
| Chat history in memory | Simple; nothing personal stored in chat logs | Lost on restart; single instance |
| Pattern matching for spoken limits | Predictable and testable | Misses unusual phrasing |
| Hiding restaurant descriptions from the model | Injection cannot succeed through text it never sees | Genie cannot describe a restaurant |
| Polling for order status | Little code, works through any proxy | Up to 4 seconds behind |
| Free hosting | No cost | Cold start after 15 idle minutes |
