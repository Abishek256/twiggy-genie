# Connecting to the Twiggy MCP server

Endpoint: `http://127.0.0.1:8000/mcp` locally (Streamable HTTP). Public URL: `https://twiggy-genie-8cps.onrender.com/mcp`.

## 1. Get a token
    curl -X POST http://127.0.0.1:8000/api/eval/token \
      -H 'Content-Type: application/json' \
      -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'

Use one of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune to get restaurants.

## 2. Connect
**Claude Code** (verified):

    claude mcp add --transport http twiggy http://127.0.0.1:8000/mcp \
      --header "Authorization: Bearer <token>"

**MCP Inspector CLI** (verified with 2.20.0):

    npx @modelcontextprotocol/inspector --cli http://127.0.0.1:8000/mcp --transport http \
      --header "Authorization: Bearer <token>" --method tools/list

**Claude.ai web and similar chat apps** expect OAuth for custom connectors; static bearer
headers there are a limited beta. This server does not implement OAuth.

## 3. Tools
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

Change a quantity with `mode: "set"`; `quantity: 0` removes the item.

Example call:

    ... --method tools/call --tool-name add_to_cart --tool-arg dish_id=D0001 --tool-arg quantity=2

Business failures come back with `isError: true` and a JSON body such as
`{"error": "ALLERGEN_VIOLATION", "message": "...", "details": []}`.

## Deployment setting
Set `MCP_ALLOWED_HOSTS=["your-host.example.com"]` to enable Host header checking.
