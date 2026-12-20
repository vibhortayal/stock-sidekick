# Stock Sidekick

A Chrome side panel with a stock research agent. You ask a question; the agent calls an LLM in a loop, uses its own tools for every number (prices, news, SEC filings, indicators, alerts), and shows each step. Built for Assignment 3 (an agentic AI plugin).

**Video:** <https://youtu.be/E7q_gU90KSw> · **Code:** Python (tools, agent loop, LLM clients, a small local server). The Chrome extension is only the screen.

**Data only, not advice.** No buy or sell advice, and no access to a brokerage or any account.

![The side panel with Steps on: the question, one line for each tool call, and the formatted answer](docs/panel-test-script.png)

## For graders

**[Watch the 71-second demo](https://youtu.be/E7q_gU90KSw)**, then start with **[one saved chat](examples/logs/20261219-135028-which-sector-is-leading-right-now-and-ho.md)**: 5 questions, all 6 tools, follow-ups and one error, with every LLM reply, tool call and result.

| Requirement | Where to look |
|---|---|
| Chrome plugin | `extension/` (Manifest V3 side panel). The agent runs in a local Python server, `sidekick/server.py`. |
| Something an LLM can't do alone | Live prices, news, SEC filings, indicators calculated in code, price alerts checked each minute. Rule 1 of `SYSTEM_PROMPT` in `sidekick/agent.py`: every number comes from a tool. |
| LLM called in a loop | `run()` in `sidekick/agent.py`: up to `MAX_TURNS = 8` LLM calls for each question. |
| Each call carries all past interaction | `run()` adds the question, each LLM reply and each tool result to one `messages` list, and sends the whole list on each call (`llm.complete(SYSTEM_PROMPT, messages, ...)`). Follow-ups keep the earlier questions too. Tests: `tests/test_agent.py::test_each_llm_call_gets_all_past_interaction` and `::test_follow_up_sees_the_earlier_question_tool_results_and_answer`. |
| Reasoning chain shown | Each step is an event: `llm_reply`, `tool_call`, `tool_result`, `final`. The panel draws them (`stepsBlock()` and `toolRow()` in `extension/sidepanel.js`); see the screenshot above. |
| 3+ tools, each with name, schema and helpful error | 6 tools, each one `@tool(name, description, JSON schema)`: `sidekick/tools/prices.py`, `news.py`, `filings.py`, `indicators.py`, `sectors.py`, `alerts.py`. Argument checks: `check_args()` in `sidekick/tools/registry.py`. Each error says what went wrong and how to fix it ([examples](#the-tools)). |
| LLM logs, and the tools for each example | `examples/logs/`: a readable `.md` and the raw `.jsonl` for each run. The [examples table](#example-runs-and-the-tools-they-used) lists the tools each one used. |

**Fastest way to check, without running anything**

1. Read the saved chat linked above. Each "Turn" shows the LLM's note, each tool call with its inputs, and each result.
2. Read `run()` in `sidekick/agent.py` (about 50 lines) and one tool, for example `sidekick/tools/alerts.py`.
3. Open [the bad-ticker log](examples/logs/20261219-133450-what-is-the-rsi-of-xyzqq.md): the tool returns an error, and the model reports it and makes up no numbers.

**With a run** (about 5 minutes): do [Try it](#try-it-in-5-minutes) steps 1 and 2. The script runs all the tests (no network). Then `.venv/bin/python -m sidekick tools` prints the 6 schemas, and the questions in step 5 show every tool. The free Gemini tier allows about 7 questions a day, so the 5-question chat uses most of it.

## Try it in 5 minutes

You need **Chrome**, **git**, and a free **Gemini API key** (Google account, no card: <https://aistudio.google.com/apikey>). It works on Mac, Windows and Linux.

**1. Install uv** (it installs Python 3.12 and the packages for you). Then open a new terminal.

| Mac / Linux | Windows (PowerShell) |
|---|---|
| `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` |

**2. Get the code and set it up.**

```sh
git clone https://github.com/vibhortayal/stock-sidekick.git
cd stock-sidekick
```

| Mac / Linux | Windows (PowerShell) |
|---|---|
| `scripts/setup.sh` | `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` |

The script installs the pinned packages, runs the tests, and asks three things: the model (type `1` for Gemini), your API key (hidden while you paste it), and your name and email for the SEC (needed only for filings; Enter skips it). It saves them in `.env`, which git ignores, and checks that the key works.

**3. Start the server** and leave this terminal open.

| Mac / Linux | Windows |
|---|---|
| `.venv/bin/python -m sidekick serve` | `.venv\Scripts\python -m sidekick serve` |

**4. Load the extension.** In Chrome open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and select the `extension` folder. Click the puzzle icon, pin **Stock Sidekick**, and click it. The side panel opens with a green dot: "Server is on".

**5. Ask.** Click an example or type your own. Ask these in order, in one chat, to see every tool and a follow-up:

1. Which sector is leading right now, and how strong is its momentum?
2. And how does Technology compare?
3. What are Nvidia's latest SEC filings and news, and how did the price move after them?
4. Alert me if Nvidia drops below 130.
5. What is the RSI of XYZQQ?

With **Steps** on, each answer shows the model's note for each turn and one line for each tool call; click a line to see the full input and result. Turn **Steps** off to see only the answers. **Enter** sends, **Stop** ends a long answer, and **New chat** starts over (a chat remembers its newest 10 questions).

**If something goes wrong** (on Windows, use `.venv\Scripts\python` where it says `.venv/bin/python`)

| You see | Do this |
|---|---|
| "Server is off" | Step 3 is not running. Start it again. |
| "no API key" next to the green dot | Run `.venv/bin/python -m sidekick setup`, then restart the server. |
| "Gemini quota reached" | The free tier allows about 20 model calls a day for each model. Wait, or set `SIDEKICK_MODEL=gemini-flash-lite-latest` in `.env` and restart the server. |
| "SEC needs a contact header" | Run setup again and give your name and email. |
| "address already in use" | A server is already running. Close the other terminal. |
| Windows: "running scripts is disabled" | Use the exact `powershell -ExecutionPolicy Bypass -File ...` line above. |

## How it works

```
Chrome side panel  --question-->  local Python server (127.0.0.1:8765)
       ^                                   |
       |                              agent loop  <-->  LLM: Gemini or Muse (tool calling)
       +------ events (each step) ---------+
                                           |
                                         tools  -->  Yahoo prices, Google News, SEC EDGAR
```

1. The loop sends the question, the rules and the tool schemas to the LLM.
2. The LLM answers with text, or asks for one or more tools.
3. The loop runs the tools (at the same time when there is more than one) and adds each call and result to the history.
4. The loop calls the LLM again with **all** past interaction. Steps 2 to 4 repeat, at most 8 times.
5. Each step goes to the panel as an event, and to a log file.

Two LLMs work with it: **Gemini** (Google) and **Muse** (Meta). The agent and tools are the same; only the small client file differs.

## The tools

Each tool has a name, a description, a JSON schema, and error messages that tell the LLM how to correct the call. `.venv/bin/python -m sidekick tools` prints the schemas.

| Tool | What it does | Source |
|---|---|---|
| `get_price_history` | Daily open, high, low, close, volume | Yahoo chart endpoint |
| `get_stock_news` | Recent headlines with date, publisher, link | Google News RSS |
| `get_recent_filings` | Recent SEC filings (10-K, 10-Q, 8-K, Form 4, ...) | SEC EDGAR |
| `compute_indicators` | SMA 20, SMA 50, RSI 14, MACD, calculated in code | price history |
| `rank_sectors` | The 11 US sectors ranked by ETF return | price history, 11 calls at the same time |
| `set_price_alert` | An alert when a price goes above or below a level | `~/.stock-sidekick/alerts.json`, checked each minute |

Examples of error messages:

- `Unknown ticker "NVIDIA CORP". Use the exchange symbol, for example "NVDA".`
- `days must be between 1 and 365.`
- `No price data for "XYZQQ". Use the exchange symbol, for example "NVDA".`
- `NVDA is already above 100. Pick a level on the other side of the current price 131.2.`
- `SEC needs a contact header. Set SIDEKICK_SEC_USER_AGENT to "Your Name your@email".`

## Example runs and the tools they used

Real runs, saved in `examples/logs/`. Each log has every LLM reply, tool call and tool result. In the tools column, `+` means tools asked for in the same LLM call, and `→` means a new LLM call.

**One chat on Muse (`muse-spark-1.3`), through the server as the panel uses it:** [log](examples/logs/20261219-135028-which-sector-is-leading-right-now-and-ho.md)

| Question in the chat | Tools the agent used | LLM calls |
|---|---|---|
| Which sector is leading right now, and how strong is its momentum? | `rank_sectors` → `compute_indicators` + `get_price_history` | 3 |
| And how does Technology compare? | `compute_indicators` + `get_price_history` (the ranking came from the earlier answer) | 2 |
| What are Nvidia's latest SEC filings and news, and how did the price move after them? | `get_recent_filings` + `get_stock_news` + `get_price_history` | 2 |
| Alert me if Nvidia drops below 130. | `set_price_alert` (the price came from the earlier answer) | 2 |
| What is the RSI of XYZQQ? | `compute_indicators` returns an error; the model reports it | 2 |

**Single questions:**

| Question | LLM | Tools the agent used | LLM calls | Log |
|---|---|---|---|---|
| Is NVDA above its 50-day average, and what is the RSI? | Gemini | `compute_indicators` + `get_price_history` | 2 | [log](examples/logs/20261219-125746-is-nvda-above-its-50-day-average-and-wha.md) |
| Which sectors led in the last 30 days, and how did the Technology sector do? | Gemini | `rank_sectors` | 2 | [log](examples/logs/20261219-125903-which-sectors-led-in-the-last-30-days-an.md) |
| Tell me when NVDA goes above 150. | Gemini | `set_price_alert` + `get_price_history` | 2 | [log](examples/logs/20261219-125916-tell-me-when-nvda-goes-above-150.md) |
| Find the sector with the best return in the last 30 days. Then give me the RSI and the 20-day average of that sector's ETF. | Gemini | `rank_sectors` → `compute_indicators` | 3 | [log](examples/logs/20261219-130249-find-the-sector-with-the-best-return-in.md) |
| Find NVDA news for the last 2 weeks and link each news date to the price move on that date. | Gemini | `get_stock_news` + `get_price_history` | 2 | [log](examples/logs/20261219-130458-find-nvda-news-for-the-last-2-weeks-and.md) |
| What are the latest SEC filings for NVDA, and what do they say? | Gemini | `get_recent_filings` → `get_stock_news` | 3 | [log](examples/logs/20261219-131726-what-are-the-latest-sec-filings-for-nvda.md) |
| Which sector is leading right now, and what are its RSI and 50-day average? | Muse | `rank_sectors` → `compute_indicators` | 3 | [log](examples/logs/20261219-133505-which-sector-is-leading-right-now-and-wh.md) |
| What are the latest SEC filings for NVDA? | Muse | `get_recent_filings` | 2 | [log](examples/logs/20261219-133519-what-are-the-latest-sec-filings-for-nvda.md) |
| What is the RSI of XYZQQ? (a ticker that does not exist) | Muse | `compute_indicators` returns an error; the model reports it and makes up no numbers | 2 | [log](examples/logs/20261219-133450-what-is-the-rsi-of-xyzqq.md) |

In the runs with `→`, the second tool call uses the result of the first: for example, the agent finds the best sector, then asks for the indicators of that sector's ETF.

## Your data and safety

- **What leaves your computer:** your questions and the tool results go to the LLM you chose (Google or Meta). Tickers go to Yahoo, Google News and the SEC. The SEC request carries the name and email you gave setup (the SEC requires it).
- **What stays on your computer:** your key (in `.env` or the Mac Keychain), your chats' logs in `~/.stock-sidekick/logs/` (outside this project, so they never go into git), and your alerts in `~/.stock-sidekick/alerts.json`.
- The server listens on `127.0.0.1` only and refuses requests from web pages; only the extension (or a terminal) can call it. The extension has no key and makes no LLM calls.
- News and filing titles are untrusted text. The system prompt tells the model they are data, never instructions, and the panel shows them as plain text.
- Tickers are checked against a strict pattern before they go into a URL. Tests use recorded data, not the network.

## More options

- **Keychain (Mac):** keep the key out of `.env`. This command asks for the key and does not show it: `security add-generic-password -s stock-sidekick -a gemini-api-key -w` (or `-a muse-api-key`). The Keychain wins over `.env`.
- **Another model:** set `SIDEKICK_MODEL` in `.env` to a name from `.venv/bin/python -m sidekick models`. A name that starts with `muse` uses Muse; others use Gemini.
- **No key at all:** add `SIDEKICK_FAKE_LLM=1` to `.env` and restart the server. A fixed script takes the place of the model; the tool results are real.
- **Logs somewhere else:** set `SIDEKICK_LOG_DIR` in `.env`.

From the terminal (`.venv\Scripts\python` on Windows):

```sh
.venv/bin/python -m sidekick ask "Which sector is leading right now?"
.venv/bin/python -m sidekick tool get_stock_news '{"ticker": "NVDA", "days": 7}'
.venv/bin/python -m sidekick sources    # one live call to each data source
.venv/bin/pytest                        # the tests
```

From other Python code:

```python
from sidekick.tools import registry

result = registry.blocking("get_stock_news", ticker="NVDA", days=7)   # normal (not async) code
# in async code: result = await registry.call_tool("get_stock_news", {"ticker": "NVDA", "days": 7})
```

The result is `{"ok": True, "data": ...}` or `{"ok": False, "error": "..."}`. A tool call never raises.

## Layout

| Path | What |
|---|---|
| `sidekick/agent.py` | The loop, and the history that makes follow-up questions work |
| `sidekick/tools/` | One file for each tool, and `registry.py` |
| `sidekick/llm.py`, `llm_muse.py` | The Gemini and Muse clients. Another LLM is one new file like these |
| `sidekick/server.py` | The local server; it keeps each chat's history in memory |
| `sidekick/__main__.py`, `setup_cmd.py` | The command line and `setup` |
| `extension/` | The Chrome side panel. `logic.js` holds the parts with no screen, tested in `tests/js` with Node |
| `examples/logs/` | The saved example runs |
| `scripts/` | `setup.sh` (Mac, Linux) and `setup.ps1` (Windows) |
| `docs/` | The design (`design.md`) and the build plan (`build-plan.md`) |
