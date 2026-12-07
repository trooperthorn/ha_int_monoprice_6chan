"""Support for Monoprice 6-Zone Amplifier switches."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .__init__ import MonopriceConfigEntry
from .const import CONF_ZONE_NAMES
from .coordinator import MonopriceCoordinator
from .entity import MonopriceZoneEntity, async_add_unit_entities

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonopriceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Monoprice switch entities."""
    coordinator = entry.runtime_data.coordinator
    zone_names = entry.options.get(CONF_ZONE_NAMES, {})

    def _build(unit: int) -> list[MonopriceFlagSwitch]:
        master_id = unit * 10
        entities: list[MonopriceFlagSwitch] = []
        for zone_id in (master_id, *(master_id + zone for zone in range(1, 7))):
            entities.extend(
                switch_class(
                    hass,
                    coordinator,
                    entry.entry_id,
                    zone_id,
                    is_master=zone_id == master_id,
                    zone_names=zone_names,
                )
                for switch_class in (MonopricePASwitch, MonopriceDNDSwitch)
            )
        return entities

    async_add_unit_entities(hass, entry, async_add_entities, _build)


class MonopriceFlagSwitch(MonopriceZoneEntity, SwitchEntity):
    """A zone's on/off flag, read from its status and written with one command.

    Subclasses name the status field, the API setter, the unique-id suffix and
    the entity names. Turning a flag off is never subject to the master
    exclusion list, for the same reason "all off" is not.
    """

    _status_field: str
    _setter: str
    _unique_suffix: str
    _master_name: str
    _zone_name: str

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: MonopriceCoordinator,
        entry_id: str,
        zone_id: int,
        is_master: bool = False,
        zone_names: dict[str, str] | None = None,
    ) -> None:
        """Initialize the flag switch."""
        super().__init__(hass, coordinator, entry_id, zone_id, zone_names)
        self._is_master = is_master
        # Kept short so it appends cleanly to the device name.
        self._attr_name = self._master_name if is_master else self._zone_name
        self._attr_unique_id = f"{entry_id}_{zone_id}_{self._unique_suffix}"

    @property
    def is_on(self) -> bool | None:
        """Return the flag from the last poll."""
        if (zone_status := self.zone_data) is None:
            return None
        return getattr(zone_status, self._status_field, False)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the flag."""
        await self._async_send(self._setter, True)
        await self.coordinator.async_refresh_zone(self._zone_id)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Clear the flag, on every zone the entity reaches."""
        await self._async_send(self._setter, False, honour_exclusions=False)
        await self.coordinator.async_refresh_zone(self._zone_id)


class MonopricePASwitch(MonopriceFlagSwitch):
    """Public Address (PA) toggle switch."""

    _attr_translation_key = "pa_switch"
    _status_field = "pa"
    _setter = "set_pa"
    _unique_suffix = "pa_switch"
    _master_name = "PA"
    _zone_name = "Public Address"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn PA on, reporting that the amplifier refused it.

        No known implementation believes this write works: paging is done
        through the amplifier's +12V trigger input, and the openHAB binding
        documents that for the whole family while pyxantech defines no PA
        command at all. It is still sent, because `<ZZPA01` is accepted with a
        normal echo (a malformed `<ZZPA1` is what draws "Command Error."), so
        reading the flag back is the only way to tell a working firmware from
        a no-op. See docs/protocol.md.
        """
        await super().async_turn_on(**kwargs)
        if not self.is_on:
            raise HomeAssistantError(
                f"Zone {self._zone_id} did not accept the PA command. PA "
                "reports the amplifier's +12V paging trigger input and is not "
                "settable over RS-232; wire the announcement trigger to that "
                "input instead. See docs/protocol.md."
            )


class MonopriceDNDSwitch(MonopriceFlagSwitch):
    """Do Not Disturb (DND) toggle switch."""

    _attr_translation_key = "dnd_switch"
    _status_field = "do_not_disturb"
    _setter = "set_dnd"
    _unique_suffix = "dnd_switch"
    _master_name = "Master DND"
    _zone_name = "Do Not Disturb"
