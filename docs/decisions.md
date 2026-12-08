# Decisions

Dated decisions with the alternative rejected and why.

## 2026-12-07, the project is licensed under Apache 2.0, and the licence ships in the integration folder

The `LICENSE` file was an MIT licence copied by mistake from an unrelated project,
with that project's author as the copyright holder, so it did not describe this
code at all. The integration is derived from Home Assistant Core's `monoprice`
integration, which is Apache 2.0, and most of what is left is new work by this
repository's owner, so the project now uses the Apache License 2.0 with
trooperthorn as the holder. `NOTICE.md` credits Home Assistant Core and
pymonoprice (MIT, whose full notice is kept), records that the repository began as
a fork of an unlicensed project whose material is gone (see the entry above), and
credits the projects `TODO.md` quotes for reference.

Apache 2.0 requires that anyone who receives the work gets a copy of the licence,
and that modified files say they were modified. HACS copies only
`custom_components/monoprice_custom/` and the release archive packs only that folder,
so a licence at the repository root never reaches an install. The folder therefore
holds its own `LICENSE`, a short `NOTICE.md` and `LICENSE.pymonoprice`, and
`build_release_artifacts.py` already packs every file in the folder. A test builds
the real archive and fails if any of the three is missing. The Python and YAML files
derived from core carry a header naming the core file; the JSON files cannot hold
comments, so the notices list them instead.

Rejected: keeping MIT with the right holder, which would drop the Apache terms the
core-derived files must keep; and a root-only `LICENSE`, which leaves every install
without one.

## 2026-12-07, nothing written in the parent fork stays, but the names automations call do

This repository is a GitHub fork of Brad Sanders' Monoprice-6-Zone-Audio-Controller,
which publishes no licence. Without one, nobody else may copy or relicense its text,
so this project cannot ship his writing under its own licence. A line-by-line blame
of `main` against that project's history found what was still his: `info.md`, the
three 4/24/22 entries in `Changelog.md`, the field descriptions of the `set_balance`,
`set_bass` and `set_treble` actions in `services.yaml`, their names and descriptions
in `strings.json` and `translations/en.json`, the constants behind them in `const.py`,
the sound-mode table in `media_player.py`, the README title, the HACS display name,
and an ignore line for a file that no longer exists.

`info.md` and the changelog entries are deleted: HACS renders the README
(`render_readme`), so `info.md` was not shown anywhere, and its install steps and
feature list repeated the README. The action names, descriptions and field
descriptions are rewritten in new words, and the field descriptions now say what the
raw step means (10 is even balance, 7 is flat bass or treble). The constants are
replaced by one `level` field constant and a table of the three tone actions with
their highest step, which `services.py` registers in a loop. The sound modes are a
table of preset bass levels. The README title and HACS name are new.

What stays is what users' automations and dashboards depend on: the action ids, the
`level` field, the 0 to 20 and 0 to 14 ranges, the sound-mode labels and the bass
level each one sets. These are short functional names and settings, not prose, and
renaming them would break every automation that uses them. New tests in
`tests/test_services.py` and `tests/test_media_player.py` pin them, and they passed
on the code before the rewrite.

Rejected: asking for permission and keeping the text, which leaves the relicensing
waiting on a reply for a few sentences that are quicker to rewrite; and renaming the
actions and sound modes too, which breaks users for no gain.

## 2026-12-07, a failed link speed is saved before the error, and saving it does not reload

The 2026-09-19 decision below says a speed that failed to confirm is never attempted
again, and three gaps broke that. The coordinator wrote the learned speeds to the entry
only after a successful negotiation, so the failure that matters most, a switch the
amplifier took but the sweep then could not find, raised before anything was saved.
Every recovery then reloaded `proven_baud` and `failed_baud` from the entry, replacing
what the gateway had just learned with the older copy, so once a power cycle made the
amplifier reachable again the same speed was sent again and stranded it again. And an
exception while sending the switch (a write timeout or a failed port) escaped the
gateway without being recorded at all.

Now the gateway records the failed speed before any error leaves it, including an
exception from `api.set_baud_rate`, which is treated like an unconfirmed switch because
the amplifier may have read the command before the write failed. When the sweep cannot
find the amplifier after an unconfirmed switch, `last_known_baud` becomes the speed it
moved to, so the outage reads as a power cycle when the amplifier comes back at 9600.
After a send that raised, the speed it was found on stands, since whether it moved is
unknown and the next recovery sweeps every speed anyway. `coordinator.async_negotiate_link`
saves the gateway's link state in a `finally`, so a failure is in the entry before the
poll fails, and the `set_baud_rate` action negotiates through it too. Setup loads the
saved state into the gateway once, when it builds it; recovery no longer reads it back.

A new failure only ever lowers the saved failed speed. The `set_baud_rate` action sends
the speed it is given even above the automatic cap, so it can fail at a speed higher
than one that already failed. Saving the higher one would loosen the cap, and the next
automatic recovery would climb back onto the lower speed that strands the amplifier, so
the gateway keeps the lower of the two.

Saving mid-outage exposed a second problem: the update listener reloaded on any entry
change, so saving a failure would have torn the entry down while the amplifier was
unreachable and left the connectivity entity unavailable, which the 2026-09-19
connectivity decision exists to prevent. The listener now compares the options and the
rest of the entry data with what setup applied and reloads only when they differ; a
change to `last_known_baud`, `proven_baud` or `failed_baud` alone does not reload. That
also ends the reload that followed every recovery that learned something, and with it
the extra climb step the fresh setup took.

Rejected: saving only on the next successful recovery, which loses the failure if Home
Assistant restarts before the amplifier is power cycled; merging the entry's values
with the gateway's on each recovery instead of loading them once, which keeps two
sources for one fact; and keeping the reload on every change and accepting setup
retries mid-outage, which hides the outage the connectivity entity is there to report.

## 2026-12-07, Marketplace metadata, README markers, and no ignored HACS checks

The manifest lists `categories: ["media_entertainment.speakers_audio"]` and
`connectivity: ["network", "serial"]` (developer blog 2026-10-20,
"integration-categories", and 2026-12-03, "marketplace-connectivity"). A multi-zone
audio amplifier is what Speakers & audio covers, and core's `monoprice` manifest uses
the same value. `serial` covers the amplifier's RS-232 port on a local adapter.
`network` covers the `socket://host:port` URLs the port field takes: newer amplifiers
speak the protocol over IP on their own Ethernet port, and older ones sit behind a
serial bridge such as `ser2net` (see the README's "Serial over IP"). The connectivity
guide asks for every way the integration reaches its devices, so both are listed.

The README wraps its badges and its install steps in the
`<!-- ha-marketplace:exclude-start -->` and `<!-- ha-marketplace:exclude-end -->`
markers, so the Marketplace page leaves them out (developer blog 2026-11-25,
"leave-readme-sections-out-of-the-marketplace"). The README is this repository's own
rather than a copy of upstream's, so the markers belong in it. The install steps now give
the Marketplace path with the `marketplace_repository` My link and the manual copy, and
drop the HACS steps: from Home Assistant 2026.11 the Marketplace replaces HACS and Home
Assistant blocks the HACS custom integration, and this integration needs 2026.12.0.

The HACS action no longer ignores `license` on branches other than `main`. The catalog
accepts no ignored checks, `license` is not among the checks the docs allow to skip, and
the check reads the license GitHub reports for the repository, which does not depend on
the branch that runs it. `brand/icon.png` is already in place, so the action runs every
check.

Rejected: adding `esphome` for serialx's `esphome://` serial proxy, which this
integration neither documents nor tests; and listing only `serial` on the grounds that a
bridge takes the protocol of the devices behind it, which would leave out the amplifiers
that are on the network themselves.

## 2026-12-07, which failed polls count as unreachable

Core 2026.12 adds `UpdateFailedUnreachable`, a subclass of `UpdateFailed` that the
coordinator logs once at info level instead of at error level (developer blog
2026-11-13, "update-failed-unreachable"; core `homeassistant/helpers/update_coordinator.py`).
The coordinator raises it when the amplifier or the link to it never answered, which is
every `OSError`: a read or write timeout (pymonoprice raises
`serialx.SerialTimeoutException`, which is `TimeoutError`), recovery finding no answer at
any supported rate, and the adapter or a `socket://` bridge failing (adapter removed,
connection refused, socket closed by the peer). Everything else stays `UpdateFailed` at
error level, because something answered or the fault is on this side: a "Command Error."
rejection (`MonopriceCommandError`), a serialx protocol error such as an RFC 2217 server
refusing an option, a reply that does not decode, and a poll during shutdown. serialx has
no TLS transport, so no certificate failure can reach this path.

pymonoprice raises the same timeout whether no byte arrived or a reply stopped partway,
and its message is the only difference. Both count as unreachable: a reply cut off
mid-frame is a link that dropped, or a rate mismatch after a power cycle that the next
poll's recovery sweep resolves.

The outage-start line the coordinator writes for the connection history is logged at
info level for an unreachable amplifier, next to core's "is unavailable" line, and keeps
the warning level for any other failure, where its text now says the poll failed rather
than that the amplifier is unreachable. The backoff, the outage history and the
`retry_after` value are unchanged.

Rejected: treating every failed poll as unreachable, which would hide an amplifier that
answers with rejections or garbage behind an info-level message.

## 2026-12-07, minimum Home Assistant is 2026.12.0, and tests run on pytest-homeassistant

Core now publishes its own test harness, `pytest-homeassistant`, from
`packages/pytest-homeassistant` with the same version number as the core release it
pins. Its README says not to install it next to `pytest-homeassistant-custom-component`,
which supplies overlapping fixtures, and the community pin here (0.13.362) was cut from a
2026.9 beta, which is why the stable core had to be pinned in `requirements_core.txt`
and installed over it. `requirements_test.txt` now pins `pytest-homeassistant==2026.12.0`,
so the suite runs on core 2026.12.0 and `requirements_core.txt` is gone. Tests import
`MockConfigEntry` from `pytest_homeassistant.common`, and `pytest.ini` takes the settings
the harness README asks for. `aiohasupervisor` joins the test pins at core's constraint
(0.11.0): the `usb` dependency imports `hassio`, which needs it, and the `homeassistant`
package does not install it. `serialx` moves to 1.15.1, core 2026.12.0's constraint and
so the version every 2026.12.0 install runs. CI fails unless the installed core and
harness are 2026.12.0 and Python is at least 3.14.2, the floor in core's
`REQUIRED_PYTHON_VER`, and `hacs.json` follows the tested core. Dependabot groups
`homeassistant` with `pytest-homeassistant`, because the harness pins its core exactly
and a lone bump of either cannot install. The Security workflow pins bandit 1.9.4,
because 1.8.6 fails on every file under Python 3.14 and still exits 0, so it scanned
nothing.

Rejected: keeping a separate `homeassistant==2026.12.0` pin, which can only ever equal
the harness's own pin and is one more file for a bump to miss.

## 2026-12-06, the poll reads each unit with one `?N0` query and sends no wake

The poll sent a wake and then one `?NZ` per zone, so a unit cost seven commands,
each paying `MIN_COMMAND_INTERVAL` and an executor hop. It now sends one `?N0`
per active unit through `pymonoprice.all_zone_status`, which reads the seven
EOL frames that reply carries, and keeps only records for that unit's own zone
ids. A master write's refresh does the same, one query instead of six. The
per-poll wake is gone: recovery's probe already sends one and waits
`PROBE_SETTLE` for its reply, while the poll's wake had only the 0.05s floor
before `?11`, and pymonoprice clears the input buffer before writing, so a wake
reply arriving after that clear was read as the start of zone 11's record.
The coordinator also sets `always_update=False`: `ZoneStatus` is a dataclass,
so an unchanged poll compares equal and skips rewriting every entity, and a
poll that re-established the link notifies anyway, since that is when the
link-speed and connection sensors change without the zones changing.
Rejected: `?NZ` for zones whose keypad changed, since nothing reports which
changed; and keeping the wake with a `PROBE_SETTLE` wait, which adds 0.15s per
poll to guard a command with no documented need between successful polls.
Not yet timed on the bench 10761.

## 2026-12-06, restore writes field by field through the entity, and `zone_field_status` is gone

`monoprice_custom.restore` called pymonoprice's `restore_zone`, which sends seven
writes from one executor job, so only the first was paced by
`MIN_COMMAND_INTERVAL`. It also addresses the snapshot's own zone id, and a
master's snapshot is read from zone N1, so restoring a master only ever reached
that one zone. The entity now sends each field through its own `_async_send`:
every write is paced, a master broadcasts or fans out per the exclusion list,
and the volume is held to `CONF_MAX_VOLUME`. Power goes on first when the
snapshot was on and off last when it was off, because writes to an off zone are
discarded. Rejected: overriding `restore_zone` in `api.py` with sleeps, which
would fix the pacing but not the addressing or the exclusions.

`api.zone_field_status` (`?ZZPP`) had no caller, and the README presented it as
available to automations when nothing exposes it. Removed; the framing fact it
relied on stays in `protocol.md`, and the method is in history if targeted
refreshes are wanted later. Not changed: `device.py::zone_device_info` looks its
parent device up once per entity, but that is an indexed dict lookup made only
at setup, and passing device ids through every constructor would cost more
clarity than it saves.

## 2026-09-03, the manifest is the version source, not tag history

`Release` now publishes the version already written in `manifest.json` and refuses drift;
`Prepare release` bumps it through `scripts/set_version.py` in a reviewed PR. Rejected:
resolving the next version from git tags at release time and stamping it only into the
zip. HACS installs this integration from the tagged tree, so that design shipped a tree
whose manifest said one version while the release said another (the tree at
`v2026.09.03.00` carried manifest version 2026.09.01.1).

## 2026-09-03, sequence numbers are unpadded and start at 1

`YYYY.MM.DD.N` with `N` from 1, matching the other trooperthorn repositories and the
shared scripts. Rejected: keeping the two-digit `00` sequence the previous script used.
Older tags keep their names; the reader simply ignores them when counting.

## 2026-09-03, the release archive stays even though HACS installs the tree

The zip is the fixed subject for the SBOM and provenance attestation and is built from
the same tree. Rejected: dropping the archive, which would leave nothing to attest.

## Recorded, devices are modeled controller, unit, zone through `via_device_id`

See `design.md`. Rejected: the retired `via_device` identifier shim, which core removed,
and a flat device per zone, which loses the hardware hierarchy.

## Recorded, entity services register from `async_setup`

All six entity services register through `service.async_register_platform_entity_service`
so they exist before any platform loads (developer blog 2025-09-25). Rejected: the
deprecated per-platform registration.

## 2026-09-19, the configured link speed is a ceiling, and climbing to it is the default

The amplifier changes speed on receipt and never acknowledges, so a speed the
cabling cannot carry leaves it unreachable with no way to command it back: the
only recovery is removing power for 30 seconds. That asymmetry means "pick the
highest and see" is a trap rather than an experiment, and the previous
behaviour walked straight into it by switching directly to whatever was
configured and then raising on every subsequent poll.

`CONF_AUTO_LINK_SPEED`, on by default, treats the configured value as a maximum
and climbs one supported step per link-up. A speed confirmed on this cabling is
recorded in the entry and returned to directly rather than re-climbed, and a
speed that failed to confirm is recorded too and never attempted again. An
unconfirmed switch now triggers a full search before the gateway gives up,
because the amplifier having moved is not the same as the amplifier being
unreachable, and when it truly is gone the error says to power cycle it rather
than just reporting a timeout.

Rejected: stepping down from the ceiling on failure, which cannot work. Once
the switch has been sent the amplifier is already at the higher speed, so there
is no way to negotiate downward if that speed is unusable. Climbing is the only
direction that fails safe. Also rejected: making the checkbox default to off to
preserve existing behaviour, since existing behaviour is the trap being fixed,
and an entry configured for a speed that already works reaches it on the first
link-up either way.

The `set_baud_rate` service keeps the direct path regardless of the checkbox.
Someone naming a speed in a service call means that speed, and the service is
the right place to keep an escape hatch.

## 2026-09-19, failed polls back off, and the connectivity entity never hides

Two decisions from the same problem: what the integration should do while the
amplifier is not answering.

**Backoff.** A failed poll runs the six-rate recovery sweep, roughly two seconds
per rate, so retrying at the default five-second interval means the serial line
is never idle during an outage. `UpdateFailed` takes a `retry_after` and the
coordinator honours it for the next refresh, so the backoff is expressed by
passing a growing value on each consecutive failure: the poll interval, then
doubling to a 120 second cap, reset on the first success. Rejected: a custom
timer, which would duplicate scheduling the coordinator already owns; and a flat
long retry, which would make a power cycle take minutes to recover from when the
amplifier is reachable about eight seconds after power returns.

**The connectivity entity overrides `available`.** A `CoordinatorEntity` reports
itself unavailable when the coordinator's update fails, which for this entity
would mean going quiet at the exact moment it has something to say, and leaving
nothing for an automation to trigger on. It returns `True` unconditionally and
derives its state from the coordinator instead. The same applies to the link
speed and last-disconnected sensors: those readings matter most during an
outage. Rejected: letting them follow the coordinator like every other entity,
which is right for a zone's volume and wrong for "is it there".

## 2026-09-19, an outage's cause is inferred from the rate it comes back on

Losing power resets the amplifier's link speed to 9600; a serial fault leaves it
where it was. So a link that was above 9600 and returns at 9600 was power
cycled, and one that returns at its previous rate never lost power. Both were
observed in one session: a power cycle the amplifier recovered from in 48
seconds, and an eight-minute outage at every rate that cleared only when the
cable was reseated.

`_classify_outage` reports `power_cycle`, `link_fault` or `unknown`, and the
last one is deliberate rather than a fallback: at 9600 both failures leave the
amplifier at 9600 and there is genuinely nothing to distinguish them. Rejected:
guessing from outage duration, which would dress an unreliable signal up as a
diagnosis. The honest consequence, written down in the README, is that this
diagnostic only exists if the link is negotiated above 9600.

## 2026-09-19, this integration targets the 10761 six-zone family, and says so

Zone and source counts stay constants. `range(1, 7)` in the coordinator and
every platform, `SOURCE_INDEXES` in `api.py`, and `CONF_SOURCE_1..6` in
`const.py` all encode six, and the same command set runs hardware that is not
six: Monoprice 44519 is four zones, 44518 is eight, Dayton DAX88 is eight zones
and eight sources, Xantech is eight sources. Supporting any of them means zone
count and source count becoming per-entry configuration discovered at setup,
which reaches the config flow, every platform, the entity ids and the stored
options. Rejected: doing that speculatively. The scope is the Monoprice 10761
and the units that match it exactly (DAX66, 39261, WS66i and the generic
clones), and `protocol.md` now marks the zone-id rejection as a fact about
six-zone units rather than a protocol invariant, so the door is documented
rather than nailed shut.

Two nearby families are explicitly out: the Monoprice 31028 / PAM1270 is a
70-volt unit with a different framing entirely (`!` prefix, `+\r` suffix, `ZS`
query suffix, no tone or balance in the status record), and Xantech's own
controllers use single-digit zones, eight sources, a balance range offset by
32, and emit unsolicited keypad updates this reader does not expect. The
family resemblance is real - pyxantech records that Monoprice and Dayton
appear to have licensed or copied the Xantech serial interface - which is
exactly why the boundary needs writing down.

## 2026-09-19, new behaviour options are per-entry, and the exclusion list
changes how a master write is addressed

Poll interval, maximum volume, master power-on volume and the master exclusion
list are all config-entry options rather than constants or YAML. The first
three are clamps and intervals the code applies directly. The exclusion list is
different: `<N0..` broadcasts inside the amplifier's firmware, so excluding a
zone means not using the broadcast at all and addressing the remaining zones
one at a time, six commands instead of one. That trade only happens when a list
is actually set, and `zones.py::write_targets` is the single place that decides
it, kept free of Home Assistant imports so the rule is testable on its own.
Turning everything off deliberately ignores the list, following the openHAB
binding's "except All Off": an excluded zone is one that should not be switched
on or re-sourced behind the user's back, not one that should be left playing
when the house goes quiet.

## 2026-09-19, commands are paced, and the pacing lives in the gateway

Every source that documents timing enforces a floor between RS-232 commands;
pyxantech sets 0.05s on all six series it supports. The gateway's lock
serialized access but let commands run back to back, and the poll issues a
wake plus six to eighteen queries every five seconds. `MIN_COMMAND_INTERVAL`
is now held inside the lock, measured from when the previous command finished.
Rejected: pacing inside `api.py`, which would miss the config-flow path and
would have to be repeated per method; and pacing at the coordinator, which
would leave entity setters and services unpaced.

Expansion-unit probes get their own, larger spacing. A probe that times out is
read as "unit absent" and silently removes six or twelve zones, so the cost of
being early is much higher than the cost of waiting; S1 spaces the equivalent
queries by a full second and `EXPANSION_PROBE_SPACING` matches it. This is a
precaution on precedent rather than a validated fix, because the bench has no
expansion units to reproduce the failure against. Recorded as still open in
`TODO.md` rather than closed.

## 2026-09-18, reply frame counts are per command, confirmed on hardware

A bench session against a 10761 found four commands reading one EOL frame where
the amplifier sends two, and the per-unit poll reading `?N0` as if it were a
zone when it answers with one frame per zone. Each left frames in the buffer for
the next command to read as its own reply, and `send_raw` and `zone_field_status`
returned the command echo rather than the answer. `api.py` now names the count
(`REPLY_EOLS`) where it is known and drains where it is not, and `coordinator.py`
stops querying `?N0` at all. Rejected: draining unconditionally after every
command, which hides a wrong count instead of stating it, and costs a settle
delay on the control writes that are already framed correctly.

The same session found that `VO`/`MU`/`CH`/`TR`/`BS`/`BL` writes are accepted
and discarded while a zone is powered off, and that `<ZZPA01` is accepted and
ignored on this hardware while the malformed `<ZZPA1` draws "Command Error.".
Both are recorded in `protocol.md`. The PA switch now reads the flag back and
raises rather than silently returning to off; rejected: deleting the entity or
moving it to `binary_sensor`, which breaks existing dashboards for a fact
confirmed on one unit only.

## 2026-09-08, zone names live only in the config entry, never on the device

`CONF_ZONE_NAMES` stores a zone's room name in the config entry's options, consumed by
`device.py::zone_device_info()`. Rejected: sending it to the amplifier the way source
names and the keypad boot message are sent (`text.py`'s `rename_source`/
`set_keypad_message`). `docs/protocol.md`'s command table has no zone-label command;
the amplifier's own concept of a zone is just its number. There is nothing to reject
here beyond confirming that fact before building anything that assumed otherwise.

## 2026-09-08, this same design already told a live install that removing and
re-adding the integration would break it, and it happened anyway

A production instance's `media_player.monoprice_kitchen`/`garage_left`/`garage_right`
and their bass/treble number entities were lost after the config entry behind them was
removed and a fresh one added, resetting every zone to its default `Zone N` name and
id. The entity ids here are `f"{entry.entry_id}_{zone_id}"` - standard practice, and the
same thing Elk-M1 and Davis Vantage do - so this isn't a defect in that scheme; a
config entry's internal id is only ever stable for that entry's own lifetime, and no
unique-id design survives the entry itself being deleted, because Home Assistant
deletes that entry's entity-registry rows, custom names included, when the entry goes.
The README already said to use Reconfigure instead of removing and re-adding
(added by the 2026-09-06 PR, #9); it did not stop this from happening once, either
because it happened before that line existed or because it was overlooked in the
moment. Rejected: trying to design around this after the fact by keying entity ids to
something that would survive a full delete - Home Assistant does not leave anything to
key against once the entry is gone, so no unique-id scheme fixes a delete-then-recreate.
The actual fix is the zone-names step (this session): naming a zone at setup time, or
from Configure without touching the port at all, means even a future accidental
remove-and-re-add only costs re-typing the same names once, not reverse-engineering
which zone number used to be which room.

## 2026-09-06, `serialx` is now declared in the manifest

The integration has imported `serialx` directly since the serialx migration, but the
manifest listed only `pymonoprice`, so the import worked only because another
integration on the same host (Elk-M1 or Davis) had installed serialx. When those two
failed to install on core 2026.9.1 (their exact `serialx==1.9.0` pins collided with
core's new `serialx==1.10.0` constraint) this integration was one uninstall away from
losing its import. The manifest now declares `serialx>=1.9.0,<2` as a range so core's
own `package_constraints.txt` picks the version; hassfest only requires exact pins for
core integrations. The test pin stays exact and tracks core's current constraint.
