"""The REST API client."""

from collections.abc import AsyncIterator

import pytest
from aiohttp import ClientResponseError

from custom_components.airbolt.airbolt_api.client import (
    AirboltClient,
    AirboltClientError,
)

from .conftest import (
    DEVICE_ID,
    DEVICE_UUID,
    FakeAirbolt,
    FakeResponse,
    login_payload,
)


@pytest.fixture
async def client(airbolt: FakeAirbolt) -> AsyncIterator[AirboltClient]:
    """Return a logged-in client with the request log cleared."""
    async with AirboltClient() as api:
        await api.login("tester", "test-password")
        airbolt.requests.clear()
        yield api


async def test_login_sets_authorization(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """The token from login is sent with later requests."""
    assert client.auth_header == "Basic test-token"
    assert airbolt.headers["Authorization"] == "Basic test-token"


async def test_auth_header_is_empty_before_login(airbolt: FakeAirbolt) -> None:
    """There is no token until login succeeds."""
    async with AirboltClient() as api:
        assert api.auth_header == ""


async def test_reads(client: AirboltClient) -> None:
    """Responses are parsed into models."""
    assert (await client.get_user_info()).username == "tester"
    assert [d.device_uuid for d in await client.find_devices()] == [DEVICE_UUID]
    page = await client.get_device_history_page(DEVICE_UUID)
    assert page.data[0].latitude == 40.0  # noqa: PLR2004


async def test_get_raises_on_server_error(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """A failed read raises instead of returning nothing."""
    airbolt.queued = [FakeResponse(500, {})]
    with pytest.raises(ClientResponseError):
        await client.get_user_info()


@pytest.mark.parametrize(
    ("call", "args", "method", "path", "body"),
    [
        (
            "request_location",
            (DEVICE_UUID,),
            "POST",
            f"/api/devices/locate/{DEVICE_UUID}",
            {"locationReportMode": "once"},
        ),
        (
            "update_tracking_mode",
            (DEVICE_UUID, "auto"),
            "PUT",
            f"/v3/api/devices/tracking-mode/{DEVICE_UUID}",
            {"tracking_mode": "auto"},
        ),
        (
            "update_operating_mode",
            (DEVICE_ID, "responsiveness"),
            "PUT",
            f"/api/devices/operating-mode/{DEVICE_ID}",
            {"operatingMode": "responsiveness"},
        ),
    ],
)
async def test_commands(
    client: AirboltClient,
    airbolt: FakeAirbolt,
    call: str,
    args: tuple[str, ...],
    method: str,
    path: str,
    body: dict[str, str],
) -> None:
    """Each command uses the expected method, path and body."""
    await getattr(client, call)(*args)
    assert airbolt.requests == [(method, path, body)]


async def test_update_device_settings(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """Settings updates carry the document id."""
    await client.update_device_settings(DEVICE_ID, scheduleReport=["gps"])
    assert airbolt.requests == [
        (
            "PUT",
            f"/api/devices/{DEVICE_ID}",
            {"_id": DEVICE_ID, "scheduleReport": ["gps"]},
        )
    ]


async def test_command_logs_in_again_on_401(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """An expired token is refreshed once and the command repeated."""
    airbolt.queued = [FakeResponse(401, {})]
    await client.request_location(DEVICE_UUID)
    assert [path for _, path, _ in airbolt.requests] == [
        f"/api/devices/locate/{DEVICE_UUID}",
        "/api/login",
        f"/api/devices/locate/{DEVICE_UUID}",
    ]


async def test_command_rejection_raises(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """A refused command reports the status."""
    airbolt.queued = [FakeResponse(400, {"message": "no"})]
    with pytest.raises(AirboltClientError, match="400"):
        await client.request_location(DEVICE_UUID)


async def test_get_logs_in_again_on_401(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """A read with an expired token logs in and repeats."""
    airbolt.queued = [FakeResponse(401, {})]
    assert (await client.get_user_info()).username == "tester"
    assert [path for _, path, _ in airbolt.requests] == [
        "/api/users/me",
        "/api/login",
        "/api/users/me",
    ]


async def test_get_retries_only_once(
    client: AirboltClient, airbolt: FakeAirbolt
) -> None:
    """A read that is still refused after logging in raises."""
    airbolt.queued = [
        FakeResponse(401, {}),
        FakeResponse(200, login_payload()),
        FakeResponse(401, {}),
    ]
    with pytest.raises(ClientResponseError):
        await client.get_user_info()
    assert len(airbolt.requests) == 3  # noqa: PLR2004


@pytest.mark.parametrize("status", [401, 500])
async def test_failed_login_is_not_retried(airbolt: FakeAirbolt, status: int) -> None:
    """A failed login raises after one request."""
    airbolt.queued = [FakeResponse(status, {})]
    async with AirboltClient() as api:
        with pytest.raises(ClientResponseError):
            await api.login("tester", "wrong")
    assert len(airbolt.requests) == 1
