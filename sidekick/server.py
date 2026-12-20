"""The local server for the Chrome side panel. It listens on 127.0.0.1 only and streams the agent's events."""

import asyncio
import contextlib
import json
import logging
import os
import re
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from sidekick import agent, http, llm
from sidekick.errors import ToolError
from sidekick.runlog import RunLog
from sidekick.tools import alerts

HOST, PORT = "127.0.0.1", 8765
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
EXTENSION = "chrome-extension://"
log = logging.getLogger("sidekick")


def log_dir() -> Path:
    """Each chat's log goes on this computer, outside the repo: ~/.stock-sidekick/logs, or SIDEKICK_LOG_DIR."""
    return Path(os.environ.get("SIDEKICK_LOG_DIR") or Path.home() / ".stock-sidekick" / "logs")


class LocalOnly:
    """Refuse web pages. Only the extension (or a tool with no Origin, such as curl) can call the server."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        origin = headers.get("origin")
        host = headers.get("host", "").rsplit(":", 1)[0]
        if host not in ALLOWED_HOSTS or (origin is not None and not origin.startswith(EXTENSION)):
            return await JSONResponse({"error": "This server answers only the Stock Sidekick extension."}, status_code=403)(scope, receive, send)
        cors = [] if origin is None else [
            (b"access-control-allow-origin", origin.encode()), (b"vary", b"Origin"),
            (b"access-control-allow-methods", b"GET, POST, OPTIONS"), (b"access-control-allow-headers", b"content-type")]
        if scope["method"] == "OPTIONS":
            return await Response(status_code=204, headers={k.decode(): v.decode() for k, v in cors})(scope, receive, send)

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": list(message.get("headers", [])) + cors}
            await send(message)

        await self.app(scope, receive, send_with_cors)


_key_seen: bool | None = None  # the panel polls /health; read the Keychain once, not on every poll


async def health(request: Request) -> JSONResponse:
    global _key_seen
    if not _key_seen:
        try:
            await llm.load_key(llm.provider_for(os.environ.get("SIDEKICK_MODEL", "")))
            _key_seen = True
        except ToolError:
            _key_seen = False
    key = bool(_key_seen) or os.environ.get("SIDEKICK_FAKE_LLM") == "1"
    return JSONResponse({"ok": True, "model": os.environ.get("SIDEKICK_MODEL") or None, "key": key})


async def fired_alerts(request: Request) -> JSONResponse:
    try:
        return JSONResponse({"fired": alerts.take_fired()})
    except ToolError as e:
        return JSONResponse({"fired": [], "error": str(e)})


MAX_CHATS = 20  # conversations kept in memory; the oldest goes first. All are lost when the server stops.
CHATS: dict[str, dict] = {}  # chat id -> {"history": [...], "log": RunLog or None}
CHAT_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def _chat(chat_id: str | None) -> dict:
    if chat_id is None:
        return {"history": [], "log": None}
    if chat_id not in CHATS:
        CHATS[chat_id] = {"history": [], "log": None}
        while len(CHATS) > MAX_CHATS:
            CHATS.pop(next(iter(CHATS)))
    return CHATS[chat_id]


async def ask(request: Request) -> Response:
    try:
        body = await request.json()
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    question = body["question"].strip() if isinstance(body.get("question"), str) else ""
    if not 1 <= len(question) <= 1000:
        return JSONResponse({"error": 'Send JSON with a "question" of 1 to 1000 characters.'}, status_code=400)
    chat_id = body.get("chat_id")
    if chat_id is not None and not (isinstance(chat_id, str) and CHAT_ID.match(chat_id)):
        return JSONResponse({"error": "chat_id must be 8 to 64 letters, digits or dashes."}, status_code=400)
    chat = _chat(chat_id)

    async def stream():
        try:
            model = await (request.app.state.llm_factory or llm.make_llm)()
        except ToolError as e:
            yield _sse({"type": "error", "turn": 0, "message": str(e)})
            return
        if chat["log"] is None:
            chat["log"] = RunLog(log_dir(), question, model=model.model)
        else:
            chat["log"].add_question(question)
        try:
            async for event in agent.run(question, model, log=chat["log"], history=chat["history"]):
                yield _sse(event)
        finally:
            chat["log"].close()
            if hasattr(model, "aclose"):
                await model.aclose()

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"cache-control": "no-store"})


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


async def alert_loop(interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            for alert in await alerts.check_alerts():
                log.info("Alert fired: %s %s %s", alert["ticker"], alert["direction"], alert["level"])
        except Exception as e:  # one bad check must not stop the loop
            log.warning("Alert check failed: %s", type(e).__name__)


def create_app(*, llm_factory=None, alert_interval: float = 60.0) -> Starlette:
    @contextlib.asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(alert_loop(alert_interval))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await http.aclose()

    app = Starlette(routes=[Route("/health", health), Route("/alerts", fired_alerts), Route("/ask", ask, methods=["POST"])], lifespan=lifespan)
    app.state.llm_factory = llm_factory
    app.add_middleware(LocalOnly)
    return app


app = create_app()
