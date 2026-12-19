"""The tool registry: each tool has a name, a description, a JSON schema and an async function."""

import asyncio
import re
from dataclasses import dataclass
from typing import Awaitable, Callable

from sidekick import http
from sidekick.errors import ToolError

TICKER = re.compile(r"^[A-Z][A-Z0-9-]{0,9}$")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., Awaitable[dict]]


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, parameters: dict):
    def register(fn):
        TOOLS[name] = Tool(name, description, parameters, fn)
        return fn

    return register


def normalize_ticker(raw: str) -> str:
    ticker = str(raw).strip().upper().replace(".", "-")
    if not TICKER.match(ticker):
        raise ToolError(f'Unknown ticker "{str(raw)[:20]}".', 'Use the exchange symbol, for example "NVDA".')
    return ticker


def _check_value(name: str, value, spec: dict):
    kind = spec.get("type")
    if kind == "string":
        if not isinstance(value, str):
            raise ToolError(f"{name} must be a string.")
    elif kind in ("integer", "number"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ToolError(f"{name} must be a number.")
        if kind == "integer":
            if float(value) != int(value):
                raise ToolError(f"{name} must be a whole number.")
            value = int(value)
        low, high = spec.get("minimum"), spec.get("maximum")
        if low is not None and high is not None and not low <= value <= high:
            raise ToolError(f"{name} must be between {low} and {high}.")
        if "exclusiveMinimum" in spec and not value > spec["exclusiveMinimum"]:
            raise ToolError(f"{name} must be more than {spec['exclusiveMinimum']}.")
    elif kind == "array":
        if not isinstance(value, list):
            raise ToolError(f"{name} must be a list.")
        low, high = spec.get("minItems", 0), spec.get("maxItems", 100)
        if not low <= len(value) <= high:
            raise ToolError(f"{name} must have {low} to {high} items.")
        value = [_check_value(f"each item of {name}", item, spec.get("items", {})) for item in value]
    if "enum" in spec and value not in spec["enum"]:
        raise ToolError(f"{name} must be one of: {', '.join(map(str, spec['enum']))}.")
    return value


def check_args(tool_: Tool, args: dict) -> dict:
    if not isinstance(args, dict):
        raise ToolError("The arguments must be a JSON object.")
    properties = tool_.parameters.get("properties", {})
    for key in args:
        if key not in properties:
            raise ToolError(f'Unknown argument "{key}".', f"Allowed arguments: {', '.join(properties) or 'none'}.")
    for key in tool_.parameters.get("required", []):
        if key not in args:
            raise ToolError(f'Missing argument "{key}".')
    return {key: _check_value(key, value, properties[key]) for key, value in args.items()}


async def call_tool(name: str, args: dict) -> dict:
    """Run one tool. It never raises: the result is {"ok": True, "data": ...} or {"ok": False, "error": "..."}."""
    tool_ = TOOLS.get(name)
    if tool_ is None:
        return {"ok": False, "error": f'Unknown tool "{name}". Known tools: {", ".join(sorted(TOOLS))}.'}
    try:
        return {"ok": True, "data": await tool_.fn(**check_args(tool_, args))}
    except ToolError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # a tool must not stop the agent loop
        return {"ok": False, "error": f"The tool {name} failed ({type(e).__name__}). Try again or use another tool."}


def blocking(name: str, **args) -> dict:
    """For code that is not async (for example the fund): run one tool and wait for the result."""

    async def run():
        try:
            return await call_tool(name, args)
        finally:
            await http.aclose()

    return asyncio.run(run())
