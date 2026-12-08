"""Coordinator for the Monoprice 6-Zone Amplifier integration."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

import serialx
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)
from pymonoprice import ZoneStatus

from .api import MonopriceCommandError
from .const import (
    CONF_AUTO_LINK_SPEED,
    CONF_BAUD_RATE,
    CONF_FAILED_BAUD,
    CONF_LAST_KNOWN_BAUD,
    CONF_POLL_INTERVAL,
    CONF_PROVEN_BAUD,
    DEFAULT_AUTO_LINK_SPEED,
    DEFAULT_POLL_INTERVAL,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
)
from .gateway import MonopriceGateway
from .serial import (
    EXPANSION_PROBE_SPACING,
    POWER_ON_BAUD_RATE,
    SUPPORTED_BAUD_RATES,
)
from .zones import ZONES_PER_UNIT, is_master

_LOGGER = logging.getLogger(__name__)

DEFAULT_TARGET_BAUD = POWER_ON_BAUD_RATE
UPDATE_INTERVAL = timedelta(seconds=DEFAULT_POLL_INTERVAL)
EXPANSION_DISCOVERY_INTERVAL = timedelta(minutes=5)
# A failed poll runs the six-rate recovery sweep, which costs about two
# seconds per rate, so retrying at the poll interval means the serial line
# is never idle while the amplifier is off. Back off instead: double on each
# consecutive failure up to the cap, and reset on the first success. The
# amplifier is reachable roughly eight seconds after power returns (see
# docs/protocol.md), so the early retries still catch a reboot quickly.
MAX_RETRY_INTERVAL = 120.0

# How an outage ended, inferred from the rate the amplifier was found on.
CAUSE_POWER_CYCLE = "power_cycle"
CAUSE_LINK_FAULT = "link_fault"
CAUSE_UNKNOWN = "unknown"
# A rejection means the reply stream is not where the reader thinks it is,
# so it is handled like a link fault: drop _link_ready and let the next
# poll re-probe rather than parsing onward.
_COMMUNICATION_ERRORS = (
    serialx.SerialException,
    TimeoutError,
    OSError,
    MonopriceCommandError,
)
# The amplifier or the link to it never answered: a read or write timeout
# (pymonoprice raises serialx.SerialTimeoutException, which is TimeoutError),
# recovery finding no answer at any rate, or the port or bridge failing with
# OSError. A rejection or a serialx protocol error means something answered.
_UNREACHABLE_ERRORS = (OSError,)


def poll_interval(entry: ConfigEntry) -> timedelta:
    """Return the configured poll interval, clamped to the supported range."""
    try:
        seconds = int(entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL))
    except (TypeError, ValueError):
        seconds = DEFAULT_POLL_INTERVAL
    return timedelta(seconds=max(MIN_POLL_INTERVAL, min(seconds, MAX_POLL_INTERVAL)))


class MonopriceCoordinator(DataUpdateCoordinator[dict[int, ZoneStatus]]):
    """Manage polling, recovery, and expansion-unit discovery."""

    def __init__(
        self,
        hass: HomeAssistant,
        gateway: MonopriceGateway,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the coordinator."""
        self.gateway = gateway
        self.entry = entry
        self.active_units: list[int] = []
        self.last_successful_poll: datetime | None = None
        self.last_poll_duration: float | None = None
        self._link_ready = False
        self._next_expansion_discovery = 0.0

        # Outage history, for telling a power event apart from a serial fault.
        self.offline_since: datetime | None = None
        self.last_offline_at: datetime | None = None
        self.last_outage_duration: timedelta | None = None
        self.last_outage_cause: str | None = None
        self.outage_count = 0
        # Per-unit outcome of the last expansion probe, kept for the
        # diagnostics download. This path cannot be exercised without
        # expansion hardware, so a field report needs to say exactly what
        # each probe did rather than only which units survived it.
        self.last_discovery: list[dict[str, Any]] = []
        self.consecutive_failures = 0
        self.retry_delay: float | None = None
        self._baud_at_outage: int | None = None

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="Monoprice 6-Zone",
            update_interval=poll_interval(entry),
            # ZoneStatus is a dataclass, so an unchanged poll compares equal
            # and the ~46 entities per unit are not rewritten every interval.
            # Raised for one refresh in _async_update_data when the link was
            # just re-established, since that is when the link-speed and
            # connection sensors change without the zone data changing.
            always_update=False,
        )

    @property
    def auto_link_speed(self) -> bool:
        """Whether the integration works up to the configured rate itself."""
        return bool(
            self.entry.options.get(CONF_AUTO_LINK_SPEED, DEFAULT_AUTO_LINK_SPEED)
        )

    @property
    def target_baud_rate(self) -> int:
        """Return the configured target link speed."""
        try:
            configured = int(
                self.entry.options.get(CONF_BAUD_RATE, DEFAULT_TARGET_BAUD)
            )
        except (TypeError, ValueError):
            return DEFAULT_TARGET_BAUD
        return configured if configured in SUPPORTED_BAUD_RATES else DEFAULT_TARGET_BAUD

    async def _async_ensure_link(self) -> bool:
        """Run bounded recovery and link-speed negotiation when required.

        Returns whether recovery actually ran.
        """
        if self._link_ready:
            return False
        await self.async_negotiate_link(self.target_baud_rate, self.auto_link_speed)
        self._link_ready = True
        self._next_expansion_discovery = 0.0
        return True

    async def async_negotiate_link(self, target_baud: int, auto: bool) -> int:
        """Negotiate the link through the gateway and save what it learned.

        Saved whether negotiation succeeds or raises. A switch that leaves the
        amplifier unreachable raises, and that is the lesson that matters
        most: kept only in memory, a restart forgets it and tries the same
        rate again as soon as a power cycle makes the amplifier reachable.
        The `set_baud_rate` action comes through here too, so its outcome is
        saved the same way.
        """
        try:
            return await self.gateway.async_ensure_link(target_baud, auto)
        finally:
            self._async_save_link_state()

    @callback
    def _async_save_link_state(self) -> None:
        """Write the gateway's link state to the entry when it has changed.

        The update listener in `__init__.py` does not reload for these keys
        alone, so this is safe mid-outage.
        """
        learned = {
            CONF_LAST_KNOWN_BAUD: self.gateway.last_known_baud,
            CONF_PROVEN_BAUD: self.gateway.proven_baud,
            CONF_FAILED_BAUD: self.gateway.failed_baud,
        }
        if any(self.entry.data.get(key) != value for key, value in learned.items()):
            self.hass.config_entries.async_update_entry(
                self.entry, data={**self.entry.data, **learned}
            )

    async def _async_read_unit(self, unit: int) -> dict[int, ZoneStatus]:
        """Read one unit's zones with a single `?N0` query.

        Only records for this unit's own zone ids are kept, so a stray frame
        cannot land under another zone's key. The master id has no readable
        record of its own: a `<N0..` write broadcasts to every zone, and the
        master mirrors the unit's first zone.
        """
        master = unit * 10
        own_zones = range(master + 1, master + ZONES_PER_UNIT + 1)
        zones = {
            status.zone: status
            for status in await self.gateway.async_unit_status(unit)
            if status.zone in own_zones
        }
        if (first := zones.get(master + 1)) is not None:
            zones[master] = first
        return zones

    async def _async_discover_active_units(self) -> None:
        """Rediscover expansion units at startup, after recovery, and periodically."""
        active = [1]
        probe_log: list[dict[str, Any]] = []
        for unit in (2, 3):
            if unit == 3 and 2 not in active:
                probe_log.append(
                    {"unit": unit, "probed": False, "reason": "unit 2 absent"}
                )
                break
            # A timeout here means "absent", so give a slow unit room to answer
            # rather than dropping its entities until the next rediscovery.
            await asyncio.sleep(EXPANSION_PROBE_SPACING)
            zone_id = unit * 10 + 1
            started = monotonic()
            try:
                status = await self.gateway.async_zone_status(zone_id)
            except _COMMUNICATION_ERRORS as err:
                probe_log.append(
                    {
                        "unit": unit,
                        "probed": True,
                        "answered": False,
                        "reason": f"{type(err).__name__}: {err}",
                        "seconds": round(monotonic() - started, 2),
                    }
                )
                _LOGGER.debug(
                    "Expansion probe ?%d raised %s after %.2fs; treating unit %d "
                    "as absent",
                    zone_id,
                    type(err).__name__,
                    monotonic() - started,
                    unit,
                )
                break
            if status is None:
                probe_log.append(
                    {
                        "unit": unit,
                        "probed": True,
                        "answered": False,
                        "reason": "reply did not parse as a zone status",
                        "seconds": round(monotonic() - started, 2),
                    }
                )
                _LOGGER.debug(
                    "Expansion probe ?%d returned no parseable status after "
                    "%.2fs; treating unit %d as absent",
                    zone_id,
                    monotonic() - started,
                    unit,
                )
                break
            probe_log.append(
                {
                    "unit": unit,
                    "probed": True,
                    "answered": True,
                    "zone": getattr(status, "zone", None),
                    "seconds": round(monotonic() - started, 2),
                }
            )
            _LOGGER.debug(
                "Expansion probe ?%d answered as zone %s in %.2fs; unit %d present",
                zone_id,
                getattr(status, "zone", None),
                monotonic() - started,
                unit,
            )
            active.append(unit)

        self.last_discovery = probe_log
        _LOGGER.debug(
            "Expansion discovery finished: units=%s probes=%s spacing=%ss",
            active,
            probe_log,
            EXPANSION_PROBE_SPACING,
        )

        if active != self.active_units:
            _LOGGER.info(
                "Detected Monoprice amplifier units: %s (was %s)",
                active,
                self.active_units or "none yet",
            )
            self.active_units = active
        self._next_expansion_discovery = (
            monotonic() + EXPANSION_DISCOVERY_INTERVAL.total_seconds()
        )

    @property
    def is_online(self) -> bool:
        """Whether the last poll reached the amplifier."""
        return self.offline_since is None and self.last_update_success

    def _next_retry_delay(self) -> float:
        """Return the backoff delay for the next attempt after a failure."""
        base = poll_interval(self.entry).total_seconds()
        delay = base * (2 ** max(0, self.consecutive_failures - 1))
        return min(delay, MAX_RETRY_INTERVAL)

    def _note_failure(self, *, unreachable: bool = False) -> None:
        """Open an outage on the first failure and grow the backoff.

        An unreachable amplifier is logged at info level, like the coordinator's
        own UpdateFailedUnreachable message; any other failure stays a warning.
        """
        self.consecutive_failures += 1
        if self.offline_since is None:
            now = datetime.now(UTC)
            self.offline_since = now
            self.last_offline_at = now
            self.outage_count += 1
            # Captured before recovery negotiates anything, so the comparison
            # on the way back out is against where the link actually was.
            self._baud_at_outage = self.gateway.last_known_baud
            if unreachable:
                _LOGGER.info(
                    "Monoprice unreachable; outage %d started (link was at %s baud)",
                    self.outage_count,
                    self._baud_at_outage,
                )
            else:
                _LOGGER.warning(
                    "Monoprice poll failed; outage %d started (link was at %s baud)",
                    self.outage_count,
                    self._baud_at_outage,
                )
        self.retry_delay = self._next_retry_delay()

    def _classify_outage(self) -> str:
        """Infer whether the amplifier lost power or the serial link dropped.

        The amplifier resets to 9600 whenever it loses power and keeps its
        configured rate otherwise, so a link that was above 9600 and comes back
        at 9600 was power cycled, while one that comes back where it was never
        lost power. Running at 9600 makes the two indistinguishable, which is
        the honest answer rather than a guess.
        """
        before = self._baud_at_outage
        found = self.gateway.last_detected_baud
        if before is None or found is None or before == POWER_ON_BAUD_RATE:
            return CAUSE_UNKNOWN
        if found == POWER_ON_BAUD_RATE:
            return CAUSE_POWER_CYCLE
        if found == before:
            return CAUSE_LINK_FAULT
        return CAUSE_UNKNOWN

    def _note_success(self) -> None:
        """Close any open outage and reset the backoff."""
        self.consecutive_failures = 0
        self.retry_delay = None
        if self.offline_since is None:
            return
        self.last_outage_duration = datetime.now(UTC) - self.offline_since
        self.last_outage_cause = self._classify_outage()
        _LOGGER.info(
            "Monoprice reachable again after %.0fs; suspected cause: %s",
            self.last_outage_duration.total_seconds(),
            self.last_outage_cause,
        )
        self.offline_since = None
        self._baud_at_outage = None

    async def async_refresh_zone(self, zone_id: int) -> None:
        """Refresh one zone and publish it immediately.

        A master write lands on every zone in the unit, so a master refresh
        re-reads the whole unit, in one `?N0` query rather than six. A write
        to a unit's first zone also moves the master that mirrors it.
        """
        try:
            if is_master(zone_id):
                fresh = await self._async_read_unit(zone_id // 10)
            else:
                status = await self.gateway.async_zone_status(zone_id)
                fresh = {zone_id: status} if status is not None else {}
        except _COMMUNICATION_ERRORS:
            self._link_ready = False
            await self.async_request_refresh()
            return

        if not fresh:
            return
        if zone_id % 10 == 1:
            fresh[zone_id - 1] = fresh[zone_id]
        self.async_set_updated_data({**(self.data or {}), **fresh})

    async def _async_update_data(self) -> dict[int, ZoneStatus]:
        """Fetch all known zones through the single gateway."""
        started = monotonic()
        try:
            relinked = await self._async_ensure_link()
            # Notify listeners after a re-link even if no zone changed; see
            # the always_update note in __init__.
            self.always_update = relinked
            if monotonic() >= self._next_expansion_discovery:
                await self._async_discover_active_units()

            # No wake here. Recovery's probe already sends one and lets its
            # reply settle; sending another before every poll with only the
            # inter-command floor between them let a late wake reply be read
            # as the start of the first zone record.
            zones: dict[int, ZoneStatus] = {}
            for unit in self.active_units:
                try:
                    zones.update(await self._async_read_unit(unit))
                except _COMMUNICATION_ERRORS:
                    if unit == 1:
                        raise
                    _LOGGER.debug(
                        "Expansion unit %d stopped responding during polling", unit
                    )
                    self._next_expansion_discovery = 0.0

            self.last_successful_poll = datetime.now(UTC)
            self._note_success()
            return zones
        except _COMMUNICATION_ERRORS as err:
            self._link_ready = False
            self._next_expansion_discovery = 0.0
            unreachable = isinstance(err, _UNREACHABLE_ERRORS)
            self._note_failure(unreachable=unreachable)
            _LOGGER.debug(
                "Monoprice communication failed; retrying in %.0fs: %s",
                self.retry_delay,
                err,
            )
            failure = UpdateFailedUnreachable if unreachable else UpdateFailed
            raise failure(
                f"Error communicating with amplifier: {err}",
                retry_after=self.retry_delay,
            ) from err
        except Exception as err:
            self._note_failure()
            raise UpdateFailed(
                f"Error communicating with amplifier: {err}",
                retry_after=self.retry_delay,
            ) from err
        finally:
            self.last_poll_duration = monotonic() - started
