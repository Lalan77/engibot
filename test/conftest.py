import pytest


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch):
    """Los reintentos no esperan de verdad en los tests."""

    async def instant(seconds):
        return None

    monkeypatch.setattr("engibot.sources.http.pause", instant)