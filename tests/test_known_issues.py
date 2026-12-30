"""
Bugs found while writing these tests.

Each test states the intended behaviour and is expected to fail until the bug is
fixed; strict mode then makes the passing test fail so the marker gets removed.
"""

from unittest.mock import AsyncMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.airbolt.hub import Hub, InvalidCredentialsError

from .conftest import FakeAirbolt, FakeResponse


@pytest.mark.xfail(
    strict=True,
    reason="hub catches aiohttp.web.HTTPClientError; the client raises "
    "aiohttp.ClientResponseError",
)
async def test_failed_login_raises_invalid_credentials(
    hass: HomeAssistant, airbolt: FakeAirbolt
) -> None:
    """A refused login should be reported as bad credentials."""
    airbolt.queued = [FakeResponse(403, {})]
    hub = Hub(hass)
    try:
        with pytest.raises(InvalidCredentialsError):
            await hub.verify_credentials("tester", "wrong")
    finally:
        await hub.close()


@pytest.mark.xfail(
    strict=True,
    reason="a 401 from /login makes the client wait 500 s and log in again, forever",
)
async def test_unauthorized_login_gives_up(
    hass: HomeAssistant, airbolt: FakeAirbolt, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 401 at login should fail promptly."""
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    airbolt.queued = [FakeResponse(401, {}) for _ in range(3)]
    hub = Hub(hass)
    try:
        await hub.verify_credentials("tester", "wrong")
        # Only reachable because the fake stops refusing after three attempts.
        assert len(airbolt.requests) == 1
    finally:
        await hub.close()
