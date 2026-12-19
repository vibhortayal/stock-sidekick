"""python -m sidekick setup: ask for the model, the API key and the SEC contact, and write them to .env."""

import asyncio
import getpass
import os
from pathlib import Path

from sidekick.errors import ToolError

CHOICES = {
    "1": ("gemini", "gemini-flash-latest", "GEMINI_API_KEY", "Gemini (free key, no card: https://aistudio.google.com/apikey)"),
    "2": ("muse", "muse-spark-1.3", "MUSE_API_KEY", "Muse by Meta (key from https://dev.meta.ai)"),
}


def _clean(text: str) -> str:
    """One line with no quotes, so an answer can never add or break a line of .env."""
    return text.replace('"', "").replace("'", "").replace("\r", "").replace("\n", "").strip()


def _read(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.is_file() else []


def _value(lines: list[str], name: str) -> str:
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip('"').strip("'")
    return ""


def _set(lines: list[str], name: str, value: str) -> list[str]:
    new = f'{name}="{value}"'
    out, done = [], False
    for line in lines:
        if line.partition("=")[0].strip() == name and not line.lstrip().startswith("#"):
            if not done:
                out.append(new)
                done = True
        else:
            out.append(line)
    return out if done else out + [new]


async def _check_key(provider: str, key: str) -> str | None:
    """None when the key works; otherwise the reason. Listing models uses no model quota."""
    from sidekick import llm

    try:
        await llm.list_models(key, provider=provider)
        return None
    except ToolError as e:
        return str(e)
    except Exception as e:  # network trouble: no detail, it can hold the key
        return f"The key check failed ({type(e).__name__}). Check the network."


def run_setup(path: Path | str = ".env", *, ask=input, ask_secret=getpass.getpass, check_key=_check_key, out=print) -> int:
    path = Path(path)
    lines = _read(path)
    out("Stock Sidekick setup. Your answers go in the .env file in this folder (git ignores it).\n")
    for number, (_, _, _, label) in CHOICES.items():
        out(f"  {number}. {label}")
    choice = ask("Which model? Type 1 or 2: ").strip()
    while choice not in CHOICES:
        choice = ask("Please type 1 or 2: ").strip()
    provider, model, key_name, _ = CHOICES[choice]

    key = _clean(ask_secret(f"Paste your {provider.title()} API key (it is not shown; Enter keeps the current one): "))
    key = key or _value(lines, key_name)
    if not key:
        out("No key was given. Run setup again when you have one.")
        return 1

    saved = _value(lines, "SIDEKICK_SEC_USER_AGENT")
    skip = f"or press Enter to keep '{saved}'" if saved else "or press Enter to skip (the filings tool then will not work)"
    contact = _clean(ask("For SEC filings, the SEC asks for your name and email, for example 'Ada Lovelace ada@example.com'.\n"
                         f"Type them, {skip}: "))

    lines = _set(lines, "SIDEKICK_MODEL", model)
    lines = _set(lines, key_name, key)
    if contact:
        lines = _set(lines, "SIDEKICK_SEC_USER_AGENT", contact)
    path.write_text("\n".join(lines) + "\n")
    if os.name == "posix":
        path.chmod(0o600)
    out(f"\nSaved to {path.name}.")

    problem = asyncio.run(check_key(provider, key))
    if problem:
        out(f"The key did not work: {problem}")
        return 1
    out(f"The {provider.title()} key works. Model: {model}.")
    python = ".venv\\Scripts\\python" if os.name == "nt" else ".venv/bin/python"
    out(f"\nNext: start the server with:  {python} -m sidekick serve")
    out("Then load the extension folder in Chrome (README, step 4).")
    return 0
