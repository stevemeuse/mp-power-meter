# Vendored from mp-common 0.1.0 (sha256 2f938c79920782e2): edit it there, then run `make sync-common`.
"""Enumerate serial devices on the local machine.

Uses pyserial when available (it filters out the phantom /dev/ttyS* ports
that most PCs expose) and also lists the stable /dev/serial/by-id/* aliases,
which survive reboots and re-plugging far better than /dev/ttyUSBn.
"""

from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SerialPort:
    device: str
    description: str

    @property
    def label(self) -> str:
        return f"{self.device}  —  {self.description}" if self.description else self.device


def list_serial_ports() -> list[SerialPort]:
    ports: dict[str, SerialPort] = {}

    by_id = {}
    for link in sorted(glob.glob("/dev/serial/by-id/*")):
        by_id.setdefault(os.path.realpath(link), []).append(link)

    try:
        from serial.tools import list_ports
        found = []
        for p in list_ports.comports():
            desc = p.description if p.description not in ("n/a", p.name) else ""
            # pyserial often reports "Product - Product"
            parts = desc.split(" - ")
            if len(parts) == 2 and parts[0] == parts[1]:
                desc = parts[0]
            found.append((p.device, desc))
    except ImportError:
        found = []
        for pattern in ("/dev/ttyUSB*", "/dev/ttyACM*", "/dev/ttyAMA*", "/dev/rfcomm*", "/dev/ttyS*"):
            for dev in sorted(glob.glob(pattern)):
                if dev.startswith("/dev/ttyS") and not _real_8250(dev):
                    continue
                found.append((dev, ""))

    for dev, desc in sorted(found, key=lambda t: _sort_key(t[0])):
        if os.path.basename(dev).startswith("ttyS") and not _real_8250(dev):
            continue  # phantom legacy UART with no hardware behind it
        # Prefer the stable by-id alias(es) first, then the kernel name.
        for alias in by_id.get(os.path.realpath(dev), []):
            ports[alias] = SerialPort(alias, f"→ {os.path.basename(dev)}")
        ports[dev] = SerialPort(dev, desc)
    return list(ports.values())


def _sort_key(dev: str):
    m = re.match(r"(.*?)(\d+)$", dev)
    return (m.group(1), int(m.group(2))) if m else (dev, -1)


def _real_8250(dev: str) -> bool:
    """Linux creates ttyS0..ttySn whether or not a UART exists; sysfs 'type' is
    0 (PORT_UNKNOWN) for the phantom ones."""
    name = os.path.basename(dev)
    try:
        with open(f"/sys/class/tty/{name}/type") as f:
            return int(f.read().strip()) != 0
    except (OSError, ValueError):
        return True


def user_can_access(dev: str) -> bool:
    return os.access(dev, os.R_OK | os.W_OK)
