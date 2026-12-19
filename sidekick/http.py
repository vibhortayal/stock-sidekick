"""One shared async HTTP client. Every network read of the tools goes through get_text or get_json."""

import json

import httpx

from sidekick.errors import ToolError

USER_AGENT = "Mozilla/5.0 (stock-sidekick)"
_client: httpx.AsyncClient | None = None


class HttpStatusError(ToolError):
    def __init__(self, status: int, host: str):
        self.status = status
        super().__init__(f"The source {host} refused the request (HTTP {status}).", "Try again later.")


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(follow_redirects=True, headers={"User-Agent": USER_AGENT})
    return _client


async def aclose() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def get_text(url: str, *, params: dict | None = None, headers: dict | None = None, timeout: float = 15.0) -> str:
    host = httpx.URL(url).host
    try:
        response = await client().get(url, params=params, headers=headers, timeout=timeout)
    except httpx.TimeoutException:
        raise ToolError(f"The source {host} did not answer in {timeout:.0f} seconds.", "Try again later.") from None
    except httpx.HTTPError:
        raise ToolError(f"The source {host} did not answer.", "Try again later.") from None
    if not response.is_success:
        raise HttpStatusError(response.status_code, host)
    return response.text


async def get_json(url: str, *, params: dict | None = None, headers: dict | None = None, timeout: float = 15.0):
    text = await get_text(url, params=params, headers=headers, timeout=timeout)
    try:
        return json.loads(text)
    except ValueError:
        host = httpx.URL(url).host
        raise ToolError(f"The source {host} sent a page that is not data.", "Try again later.") from None
