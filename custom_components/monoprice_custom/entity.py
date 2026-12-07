"""Shared base and setup helper for the per-zone entity platforms.

Every zone platform (media player, switch, number, keypad sensor) used to
carry its own copy of the zone bookkeeping: the zone id, the device it hangs
off, availability tied to the unit being detected, and the write fan-out that
honours the master exclusion list. The same was true of the setup code that
adds a unit's entities once, at startup or when an expansion unit appears.
Both live here now.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from pymonoprice import ZoneStatus

from .const import CONF_IGNORE_ZONES
from .coordinator import MonopriceCoordinator
from .device import async_ensure_unit_devices, zone_device_info
from .zones import write_targets

if TYPE_CHECKING:
    from . import MonopriceConfigEntry


@callback
def async_add_unit_entities(
    hass: HomeAssistant,
    entry: MonopriceConfigEntry,
    async_add_entities: AddEntitiesCallback,
    build: Callable[[int], Iterable[Entity]],
) -> None:
    """Add `build(unit)`'s entities for every detected unit, each unit once.

    Runs now for the units already detected, then again whenever the
    coordinator reports, so an expansion unit found after startup gets its
    entities without a reload. Parent devices are registered first because a
    zone's DeviceInfo names its unit by registry id; see docs/design.md.
    """
    coordinator = entry.runtime_data.coordinator
    known_units: set[int] = set()

    @callback
    def _async_add_new_units() -> None:
        new_units = set(coordinator.active_units) - known_units
        if not new_units:
            return
        async_ensure_unit_devices(hass, entry.entry_id, new_units)
        entities = [entity for unit in sorted(new_units) for entity in build(unit)]
        if entities:
            async_add_entities(entities)
            known_units.update(new_units)

    _async_add_new_units()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_units))


class MonopriceZoneEntity(CoordinatorEntity[MonopriceCoordinator]):
    """An entity belonging to one zone id, master ids (10/20/30) included."""

    _attr_has_entity_name = True

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: MonopriceCoordinator,
        entry_id: str,
        zone_id: int,
        zone_names: dict[str, str] | None = None,
    ) -> None:
        """Attach the entity to its zone's device.

        `zone_names` is the user's room names from the config entry; the
        amplifier has no zone-label command, so the name lives on the device.
        """
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_device_info = zone_device_info(
            hass, entry_id, zone_id, (zone_names or {}).get(str(zone_id))
        )

    @property
    def available(self) -> bool:
        """Available only while this zone's unit is currently detected."""
        return (
            super().available and self._zone_id // 10 in self.coordinator.active_units
        )

    @property
    def zone_data(self) -> ZoneStatus | None:
        """Return this zone's last polled status, if any."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get(self._zone_id)

    async def _async_send(
        self, method: str, *args: Any, honour_exclusions: bool = True
    ) -> None:
        """Send a command to every zone this entity addresses.

        A master id broadcasts as one command unless the exclusion list forces
        it to fan out; see zones.py::write_targets.
        """
        for zone_id in write_targets(
            self._zone_id,
            self.coordinator.entry.options.get(CONF_IGNORE_ZONES),
            honour_exclusions=honour_exclusions,
        ):
            await self.coordinator.gateway.async_execute(method, zone_id, *args)
