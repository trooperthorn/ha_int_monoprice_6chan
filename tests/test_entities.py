"""Entity topology tests for late expansion discovery."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

pytest.importorskip("homeassistant")

from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monoprice_custom.const import CONF_ZONE_NAMES, DOMAIN
from custom_components.monoprice_custom.coordinator import MonopriceCoordinator
from custom_components.monoprice_custom.device import async_ensure_unit_devices
from custom_components.monoprice_custom.media_player import (
    async_setup_entry as media_player_setup,
)
from custom_components.monoprice_custom.number import (
    EQ_WIRE_OFFSET,
    NUMBER_DESCRIPTIONS,
    MonopriceZoneNumber,
    async_setup_entry,
)
from custom_components.monoprice_custom.sensor import (
    async_setup_entry as sensor_setup,
)
from custom_components.monoprice_custom.switch import (
    async_setup_entry as switch_setup,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_unit_devices_register_without_dict_style_device_info(
    hass, caplog
) -> None:
    """The controller is created from its DeviceInfo, not by unpacking it.

    Core 2026.12 logs dict-style use of a DeviceInfo, `**` unpacking included,
    and it stops working in 2027.12.
    """
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)

    async_ensure_unit_devices(hass, entry.entry_id, {1})

    assert "device infos are dataclasses" not in caplog.text
    registry = dr.async_get(hass)
    controller = registry.async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), config_entry_id=entry.entry_id
    )
    unit = registry.async_get_device_by_identifier(
        (DOMAIN, f"{entry.entry_id}_10"), config_entry_id=entry.entry_id
    )
    assert controller is not None
    assert controller.name == "Monoprice Controller"
    assert unit is not None
    assert unit.via_device_id == controller.id


@pytest.mark.parametrize(
    ("control", "display", "wire"),
    (
        # Round-tripped on a 10761: these exact pairs were written and read
        # back unchanged, and match the openHAB binding's toneOffset=7 and
        # balOffset=10 for this family. See docs/protocol.md.
        ("Bass", -7, 0),
        ("Bass", 0, 7),
        ("Bass", 7, 14),
        ("Treble", -7, 0),
        ("Treble", 7, 14),
        ("Balance", -10, 0),
        ("Balance", 0, 10),
        ("Balance", 10, 20),
    ),
)
async def test_eq_display_values_match_the_wire(
    hass, control: str, display: int, wire: int
) -> None:
    """The offsets the user sees and the ones sent to the amplifier agree."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    gateway = SimpleNamespace(async_execute=AsyncMock())
    coordinator = MonopriceCoordinator(hass, gateway, entry)
    coordinator.active_units = [1]
    # A zone's DeviceInfo resolves its parent unit by registry id, so the unit
    # device has to exist first; see docs/design.md.
    async_ensure_unit_devices(hass, entry.entry_id, {1})

    description = next(d for d in NUMBER_DESCRIPTIONS if d.key == control)
    number = MonopriceZoneNumber(hass, coordinator, entry.entry_id, 11, description)

    # Reading: a wire value is shown as the signed display value.
    field = {"Bass": "bass", "Treble": "treble", "Balance": "balance"}[control]
    coordinator.data = {11: SimpleNamespace(**{field: wire})}
    assert number.native_value == display

    # Writing: the display value is translated back before it is sent.
    coordinator.async_refresh_zone = AsyncMock()
    await number.async_set_native_value(display)
    method = {"Bass": "set_bass", "Treble": "set_treble", "Balance": "set_balance"}[
        control
    ]
    gateway.async_execute.assert_awaited_once_with(method, 11, wire)


def test_eq_offset_is_half_the_wire_range() -> None:
    """A changed offset would silently misreport every tone value."""
    assert EQ_WIRE_OFFSET == 7


async def test_late_expansion_adds_entities_without_precreating_all_units(hass) -> None:
    """Only detected units are registered, and a newly found unit is added once."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    coordinator = MonopriceCoordinator(hass, SimpleNamespace(), entry)
    coordinator.active_units = [1]
    entry.runtime_data = SimpleNamespace(coordinator=coordinator)
    add_entities = Mock()

    try:
        await async_setup_entry(hass, entry, add_entities)

        assert len(add_entities.call_args_list) == 1
        assert len(add_entities.call_args_list[0].args[0]) == 18

        coordinator.active_units = [1, 2]
        coordinator.async_set_updated_data({})
        assert len(add_entities.call_args_list) == 2
        assert len(add_entities.call_args_list[1].args[0]) == 18

        coordinator.async_set_updated_data({})
        assert len(add_entities.call_args_list) == 2
    finally:
        await coordinator.async_shutdown()


async def test_zone_names_option_renames_only_the_matching_zone(hass) -> None:
    """A stored zone name becomes that zone's device name; others keep the default."""
    entry = MockConfigEntry(
        domain=DOMAIN, data={}, options={CONF_ZONE_NAMES: {"11": "Kitchen"}}
    )
    entry.add_to_hass(hass)
    coordinator = MonopriceCoordinator(hass, SimpleNamespace(), entry)
    coordinator.active_units = [1]
    entry.runtime_data = SimpleNamespace(coordinator=coordinator)
    add_entities = Mock()

    try:
        await async_setup_entry(hass, entry, add_entities)
        entities = {e._zone_id: e for e in add_entities.call_args_list[0].args[0]}

        assert entities[11]._attr_device_info.name == "Kitchen"
        assert entities[12]._attr_device_info.name == "Zone 12"
    finally:
        await coordinator.async_shutdown()


@pytest.mark.parametrize(
    ("setup", "expected"),
    (
        # Unique ids are how the registry finds a user's existing entities,
        # renamed or not. These are the ids the per-platform classes produced
        # before they moved onto MonopriceZoneEntity; a change here orphans
        # every installed entity, so the list is spelled out, not derived.
        (
            media_player_setup,
            {"E_10", *(f"E_{z}" for z in range(11, 17))},
        ),
        (
            switch_setup,
            {
                f"E_{z}_{kind}_switch"
                for z in (10, *range(11, 17))
                for kind in ("pa", "dnd")
            },
        ),
        (
            async_setup_entry,
            {
                f"E_{z}_{control}"
                for z in range(11, 17)
                for control in ("Balance", "Bass", "Treble")
            },
        ),
        (
            sensor_setup,
            {"E_link_speed", "E_last_disconnected"}
            | {f"E_{z}_keypad_status" for z in range(11, 17)},
        ),
    ),
)
async def test_unique_ids_are_unchanged(hass, setup, expected) -> None:
    """Moving the platforms onto a shared base must not rename any entity."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="E", data={"port": "COM1"})
    entry.add_to_hass(hass)
    coordinator = MonopriceCoordinator(hass, SimpleNamespace(), entry)
    coordinator.active_units = [1]
    entry.runtime_data = SimpleNamespace(coordinator=coordinator)
    add_entities = Mock()

    try:
        await setup(hass, entry, add_entities)
        unique_ids = {
            entity.unique_id
            for call in add_entities.call_args_list
            for entity in call.args[0]
        }
        assert unique_ids == expected
    finally:
        await coordinator.async_shutdown()


async def test_switch_names_distinguish_master_from_zone(hass) -> None:
    """The master switches keep their short names, the zone ones the long."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="E", data={})
    entry.add_to_hass(hass)
    coordinator = MonopriceCoordinator(hass, SimpleNamespace(), entry)
    coordinator.active_units = [1]
    entry.runtime_data = SimpleNamespace(coordinator=coordinator)
    add_entities = Mock()

    try:
        await switch_setup(hass, entry, add_entities)
        names = {e.unique_id: e.name for e in add_entities.call_args_list[0].args[0]}
        assert names["E_10_pa_switch"] == "PA"
        assert names["E_10_dnd_switch"] == "Master DND"
        assert names["E_11_pa_switch"] == "Public Address"
        assert names["E_11_dnd_switch"] == "Do Not Disturb"
    finally:
        await coordinator.async_shutdown()
