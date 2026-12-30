"""The configuration flow."""

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.airbolt.const import DOMAIN

from .conftest import FakeAirbolt, FakeResponse

USER_INPUT = {"username": "tester", "password": "test-password"}


async def start_flow(hass: HomeAssistant, data: dict | None = None) -> dict:
    """Run the user step."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    if data is None:
        return result
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def test_shows_form(hass: HomeAssistant, airbolt: FakeAirbolt) -> None:
    """The first step asks for credentials."""
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}


async def test_creates_entry(hass: HomeAssistant, airbolt: FakeAirbolt) -> None:
    """Valid credentials create an entry."""
    result = await start_flow(hass, USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == USER_INPUT


async def test_login_error(hass: HomeAssistant, airbolt: FakeAirbolt) -> None:
    """A failed login returns to the form and closes the session."""
    airbolt.queued = [FakeResponse(500, {})]
    result = await start_flow(hass, USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}
    assert airbolt.closed


@pytest.mark.parametrize("status", [400, 401, 403])
async def test_refused_credentials(
    hass: HomeAssistant, airbolt: FakeAirbolt, status: int
) -> None:
    """Refused credentials are reported as such."""
    airbolt.queued = [FakeResponse(status, {})]
    result = await start_flow(hass, USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert airbolt.closed


async def test_duplicate_account(hass: HomeAssistant, airbolt: FakeAirbolt) -> None:
    """The same account cannot be added twice."""
    await start_flow(hass, USER_INPUT)
    result = await start_flow(hass, USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
