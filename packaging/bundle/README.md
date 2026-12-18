# Windows and macOS builds (trial)

MP Power Meter is a Linux app first (see `docs/MP-STYLE.md`). This folder bundles it with
PyInstaller for Windows and for Apple Silicon Macs, in CI only (the `windows` and `macos`
jobs in `.github/workflows/bundles.yml`, each running the tests first): nothing here is
used by the Linux packages.

- `mp-power-meter.py`: the bundles' entry point (`python -m power_meter`).
- `make_icon.py`: renders `data/mp-power-meter.svg` to the `.exe` icon (`.ico`) or the `.app`
  icon (a `.png` that PyInstaller turns into `.icns`).

A release attaches each one only if its tests and its bundle both passed (they are
optional: a failure, or GitHub having no Mac free, leaves it out instead of stopping the
release). `backfill.yml` then tries again each night for 14 days, and attaches it to the
release when it builds:

- `mp-power-meter-<version>-windows.zip`: unzip it anywhere and run `mp-power-meter.exe`. Settings go in
  the registry (`HKCU\Software\mp-power-meter`), the password (if any) in the Credential Manager.
- `mp-power-meter-<version>-macos-arm64.dmg`: `MP Power Meter.app`, ad-hoc signed (Apple Silicon runs
  nothing unsigned) but not signed with a Developer ID or notarized, so Gatekeeper blocks
  the first start (see README). Settings go in `~/Library/Preferences`.

The bundles are the window only: `mp-power-meterd` and `mp-power-meter-cli` stay
Linux tools. The window talks to the meter on its serial port (`COMn` on Windows,
`/dev/cu.*` on macOS) or to a daemon on another computer.

Known gaps on both: no desktop notifications (they use D-Bus). On macOS, Qt moves menu
items it recognises (About, Quit, and likely Setup) into the app menu.
