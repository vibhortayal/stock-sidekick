"""Command line: python -m sidekick setup | ask | tool | tools | models | sources | serve"""

import argparse
import asyncio
import json
import os
import sys

from sidekick import agent, http, llm
from sidekick.errors import ToolError
from sidekick.runlog import RunLog
from sidekick.settings import load_env_file
from sidekick.tools import registry


def _short(value, limit: int = 600) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + f"... ({len(text)} characters)"


async def _tool(name: str, raw: str) -> int:
    try:
        args = json.loads(raw)
    except ValueError:
        print("The arguments must be JSON in single quotes, for example: " """'{"ticker": "NVDA"}'""", file=sys.stderr)
        return 1
    result = await registry.call_tool(name, args)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


async def _ask(question: str) -> int:
    from sidekick.server import log_dir

    try:
        model = await llm.make_llm()
    except ToolError as e:
        print(e)
        return 1
    run_log = RunLog(log_dir(), question, model=model.model)
    code = 0
    try:
        async for e in agent.run(question, model, log=run_log):
            if e["type"] == "llm_reply":
                asked = ", ".join(c["name"] for c in e["tool_calls"]) or "no tool"
                print(f"[turn {e['turn']}] LLM reply (asks for: {asked}) {e['text']}".rstrip())
            elif e["type"] == "tool_call":
                print(f"[turn {e['turn']}] Tool call: {e['name']} {_short(e['args'])}")
            elif e["type"] == "tool_result":
                print(f"[turn {e['turn']}] Tool result ({'ok' if e['ok'] else 'error'}): {_short(e['result'])}")
            elif e["type"] == "final":
                print(f"\nAnswer:\n{e['text']}")
            else:
                print(f"\nError: {e['message']}")
                code = 1
    finally:
        print(f"\nLog: {run_log.close()}")
        if hasattr(model, "aclose"):
            await model.aclose()
    return code


async def _models() -> int:
    try:
        provider = llm.provider_for(os.environ.get("SIDEKICK_MODEL", ""))
        for name in await llm.list_models(await llm.load_key(provider), provider=provider):
            print(name)
        return 0
    except ToolError as e:
        print(e)
        return 1


async def _sources() -> int:
    """One live call for each data source. A report only: the exit code is always 0."""

    checks = {
        "Yahoo prices": registry.call_tool("get_price_history", {"ticker": "SPY", "days": 5}),
        "Google News": registry.call_tool("get_stock_news", {"ticker": "NVDA", "days": 2}),
        "SEC EDGAR": registry.call_tool("get_recent_filings", {"ticker": "NVDA", "limit": 1}),
    }
    results = await asyncio.gather(*checks.values(), return_exceptions=True)
    for name, result in zip(checks, results):
        if isinstance(result, dict) and result.get("ok"):
            print(f"OK     {name}")
        else:
            print(f"FAIL   {name}: {result['error'] if isinstance(result, dict) else result}")
    return 0


def _tools() -> int:
    for t in registry.TOOLS.values():
        print(f"{t.name}\n  {t.description}\n  {json.dumps(t.parameters['properties'])}\n")
    return 0


async def _run(coro) -> int:
    try:
        return await coro
    finally:
        await http.aclose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sidekick", description="Stock Sidekick. Data only, not advice.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="pick the model and save the API key and SEC contact in .env")
    sub.add_parser("ask", help="ask the agent a question").add_argument("question")
    tool = sub.add_parser("tool", help="run one tool with JSON arguments")
    tool.add_argument("name")
    tool.add_argument("args", nargs="?", default="{}")
    sub.add_parser("tools", help="list the tools and their schemas")
    sub.add_parser("models", help="list the models your key can call")
    sub.add_parser("sources", help="test each data source with one live call")
    sub.add_parser("serve", help="start the local server for the Chrome side panel")
    args = parser.parse_args(argv)
    if args.command == "setup":
        from sidekick.setup_cmd import run_setup

        return run_setup()
    load_env_file()
    if args.command == "serve":
        import uvicorn

        from sidekick.server import HOST, PORT

        uvicorn.run("sidekick.server:app", host=HOST, port=PORT, log_level="info")
        return 0
    if args.command == "tools":
        return _tools()
    coro = {"ask": lambda: _ask(args.question), "tool": lambda: _tool(args.name, args.args),
            "models": _models, "sources": _sources}[args.command]()
    return asyncio.run(_run(coro))


if __name__ == "__main__":
    sys.exit(main())
