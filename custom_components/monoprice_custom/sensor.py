"""Support for Monoprice 6-Zone Amplifier sensors."""

from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .__init__ import MonopriceConfigEntry
from .const import CONF_ZONE_NAMES
from .coordinator import MonopriceCoordinator
from .device import controller_device_info
from .entity import MonopriceZoneEntity, async_add_unit_entities

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

KEYPAD_OPTIONS = ["connected", "disconnected"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonopriceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Monoprice sensor entities from a config entry."""
    coordinator = entry.runtime_data.coordinator
    zone_names = entry.options.get(CONF_ZONE_NAMES, {})

    async_add_entities(
        [
            MonopriceLinkSpeedSensor(coordinator, entry.entry_id),
            MonopriceLastOfflineSensor(coordinator, entry.entry_id),
        ]
    )

    async_add_unit_entities(
        hass,
        entry,
        async_add_entities,
        lambda unit: [
            MonopriceKeypadSensor(
                hass, coordinator, entry.entry_id, unit * 10 + zone, zone_names
            )
            for zone in range(1, 7)
        ],
    )


class MonopriceControllerSensor(CoordinatorEntity, SensorEntity):
    """Base for the amplifier-wide diagnostic sensors.

    Like the connectivity sensor, these stay readable through an outage: the
    rate the link was last on and when it dropped are most useful precisely
    when the amplifier is not answering.
    """

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry_id: str, key: str) -> None:
        """Initialize a controller-level diagnostic sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = controller_device_info(entry_id)

    @property
    def available(self) -> bool:
        """Always available; an outage is when these matter most."""
        return True


class MonopriceLinkSpeedSensor(MonopriceControllerSensor):
    """The rate the serial link is actually running at."""

    _attr_name = "Link speed"
    _attr_translation_key = "link_speed"
    _attr_native_unit_of_measurement = "Bd"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:speedometer"

    def __init__(self, coordinator, entry_id: str) -> None:
        """Initialize the link-speed sensor."""
        super().__init__(coordinator, entry_id, "link_speed")

    @property
    def native_value(self) -> int:
        """Return the port's current rate."""
        return self.coordinator.gateway.current_baud_rate


class MonopriceLastOfflineSensor(MonopriceControllerSensor):
    """When contact with the amplifier was most recently lost.

    Reported as a timestamp rather than an elapsed time so Home Assistant can
    render "x minutes ago" itself; an elapsed-seconds sensor would only update
    when a poll ran, and polls are deliberately backed off during an outage.
    """

    _attr_name = "Last disconnected"
    _attr_translation_key = "last_disconnected"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:lan-disconnect"

    def __init__(self, coordinator, entry_id: str) -> None:
        """Initialize the last-disconnected sensor."""
        super().__init__(coordinator, entry_id, "last_disconnected")

    @property
    def native_value(self):
        """Return when the most recent outage began, or None if never."""
        return self.coordinator.last_offline_at


class MonopriceKeypadSensor(MonopriceZoneEntity, SensorEntity):
    """Representation of a Monoprice zone keypad connection status."""

    _attr_translation_key = "keypad_status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = KEYPAD_OPTIONS
    _attr_icon = "mdi:dialpad"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: MonopriceCoordinator,
        entry_id: str,
        zone_id: int,
        zone_names: dict[str, str] | None = None,
    ) -> None:
        """Initialize keypad sensor."""
        super().__init__(hass, coordinator, entry_id, zone_id, zone_names)
        self._attr_unique_id = f"{entry_id}_{zone_id}_keypad_status"

    @property
    def native_value(self) -> str | None:
        """Return keypad connection status."""
        if not (zone_status := self.zone_data):
            return None
        return "connected" if getattr(zone_status, "keypad", False) else "disconnected"
