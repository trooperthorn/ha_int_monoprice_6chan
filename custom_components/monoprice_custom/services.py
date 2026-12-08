# This file is based on homeassistant/components/monoprice/services.py in
# Home Assistant Core (https://github.com/home-assistant/core), which is
# licensed under the Apache License 2.0. It follows release 2026.5.0 and has
# been modified in this repository. See NOTICE.md.
"""Entity services for the Monoprice integration."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.components.remote import DOMAIN as REMOTE_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service

from .const import (
    ATTR_BAUD_RATE,
    ATTR_LEVEL,
    SERVICE_RESTORE,
    SERVICE_SET_BAUD_RATE,
    SERVICE_SNAPSHOT,
    TONE_ACTION_MAX_LEVEL,
)
from .serial import SUPPORTED_BAUD_RATES


def _level_schema(highest: int) -> dict:
    """Return the schema for a tone action: one raw step from 0 to `highest`."""
    return {
        vol.Required(ATTR_LEVEL): vol.All(
            cv.positive_int, vol.Range(min=0, max=highest)
        )
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Set up entity services."""
    service.async_register_platform_entity_service(
        hass,
        MEDIA_PLAYER_DOMAIN,
        SERVICE_SNAPSHOT,
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="async_snapshot",
    )
    service.async_register_platform_entity_service(
        hass,
        MEDIA_PLAYER_DOMAIN,
        SERVICE_RESTORE,
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema=None,
        func="async_restore",
    )
    # Each tone action calls the entity method of the same name, so
    # `set_bass` runs `MonopriceZone.async_set_bass`.
    for action, highest in TONE_ACTION_MAX_LEVEL.items():
        service.async_register_platform_entity_service(
            hass,
            MEDIA_PLAYER_DOMAIN,
            action,
            entity_domain=MEDIA_PLAYER_DOMAIN,
            schema=_level_schema(highest),
            func=f"async_{action}",
        )
    service.async_register_platform_entity_service(
        hass,
        REMOTE_DOMAIN,
        SERVICE_SET_BAUD_RATE,
        entity_domain=REMOTE_DOMAIN,
        schema={vol.Required(ATTR_BAUD_RATE): vol.In(SUPPORTED_BAUD_RATES)},
        func="async_set_baud_rate",
    )
