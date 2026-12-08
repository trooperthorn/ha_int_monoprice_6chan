"""Media player write paths: volume steps, sound modes, and snapshot restore."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("homeassistant")

from pymonoprice import ZoneStatus
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monoprice_custom.const import (
    CONF_BAUD_RATE,
    CONF_IGNORE_ZONES,
    CONF_MAX_VOLUME,
    DOMAIN,
)
from custom_components.monoprice_custom.coordinator import MonopriceCoordinator
from custom_components.monoprice_custom.device import async_ensure_unit_devices
from custom_components.monoprice_custom.media_player import MonopriceZone

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

SOURCES = ({1: "One"}, {"One": 1}, ["One"])


def _status(zone: int, *, power: bool = True, volume: int = 10) -> ZoneStatus:
    return ZoneStatus(zone, False, power, True, False, volume, 9, 5, 12, 3, True)


def _zone(hass, zone_id: int, **options) -> tuple[MonopriceZone, AsyncMock]:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options)
    entry.add_to_hass(hass)
    gateway = SimpleNamespace(async_execute=AsyncMock())
    coordinator = MonopriceCoordinator(hass, gateway, entry)
    coordinator.active_units = [1]
    coordinator.async_refresh_zone = AsyncMock()
    async_ensure_unit_devices(hass, entry.entry_id, {1})
    zone = MonopriceZone(hass, coordinator, entry.entry_id, zone_id, SOURCES)
    return zone, gateway.async_execute


def _sent(execute: AsyncMock) -> list[tuple]:
    return [call.args for call in execute.await_args_list]


@pytest.mark.parametrize(
    ("volume", "step", "max_volume", "expected"),
    (
        (10, "up", 38, 11),
        (10, "down", 38, 9),
        (0, "down", 38, 0),
        (38, "up", 38, 38),
        # At the configured ceiling, up stays put.
        (20, "up", 20, 20),
        # Above a ceiling lowered after the fact, down lands on the ceiling.
        (30, "down", 20, 20),
    ),
)
async def test_volume_steps_from_the_wire_value(
    hass, volume: int, step: str, max_volume: int, expected: int
) -> None:
    """A step is one wire unit, held to the configured ceiling."""
    zone, execute = _zone(hass, 11, **{CONF_MAX_VOLUME: max_volume})
    zone.coordinator.data = {11: _status(11, volume=volume)}

    await (zone.async_volume_up() if step == "up" else zone.async_volume_down())

    assert _sent(execute) == [("set_volume", 11, expected)]


async def test_volume_step_without_data_sends_nothing(hass) -> None:
    """No poll yet means no known volume to step from."""
    zone, execute = _zone(hass, 11)
    zone.coordinator.data = None

    await zone.async_volume_up()

    execute.assert_not_awaited()


async def test_restore_powered_on_snapshot_turns_on_first(hass) -> None:
    """Writes to an off zone are discarded, so power goes on before them."""
    zone, execute = _zone(hass, 11)
    zone._snapshot = _status(11, power=True, volume=15)

    await zone.async_restore()

    assert _sent(execute) == [
        ("set_power", 11, True),
        ("set_mute", 11, True),
        ("set_volume", 11, 15),
        ("set_treble", 11, 9),
        ("set_bass", 11, 5),
        ("set_balance", 11, 12),
        ("set_source", 11, 3),
    ]


async def test_restore_powered_off_snapshot_turns_off_last(hass) -> None:
    """Settings go out while the zone may still be on, then it is switched off."""
    zone, execute = _zone(hass, 11)
    zone._snapshot = _status(11, power=False)

    await zone.async_restore()

    sent = _sent(execute)
    assert sent[-1] == ("set_power", 11, False)
    assert ("set_power", 11, True) not in sent


async def test_restore_caps_volume(hass) -> None:
    """A restored volume is held to the ceiling like any other write."""
    zone, execute = _zone(hass, 11, **{CONF_MAX_VOLUME: 20})
    zone._snapshot = _status(11, volume=30)

    await zone.async_restore()

    assert ("set_volume", 11, 20) in _sent(execute)


async def test_master_restore_reaches_the_whole_unit(hass) -> None:
    """A master snapshot is read from zone N1 but must restore through N0.

    pymonoprice's restore_zone addressed the snapshot's own zone id, so a
    master restore only ever reached zone N1.
    """
    zone, execute = _zone(hass, 10)
    zone._snapshot = _status(11, power=True)

    await zone.async_restore()

    assert {args[1] for args in _sent(execute)} == {10}


async def test_master_restore_honours_exclusions_except_power_off(hass) -> None:
    """Excluded zones are skipped, except by power-off, as in async_turn_off."""
    zone, execute = _zone(hass, 10, **{CONF_IGNORE_ZONES: ["13"]})
    zone._snapshot = _status(11, power=False)

    await zone.async_restore()

    sent = _sent(execute)
    volume_targets = {args[1] for args in sent if args[0] == "set_volume"}
    assert volume_targets == {11, 12, 14, 15, 16}
    assert sent[-1] == ("set_power", 10, False)


async def test_restore_without_snapshot_sends_nothing(hass) -> None:
    """Restore before any snapshot is a no-op, not an error."""
    zone, execute = _zone(hass, 11)

    await zone.async_restore()

    execute.assert_not_awaited()


@pytest.mark.parametrize(
    ("configured", "expected"),
    ((38400, 38400), ("57600", 57600), (12345, 9600), ("fast", 9600), (None, 9600)),
)
async def test_target_baud_rate_tolerates_bad_options(
    hass, configured, expected: int
) -> None:
    """A malformed stored option falls back to 9600 instead of failing polls."""
    entry = MockConfigEntry(
        domain=DOMAIN, data={}, options={CONF_BAUD_RATE: configured}
    )
    entry.add_to_hass(hass)
    coordinator = MonopriceCoordinator(hass, SimpleNamespace(), entry)

    assert coordinator.target_baud_rate == expected


async def test_sound_mode_list_keeps_its_labels(hass) -> None:
    """Automations select sound modes by label, so the labels must not change."""
    zone, _ = _zone(hass, 11)

    assert zone.sound_mode_list == ["Normal", "High Bass", "Medium Bass", "Low Bass"]
    assert zone.sound_mode == "Normal"


@pytest.mark.parametrize(
    ("mode", "bass"),
    (
        ("Normal", 7),
        ("High Bass", 12),
        ("Medium Bass", 10),
        ("Low Bass", 3),
        # A label the list does not offer falls back to the flat setting.
        ("Loudness", 7),
    ),
)
async def test_sound_mode_sets_the_bass_wire_value(
    hass, mode: str, bass: int
) -> None:
    """Each sound mode is a preset bass level, sent as the raw 0 to 14 value."""
    zone, execute = _zone(hass, 11)

    await zone.async_select_sound_mode(mode)

    assert _sent(execute) == [("set_bass", 11, bass)]
    assert zone.sound_mode == mode
