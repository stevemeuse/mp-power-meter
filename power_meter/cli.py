"""mp-power-meter-cli: read the LP-100A from a terminal or a script."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys

from . import DEFAULT_BAUD, DEFAULT_TCP_PORT, __version__
from .sources import MeterError, MeterSource, NetworkMeter, PortBusyError, SerialMeter, parse_host
from .stats import CSV_HEADER, Tracker, csv_row


def make_source(args) -> MeterSource:
    if args.serial:
        return SerialMeter(args.serial, args.baud, poll_interval=args.interval)
    host, port = parse_host(args.host or "localhost")
    return NetworkMeter(host, port)


def open_source(args) -> MeterSource:
    """Open the chosen source. If the serial port is busy (normally because
    mp-power-meterd owns it), say so and offer the daemon on localhost."""
    src = make_source(args)
    try:
        src.open()
        return src
    except PortBusyError as e:
        print(f"{e}.", file=sys.stderr)
        print("If mp-power-meterd is running, connect through it with: --host localhost", file=sys.stderr)
        if sys.stdin.isatty() and sys.stderr.isatty():
            ans = input("Connect to the daemon on localhost instead? [Y/n] ").strip().lower()
            if ans in ("", "y", "yes"):
                src = NetworkMeter("localhost", DEFAULT_TCP_PORT)
                src.open()
                return src
        raise SystemExit(2)


def fmt_line(m) -> str:
    r = m.reading
    hold = " Zscr" if m.z_screen else ""
    dbm = f"{r.dbm:5.1f}" if m.power_known else "  —  "
    fwd = f"{'N/A':>8}  " if m.z_screen else f"{m.forward_w:8.2f} W"
    ref = f"{'N/A':>7}  " if m.z_screen else f"{m.reflected_w:7.2f} W"
    return (f"{r.mode_name:<7}  Fwd {fwd}   Ref {ref}   SWR {m.swr:4.2f}{hold:5}  "
            f"{dbm} dBm   Peak {m.peak_w:8.2f} W   Avg {m.average_w:8.2f} W   "
            f"|Z| {r.z_ohms:5.1f} Ω  {r.phase_deg:5.1f}°")


def cmd_read(src, args) -> int:
    r = src.read(timeout=args.timeout)
    if r is None:
        print("no reply from the meter", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(r.as_dict()))
    elif args.raw:
        print(r.raw.decode("ascii", "replace"))
    else:
        print(f"forward  {r.forward_w:.2f} W\nreflected {r.reflected_w:.2f} W\nSWR      {r.swr:.2f}\n"
              f"power    {r.dbm:.1f} dBm\n|Z|      {r.z_ohms:.1f} ohms\nphase    {r.phase_deg:.1f} deg\n"
              f"pk/avg   {r.mode_label}\n"
              f"range    {r.power_range}\n"
              f"alarm    SWR {r.swr_alarm}")
    return 0


def cmd_watch(src, args) -> int:
    tr = Tracker(args.peak, args.average)
    live = sys.stdout.isatty() and not args.json and not args.raw
    missed = 0
    while True:
        r = src.read(timeout=args.timeout)
        if r is None:
            missed += 1
            if live:
                print("\r\033[K(no data from the meter)", end="", flush=True)
            continue
        m = tr.update(r)
        if args.json:
            d = r.as_dict() | {"swr": m.swr, "reflected_w": round(m.reflected_w, 3),
                               "peak_w": m.peak_w, "average_w": round(m.average_w, 2),
                               "holding": m.holding, "time": m.time}
            print(json.dumps(d), flush=True)
        elif args.raw:
            print(r.raw.decode("ascii", "replace"), flush=True)
        elif live:
            print("\r\033[K" + fmt_line(m), end="", flush=True)
        else:
            print(fmt_line(m), flush=True)


def cmd_log(src, args) -> int:
    tr = Tracker(args.peak, args.average)
    out = sys.stdout if args.file == "-" else open(args.file, "a", newline="")
    new = out is sys.stdout or out.tell() == 0
    w = csv.writer(out)
    if new:
        w.writerow(CSV_HEADER)
    last_row = 0.0
    rows = 0
    try:
        while True:
            r = src.read(timeout=args.timeout)
            if r is None:
                continue
            m = tr.update(r)
            if args.tx_only and m.forward_w <= 0 and not m.transmitting:
                continue
            if m.time - last_row < args.every:
                continue
            last_row = m.time
            w.writerow(csv_row(m))
            out.flush()
            rows += 1
            if out is not sys.stdout and sys.stderr.isatty():
                print(f"\r\033[K{rows} rows  " + fmt_line(m), end="", file=sys.stderr, flush=True)
    finally:
        if out is not sys.stdout:
            out.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="mp-power-meter-cli",
        description="Read a TelePost LP-100A wattmeter, directly or through mp-power-meterd.")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("-s", "--serial", metavar="DEVICE",
                     help="talk to the meter directly on this serial port")
    src.add_argument("-H", "--host", metavar="HOST[:PORT]",
                     help=f"connect to mp-power-meterd (default localhost:{DEFAULT_TCP_PORT})")
    ap.add_argument("-b", "--baud", type=int, default=DEFAULT_BAUD, help="serial baud rate (direct mode)")
    ap.add_argument("-i", "--interval", type=float, default=0.1, help="poll interval in direct mode, s")
    ap.add_argument("-t", "--timeout", type=float, default=2.0, help="seconds to wait for a reading")
    ap.add_argument("--version", action="version", version=f"mp-power-meter-cli {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("read", help="print one reading (default)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--raw", action="store_true", help="print the meter's raw record")

    for name, helptext in (("watch", "show readings continuously"), ("log", "append readings to a CSV file")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--peak", type=float, default=2.0, metavar="S",
                       help="peak-hold window, s (default 2)")
        p.add_argument("--average", type=float, default=5.0, metavar="S",
                       help="average window, s (default 5)")
        if name == "watch":
            p.add_argument("--json", action="store_true", help="one JSON object per line")
            p.add_argument("--raw", action="store_true", help="print raw records")
        else:
            p.add_argument("file", help="CSV file to append to, or - for standard output")
            p.add_argument("--every", type=float, default=0.0, metavar="S",
                           help="write at most one row every S seconds")
            p.add_argument("--tx-only", action="store_true", help="only log while forward power > 0")

    args = ap.parse_args(argv)
    if args.cmd is None:
        args = ap.parse_args((argv if argv is not None else sys.argv[1:]) + ["read"])

    try:
        source = open_source(args)
    except MeterError as e:
        print(e, file=sys.stderr)
        return 1
    try:
        return {"read": cmd_read, "watch": cmd_watch, "log": cmd_log}[args.cmd](source, args)
    except MeterError as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        if sys.stdout.isatty():
            print()
        return 0
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    finally:
        source.close()


if __name__ == "__main__":
    raise SystemExit(main())
