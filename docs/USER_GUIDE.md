# MP Power Meter: User Guide

MP Power Meter shows what a **TelePost LP-100A** wattmeter is reading: forward and
reflected power, SWR, return loss, |Z|, phase, R and X, with a strip chart and CSV
recording. It can talk to the meter directly on its serial port, or through
`mp-power-meterd`, a small daemon that owns the port and shares the readings over the
network.

## Getting connected

Open **Main ▸ Setup…** (Ctrl+,) and pick one of the two ways in **Connect to the meter**:

- **Through mp-power-meterd (network)**: the host name or address of the computer the
  daemon runs on, and its port (4534 unless you changed it). Use this when the meter is
  on another computer, or when more than one program wants the readings.
- **Directly on a serial port**: the meter's port and baud rate. **Refresh** lists the
  ports again. Current firmware runs at 115200 baud; older firmware used 38400 or 19200.
  You need to be in the `dialout` group to open the port.

If you pick the serial port while the daemon already owns it, MP Power Meter says so and
offers to connect through the daemon instead.

The status bar shows the connection on the right. **Main ▸ Reconnect** (Ctrl+Shift+R)
tries again straight away; it also retries on its own every few seconds.

### Two meters at once

Run a second copy with its own settings by giving it a profile name:

    mp-power-meter --profile hf2

The profile keeps its own connection, layout, window place, chart history and the rest,
and the window title ends with **[hf2]** so you can tell the windows apart. A new
profile starts from the defaults: open Setup in that window and pick the second meter's
port or daemon (a second mp-power-meterd needs a port of its own, such as 4535). Use the
same `--profile` every time, for example in a copy of the desktop launcher.

## Reading the window

- The **big read-out** is forward power. View ▸ **Live forward power** (Ctrl+1) shows it
  as it is now, **Peak hold** (Ctrl+2) the highest reading in the peak window, and
  **Average** (Ctrl+3) the average while transmitting. The buttons beside it do the same.
- **Bars** show forward and reflected power and SWR. **Power full scale** in Setup sets
  the power bar's range; **Automatic** picks a round figure above the highest recent
  reading.
- **Pk/Avg/Tune** is the meter's own Peak/Average/Tune Up button: **w** is Average,
  **W** is Peak and **T** is Tune Up, as the meter shows it.
- The **chart** at the bottom (Full layout) plots forward and reflected power. Its length
  is set in Setup (30 seconds to 10 minutes). **View ▸ Clear chart, peak and average**
  (Ctrl+L) starts it again.

The LP-100A holds its power reading for about a second and a half after you stop
transmitting, and freezes it while its screen shows Z / R / PH / X. MP Power Meter
works out when you are really transmitting from SWR and phase instead, so peak and
average only count real transmissions.

## Layouts

**View** has three layouts, also on the right-click menu. Each remembers its own size.

| Layout | Keys | What it shows |
|---|---|---|
| Full | Ctrl+Shift+1 | Everything: read-out, bars, readings, chart and status bar |
| Meter only | Ctrl+Shift+2 | The read-out and bars |
| Small | Ctrl+Shift+3 | A compact strip of forward, reflected and SWR |

In **Small**, a dot on the right shows the connection: green when readings are
arriving, amber when connected but the meter isn't answering, red when not connected.
Under it is the meter's Peak/Average/Tune Up letter. A red dot to the left of the
connection dot means the meter's SWR alarm is off.

**Always on top** (View, or the right-click menu) keeps the window above the others,
which is handy for the Small layout beside a logging program.

## The SWR alarm

**Alarm off** (in Full and Meter only) turns the meter's SWR alarm off, for tuning an
antenna or a matching unit without the beeping. The button turns soft red while the
alarm is off. Click it again to turn the alarm back on at the set point it had before.

The meter has no command to set the alarm directly, so MP Power Meter presses the
meter's alarm button for you until the alarm reads what you asked for. That takes a
moment.

## Recording to CSV

**Main ▸ Record to CSV…** (Ctrl+R), or the record button, asks for a file and adds one
line per reading to it. A file that already exists is added to, not overwritten.
**Record only while transmitting** leaves out the lines while you're not.

The columns are: `time`, `forward_w`, `reflected_w`, `swr`, `dbm`, `z_ohms`,
`phase_deg`, `peak_w`, `average_w`, `holding` (the meter is still showing a held
reading), the meter's raw fields 3, 5 and 6, `peak_avg_tune`, `power_range` and
`swr_alarm`.

If you quit while recording, it carries on into the same file the next time you start.

## Setup

**Main ▸ Setup…** (Ctrl+,), also on the right-click menu.

| Setting | What it does |
|---|---|
| Connect to the meter | Network (host and port) or serial port (device and baud rate) |
| Peak hold window | How long Peak holds the highest reading (0.2–60 s) |
| Average window | How far back Average looks (0.5–600 s) |
| Power full scale | The power bar's top, or Automatic |
| Chart length | 30 seconds to 10 minutes |
| Theme | System, Light or Dark (also View ▸ Theme) |
| Check GitHub for a newer version once a day | The update check (see [Updates](#updates)) |

**Theme** sets the colours of the menus, dialogs and title bar. **System** follows the
desktop's light or dark setting. The meter face itself stays dark.

MP Power Meter remembers the window's place and size, the layout, the settings, the last
minute or so of chart data, and whether it was recording.

## Updates

Once a day, a few seconds after it starts, MP Power Meter asks GitHub whether there's a
newer release. If there is, a window shows what's new, with three buttons:

- **Download** opens the right file in your web browser: the `.deb` or `.rpm` if you
  installed a package, the Windows zip, or the Mac `.dmg`. Install it as you did the first
  time; MP Power Meter installs nothing itself. Run from the source tree, it opens the
  release page instead.
- **Skip this version**: no more reminders until the next release.
- **Later**: ask again tomorrow.

**Help ▸ Check for updates…** asks straight away, and also says when you're up to date or
GitHub couldn't be reached. To stop the daily check, clear **Check GitHub for a newer
version once a day** in Setup. Nothing about you or your station is sent: only a request
for the latest release.

## Keyboard shortcuts

| Keys | Does |
|---|---|
| Ctrl+, | Setup |
| Ctrl+Shift+R | Reconnect |
| Ctrl+R | Record to CSV on or off |
| Ctrl+1 / Ctrl+2 / Ctrl+3 | Live / Peak / Average read-out |
| Ctrl+Shift+1 / 2 / 3 | Full / Meter only / Small layout |
| Ctrl+L | Clear chart, peak and average |
| F1 | This guide |
| Ctrl+Q | Quit |

## The daemon and the command line

`mp-power-meterd` owns the meter's serial port and shares its readings on TCP port 4534,
so the window, the command-line tool and other programs can all use the meter at once.
The package installs it as a systemd service, switched off:

```sh
sudoedit /etc/default/mp-power-meterd    # set MP_POWER_METER_DEVICE
sudo systemctl enable --now mp-power-meterd
```

There's no password on the port, so keep it on a trusted network (or start the daemon
with `--listen 127.0.0.1`).

`mp-power-meter-cli` shows the same readings in a terminal: `mp-power-meter-cli -H
shack-pc watch` to watch them, `mp-power-meter-cli -H shack-pc log power.csv --tx-only`
to record. `man mp-power-meter-cli` and `man mp-power-meterd` have the details.

## Problems

- **"Permission denied" on the serial port**: add yourself to the `dialout` group
  (`sudo usermod -aG dialout $USER`), then log out and in again.
- **Connected but no readings** (amber dot): check the baud rate, and that the meter is
  switched on.
- **The port is busy**: another program, often the daemon, has it. Connect through the
  daemon instead.

Report problems at <https://github.com/stevemeuse/mp-power-meter/issues>.
