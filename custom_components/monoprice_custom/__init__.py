# This file is derived from homeassistant/components/monoprice/__init__.py in
# Home Assistant Core (https://github.com/home-assistant/core), which is
# licensed under the Apache License 2.0. It was first copied from the 2022.4
# release series, later updated to follow release 2026.5.0, and has been
# modified in this repository. See NOTICE.md.
"""The Monoprice 6-Zone Amplifier integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Final, TypeAlias

import serialx
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import get_monoprice_extended
from .const import (
    CONF_BAUD_RATE,
    CONF_DEVICE_IDENTITY,
    CONF_FAILED_BAUD,
    CONF_IDENTITY_KIND,
    CONF_LAST_KNOWN_BAUD,
    CONF_NOT_FIRST_RUN,
    CONF_PROVEN_BAUD,
    CONF_SOURCES,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import MonopriceCoordinator
from .device import async_ensure_unit_devices
from .gateway import MonopriceGateway
from .serial import POWER_ON_BAUD_RATE, canonicalize_endpoint, endpoint_identity
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

# Set up from config entries only; async_setup exists to register services.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Entry data the coordinator writes as it learns the link, including while the
# amplifier is unreachable. The running gateway already holds these values, so
# a change to them alone is not a reason to reload.
_LINK_STATE_KEYS: Final = frozenset(
    {CONF_LAST_KNOWN_BAUD, CONF_PROVEN_BAUD, CONF_FAILED_BAUD}
)


def _settings(entry: ConfigEntry) -> dict[str, Any]:
    """Return what a reload would apply: the options and the other entry data."""
    return {
        "data": {k: v for k, v in entry.data.items() if k not in _LINK_STATE_KEYS},
        "options": dict(entry.options),
    }


@dataclass
class MonopriceData:
    """Class to hold runtime data for the Monoprice integration."""

    coordinator: MonopriceCoordinator
    gateway: MonopriceGateway
    first_run: bool
    # The settings this setup applied, for the update listener to compare.
    settings: dict[str, Any]


MonopriceConfigEntry: TypeAlias = ConfigEntry[MonopriceData]


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate version 1 ownership into version 2 data and options."""
    if entry.version > 2:
        return False
    if entry.version == 2:
        return True

    port = canonicalize_endpoint(entry.data[CONF_PORT])
    identity = endpoint_identity(port)
    data = {
        **entry.data,
        CONF_PORT: port,
        CONF_DEVICE_IDENTITY: identity.key,
        CONF_IDENTITY_KIND: identity.kind,
        CONF_LAST_KNOWN_BAUD: int(
            entry.options.get(CONF_BAUD_RATE, POWER_ON_BAUD_RATE)
        ),
    }
    legacy_sources = data.pop(CONF_SOURCES, {})
    options = {
        **entry.options,
        CONF_SOURCES: entry.options.get(CONF_SOURCES, legacy_sources),
        CONF_BAUD_RATE: int(entry.options.get(CONF_BAUD_RATE, POWER_ON_BAUD_RATE)),
    }
    hass.config_entries.async_update_entry(
        entry,
        data=data,
        options=options,
        unique_id=entry.unique_id or identity.key,
        version=2,
    )
    return True


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Monoprice component."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MonopriceConfigEntry) -> bool:
    """Set up Monoprice 6-Zone Amplifier from a config entry."""
    port = entry.data[CONF_PORT]

    try:
        monoprice = await hass.async_add_executor_job(get_monoprice_extended, port)
    except (serialx.SerialException, PermissionError, OSError) as err:
        _LOGGER.error("Error connecting to Monoprice controller at %s", port)
        raise ConfigEntryNotReady from err

    gateway = MonopriceGateway(
        hass,
        monoprice,
        int(entry.data.get(CONF_LAST_KNOWN_BAUD, POWER_ON_BAUD_RATE)),
        proven_baud=entry.data.get(CONF_PROVEN_BAUD),
        failed_baud=entry.data.get(CONF_FAILED_BAUD),
    )
    coordinator = MonopriceCoordinator(hass, gateway, entry)

    try:
        # Release the interface on failure so a retry/reconfigure can reopen it.
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await coordinator.async_shutdown()
        await gateway.async_close()
        raise

    # double negative to handle absence of value
    first_run = not bool(entry.data.get(CONF_NOT_FIRST_RUN))

    if first_run:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_NOT_FIRST_RUN: True}
        )

    entry.async_on_unload(entry.add_update_listener(_update_listener))

    entry.runtime_data = MonopriceData(
        coordinator=coordinator,
        gateway=gateway,
        first_run=first_run,
        settings=_settings(entry),
    )

    # via_device_id must name an already-registered device, so the controller
    # and unit devices are created here before any platform builds a zone's
    # DeviceInfo; see docs/design.md.
    async_ensure_unit_devices(hass, entry.entry_id, coordinator.active_units)

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await coordinator.async_shutdown()
        await gateway.async_close()
        raise

    return True


async def async_unload_entry(hass: HomeAssistant, entry: MonopriceConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        return False

    await entry.runtime_data.coordinator.async_shutdown()
    await entry.runtime_data.gateway.async_close()
    return True


async def _update_listener(hass: HomeAssistant, entry: MonopriceConfigEntry) -> None:
    """Reload when a setting changed, not when the link state was saved.

    The coordinator saves the link state mid-outage too, after a switch that
    left the amplifier unreachable. Reloading for that would tear the entry
    down and leave the connectivity entity unavailable, when it should be
    reporting the outage; see docs/decisions.md.
    """
    data = getattr(entry, "runtime_data", None)
    if data is not None and _settings(entry) == data.settings:
        return
    await hass.config_entries.async_reload(entry.entry_id)
