"""Support for Monoprice 6-Zone Amplifier EQ controls via number entities."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .__init__ import MonopriceConfigEntry
from .const import CONF_ZONE_NAMES
from .coordinator import MonopriceCoordinator
from .entity import MonopriceZoneEntity, async_add_unit_entities

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

# Wire-to-display offset for BS/TR; see docs/protocol.md.
EQ_WIRE_OFFSET = 7
# Wire-to-display offset for BL, whose wire range is 0-20.
BALANCE_WIRE_OFFSET = 10


@dataclass(frozen=True, kw_only=True)
class MonopriceNumberDescription(NumberEntityDescription):
    """A zone control: which status field it shows and which setter writes it.

    The amplifier's wire values are unsigned; `offset` is subtracted for
    display and added back before sending.
    """

    status_field: str
    setter: str
    offset: int


# `key` is part of each entity's unique id, so these strings must not change.
NUMBER_DESCRIPTIONS: tuple[MonopriceNumberDescription, ...] = (
    MonopriceNumberDescription(
        key="Balance",
        name="Balance level",
        translation_key="balance",
        status_field="balance",
        setter="set_balance",
        offset=BALANCE_WIRE_OFFSET,
        native_min_value=-BALANCE_WIRE_OFFSET,
        native_max_value=BALANCE_WIRE_OFFSET,
    ),
    MonopriceNumberDescription(
        key="Bass",
        name="Bass level",
        translation_key="bass",
        status_field="bass",
        setter="set_bass",
        offset=EQ_WIRE_OFFSET,
        native_min_value=-EQ_WIRE_OFFSET,
        native_max_value=EQ_WIRE_OFFSET,
        native_unit_of_measurement="dB",
    ),
    MonopriceNumberDescription(
        key="Treble",
        name="Treble level",
        translation_key="treble",
        status_field="treble",
        setter="set_treble",
        offset=EQ_WIRE_OFFSET,
        native_min_value=-EQ_WIRE_OFFSET,
        native_max_value=EQ_WIRE_OFFSET,
        native_unit_of_measurement="dB",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonopriceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Monoprice number entities from a config entry."""
    coordinator = entry.runtime_data.coordinator
    zone_names = entry.options.get(CONF_ZONE_NAMES, {})

    async_add_unit_entities(
        hass,
        entry,
        async_add_entities,
        lambda unit: [
            MonopriceZoneNumber(
                hass,
                coordinator,
                entry.entry_id,
                unit * 10 + zone,
                description,
                zone_names,
            )
            for zone in range(1, 7)
            for description in NUMBER_DESCRIPTIONS
        ],
    )


class MonopriceZoneNumber(MonopriceZoneEntity, NumberEntity):
    """One EQ or balance control on one zone."""

    entity_description: MonopriceNumberDescription
    _attr_mode = NumberMode.SLIDER
    _attr_native_step = 1.0

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: MonopriceCoordinator,
        entry_id: str,
        zone_id: int,
        description: MonopriceNumberDescription,
        zone_names: dict[str, str] | None = None,
    ) -> None:
        """Initialize a zone control from its description."""
        super().__init__(hass, coordinator, entry_id, zone_id, zone_names)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{zone_id}_{description.key}"

    @property
    def native_value(self) -> float | None:
        """Return the current value, translated into display units."""
        if (zone_status := self.zone_data) is None:
            return None
        description = self.entity_description
        return getattr(zone_status, description.status_field) - description.offset

    async def async_set_native_value(self, value: float) -> None:
        """Translate the display value back to wire units and send it."""
        description = self.entity_description
        await self.coordinator.gateway.async_execute(
            description.setter, self._zone_id, int(value) + description.offset
        )
        await self.coordinator.async_refresh_zone(self._zone_id)
