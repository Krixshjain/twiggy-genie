# Twiggy Genie

Order food from any AI assistant over MCP. Built with FastAPI, the official MCP Python SDK and Postgres.

**Live:** https://twiggy-genie-616v.onrender.com | **MCP:** https://twiggy-genie-616v.onrender.com/mcp |
**Design:** [ARCHITECTURE.md](ARCHITECTURE.md)

Open the live link, create an account and chat with Genie. It streams replies, shows every tool call, and supports
voice (Chrome or Edge), Hinglish, live order tracking and "my usual".

## Test logins

| Email | Password | Profile |
|---|---|---|
| `veg@demo.twiggy` | `twiggy-demo` | Bengaluru, vegetarian, no peanut |
| `jain@demo.twiggy` | `twiggy-demo` | Mumbai, Jain |
| `nonveg@demo.twiggy` | `twiggy-demo` | Chennai, non-vegetarian, no shellfish |

These are shared, so someone else's cart may be open. Sign up for a private account, or use a token as below.

## Feature status

| Feature | Status |
|---|---|
| M1 Auth and profile | Done |
| M2 Commerce API, filters, ETA, order lifecycle | Done |
| M3 MCP server, typed schemas, per-user tokens, confirmation id | Done |
| M4 Genie agent: multi-turn edits, one clarifying question, preview before ordering | Done |
| M5 Guardrails in code | Done |
| M6 Evals on all 40 intents | Done, results below |
| G1 Streaming replies and tool-call trace | Done |
| G2 Preference memory ("my usual") | Done |
| G3 Live order tracking (SSE) | Done |
| Bonus: voice in and out, Hinglish, time-of-day suggestions | Done. Voice needs Chrome or Edge |
| Bonus: group orders, weather suggestions | Not built |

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

Prerequisites: Git, Python 3.13 (see `.python-version`), and a Gemini API key for the live Genie chat. Node.js is only
needed if you want to use MCP Inspector or the Claude Desktop bridge.

```bash
git clone https://github.com/Krixshjain/twiggy-genie.git
cd twiggy-genie
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
cp .env.example .env             # Windows PowerShell: Copy-Item .env.example .env
```

Fill in `GEMINI_API_KEY` in your local `.env` (or configure `LLM_BASE_URL` and `LLM_API_KEY` for another compatible model).
See [`.env.example`](.env.example) for the supported settings. Do not commit `.env` or real credentials.

```bash
python -m uvicorn app.main:app --reload --env-file .env
```

Open http://localhost:8000. The first startup creates the tables, seeds the bundled dataset, and creates the test logins.
Without `DATABASE_URL`, it uses a local SQLite database. For PostgreSQL, set `DATABASE_URL` to your own database connection
string. The local MCP endpoint is `http://localhost:8000/mcp`; use the same test-token instructions above with the local base URL.

In another terminal, with the virtual environment activated, run:

```bash
python -m pytest -q
```

The automated tests start their own HTTP server and exercise the real MCP endpoint, with a scripted LLM instead of paid model
calls. They default to a temporary SQLite database. The PostgreSQL row-lock test is skipped on SQLite; the GitHub Actions
Tests workflow also runs against an isolated PostgreSQL instance. Never use your production database for local tests.

## Evals

`evals/run_evals.py` runs all 40 sample intents against a live server, one fresh user each, and checks carts against the
dataset rather than trusting the agent. If a city does not sell the dish, saying so honestly counts as success.

```bash
python evals/run_evals.py --base https://twiggy-genie-616v.onrender.com
```

It can also be started from the Actions tab ("Evals"). The saved [results](evals/results.json) and [summary](evals/results.md)
record the latest live evaluation run (not a guarantee that every future model response will be identical):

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

## AI Usage Log

AI assistance was used throughout development, as permitted by India AI Open. The following records the development and
verification contributions, including the final documentation audit.

### What AI (Claude) did

- Drafted much of the initial implementation, including FastAPI route structures, MCP tool schemas and handlers,
  dataset seeding, SQLite/PostgreSQL setup, and the `evals/run_evals.py` scaffold.
- Helped write the Genie chat UI, tests, MCP client connection examples (MCP Inspector, Cursor and Claude Desktop),
  and the documentation structure (`README.md` and `ARCHITECTURE.md`).
- Suggested the fallback model ordering (`LLM_MODELS`) and initial test/evaluation script structure.

### What I (Krish Jain) did

- Set up GitHub, Render, Neon and the model credentials; worked through the deployments, tested sign-up and ordering,
  and decided what to prioritise against the scoring criteria.
- Implemented and verified per-user authentication, fresh test-user creation through `/api/eval/token`, and isolation
  across carts, orders and `/mcp` bearer tokens.
- Enforced deterministic rules in code: keeping `place_order` away from the LLM until a plain "yes" after a preview,
  injecting chat allergens and price limits into tool calls, withholding restaurant descriptions to block prompt
  injections, checking `is_open`, computing distance-based travel time, and gating cancellation before out-for-delivery.
- Built and ran the delivery simulator (`SIM_SPEED`, default 10) and executed the 40-intent evaluation suite against
  the live deployment (39/40 passed; zero constraint violations recorded).
- Investigated the remaining failure (Intent 10, "chinese food, I am allergic to soy") and reviewed the code,
  environment variables and walkthrough edge cases before submission. This failure remains recorded above.

### What AI (ChatGPT/Codex) did during the submission audit

- Reviewed the existing source and documentation, scanned the cloned Git history for credential patterns, and checked
  the live application, test logins, token contract and MCP tool schemas.
- Ran the local SQLite test suite (47 passed, 1 skipped because it requires PostgreSQL) and improved the README setup
  instructions and AI usage disclosure. No application implementation or recorded evaluation results were changed.

## Decisions

- Genie's LLM is never given `place_order`. Code calls it, and only when the message after a preview is a plain yes.
- Allergens and price limits written in the chat are read by code and added to the tool calls.
- `is_open` decides whether a restaurant takes orders. `open_hours` is stored but not enforced.
- Travel time = straight-line distance x 1.3 at 25 km/h. Without coordinates, distance is measured from the city centre.
- Restaurant descriptions contain prompt injections, so no tool or API returns them.
- Orders can be cancelled until they are out for delivery.
