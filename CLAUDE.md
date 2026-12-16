# MP Power Meter

Daemon, CLI and Qt GUI for the TelePost LP-100A RF wattmeter. Part of the MP series:
**follow `docs/MP-STYLE.md`** for look, menus, shortcuts, settings, tests, packaging
and release. This file only adds what is specific to this repo.

## Commands

- Run from source: `python3 -m power_meter` (GUI), `python3 -m power_meter --daemon`,
  `python3 -m power_meter --cli`
- Fake meter for trying it without hardware: `python3 -m tests.fake_meter` (prints a
  pseudo-terminal device to use)
- Tests: `make test`
- Packages: `make deb`, `make rpm` (output in `dist/`)

## Layout

- `protocol.py`: LP-100A serial protocol parsing (no Qt)
- `sources.py`: `SerialMeter` / `NetworkMeter` (blocking I/O), `port_users()` for "port busy"
- `worker.py`: `MeterWorker` QThread: reads a source, emits readings, handles the SWR alarm
- `daemon.py`: `mp-power-meterd`, shares the meter over TCP port 4534 (protocol in README)
- `cli.py`: `mp-power-meter-cli`
- `session.py`, `stats.py`: recording, peak/average maths
- `app.py`, `widgets.py`, `setup_dialog.py`: the GUI
- `data/mp-power-meterd.{service,default,8}`: systemd unit, `/etc/default` file, man page

## Specific to this app

- Three binaries from one package; each has its own man page and `--version`.
- The serial meter is read in a QThread (blocking pyserial); that's the style guide's rule
  for blocking serial I/O, not a gap.
- The daemon logs with `logging` (journald under systemd); `cli.py` prints its output.
- The version check in CI also covers `data/mp-power-meterd.8`: bump it too.
- App-specific keys: Ctrl+1…3 Live / Peak / Average, Ctrl+R record, Ctrl+L clear chart.

## Known gaps (older than the style guide)

When working in these areas, move them to the style guide's pattern; don't copy them.

1. **About box** is minimal: add the "Meat Proxy" line, author, URL, issues link and
   licence (see the template). `__init__.py` needs `__author__` and `__url__`.
2. **Help menu** has only About: add a User guide (F1) backed by `docs/USER_GUIDE.md`
   (installed by the Makefile).
3. **Window icon** uses only `QIcon.fromTheme()`; add the source-tree SVG fallback.
4. **No run-from-source launcher** `./mp-power-meter` and no `make run` target.
5. **GUI `--help`** isn't handled (`__main__.py` only knows `--version`, `--cli`, `--daemon`).
6. **Test set-up** is in `tests/qt_helper.py` rather than `tests/__init__.py`; fine, but
   every GUI test must import it first.
7. **`style.py` has drifted** from mp-rig-display's copy: this one has
   `PillButton.set_highlight` and the `Hud` alarm dot; rig-display's has
   `PillButton.set_compact`. Merge them in mp-common, not here.
