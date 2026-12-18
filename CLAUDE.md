# MP Power Meter

Daemon, CLI and Qt GUI for the TelePost LP-100A RF wattmeter. Part of the MP series:
**follow `docs/MP-STYLE.md`** for look, menus, shortcuts, settings, tests, packaging
and release. This file only adds what is specific to this repo.

## Commands

- Run from source: `./mp-power-meter` or `make run` (GUI); `./mp-power-meter --daemon ...`,
  `./mp-power-meter --cli ...`
- Fake meter for trying it without hardware: `python3 -m tests.fake_meter` (prints a
  pseudo-terminal device to use)
- Tests: `make test`
- Packages: `make deb`, `make rpm` (output in `dist/`). Windows zip and Apple Silicon
  `.dmg`: CI only (PyInstaller, `packaging/bundle/`, unsigned trials). A release needs the
  `.deb` and `.rpm`; the zip and `.dmg` are optional, each attached only if its tests and
  bundle checks pass (`.github/workflows/bundles.yml`; GitHub's Apple Silicon runners are
  sometimes all busy, and an unclaimed job is cancelled). `backfill.yml` builds a missing
  one for the latest release each night, for 14 days; `.github/release-notes.sh` writes
  the notes for both
- README images: `make screenshots` (`tools/screenshots.py`: Dark theme, offscreen, fake or
  dummy hardware; re-run after a visible UI change)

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

- `theme.py`, `style.py`, `serialports.py`, `settings_base.py`, `helpmenu.py`,
  `ruff.toml`, `docs/MP-STYLE.md` and `tests/test_vendored.py` are vendored from
  `../mp-common`: never edit them here. Change mp-common, then `make sync-common`
  (`make check-common` shows whether a sync is due).
- Three binaries from one package; each has its own man page and `--version`.
- The serial meter is read in a QThread (blocking pyserial); that's the style guide's rule
  for blocking serial I/O, not a gap.
- The daemon logs with `logging` (journald under systemd); `cli.py` prints its output.
- The version check in CI also covers `data/mp-power-meterd.8`: bump it too.
- App-specific keys: Ctrl+1…3 Live / Peak / Average, Ctrl+R record, Ctrl+L clear chart.

## Known gaps (older than the style guide)

When working in these areas, move them to the style guide's pattern; don't copy them.

1. **Test set-up** is in `tests/qt_helper.py` rather than `tests/__init__.py`; fine, but
   every GUI test must import it first.
