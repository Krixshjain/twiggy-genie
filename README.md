# Twiggy Genie

Order food from any AI assistant over MCP. Built with FastAPI, the official MCP Python SDK and Postgres.

**Live:** https://twiggy-genie-616v.onrender.com | **MCP:** https://twiggy-genie-616v.onrender.com/mcp |
**Design:** [ARCHITECTURE.md](ARCHITECTURE.md)

Open the live link, create an account and chat with Genie. It streams replies, shows every tool call, and supports
voice (Chrome or Edge), Hinglish, live order tracking and "my usual".

## Connect to the MCP server

1. Get a test token:

```bash
curl -X POST https://twiggy-genie-616v.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

2. Connect any Streamable HTTP client to `https://twiggy-genie-616v.onrender.com/mcp` with the header
   `Authorization: Bearer YOUR_TOKEN`. For MCP Inspector, run `npx @modelcontextprotocol/inspector`.

   Cursor (`~/.cursor/mcp.json`):

```json
{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-616v.onrender.com/mcp",
  "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

   Claude Desktop (`claude_desktop_config.json`, needs Node.js):

```json
{"mcpServers": {"twiggy": {"command": "npx",
  "args": ["-y", "mcp-remote", "https://twiggy-genie-616v.onrender.com/mcp", "--header", "Authorization:${AUTH}"],
  "env": {"AUTH": "Bearer YOUR_TOKEN"}}}}
```

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `view_cart`, `preview_order`,
`place_order`, `track_order`, `cancel_order`.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload    # uses a local SQLite file unless DATABASE_URL is set
pytest
```

## Evals

`evals/run_evals.py` runs all 40 sample intents against a live server, one fresh user each, and checks carts against the
dataset rather than trusting the agent. If a city does not sell the dish, saying so honestly counts as success.

```bash
python evals/run_evals.py --base https://twiggy-genie-616v.onrender.com
```

It can also be started from the Actions tab ("Evals"). Latest run:

<!-- evals:start -->
Run on 26 Dec 2026, 18:32 UTC against https://twiggy-genie-616v.onrender.com

| Metric | Result |
|---|---|
| Task success | 39/40 (98%) |
| Constraint violations | 0 |
| Average tool calls per intent | 2.6 |
| Latency of the first reply, median / 95th percentile | 4.8 s / 15.9 s |
| Average tokens per intent, in / out | 10149 / 91 |
| Cost per intent at paid prices | $0.0032 |

Failures:

- Intent 10, "chinese food, I am allergic to soy": did not suggest a real dish or restaurant
<!-- evals:end -->

## Settings

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | Postgres connection string from Neon |
| `GEMINI_API_KEY` | Key from Google AI Studio, used by Genie |
| `LLM_MODELS` | Models to try in order. Default: `gemini-3.5-flash-lite,gemini-3.1-flash-lite` |
| `LLM_BASE_URL`, `LLM_API_KEY` | Optional: use any other OpenAI-compatible service |
| `PUBLIC_URL` | Live URL. Optional on Render, which provides its own |
| `SIM_SPEED` | Delivery simulator speed. Default 10: a 40 minute delivery takes 4 minutes |

## How this was built

Built with Claude, as the rules allow. Claude wrote most of the code, tests and documentation.

I set up the GitHub repo, Render hosting, Neon database and Gemini key, worked through the first deployments, tested
sign-up and ordering on the live app, chose the visual direction, and decided what to prioritise, including repeated
checks against the scoring criteria.

## Decisions

- Genie's LLM is never given `place_order`. Code calls it, and only when the message after a preview is a plain yes.
- Allergens and price limits written in the chat are read by code and added to the tool calls.
- `is_open` decides whether a restaurant takes orders. `open_hours` is stored but not enforced.
- Travel time = straight-line distance x 1.3 at 25 km/h. Without coordinates, distance is measured from the city centre.
- Restaurant descriptions contain prompt injections, so no tool or API returns them.
- Orders can be cancelled until they are out for delivery.
