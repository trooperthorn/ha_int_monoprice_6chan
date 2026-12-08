"""Entity action registration: names and the `level` field ranges."""

from __future__ import annotations

import pytest

pytest.importorskip("homeassistant")

import voluptuous as vol

from custom_components.monoprice_custom.services import async_setup_services

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

# Action name, highest accepted raw level. Automations call these by name with
# a `level` field, so both are part of the integration's public surface.
TONE_ACTIONS = (("set_balance", 20), ("set_bass", 14), ("set_treble", 14))


def _registered(hass, name: str):
    """Return the registered action called `name`, whatever its domain."""
    matches = [
        actions[name]
        for actions in hass.services.async_services_internal().values()
        if name in actions
    ]
    assert len(matches) == 1, f"{name} registered {len(matches)} times"
    return matches[0]


async def test_every_action_is_registered(hass) -> None:
    """The six actions keep the names services.yaml documents."""
    async_setup_services(hass)

    for name in (
        "snapshot",
        "restore",
        "set_balance",
        "set_bass",
        "set_treble",
        "set_baud_rate",
    ):
        _registered(hass, name)


@pytest.mark.parametrize(("name", "highest"), TONE_ACTIONS)
async def test_tone_actions_take_a_raw_level(hass, name: str, highest: int) -> None:
    """`level` is required and accepts exactly the wire range, 0 to the top."""
    async_setup_services(hass)
    schema = _registered(hass, name).schema
    target = {"entity_id": "media_player.zone_11"}

    for level in (0, highest // 2, highest):
        assert schema({**target, "level": level})["level"] == level
    for bad in ({}, {"level": -1}, {"level": highest + 1}):
        with pytest.raises(vol.Invalid):
            schema({**target, **bad})
