"""Coordinator recovery and expansion rediscovery tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")

from homeassistant.helpers.update_coordinator import UpdateFailed
from pymonoprice import ZoneStatus
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.monoprice_custom.const import (
    CONF_BAUD_RATE,
    CONF_LAST_KNOWN_BAUD,
    DOMAIN,
)
from custom_components.monoprice_custom.coordinator import (
    CAUSE_LINK_FAULT,
    CAUSE_POWER_CYCLE,
    CAUSE_UNKNOWN,
    MAX_RETRY_INTERVAL,
    MonopriceCoordinator,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


@pytest.fixture(autouse=True)
def _no_expansion_probe_spacing():
    """Drop the probe spacing so tests do not wait out a real second."""
    from custom_components.monoprice_custom import coordinator as coordinator_module

    with patch.object(coordinator_module, "EXPANSION_PROBE_SPACING", 0):
        yield


class FakeGateway:
    """Gateway fake with selectable expansion-unit responses."""

    def __init__(self) -> None:
        self.last_known_baud = 9600
        self.last_detected_baud: int | None = None
        self.proven_baud: int | None = None
        self.failed_baud: int | None = None
        self.ensure_calls: list[int] = []
        self.present_units = {1}
        self.fail_with: Exception | None = None
        # Units whose `?N0` query raises, for the mid-poll expansion failure.
        self.failing_units: set[int] = set()
        # Every serial command issued, in order, as ("zone"|"unit", id).
        self.commands: list[tuple[str, int]] = []
        # Extra records appended to a unit reply, for the stray-frame filter.
        self.extra_records: list = []

    async def async_ensure_link(self, target: int, auto: bool = True) -> int:
        self.ensure_calls.append(target)
        self.last_known_baud = target
        return target

    async def async_zone_status(self, zone: int):
        self.commands.append(("zone", zone))
        if self.fail_with is not None:
            raise self.fail_with
        unit = zone // 10
        if unit not in self.present_units:
            return None
        return SimpleNamespace(zone=zone)

    async def async_unit_status(self, unit: int):
        self.commands.append(("unit", unit))
        if self.fail_with is not None:
            raise self.fail_with
        if unit in self.failing_units:
            raise TimeoutError(f"unit {unit} stopped answering")
        if unit not in self.present_units:
            return []
        records = [
            ZoneStatus(unit * 10 + z, False, True, False, False, 10, 7, 7, 10, 1, True)
            for z in range(1, 7)
        ]
        return records + list(self.extra_records)


def _coordinator(hass, gateway, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LAST_KNOWN_BAUD: 9600},
        options={CONF_BAUD_RATE: 9600} | options,
    )
    entry.add_to_hass(hass)
    return MonopriceCoordinator(hass, gateway, entry)


async def test_repeated_failures_back_off_and_reset_on_success(hass) -> None:
    """A powered-off amplifier must not be swept at the poll interval forever.

    Each failed poll runs the six-rate recovery sweep, which takes longer than
    the default interval, so without backoff the serial line never goes idle.
    """
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)
    gateway.fail_with = TimeoutError("amplifier is off")

    delays = []
    for _ in range(6):
        with pytest.raises(UpdateFailed) as caught:
            await coordinator._async_update_data()
        delays.append(caught.value.retry_after)

    # Doubling from the 5s poll interval, capped.
    assert delays == [5.0, 10.0, 20.0, 40.0, 80.0, 120.0]
    assert delays[-1] == MAX_RETRY_INTERVAL
    assert coordinator.outage_count == 1, "one outage, not one per failed poll"
    assert coordinator.offline_since is not None
    assert coordinator.is_online is False

    gateway.fail_with = None
    await coordinator._async_update_data()
    assert coordinator.consecutive_failures == 0
    assert coordinator.retry_delay is None
    assert coordinator.offline_since is None


@pytest.mark.parametrize(
    ("before", "found", "expected"),
    (
        # Power resets the amplifier to 9600; a link fault leaves it alone.
        (19200, 9600, CAUSE_POWER_CYCLE),
        (38400, 9600, CAUSE_POWER_CYCLE),
        (19200, 19200, CAUSE_LINK_FAULT),
        # At 9600 both look identical, so say so rather than guess.
        (9600, 9600, CAUSE_UNKNOWN),
        (19200, 38400, CAUSE_UNKNOWN),
        (19200, None, CAUSE_UNKNOWN),
    ),
)
async def test_outage_cause_is_inferred_from_the_recovered_rate(
    hass, before: int, found: int | None, expected: str
) -> None:
    """The rate the amplifier is found on separates power loss from a bad cable."""
    gateway = FakeGateway()
    # The link negotiates to the configured target, and it is that negotiated
    # rate the outage is measured against, so the entry has to be configured
    # for `before` rather than the gateway poked directly: the first poll calls
    # async_ensure_link, which would overwrite it.
    coordinator = _coordinator(hass, gateway, **{CONF_BAUD_RATE: before})

    gateway.fail_with = TimeoutError("gone")
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    gateway.fail_with = None
    gateway.last_detected_baud = found
    await coordinator._async_update_data()

    assert coordinator.last_outage_cause == expected
    assert coordinator.last_outage_duration is not None


async def test_outage_timestamps_are_recorded(hass) -> None:
    """last_offline_at survives the outage closing, for the diagnostic sensor."""
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)
    gateway.fail_with = TimeoutError("gone")
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    started = coordinator.offline_since
    assert started is not None
    assert coordinator.last_offline_at == started

    gateway.fail_with = None
    await coordinator._async_update_data()

    assert coordinator.offline_since is None
    assert coordinator.last_offline_at == started, "kept after recovery"
    assert coordinator.outage_count == 1


async def test_expansion_probe_outcomes_are_recorded(hass) -> None:
    """A field report has to say what each probe did, not just what survived.

    This path cannot be exercised here: the development hardware is one unit
    with nothing chained to it. The record below is what a user with expansion
    units sends back in a diagnostics download.
    """
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)

    await coordinator._async_discover_active_units()

    assert coordinator.active_units == [1]
    # Unit 2 was probed and did not answer; unit 3 was never probed because
    # units are numbered contiguously.
    assert coordinator.last_discovery == [
        {
            "unit": 2,
            "probed": True,
            "answered": False,
            "reason": "reply did not parse as a zone status",
            "seconds": coordinator.last_discovery[0]["seconds"],
        }
    ]


async def test_a_present_expansion_unit_is_recorded_as_answering(hass) -> None:
    """The success case records the zone that replied, for the same reason."""
    gateway = FakeGateway()
    gateway.present_units = {1, 2}
    coordinator = _coordinator(hass, gateway)

    await coordinator._async_discover_active_units()

    assert coordinator.active_units == [1, 2]
    unit_two = next(p for p in coordinator.last_discovery if p["unit"] == 2)
    assert unit_two["answered"] is True
    assert unit_two["zone"] == 21
    # Unit 3 was probed too, since unit 2 answered.
    assert any(p["unit"] == 3 for p in coordinator.last_discovery)


async def test_first_update_runs_bounded_recovery(hass) -> None:
    """The first poll recovers the link and negotiates the configured target."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LAST_KNOWN_BAUD: 9600},
        options={CONF_BAUD_RATE: 38400},
    )
    entry.add_to_hass(hass)
    gateway = FakeGateway()
    coordinator = MonopriceCoordinator(hass, gateway, entry)

    data = await coordinator._async_update_data()

    assert gateway.ensure_calls == [38400]
    assert coordinator.active_units == [1]
    assert set(data) == {10, 11, 12, 13, 14, 15, 16}


async def test_expansion_unit_return_is_rediscovered(hass) -> None:
    """An expansion absent at startup can become active without a reload."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_LAST_KNOWN_BAUD: 9600},
        options={CONF_BAUD_RATE: 9600},
    )
    entry.add_to_hass(hass)
    gateway = FakeGateway()
    coordinator = MonopriceCoordinator(hass, gateway, entry)

    await coordinator._async_discover_active_units()
    assert coordinator.active_units == [1]

    gateway.present_units.add(2)
    await coordinator._async_discover_active_units()
    assert coordinator.active_units == [1, 2]


async def test_poll_reads_each_unit_with_one_query(hass) -> None:
    """A poll is one `?N0` per active unit: no wake, no per-zone queries.

    Six zone queries per unit each paid the inter-command floor and an
    executor hop, and the wake sent ahead of them could have its reply read as
    the first zone's record.
    """
    gateway = FakeGateway()
    gateway.present_units = {1, 2}
    coordinator = _coordinator(hass, gateway)
    # The first poll links up and runs discovery; measure a steady-state one.
    await coordinator._async_update_data()
    gateway.commands.clear()

    data = await coordinator._async_update_data()

    assert gateway.commands == [("unit", 1), ("unit", 2)]
    assert set(data) == {10, *range(11, 17), 20, *range(21, 27)}
    assert data[10] is data[11], "master mirrors the unit's first zone"
    assert data[20] is data[21]


async def test_unit_reply_keeps_only_its_own_zones(hass) -> None:
    """A stray record for another unit cannot overwrite that unit's zone."""
    gateway = FakeGateway()
    gateway.extra_records = [SimpleNamespace(zone=21), SimpleNamespace(zone=17)]
    coordinator = _coordinator(hass, gateway)

    data = await coordinator._async_update_data()

    assert set(data) == {10, *range(11, 17)}


async def test_expansion_unit_failing_mid_poll_keeps_unit_one(hass) -> None:
    """Unit 2 dropping out must not fail the poll, only schedule rediscovery."""
    gateway = FakeGateway()
    gateway.present_units = {1, 2}
    coordinator = _coordinator(hass, gateway)
    await coordinator._async_discover_active_units()
    gateway.failing_units = {2}

    data = await coordinator._async_update_data()

    assert set(data) == {10, *range(11, 17)}
    assert coordinator._next_expansion_discovery == 0.0


async def test_unit_one_failing_fails_the_poll(hass) -> None:
    """The main unit not answering is an outage, not a missing expansion."""
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)
    gateway.failing_units = {1}

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._link_ready is False


async def test_master_refresh_is_one_unit_query(hass) -> None:
    """A master write re-reads the unit with one query, not six."""
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)
    coordinator.async_set_updated_data(await coordinator._async_update_data())
    gateway.commands.clear()

    await coordinator.async_refresh_zone(10)

    assert gateway.commands == [("unit", 1)]
    assert coordinator.data[10] is coordinator.data[11]


async def test_first_zone_refresh_moves_the_master(hass) -> None:
    """The master mirrors zone N1, so refreshing N1 refreshes it too."""
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)
    coordinator.async_set_updated_data(await coordinator._async_update_data())
    gateway.commands.clear()

    await coordinator.async_refresh_zone(11)
    assert gateway.commands == [("zone", 11)]
    assert coordinator.data[10] is coordinator.data[11]

    before = coordinator.data[10]
    await coordinator.async_refresh_zone(12)
    assert coordinator.data[10] is before


async def test_unchanged_poll_does_not_notify_listeners(hass) -> None:
    """Equal zone data skips the entity writes; a re-link always notifies."""
    gateway = FakeGateway()
    coordinator = _coordinator(hass, gateway)
    calls = []
    unsub = coordinator.async_add_listener(lambda: calls.append(1))

    await coordinator.async_refresh()
    assert coordinator.always_update is True, "first poll re-linked"
    assert len(calls) == 1

    await coordinator.async_refresh()
    assert coordinator.always_update is False
    assert len(calls) == 1, "identical data, no listener call"

    coordinator._link_ready = False
    await coordinator.async_refresh()
    assert len(calls) == 2, "re-link notifies even with identical data"
    unsub()
