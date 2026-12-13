import asyncio

import httpx
import pytest

from engibot.sources.base import JobSource, SourceError
from engibot.sources.http import fetch_json, retry_delay


def patch_get(monkeypatch, responses):
    """Hace que cada get devuelva (o lance) lo siguiente de la lista."""

    calls = []

    async def fake_get(self, url, **kwargs):
        calls.append(kwargs)
        item = responses[min(len(calls) - 1, len(responses) - 1)]

        if isinstance(item, Exception):
            raise item

        return httpx.Response(
            status_code=item[0],
            json=item[1] if len(item) > 1 else None,
            headers=item[2] if len(item) > 2 else None,
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    return calls


def run(coro):
    return asyncio.run(coro)


def test_success_on_first_try(monkeypatch):
    calls = patch_get(monkeypatch, [(200, {"ok": True})])
    assert run(fetch_json("https://x.test", {"a": 1}, "Test")) == {"ok": True}
    assert len(calls) == 1


def test_server_errors_are_retried_until_success(monkeypatch):
    calls = patch_get(monkeypatch, [(503,), (502,), (200, [1])])
    assert run(fetch_json("https://x.test", None, "Test")) == [1]
    assert len(calls) == 3


def test_gives_up_after_the_last_attempt(monkeypatch):
    calls = patch_get(monkeypatch, [(500,)])

    with pytest.raises(SourceError, match="500"):
        run(fetch_json("https://x.test", None, "Test"))

    assert len(calls) == 3


def test_client_errors_are_not_retried(monkeypatch):
    calls = patch_get(monkeypatch, [(404,)])

    with pytest.raises(SourceError, match="404"):
        run(fetch_json("https://x.test", None, "Test"))

    assert len(calls) == 1


def test_network_errors_are_retried(monkeypatch):
    error = httpx.ConnectError("sin red")
    calls = patch_get(monkeypatch, [error, error, (200, {"ok": 1})])
    assert run(fetch_json("https://x.test", None, "Test")) == {"ok": 1}
    assert len(calls) == 3


def test_invalid_json_is_not_retried(monkeypatch):
    async def fake_get(self, url, **kwargs):
        return httpx.Response(
            200, content=b"no es json", request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    with pytest.raises(SourceError, match="JSONDecodeError"):
        run(fetch_json("https://x.test", None, "Test"))


def test_retry_after_is_respected_with_a_cap():
    assert retry_delay(0, "5") == 5.0
    assert retry_delay(0, "9999") == 30.0
    assert 0.5 <= retry_delay(0) <= 1.0
    assert 1.0 <= retry_delay(1) <= 2.0
    assert retry_delay(0, "mañana") <= 1.0


def test_user_agent_is_sent(monkeypatch):
    seen = {}
    original = httpx.AsyncClient.__init__

    def spy(self, *args, **kwargs):
        seen.update(kwargs.get("headers", {}))
        original(self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", spy)
    patch_get(monkeypatch, [(200, {})])
    run(fetch_json("https://x.test", None, "Test"))
    assert seen["User-Agent"].startswith("EngiBot/")


def test_downloads_are_cached_per_source(monkeypatch):
    calls = patch_get(monkeypatch, [(200, {"jobs": []})])

    class Dummy(JobSource):
        name = "dummy"

        async def search(self, keywords, location="", limit=20):
            return []

    source = Dummy()

    async def twice():
        await source.download("https://x.test", {"a": 1}, "Test")
        await source.download("https://x.test", {"a": 1}, "Test")
        await source.download("https://x.test", {"a": 2}, "Test")

    run(twice())
    assert len(calls) == 2