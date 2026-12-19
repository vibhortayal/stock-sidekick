"""Save one conversation: a .jsonl file (one event per line) and a readable .md copy."""

import json
import re
from datetime import datetime
from pathlib import Path

KEY = re.compile(r"AIza[0-9A-Za-z_\-]{35}")


def redact(text: str) -> str:
    return KEY.sub("[key removed]", text)


def _block(value) -> str:
    return "```json\n" + json.dumps(value, indent=2, ensure_ascii=False) + "\n```"


def to_markdown(question: str, model: str, events: list[dict]) -> str:
    out = ["# Stock Sidekick run", "", f"**Model:** {model or 'unknown'}", "", "## Question", "", question, "", "## Steps", ""]
    for e in events:
        if e["type"] == "llm_reply":
            asked = ", ".join(c["name"] for c in e["tool_calls"]) or "no tool"
            out += [f"### Turn {e['turn']}: LLM reply (asks for: {asked})", "", e["text"] or "_(no text)_", ""]
        elif e["type"] == "tool_call":
            out += [f"**Tool call: `{e['name']}`**", "", _block(e["args"]), ""]
        elif e["type"] == "tool_result":
            out += [f"**Tool result: `{e['name']}` ({'ok' if e['ok'] else 'error'})**", "", _block(e["result"]), ""]
        elif e["type"] == "final":
            out += ["## Answer", "", e["text"], ""]
        elif e["type"] == "error":
            out += ["## Error", "", e["message"], ""]
        elif e["type"] == "question":
            out += ["## Follow-up question", "", e["text"], "", "## Steps", ""]
    return "\n".join(out)


class RunLog:
    def __init__(self, directory: Path, question: str, *, model: str = ""):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", question.lower()).strip("-")[:40].strip("-") or "run"
        self.path = directory / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}.jsonl"
        self.question, self.model, self.events = question, model, []
        self._line({"type": "question", "text": question, "model": model})

    def _line(self, event: dict) -> None:
        with self.path.open("a") as f:
            f.write(redact(json.dumps(event, ensure_ascii=False)) + "\n")

    def write(self, event: dict) -> None:
        self.events.append(event)
        self._line(event)

    def add_question(self, text: str) -> None:
        """A follow-up question in the same conversation."""
        self.write({"type": "question", "text": text})

    def close(self) -> Path:
        """Write the readable copy. It can be called again after more questions."""
        markdown = self.path.with_suffix(".md")
        markdown.write_text(redact(to_markdown(self.question, self.model, self.events)))
        return markdown
