"""Support for raw RS232 string execution."""

from __future__ import annotations

from homeassistant.components.remote import RemoteEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .__init__ import MonopriceConfigEntry
from .const import CONF_BAUD_RATE
from .device import controller_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MonopriceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Monoprice remote platform."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities([MonopriceRemote(coordinator, entry.entry_id)])


class MonopriceRemote(CoordinatorEntity, RemoteEntity):
    """Representation of the Monoprice RS232 controller."""

    _attr_has_entity_name = True
    _attr_name = "RS232 Controller"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_rs232"
        self._attr_device_info = controller_device_info(entry_id)

    @property
    def is_on(self) -> bool:
        """Always true if the integration is running."""
        return True

    async def async_send_command(self, command: list[str], **kwargs) -> None:
        """Send raw RS232 commands to the device, serialized against polling."""
        for cmd in command:
            await self.coordinator.gateway.async_execute("send_raw", cmd)

    async def async_set_baud_rate(self, baud_rate: int) -> None:
        """Negotiate the amplifier and local port to a new link speed.

        Called explicitly, so it goes to the requested rate directly rather
        than climbing toward it: someone naming a rate in a service call means
        that rate, not a ceiling. Negotiated through the coordinator so a
        failed switch is saved to the entry before the error reaches the
        caller, like one from the coordinator's own recovery.
        """
        await self.coordinator.async_negotiate_link(baud_rate, auto=False)
        self.hass.config_entries.async_update_entry(
            self.coordinator.entry,
            options={
                **self.coordinator.entry.options,
                CONF_BAUD_RATE: baud_rate,
            },
        )
