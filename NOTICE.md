# Notice

Monoprice 6-Zone Amplifier, a custom integration for Home Assistant
(https://github.com/trooperthorn/ha_int_monoprice_6chan).

Copyright 2026 trooperthorn

This project is licensed under the Apache License 2.0 (see LICENSE).

This project uses material from the sources below. Each section gives the
source's licence, its copyright line or credit, where it comes from, the
version used, and the paths in this repository that derive from it.

## Home Assistant Core

Home Assistant Core is licensed under the Apache License 2.0. It has no
NOTICE file and its LICENSE.md carries no copyright line, so the credit goes
to the Home Assistant Core contributors, including @etsinko and @OnFreund,
who are the codeowners of the `monoprice` integration in every release used
here. The source is the integration at `homeassistant/components/monoprice`
in https://github.com/home-assistant/core.

The integration was first copied in April 2022 from the 2022.4 release
series; its files are identical from 2022.4.0 through 2022.4.7, so the exact
patch release cannot be told apart. Later changes follow release 2023.3.0 in
`media_player.py`, release 2023.8.0 in the snapshot and restore action
strings in `strings.json`, and release 2026.5.0 in `__init__.py` and
`services.py`.

These files under `custom_components/monoprice_custom/` derive from it and
have been modified in this repository: `__init__.py`, `config_flow.py`,
`const.py`, `media_player.py`, `services.py`, `services.yaml`,
`strings.json`, `manifest.json` and `translations/en.json`. The Python and
YAML files among them carry a header that names the file they derive from.
JSON files cannot hold comments, so this notice and the shipped copy in
`custom_components/monoprice_custom/NOTICE.md` are the record that
`strings.json`, `manifest.json` and `translations/en.json` were modified.

The other 28 files in `custom_components/monoprice_custom/translations/`
(bg, ca, cs, de, el, es, es-419, et, fr, he, hu, id, it, ja, ko, lb, nl, no,
pl, pt, pt-BR, ru, sk, sl, sv, tr, uk and zh-Hant) are unchanged copies of
the 2022.4 translation files.

## pymonoprice

pymonoprice is licensed under the MIT License and carries the line
"Copyright (c) 2017 Egor Tsinko". The source is
https://github.com/OnFreund/pymonoprice. It is a runtime requirement declared
in `manifest.json` as version 0.6.1 or later, and it is not included in this
repository. `custom_components/monoprice_custom/api.py` subclasses its
`Monoprice` class, and the command formatters `_format_set_pa` and
`_format_set_dnd` in that file follow the pattern of pymonoprice's
`_format_set_power`. The full MIT notice is kept in
`custom_components/monoprice_custom/LICENSE.pymonoprice`.

The other runtime requirement, serialx (https://github.com/puddly/serialx,
Apache License 2.0), is imported by name only; none of its code is in this
repository.

## Origin of this repository

This repository began as a GitHub fork of Monoprice-6-Zone-Audio-Controller
by Brad Sanders
(https://github.com/thebradleysanders/Monoprice-6-Zone-Audio-Controller),
which was the immediate parent of this project and itself began as a copy of
the Home Assistant Core integration in April 2022. That project publishes no
licence, so this project claims no licence to its material, and none of its
code or text remains here: what was left of it was removed or rewritten in
new words (see docs/decisions.md, 2026-12-07). The Home Assistant Core
material that arrived through it is used under the Apache License 2.0,
directly from Home Assistant Core. The features it introduced (the master
zones, the sound modes, and the balance, bass and treble controls) were
reimplemented in this repository. The names that existing automations depend
on are kept: the action names, the `level` field name, and the sound-mode
labels with their bass settings.

## Quoted material

`TODO.md` quotes short excerpts from three projects for reference,
`docs/decisions.md` repeats a phrase from one of them, and the ser2net
example in `README.md` follows the third. These excerpts remain under their
own licences.

- mpr-6zhmaut-api (https://github.com/jnewland/mpr-6zhmaut-api) is licensed
  under the MIT License and carries the line
  "Copyright (c) 2015 Jesse Newland". `TODO.md` quotes sentences from its
  README and lines from its `app.js`. The full MIT notice is kept in
  `docs/third_party/LICENSE.mpr-6zhmaut-api`.
- pyxantech (https://github.com/rsnodgrass/pyxantech) is licensed under the
  MIT License and carries the lines "Copyright (c) 2017 Egor Tsinko" and
  "Copyright (c) 2020 Ryan Snodgrass". `TODO.md` quotes sentences from its
  README and from `protocol.py`, lines from
  `pyxantech/protocols/dax66.yaml`, and a status format from
  `docs/dax88-rs232.txt`, and `docs/decisions.md` repeats a phrase from its
  README. The full MIT notice is kept in
  `docs/third_party/LICENSE.pyxantech`.
- The openHAB `monopriceaudio` binding
  (https://github.com/openhab/openhab-addons) is licensed under the Eclipse
  Public License 2.0 and is produced and maintained by the openHAB project.
  `TODO.md` quotes sentences from its README and source, and two ser2net
  examples from its README; the ser2net example in `README.md` follows the
  same configuration.

## Trademarks

Monoprice, Dayton Audio, Xantech and the other product and company names in
this repository are trademarks of their owners. They are used only to
identify the hardware this integration works with, and they are not covered
by the Apache License 2.0.

## Licence files in this repository

- `LICENSE`: the Apache License 2.0, which covers this project.
- `custom_components/monoprice_custom/LICENSE` and
  `custom_components/monoprice_custom/NOTICE.md`: copies that ship with the
  integration, because the release archive and HACS install only that
  folder.
- `custom_components/monoprice_custom/LICENSE.pymonoprice`: the pymonoprice
  MIT notice.
- `docs/third_party/LICENSE.mpr-6zhmaut-api` and
  `docs/third_party/LICENSE.pyxantech`: the MIT notices for the quoted
  excerpts.

## Modifications

Changes made in this repository are recorded in its git history and
summarised in Changelog.md. Design decisions are recorded in
docs/decisions.md.
