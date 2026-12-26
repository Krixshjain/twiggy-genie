# Architecture

```mermaid
flowchart LR
  A[Claude, Cursor, MCP Inspector] -->|bearer token| M["/mcp: mcp_server.py"]
  B[Browser chat page] -->|"/api/chat, SSE"| G[genie.py]
  G -->|same user's token| M
  G --> L[LLM through llm.py]
  B -->|"/api"| R[main.py REST]
  M --> S[service.py]
  R --> S
  S --> K[rules.py]
  S --> D[(Postgres)]
```

One FastAPI process serves the web page, the REST API and the MCP server. All of them go through `service.py`, so a rule
written there holds for every client.

| File | Job |
|---|---|
| `rules.py` | Diet, allergen, distance and limit rules. No database, no LLM |
| `service.py` | Search, menu, cart, preview, order, tracking |
| `mcp_server.py` | Typed MCP tools, and token checks |
| `genie.py` | The agent: decides when to ask, act and confirm |
| `llm.py` | Streaming calls to any OpenAI-compatible LLM, with a fallback model |
| `static/` | The web page: plain HTML, CSS and JavaScript modules, no build step |
| `auth.py`, `db.py`, `seed.py`, `main.py` | Accounts, tables, dataset loading, HTTP routes |

## Why the confirmation id lives in code

A prompt is a request; the LLM may ignore it or be tricked. So `place_order` needs an id that only `preview_order` can
create. The id is random, belongs to one user, expires in 10 minutes and works once. It stores a hash of the dishes,
quantities, prices and address, so changing the cart after the preview makes it useless. Using it is one atomic
`UPDATE ... WHERE used_at IS NULL`, so two simultaneous requests cannot both order. Cart and order changes also lock the user's row, so two different
confirmations for the same cart cannot both be used.

Above ₹2,000 the first `place_order` does not order. It returns a second id, to be used after a second yes.

In Genie the LLM is not given `place_order` at all. Code calls it when the message right after a preview is a plain yes.
"Yes but make it two" is not a plain yes, so it is treated as an edit.

Limit: for outside clients such as Claude Desktop, the server cannot see whether a human really said yes. It guarantees a
preview happened and that the order matches it.

## How Genie decides to ask or act

1. Code checks whether the message contains only filler words ("something nice"), or points at something that does not
   exist ("make it two" with an empty cart). If so, the LLM gets no tools for that turn and can only ask one question.
2. Otherwise it acts on any dish, cuisine, restaurant or limit, and always ends at a preview.
3. It never asks twice in a row. After one question it makes a sensible choice and says what it assumed.

## Guardrails

- `why_blocked` is one function, used by search, menu, add to cart, preview and order.
- The rules run again at order time, because the profile or restaurant may have changed since the preview.
- Allergens and price limits written in a chat message are read by code and added to the tool calls.
- Restaurant descriptions contain injected instructions. They are stored but never returned by any tool or API.
- The user always comes from the token, never from a tool argument.

## Data model and lifecycle

```mermaid
erDiagram
  users ||--o{ tokens : "logs in with"
  users ||--o{ cart_items : has
  users ||--o{ confirmations : previews
  users ||--o{ orders : places
  users ||--o| chats : has
  restaurants ||--o{ dishes : serves
  dishes ||--o{ cart_items : "added as"
  restaurants ||--o{ orders : receives
  users { string id PK
    string email UK
    string password_hash
    string diet
    json allergens
    int budget }
  tokens { string token_hash PK
    float expires_at }
  cart_items { string user_id PK
    string dish_id PK
    int quantity }
  confirmations { string id PK
    string cart_hash
    int step
    float expires_at
    float used_at }
  orders { string id PK
    json items
    int total
    float placed_at
    float cancelled_at }
```

Tables: `users`, `tokens`, `restaurants`, `dishes`, `cart_items`, `confirmations`, `orders`, `chats`. Passwords use scrypt.
Tokens are stored as SHA-256 hashes. Orders keep a copy of names and prices.

Order status is calculated from the time since the order was placed, so it needs no worker and survives restarts. The page
follows it over server-sent events.

ETA = the slowest dish's preparation time + distance x 1.3 at 25 km/h.

## Trade-offs

| Choice | Gain | Cost |
|---|---|---|
| One service for page, API, MCP and agent | One deployment, one set of rules | They cannot be scaled separately |
| Genie calls `/mcp` over HTTP, not `service.py` directly | It uses exactly what outside clients use | A few extra milliseconds per call |
| A plain tool loop instead of an agent framework | Every step is visible and testable | We maintain the loop ourselves |
| Status calculated from the clock | No worker, survives restarts | Real kitchens would need stored events |
| Strict "yes" matching | No accidental orders | Unusual ways of saying yes need a second try |
| Bearer tokens, not full OAuth | Simple test tokens, works in Inspector and Cursor | Claude Desktop needs the `mcp-remote` bridge |
| Distance from the city centre when there is no location | Works without a maps service | ETA is approximate, and the typed address is not checked |
| Small, cheap LLM | Fast, about $0.003 per request | It needs firm code guardrails, which exist anyway |

## What real-model testing changed

| Seen with the live model | Change |
|---|---|
| "Something nice" was ordered straight away | Code now withholds the tools for vague messages |
| "Make it two" was undone because the LLM reused an old price limit | Only a limit in the current message is enforced |
| Paneer biryani was silently replaced when Pune had none | The prompt requires naming the alternative, and the last step has no tools, so it must explain |
| First eval run scored 39/40, but reading the replies showed invented restaurants and one empty answer | Search returns real suggestions when nothing matches, empty replies are retried, and the eval now fails both cases |
| English messages were answered in Hinglish | Explicit rule to match the latest message |
