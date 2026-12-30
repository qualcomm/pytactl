# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- A debug board that is unplugged, or whose USB hub re-enumerates, no longer
  fails every later command until pytactl is restarted. When a write fails
  because the device went away, the port is looked up again by serial number,
  reopened and the write retried once. FTDI ports come back driving the pins
  as last set, without setting them to their initial values again. If the
  board is still gone, the command fails with the reason.
- PSoC and PIC32CX boards no longer call `sys.exit()` from the board worker
  when a command fails, which killed the request without an answer.
- A Bughopper V2 board is opened by its serial number, not just its USB
  vendor and product ids, so with several plugged in each one drives its own
  board.
- A board that was not connected when the service started is looked for
  again on each request, instead of answering 404 until the service is
  restarted. A missing board is logged at startup.

## [3.5] - 2026-12-15

### Added

- Bundled configs and device catalog entries for SDX85 QMP (`TAC_FTDI_91`),
  SDX95 QMP5 (`TAC_FTDI_68`), Mavros MTP7950 (`TAC_FTDI_90`), DRACO LEMANS
  IOT (`TAC_PSOC_93`), Honu CDP (`TAC_FTDI_94`), CACAO XRV5100/XRV5105
  (`TAC_FTDI_99`) and SDX85 LBR (`TAC_FTDI_75`), synced from upstream QTAC
  7.0.0 ([#61](https://github.com/qualcomm/pytactl/pull/61),
  [#70](https://github.com/qualcomm/pytactl/pull/70)).

### Changed

- Boards with a KARUSSELL V2 debug board (USB descriptor `KARUSSELLV2`) use
  upstream's NordAU/SecaAU RIDE config (`TAC_PIC32CXAuto_86`) instead of the
  NordAu RIDE one (`TAC_PIC32CXAuto_54`). Power on and off are unchanged; the
  boot sequences also hold `pms_wdog_dis`, and `bootToEDL` drives `sedl`
  as well as `pedl`.

### Fixed

- `TAC_PSOC_93` (DRACO LEMANS IOT) loads. pytactl declares the
  `Optional_GPIO_Hold_Time` variable its script uses, with a default of 0,
  and indents the script ([#69](https://github.com/qualcomm/pytactl/pull/69)).
- `TAC_FTDI_90` (Mavros MTP7950) no longer drives the undefined `usb1` and
  `sedl` pins, which made its power operations fail. `bootToSecondaryEDL` is
  dropped ([#69](https://github.com/qualcomm/pytactl/pull/69)).
- `TAC_FTDI_75` (SDX85 LBR) loads. Its `bootToUEFI` delays by `$8000`, which
  is not a variable; QTAC skips that line and so does pytactl now.

## [3.4] - 2026-12-03

### Added

- A `listcommands` subcommand lists the commands a debug board supports: the
  quick methods from its config script and its pin commands
  ([#46](https://github.com/qualcomm/pytactl/pull/46)).
- A bundled config for the Bonsai XRV7205 - Twilight V2 board
  (`TAC_FTDI_96`), synced from upstream.
- A device catalog entry for the NordAu RIDE with a KARUSSELL V2 debug board
  (USB descriptor `KARUSSELLV2`), which reuses the NordAu RIDE pinout
  (`TAC_PIC32CXAuto_54`). pytactl previously failed to start for these
  boards because it found no config for them
  ([#50](https://github.com/qualcomm/pytactl/pull/50),
  [#53](https://github.com/qualcomm/pytactl/pull/53)).
- Dependabot checks the GitHub Actions and Python dependencies weekly and
  proposes updates once a release is at least seven days old.

### Changed

- The service is built on flask-restx instead of Flask-RESTful, which is
  unmaintained. The `Flask-RESTful` dependency is replaced by `flask-restx`.
  The REST endpoints are unchanged; flask-restx's Swagger UI and
  `/swagger.json` spec are not served.
- When no board matches `--serial`, the error now says the board may be
  connected but not accessible and points to the USB permissions section of
  the README. pyusb skips devices it cannot open, so a permissions problem
  used to be reported only as "board not found"
  ([#47](https://github.com/qualcomm/pytactl/pull/47)).

### Fixed

- The service answers a failed quick method or command with the error in the
  500 response's `message`, instead of a bare "Internal Server Error"
  ([#58](https://github.com/qualcomm/pytactl/pull/58)).
- In the shell, `<command> 0` sets an FTDI pin LOW. The shell passed the value
  on as a string and FTDI pins treated any non-empty string, including `0`, as
  HIGH. A value that is not an integer is now reported instead of driving the
  pin ([#60](https://github.com/qualcomm/pytactl/pull/60)).
- `TAC_FTDI_72` (AmboseliAQ JTAG MUX DC) loads. Upstream added the `edl`,
  `fastboot` and `uefi` variables its script uses.
- `TAC_FTDI_73` (Maili MTP8950) no longer drives the undefined `usb1` and
  `sedl` pins, which made its power and EDL operations fail. `powerOn` drives
  `usb0` high before pressing the power key, and `bootToSecondaryEDL` drives
  `pedl` ([#67](https://github.com/qualcomm/pytactl/pull/67)).
- `pytactl/cli.py` and `pytactl/service.py` no longer carry a shebang line;
  they are modules, run through the installed entry points.

## [3.3] - 2026-11-11

### Changed

- The service serves requests concurrently. The werkzeug server runs with
  `threaded=True` and each board has a single-worker executor, so operations
  on different boards run in parallel while requests for the same board run
  one at a time in FIFO order. This keeps a long quick method (such as
  `bootToEDL`) on one board from blocking every other board, and keeps
  read-modify-write of FTDI port state and multi-step config scripts from
  interleaving on one board. `GET` status queries stay responsive while a
  script is running ([#44](https://github.com/qualcomm/pytactl/pull/44)).

### Fixed

- The service only dispatches registered quick methods and commands. The
  method name from the URL is no longer passed straight to `getattr()` on the
  board, so a client can no longer invoke arbitrary `Board` attributes (such
  as `create_pins` or `__init__`); unknown names return 404.
- `PUT` on an unknown board or pin returns 404 instead of failing with a 500.
- Script variables are substituted as whole tokens. When a config declares two
  variables where one name is a prefix of the other (for example `edl` and
  `edl_long`), substituting `$edl` no longer rewrites the start of `$edl_long`,
  which previously left a broken script that failed with a `NameError`.
- `TAC_FTDI_65` (Hawi MTP) no longer drives an undefined `usb1` pin in its
  power script, which made every power and EDL operation fail with an error
  ([#42](https://github.com/qualcomm/pytactl/pull/42)).
- `TAC_PSOC_7` holds `pedl` longer in `bootToEDL` so the target reliably
  enters EDL mode ([#43](https://github.com/qualcomm/pytactl/pull/43)).

### Security

- The `pypa/gh-action-pypi-publish` workflow action is bumped to v1.14.3 to
  fix a vulnerability.

## [3.2] - 2026-10-19

### Added

- Bughopper V1 and V2 boards have a `wakeUp` quick method that pulses
  VOL_DOWN for 300 ms to wake the target from suspend. The JCTL header carries
  no power key, and VOL_DOWN is a wakeup source on the Arduino UNO Q.
- A `listconfigs` subcommand lists the TAC configs pytactl finds: the config
  directory in use, each `devicelist.json` entry with its config file, and
  config files no entry refers to. It exits non-zero when a referenced config
  is missing or cannot be loaded
  ([#31](https://github.com/qualcomm/pytactl/issues/31)).

### Deprecated

- `pytactl installconfigs` is deprecated and will be removed in a future
  release ([#32](https://github.com/qualcomm/pytactl/issues/32)). It installs
  raw upstream configs, without the fixes the bundled set carries, and the
  installed set then replaces the bundled one for every command not given
  `--tac-config-path`, across pytactl upgrades. The command now warns when
  run, and the board commands warn whenever they fall back to an installed
  set. Use `convertconfigs` with `--tac-config-path` for a config set of your
  own, and delete the installed directory to go back to the bundled configs.

### Changed

- The `60-pytactl.rules` udev rule for PSoC Alpaca boards (`05c6:9302`) uses
  mode `0660` instead of `0666`, like the other rules: access is granted to
  the `plugdev` group and, through `uaccess`, to the local session user,
  rather than to every user on the system.

### Fixed

- `60-pytactl.rules` grants access to FTDI-based debug boards (`0403:6011`):
  Alpaca-Lite, RIDE MX 4.0 Lite, RIDE MICRO 4.0, Hamoa Lite and TDP535 JTAG
  mux. Without it they could only be driven as root.
- The test suite no longer needs git. The two tests that read a real git
  checkout skip when git is not installed, and the provenance tests that only
  need a checkout's description stub it instead, so they run everywhere
  ([#33](https://github.com/qualcomm/pytactl/issues/33)).

## [3.1] - 2026-10-05

### Added

- An "Upstream config sync" GitHub workflow runs weekly, converts the
  upstream qcom-test-automation-controller configs with
  `scripts/sync_upstream_configs.py` and proposes a pull request when the
  bundled set has drifted. Upstream changes deliberately not taken are listed
  in `scripts/known-config-differences.json` and do not trigger a pull request
  until upstream changes that file again.

### Changed

- Bundled configs are synced with upstream per file, so they may name
  different upstream commits in their `source` annotation.

### Fixed

- `TAC_PSOC_35` uses a 2 second `powerDelay` instead of 18 seconds, which made
  the RB1 board reboot after it had already started booting.

## [3.0] - 2026-10-02

This release moves pytactl from the combined upstream `.tcnf` config files to
the shared pinout format, and bundles the full board config set with the
package. A config directory installed by 2.0 is no longer picked up as is.

### Breaking

- Board configs are loaded from `*.pinout.json` files instead of the combined
  `.tcnf` files. A config directory installed by 2.0 holds only `.tcnf` files,
  which are no longer found: re-run `pytactl installconfigs`, convert it in
  place with `pytactl convertconfigs <dir>`, or delete it to fall back to the
  bundled set.
- Config scripts must indent statements with a single tab. Configs that break
  this are rejected with a `ConfigScriptError` rather than loaded, so a raw
  upstream `.tcnf` passed to `--config-file-path` may fail where the converted
  config loads.

### Added

- `pytactl convertconfigs <dir>` converts a directory of TAC config files into
  the shared pinout format, in place or into `--output <dir>`, with `--dry-run`
  and `--write-overlay`.
- `pytactl.tacconfig`, the module behind that conversion: it splits a combined
  config into the hardware pinout and the UI overlay, merges them back, and
  loads a config file in any of the three shapes.
- The full board config set is now added into `pytactl/tac_configs/` and ships
  with the package, so FTDI, PSOC and PIC32CX boards can be driven straight
  after install with no `installconfigs` step and no network access.
  `pytactl/tac_configs/README.md` records the upstream commit it was taken from
  and how to refresh it. `installconfigs` still pulls the current upstream set
  when you want something newer than the snapshot, and what it installs keeps
  taking precedence over the bundled set.
- Converted configs are annotated with where they came from: a `source` object
  naming the repository, the commit (resolved from the ref at import time, so
  it does not move), the directory and the upstream file. `convertconfigs`
  reads this from the git checkout it is pointed at and `installconfigs` from
  the config repository, so a refresh re-stamps the set; an already annotated
  config is left alone rather than restamped from wherever it now sits.
- `convertconfigs --default-config <name>` sets the file that `devicelist.json`
  entries with no config of their own point at, for a destination that holds
  the FTDI Alpaca-Lite default under a name other than `default.pinout.json` -
  as the bundled set does.
- A ready-made `60-pytactl.rules` udev rules file ships in the repository, so
  USB access for non-root users is set up by copying it into
  `/etc/udev/rules.d/` instead of writing rules by hand. It also covers
  BugHopper v1, which the rules documented in the README were missing.

### Fixed

- `TAC_FTDI_51`, `TAC_FTDI_52` and `TAC_FTDI_77` now load. Each indents two
  script lines with spaces where the config format calls for a tab, which made
  the whole config unloadable. `installconfigs` and `convertconfigs` re-indent
  scripts with tabs as they import them, logging each file they touch, so the
  bundled set and anything imported through either command is clean.
- The example Alpaca udev rule in the README gains the missing
  `TAG+="uaccess"`, without which it granted no access to the logged-in user.
- Config-dependent tests skip, rather than fail, when no config set is
  available, so the suite passes in isolated builds such as Debian packaging.
  `PYTACTL_TAC_CONFIG_DIR` points the tests at a config set kept elsewhere.
- PIC32CX configs are tested through the PIC32CX parser rather than falling
  through to the FTDI one, which broke the tests when upstream added a new
  PIC32CX platform.

### Changed

- pytactl now loads board configs from `*.pinout.json` - the hardware half of
  the upstream config split - instead of the combined `.tcnf` files. The UI
  half (tabs, buttons, labels, tooltips, grid cells) is no longer parsed at
  all. A single config file passed with `--config-file-path` may still be a
  legacy combined `.tcnf`, or the UI overlay of a split pair; both are
  converted on load.
- `pytactl installconfigs` converts what it downloads, so the installed config
  set is `.pinout.json` files plus a `devicelist.json` whose `configPath`
  entries point at them. It is no longer needed to drive a board, but a config
  directory left by an earlier version holds `.tcnf` files that are no longer
  found: re-run `installconfigs`, convert it in place with
  `pytactl convertconfigs <dir>`, or delete it to fall back to the bundled set.
- The default FTDI Alpaca-Lite config is `TAC_FTDI_13.pinout.json` in the
  bundled set, and is installed by `installconfigs` as `default.pinout.json`
  rather than `default.tcnf`. Either name is accepted wherever that config is
  looked up, so a config directory does not have to carry both.
- The port layout of a board driven from a single config file is derived from
  the config's `platform_type` instead of being guessed from the file name, so
  a config file may now be named anything.
- A script that uses a variable the config never declares (`delay $edl` with no
  `edl` in `variables`) now raises `ConfigScriptError` naming the variables and
  what the config does declare, instead of reaching `exec()` as an opaque
  `SyntaxError`. The value is a board timing only the config can supply, so
  pytactl says so rather than guessing one.
- A config script must indent statements with a single tab. The parser rejects
  anything else with a `ConfigScriptError` naming the offending lines, instead
  of accepting whatever whitespace is there: indentation is part of the config
  file format, and a config that breaks it is one to fix. A raw upstream
  `.tcnf` passed to `--config-file-path` may therefore be rejected where the
  converted config loads - convert the directory first. A config directory
  installed by an earlier version may need `installconfigs` re-running.
- Loading a config warns when its script drives a command no pin defines,
  naming the commands. Several upstream configs carry lines for hardware the
  board does not have; that used to surface only as an `AttributeError` from
  inside the script, typically when someone tried to power a board on.
- The rule that a pin disabled in the UI gives way to an enabled pin sharing
  its command name now lives in the conversion rather than in board loading.
  `enabled` is a UI field and does not survive into the pinout file, so the
  decision is made once, up front; the resulting pin set is unchanged.

## [2.0] - 2026-08-21

The first release published to [PyPI](https://pypi.org/project/pytactl/). This
release turns a pair of in-tree scripts into an installable command line tool,
so it carries a number of breaking changes for anyone upgrading from 1.4.

### Breaking

- The project and its command are renamed from `pytac` to `pytactl`. The old
  name collides with an unrelated package on PyPI (Diamond Light Source's
  Python Toolkit for Accelerator Controls), so the project could never be
  published under it. Existing installs must switch to the `pytactl` command,
  and the installed config set moves from the `pytac` per-user data directory
  (`~/.local/share/pytac` on Linux) to `pytactl` - re-run
  `pytactl installconfigs` or copy the old directory over.
- Run modes are now subcommands rather than mutually exclusive flags:
  `pytactl shell`, `pytactl oneshot` and `pytactl service` replace
  `--shell`, `--oneshot` and `--service`. Each subcommand has its own help
  and argument set.
- The flat modules were restructured into an importable `pytactl` package and
  are driven through a single console entry point, replacing the previous
  per-script invocation from a checkout.
- Dependencies are declared in `pyproject.toml` instead of `requirements.txt`,
  which is removed. The `pyudev` dependency is dropped in favour of `pyserial`,
  and `platformdirs` is added.

### Added

- Packaging metadata and a console entry point, making the tool installable
  with `pip` and `pipx` and runnable from anywhere.
- `pytactl list` enumerates connected debug boards with their type and serial
  number, so the value needed for `--serial` is discoverable from the tool
  itself instead of `udevadm` or `lsusb`.
- `pytactl installconfigs` downloads every `.tcnf` file and `devicelist.json`
  from the TAC config repository into a local directory (the per-user data
  directory by default). The `--config-repository`, `--local-path`, `--ref`
  and `--repository-path` flags override the source repository, install
  location, git ref and in-repo path.
- `pytactl oneshot` runs a single command against a board and exits, for use
  in CI jobs, provisioning and other scripted automation.
- Support for the PIC32CX board used on automotive platforms.
- A pytest suite: smoke tests covering the package version, the default config
  path and the CLI parser, plus a CI job that pulls the upstream configs and
  checks that `powerOn`, `powerOff` and `bootToEDL` load and run for each one.
- A `Makefile` with `lint`, `format`, `test` and `install-dev` targets, so
  contributors and CI run the same checks.
- `SECURITY.md` documenting how to report a vulnerability, and a workflow that
  builds and publishes releases to PyPI via Trusted Publishing.

### Changed

- Board detection uses `pyserial`'s `serial.tools.list_ports` instead of
  `pyudev`, which depends on Linux-only `libudev`. Board enumeration, PIC32CX
  detection and serial port resolution now work on macOS and Windows as well
  as Linux.
- `--serial` may be omitted when exactly one board is connected; the tool
  assumes that board, matching how `adb` and `fastboot` behave.
- The default config directory prefers the config set installed by
  `installconfigs` when it is populated, falling back to the configs bundled
  with the package.
- The FTDI board fallback prefers `default.tcnf`, keeping `TAC_FTDI_13.tcnf`
  for the bundled case.
- `ruff` replaces `black`, `isort` and `pylint` for formatting, import
  ordering and linting, collapsing three CI jobs into one.
- The README documents `pipx` installation, the native `hidapi` system
  dependency for Ubuntu/Debian and Fedora, the udev rules needed for
  Bughopper V2 (notably under WSL2), and the `installconfigs` and `oneshot`
  subcommands.

### Fixed

- GPIO commands on Windows: a `0x00` HID report-ID placeholder is prepended to
  each write, since hidapi consumes byte 0 as the report ID. Without it the
  `CMD_GPIO` byte was stripped and the board never rebooted, which went
  unnoticed on Linux/hidraw.
- Config script parsing now handles `//` comments, and pin and function names
  that are not valid Python identifiers (for example `12vpoweroff`), so config
  files can be used unchanged.
- Pins marked as disabled but still referenced by a script are handled without
  losing the name-collision behaviour that keeps disabled pins out.
- `except:` was replaced with `except Exception:` so `KeyboardInterrupt` and
  `SystemExit` are no longer swallowed.

## [1.4] - 2026-06-10

Earlier releases are recorded in the git history and in the
[GitHub releases](https://github.com/qualcomm/pytactl/releases) page.

[Unreleased]: https://github.com/qualcomm/pytactl/compare/v3.5...HEAD
[3.5]: https://github.com/qualcomm/pytactl/compare/v3.4...v3.5
[3.4]: https://github.com/qualcomm/pytactl/compare/v3.3...v3.4
[3.3]: https://github.com/qualcomm/pytactl/compare/v3.2...v3.3
[3.2]: https://github.com/qualcomm/pytactl/compare/v3.1...v3.2
[3.1]: https://github.com/qualcomm/pytactl/compare/v3.0...v3.1
[3.0]: https://github.com/qualcomm/pytactl/compare/v2.0...v3.0
[2.0]: https://github.com/qualcomm/pytactl/compare/v1.4...v2.0
[1.4]: https://github.com/qualcomm/pytactl/releases/tag/v1.4
