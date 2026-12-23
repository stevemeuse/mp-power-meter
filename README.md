# MP Power Meter

Software for the **TelePost LP-100A** digital vector RF wattmeter on Linux:

- **`mp-power-meterd`**: a daemon that owns the meter's serial port, polls it,
  and shares it with any number of clients over TCP (port 4534).
- **`mp-power-meter`**: a Qt6 window showing forward and reflected power,
  SWR, peak and average power, return loss, |Z|, phase, R and X, and the
  meter's Peak/Average/Tune Up setting, with a strip chart
  and CSV recording.
  View ▸ Full / Meter only / Small switches between the whole window, just the
  read-out and bars, or a compact strip of forward, reflected and SWR values
  (also on the right-click menu; each layout remembers its own size).
  The **Alarm off** button (Full and Meter only) turns the meter's SWR alarm
  off and turns soft red while it's off; click it again to turn the alarm
  back on at the set point it had before.
  View ▸ Theme (or Main ▸ Setup) picks System, Light or Dark for the menus,
  dialogs and title bar; System follows the desktop's light/dark setting.
  Like MP Rotor Control it picks up where you left off: window position and
  size, layout and settings, the last minute or so of chart data, and CSV
  recording if it was on when you quit.
- **`mp-power-meter-cli`**: the same readings in a terminal or script.

*Part of the MP series: [MP Rotor Control](https://github.com/stevemeuse/mp-rotor-control), [MP Power Meter](https://github.com/stevemeuse/mp-power-meter),
[MP Rig Display](https://github.com/stevemeuse/mp-rig-display). Shared code and style: [mp-common](https://github.com/stevemeuse/mp-common).*

![MP Power Meter, Full layout, transmitting about 8 W](images/main-window.png)

**Meter only** keeps the read-out and bars:

![Meter only layout](images/meter-only.png)

**Small** is a compact strip of forward, reflected and SWR, with the connection
dot and, under it, the meter's Peak/Average/Tune Up letter (w, W or T) as the
meter shows it. A red dot to the left of the connection dot means the meter's
SWR alarm is off:

![Small layout](images/small.png)

The window and the CLI can talk to the meter **directly** on its serial port,
or **through the daemon**. If you pick the serial port while the daemon owns
it, they tell you and offer to connect through the daemon instead.

## Supported meters

**Only the TelePost LP-100A.** Other TelePost meters don't work with this
software:

- The **LP-500** and **LP-700** station monitors don't have a serial port.
  They connect over USB as a HID device (`/dev/hidraw*`) and send 64-byte
  binary reports, not the LP-100A's text records.
- The original **LP-100** isn't supported either.

Early LP-100A firmware used a slower baud rate: 38400 before 1.2.0.0, and
19200 before 1.0.3. The default is 115200, the speed of current firmware; use
`-b` for an older one (untested).

The LP-100A's protocol doesn't identify the meter's model or firmware, so
the software can't check what it's talking to. Anything that answers a `P`
with a well-formed record is treated as an LP-100A.

## Install

Download the package for your system from the
[latest release](https://github.com/stevemeuse/mp-power-meter/releases/latest):

* **Debian, Ubuntu, Mint, Raspberry Pi OS:** `sudo apt install ./mp-power-meter_*_all.deb`
* **Fedora and other RPM distributions:** `sudo dnf install ./mp-power-meter-*.noarch.rpm`

## Quick start

```sh
# Run the daemon by hand (Ctrl+C to stop)
mp-power-meterd -d /dev/serial/by-id/usb-...-port0

# Elsewhere on the LAN
mp-power-meter-cli -H shack-pc watch
mp-power-meter-cli -H shack-pc log power.csv --tx-only
mp-power-meter                 # then Main > Setup to pick the daemon's host
mp-power-meter --profile hf2   # a second window with its own settings, for another meter
```

### Running the daemon as a service

The package installs a systemd service but leaves it off:

```sh
sudoedit /etc/default/mp-power-meterd    # set MP_POWER_METER_DEVICE
sudo systemctl enable --now mp-power-meterd
journalctl -u mp-power-meterd -f
```

It runs as an unprivileged dynamic user in the `dialout` group.

## The network protocol

The daemon passes the meter's own protocol through unchanged. Each poll
produces one 43-byte record starting with `;` and **no line terminator**:

```
;0016.21,061.2,002.9,1,N1JFU ,1,1,42.1,1.23
```

| # | Field | Notes |
|---|---|---|
| 0 | Forward power, W | The meter holds its displayed peak for ~1.5 s after the carrier drops |
| 1 | \|Z\|, Ω | Meaningless with no RF |
| 2 | Phase, ° | Meaningless with no RF |
| 3 | SWR alarm set point | `0` = Off, `1` = 1.5, `2` = 2.0, `3` = 2.5, `4` = 3.0, `5` = User |
| 4 | Callsign | Padded to 6 characters |
| 5 | Power range | `0` = High, `1` = Mid, `2` = Low. The meter picks it: `2` at idle and low power, `1` above ~15 W here. The ranges' ceilings in watts are set on the meter and aren't reported |
| 6 | Peak/Average/Tune Up | The meter's Peak/Average/Tune Up button: `0` = **w** (Average), `1` = **W** (Peak), `2` = **T** (Tune Up) |
| 7 | Power, dBm | |
| 8 | SWR | Drops to 1.00 as soon as RF stops, even while field 0 is still holding |

The meter's other button, which switches its screen between power and
Z / R / PH / X, isn't reported in the record. On the Z screen the meter freezes fields 0
and 7 (power and dBm) at whatever they last read on the power screen, while
|Z|, phase and SWR stay live. So the clients don't use field 0 to tell whether
you're transmitting: a carrier is SWR above 1.00, or a phase within 20° of 0
(a 1.00 match). A power figure still showing, unchanged, more than 3 s after
the last carrier is taken as frozen. While it stays frozen, the clients show
no power, and a carrier means "transmitting, meter on its Z screen".

Anything a client sends is passed to the meter between polls, except chunks
made only of `P` (poll) bytes, which are dropped because the daemon already
polls about 10 times a second. Try it with `nc shack-pc 4534`.

There's no authentication, so keep the port on a trusted LAN (or use
`--listen 127.0.0.1`).

## Windows and macOS (trial)

**Windows (trial):** the [Releases](https://github.com/stevemeuse/mp-power-meter/releases) page has
`mp-power-meter-<version>-windows.zip` once the Windows
build has passed. Unzip it anywhere and run
`mp-power-meter.exe`. It isn't signed, so at the SmartScreen warning choose *More info*, then
*Run anyway*.

**macOS, Apple Silicon (trial):** the same page has `mp-power-meter-<version>-macos-arm64.dmg`
once the Mac build has passed, for M-series Macs (not Intel). MP Power Meter isn't signed or
notarized by Apple, so macOS blocks the first start, and since macOS 15 Control-click ▸
Open no longer gets past that:

1. Open the `.dmg` and drag **MP Power Meter** into **Applications**.
2. Open MP Power Meter. macOS says it couldn't verify the app is free of malware: click
   **Done** (not *Move to Trash*).
3. Open **System Settings ▸ Privacy & Security**, scroll down to **Security**, and click
   **Open Anyway** beside the line about MP Power Meter. The button is only there for about an
   hour after the blocked start; if it's missing, try opening MP Power Meter again first.
4. Confirm with your password or Touch ID, then click **Open**.

After that it opens normally, until the next version: each update needs steps 2–4 again.
These are the window only: `mp-power-meterd` and `mp-power-meter-cli` stay Linux tools.
The window talks to the LP-100A on its serial port (`COMn` on Windows, `/dev/cu.*` on a
Mac) or to `mp-power-meterd` on another computer.

## Building

```sh
./mp-power-meter    # run the GUI from the source tree (also: make run)
make test           # unit + end-to-end tests (fake meter on a pseudo-terminal)
make deb            # dist/mp-power-meter_X.Y.Z_all.deb
make rpm            # dist/mp-power-meter-X.Y.Z-1.noarch.rpm
python3 -m tests.fake_meter    # a pretend LP-100A to try things without hardware
```

Requires Python 3.10+, PyQt6 and pyserial.

## To do

- Meter control. Besides `P`, the meter takes three one-byte commands, each a
  step with no reply (the next record shows the result): `A` steps the SWR
  alarm set point, `M` steps the mode / power range, and `F` steps
  Peak/Average/Tune Up. Only `A` is used so far, by **Alarm off**: it presses
  `A`, waits for field 3 to change, and repeats until it reads `0` (or, to turn
  the alarm back on, the set point it had), giving up after 12 presses or 1.5 s
  without a change.
