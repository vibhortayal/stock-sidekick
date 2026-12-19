# Stock Sidekick

Built for Assignment 3: an agentic AI plugin. A stock research agent that calls an LLM in a loop, uses its own tools for every number, and shows each step.

Almost all of the code is Python: the tools, the agent loop, the LLM client and a small local server. The Chrome extension is only the screen.

**Data only, not advice.** The agent gives prices, news, filings and indicators. It gives no buy or sell advice. It has no access to a brokerage or to any account.

![The side panel with the fixed test script](docs/panel-test-script.png)

## How it works

```
Chrome side panel  --question-->  local Python server (127.0.0.1:8765)
       ^                                   |
       |                              agent loop  <-->  Gemini (function calling)
       +------ events (each step) ---------+
                                           |
                                         tools  -->  Yahoo prices, Google News, SEC EDGAR
```

1. The loop sends the question, the rules and the tool schemas to the LLM.
2. The LLM answers with text, or it asks for one or more tools.
3. The loop runs the tools (at the same time when there is more than one) and adds each call and result to the history.
4. The loop calls the LLM again with **all** past interaction. Steps 2 to 4 repeat, at most 8 times.
5. Each step is an event: `llm_reply`, `tool_call`, `tool_result`, `final`, `error`. The panel draws one card for each event, and each run is saved in `logs/`.

## The tools

Each tool has a name, a description, a JSON schema, and error messages that tell the LLM how to correct the call. Run `python -m sidekick tools` to see the schemas.

| Tool | What it does | Source |
|---|---|---|
| `get_price_history` | Daily open, high, low, close, volume | Yahoo chart endpoint |
| `get_stock_news` | Recent headlines with date, publisher, link | Google News RSS |
| `get_recent_filings` | Recent SEC filings (10-K, 10-Q, 8-K, Form 4, ...) | SEC EDGAR |
| `compute_indicators` | SMA 20, SMA 50, RSI 14, MACD, calculated in code | price history |
| `rank_sectors` | The 11 US sectors ranked by ETF return | price history, 11 calls at the same time |
| `set_price_alert` | An alert when a price goes above or below a level | local file, checked each minute |

Examples of error messages:

- `Unknown ticker "NVIDIA CORP". Use the exchange symbol, for example "NVDA".`
- `days must be between 1 and 365.`
- `NVDA is already above 100. Pick a level on the other side of the current price 131.2.`
- `SEC needs a contact header. Set SIDEKICK_SEC_USER_AGENT to "Your Name your@email".`

## Set-up (Mac)

You need [uv](https://docs.astral.sh/uv/) and Chrome.

```sh
scripts/setup.sh                      # makes .venv (Python 3.12), installs the pinned packages, runs the tests

# The Gemini key, in the macOS Keychain (the command asks for the key; it is not shown):
security add-generic-password -s stock-sidekick -a gemini-api-key -w
# or: export GEMINI_API_KEY=...

.venv/bin/python -m sidekick models                     # the models your key can call
```

Then make a file `.env` in this folder (git ignores it) with your settings:

```sh
# The SEC asks for a contact (for get_recent_filings):
SIDEKICK_SEC_USER_AGENT="Your Name your@email"
# One name from the models list:
SIDEKICK_MODEL=gemini-flash-latest
```

```sh
.venv/bin/python -m sidekick sources                    # tests each data source
```

The first time, macOS can ask if `security` may read the key. Select **Always Allow**.

## Use it

In the terminal:

```sh
.venv/bin/python -m sidekick ask "Is NVDA above its 50-day average, and what is the RSI?"
.venv/bin/python -m sidekick tool get_stock_news '{"ticker": "NVDA", "days": 7}'
```

In Chrome:

1. `.venv/bin/python -m sidekick serve`
2. `chrome://extensions` → **Developer mode** → **Load unpacked** → select the `extension` folder.
3. Click the Stock Sidekick button. The side panel opens. Type a question and press **Ask**.
4. **Copy log** copies the full run as Markdown.

To see the panel with no API key, start the server with `SIDEKICK_FAKE_LLM=1`. A fixed script then takes the place of the model; the tool results are real.

## Example questions and the tools the agent used

The logs of the real runs are in `logs/`. This table is filled from those logs.

| Question | Tools the agent used |
|---|---|
| _to be added from the demo runs_ | |

## Safety rules in the code

- The server listens on `127.0.0.1` only. It refuses each request that comes from a web page; only the extension (or a terminal) can call it.
- The API key stays in Python. The extension has no key and makes no LLM calls.
- News and filing titles are untrusted text. The system prompt tells the model that they are data and never instructions, and the panel writes them as plain text.
- Tickers are checked against a strict pattern before they go into a URL.
- Tests do not use the network. Each source has a recorded fixture.

## Use the tools from other Python code

```python
from sidekick.tools import registry

result = registry.blocking("get_stock_news", ticker="NVDA", days=7)   # normal (not async) code
# in async code: result = await registry.call_tool("get_stock_news", {"ticker": "NVDA", "days": 7})
```

The result is `{"ok": True, "data": ...}` or `{"ok": False, "error": "..."}`. A tool call never raises.

## Tests

```sh
.venv/bin/pytest
```

## Layout

| Path | What |
|---|---|
| `sidekick/tools/` | One file for each tool, and `registry.py` |
| `sidekick/agent.py` | The loop |
| `sidekick/llm.py` | The LLM interface and the Gemini client. Another model is one new class |
| `sidekick/server.py` | The local server |
| `sidekick/__main__.py` | The command line |
| `extension/` | The Chrome side panel |
| `docs/superpowers/` | The design and the build plan |
