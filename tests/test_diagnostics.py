"""Diagnostics redaction tests."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("homeassistant")

from homeassistant.components.diagnostics import REDACTED
from pytest_homeassistant.common import MockConfigEntry

from custom_components.monoprice_custom.const import (
    CONF_DEVICE_IDENTITY,
    CONF_IDENTITY_KIND,
    CONF_LAST_KNOWN_BAUD,
    DOMAIN,
)
from custom_components.monoprice_custom.coordinator import MonopriceCoordinator
from custom_components.monoprice_custom.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.monoprice_custom.gateway import ConnectionState

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

# Synthetic values. A /dev/serial/by-id path carries the adapter's serial
# number, and a socket:// URL carries the bridge's address (here from the
# RFC 5737 documentation range); either identifies the installation.
PORTS = [
    pytest.param(
        "/dev/serial/by-id/usb-FTDI_FT232R_USB_UART_A1B2C3D4-if00-port0",
        "A1B2C3D4",
        id="by-id",
    ),
    pytest.param("socket://192.0.2.10:8080", "192.0.2.10", id="socket"),
]


@pytest.mark.parametrize(("port", "identifying"), PORTS)
async def test_diagnostics_do_not_reveal_the_port(
    hass, port: str, identifying: str
) -> None:
    """The port is redacted from every field that carries it.

    The config flow titles the entry with the port, so the title leaked the
    adapter serial or the bridge address even though `data.port` was redacted.
    """
    identity = "monoprice:" + "0" * 64
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title=port,
        unique_id=identity,
        data={
            "port": port,
            CONF_DEVICE_IDENTITY: identity,
            CONF_IDENTITY_KIND: "canonical_endpoint",
            CONF_LAST_KNOWN_BAUD: 9600,
        },
        options={},
    )
    entry.add_to_hass(hass)
    gateway = SimpleNamespace(
        connection_state=ConnectionState.CONNECTED,
        current_baud_rate=9600,
        last_known_baud=9600,
        last_detected_baud=9600,
        proven_baud=None,
        failed_baud=None,
        failure_count=0,
        reconnect_count=0,
    )
    coordinator = MonopriceCoordinator(hass, gateway, entry)
    entry.runtime_data = SimpleNamespace(coordinator=coordinator, gateway=gateway)

    try:
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    finally:
        await coordinator.async_shutdown()

    redacted_entry = diagnostics["entry"]
    assert redacted_entry["title"] == REDACTED
    assert redacted_entry["unique_id"] == REDACTED
    assert redacted_entry["data"]["port"] == REDACTED
    assert redacted_entry["data"][CONF_DEVICE_IDENTITY] == REDACTED
    # Still useful for triage, and says nothing about the installation.
    assert redacted_entry["data"][CONF_IDENTITY_KIND] == "canonical_endpoint"
    assert identifying not in json.dumps(diagnostics, default=str)
