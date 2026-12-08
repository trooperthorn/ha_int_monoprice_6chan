"""Integration setup and shutdown lifecycle tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

pytest.importorskip("homeassistant.exceptions")

from homeassistant.exceptions import ConfigEntryNotReady
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monoprice_custom import async_setup_entry
from custom_components.monoprice_custom.const import (
    CONF_BAUD_RATE,
    CONF_DEVICE_IDENTITY,
    CONF_FAILED_BAUD,
    CONF_IDENTITY_KIND,
    CONF_LAST_KNOWN_BAUD,
    CONF_POLL_INTERVAL,
    CONF_PROVEN_BAUD,
    DOMAIN,
)
from custom_components.monoprice_custom.coordinator import MonopriceCoordinator

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_failed_initial_refresh_closes_client(hass) -> None:
    """A setup failure cannot leave the selected serial interface open."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id="monoprice:test",
        data={
            "port": "COM7",
            CONF_DEVICE_IDENTITY: "monoprice:test",
            CONF_IDENTITY_KIND: "canonical_endpoint",
            CONF_LAST_KNOWN_BAUD: 9600,
        },
        options={},
    )
    entry.add_to_hass(hass)
    api = SimpleNamespace(current_baud_rate=9600, close=Mock())

    with (
        patch(
            "custom_components.monoprice_custom.get_monoprice_extended",
            return_value=api,
        ),
        patch(
            "custom_components.monoprice_custom.MonopriceCoordinator."
            "async_config_entry_first_refresh",
            AsyncMock(side_effect=ConfigEntryNotReady),
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await async_setup_entry(hass, entry)

    api.close.assert_called_once_with()


def _entry(hass, **data) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id="monoprice:test",
        data={
            "port": "COM7",
            CONF_DEVICE_IDENTITY: "monoprice:test",
            CONF_IDENTITY_KIND: "canonical_endpoint",
            CONF_LAST_KNOWN_BAUD: 9600,
        }
        | data,
        options={CONF_BAUD_RATE: 38400},
    )
    entry.add_to_hass(hass)
    return entry


async def test_setup_seeds_the_gateway_with_the_saved_link_state(hass) -> None:
    """What the entry recorded about the link is loaded once, when setup builds it.

    Loading it again at every recovery replaced anything the gateway had
    learned since with the entry's older copy.
    """
    entry = _entry(
        hass,
        **{
            CONF_LAST_KNOWN_BAUD: 19200,
            CONF_PROVEN_BAUD: 19200,
            CONF_FAILED_BAUD: 38400,
        },
    )
    api = SimpleNamespace(current_baud_rate=9600, close=Mock())
    seen: dict[str, int | None] = {}

    async def first_refresh(coordinator: MonopriceCoordinator) -> None:
        gateway = coordinator.gateway
        seen["last_known"] = gateway.last_known_baud
        seen["proven"] = gateway.proven_baud
        seen["failed"] = gateway.failed_baud
        raise ConfigEntryNotReady

    with (
        patch(
            "custom_components.monoprice_custom.get_monoprice_extended",
            return_value=api,
        ),
        patch.object(
            MonopriceCoordinator, "async_config_entry_first_refresh", first_refresh
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await async_setup_entry(hass, entry)

    assert seen == {"last_known": 19200, "proven": 19200, "failed": 38400}


@pytest.mark.parametrize(
    ("data", "options", "reloads"),
    (
        pytest.param(
            {
                CONF_LAST_KNOWN_BAUD: 19200,
                CONF_PROVEN_BAUD: 9600,
                CONF_FAILED_BAUD: 19200,
            },
            {},
            False,
            id="link-state",
        ),
        pytest.param({}, {CONF_POLL_INTERVAL: 10}, True, id="option"),
        pytest.param({"port": "COM8"}, {}, True, id="port"),
    ),
)
async def test_only_a_settings_change_reloads(
    hass, data: dict, options: dict, reloads: bool
) -> None:
    """The coordinator's record of the link is not a reason to reload.

    The coordinator saves the link state whenever it changes, including when
    a switch has just left the amplifier unreachable. Reloading for that would
    tear the entry down mid-outage and leave the connectivity entity
    unavailable at the moment it has something to report.
    """
    entry = _entry(hass)
    api = SimpleNamespace(current_baud_rate=9600, close=Mock())

    with (
        patch(
            "custom_components.monoprice_custom.get_monoprice_extended",
            return_value=api,
        ),
        patch.object(MonopriceCoordinator, "async_config_entry_first_refresh"),
        patch.object(hass.config_entries, "async_forward_entry_setups"),
    ):
        assert await async_setup_entry(hass, entry)

    with patch.object(hass.config_entries, "async_reload") as reload:
        assert hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, **data},
            options={**entry.options, **options},
        )
        await hass.async_block_till_done()

    assert reload.called is reloads
    await entry.runtime_data.coordinator.async_shutdown()
