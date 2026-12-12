"""mp-power-meterd: share one LP-100A between any number of TCP clients.

The daemon owns the serial port (opened exclusively) and polls the meter
itself. Every byte the meter sends is relayed unchanged to every connected
client, so clients see the raw LP-100A protocol: a stream of 43-byte
``;...`` records, one per poll.

Bytes from clients are forwarded to the meter one chunk at a time, between
polls. A chunk made only of 'P' poll bytes is dropped: the daemon is already
polling, and passing them on would just make the meter answer twice.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import queue
import signal
import threading
import time

from . import DEFAULT_BAUD, DEFAULT_TCP_PORT, __version__
from .protocol import POLL, RECORD_LEN

log = logging.getLogger("mp-power-meterd")

MAX_WRITE_BACKLOG = 64 * 1024      # drop a client that stops reading
MAX_CLIENT_CHUNK = 256
REOPEN_DELAY = 2.0
REPLY_TIMEOUT = 0.3


class SerialPoller(threading.Thread):
    """Owns the serial port: polls the meter and sends client commands."""

    def __init__(self, device: str, baud: int, interval: float, on_data, on_state=None):
        super().__init__(name="serial", daemon=True)
        self.device = device
        self.baud = baud
        self.interval = interval
        self.on_data = on_data
        self.on_state = on_state or (lambda state: None)
        self.commands: queue.Queue[bytes] = queue.Queue(maxsize=64)
        self.stop_event = threading.Event()
        self.polls = 0
        self.replies = 0

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        import serial

        complained = False
        while not self.stop_event.is_set():
            try:
                ser = serial.Serial(self.device, self.baud, bytesize=8, parity="N", stopbits=1,
                                    timeout=0.05, exclusive=True)
            except (OSError, ValueError) as e:
                if not complained:
                    log.warning("cannot open %s: %s (retrying every %.0f s)", self.device, e, REOPEN_DELAY)
                    self.on_state("closed")
                    complained = True
                self.stop_event.wait(REOPEN_DELAY)
                continue
            complained = False
            log.info("opened %s at %d baud", self.device, self.baud)
            self.on_state("open")
            try:
                self._poll_loop(ser)
            except OSError as e:
                log.warning("serial error on %s: %s", self.device, e)
            finally:
                ser.close()
                self.on_state("closed")
            if not self.stop_event.is_set():
                self.stop_event.wait(REOPEN_DELAY)

    def _poll_loop(self, ser) -> None:
        ser.reset_input_buffer()
        silent_polls = 0
        while not self.stop_event.is_set():
            started = time.monotonic()
            while True:
                try:
                    cmd = self.commands.get_nowait()
                except queue.Empty:
                    break
                log.debug("client command %r", cmd)
                ser.write(cmd)
                self._relay(ser, quiet=0.1, limit=0.5)

            ser.write(POLL)
            self.polls += 1
            got = self._relay(ser, quiet=0.02, limit=REPLY_TIMEOUT, want=RECORD_LEN)
            if got:
                self.replies += 1
                if silent_polls >= 10:
                    log.info("meter is answering again")
                silent_polls = 0
            else:
                silent_polls += 1
                if silent_polls == 10:
                    log.warning("meter on %s is not answering polls (is it switched on?)", self.device)

            rest = self.interval - (time.monotonic() - started)
            if rest > 0:
                self.stop_event.wait(rest)

    def _relay(self, ser, quiet: float, limit: float, want: int = 0) -> int:
        """Read whatever the meter sends and pass it on. Stops after ``want``
        bytes, after ``quiet`` seconds of silence once data has started, or
        after ``limit`` seconds in all. Returns the byte count."""
        deadline = time.monotonic() + limit
        total = 0
        last = None
        while time.monotonic() < deadline:
            n = want - total if want and total < want else 0
            data = ser.read(n or max(ser.in_waiting, 1))
            if data:
                total += len(data)
                last = time.monotonic()
                self.on_data(data)
                if want and total >= want:
                    break
            elif last is not None and time.monotonic() - last >= quiet:
                break
        return total


class Daemon:
    def __init__(self, device: str, baud: int, listen: str, port: int, interval: float):
        self.listen = listen
        self.port = port
        self.clients: set[asyncio.StreamWriter] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.poller = SerialPoller(device, baud, interval, self._from_serial)

    # Called on the serial thread.
    def _from_serial(self, data: bytes) -> None:
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._broadcast, data)

    def _broadcast(self, data: bytes) -> None:
        for w in list(self.clients):
            if w.transport.get_write_buffer_size() > MAX_WRITE_BACKLOG:
                log.info("dropping %s: not reading", _peer(w))
                self.clients.discard(w)
                w.close()
                continue
            w.write(data)

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = _peer(writer)
        self.clients.add(writer)
        log.info("client %s connected (%d now)", peer, len(self.clients))
        try:
            while True:
                data = await reader.read(MAX_CLIENT_CHUNK)
                if not data:
                    break
                if not data.strip(POLL + b"\r\n"):
                    continue  # just polls; we're polling already
                try:
                    self.poller.commands.put_nowait(data)
                except queue.Full:
                    log.warning("command queue full; dropping %r from %s", data, peer)
        except (ConnectionError, OSError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()
            log.info("client %s disconnected (%d now)", peer, len(self.clients))

    async def run(self, ready: threading.Event | None = None) -> None:
        self.loop = asyncio.get_running_loop()
        server = await asyncio.start_server(self._client, self.listen or None, self.port,
                                            reuse_address=True)
        addrs = ", ".join(_fmt(s.getsockname()) for s in server.sockets)
        log.info("mp-power-meterd %s listening on %s", __version__, addrs)
        self.bound_port = server.sockets[0].getsockname()[1]
        self.poller.start()
        stop = asyncio.Event()
        self._stop = stop
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                self.loop.add_signal_handler(sig, stop.set)
            except (ValueError, RuntimeError):
                pass  # not on the main thread (tests)
        if ready:
            ready.set()
        async with server:
            await stop.wait()
            log.info("shutting down")
            self.poller.stop()
            # Close the clients first: leaving this block waits for every
            # connection to end (Python 3.12+), and they should see it end.
            server.close()
            clients = list(self.clients)
            for w in clients:
                w.close()
            if clients:
                await asyncio.wait([asyncio.ensure_future(w.wait_closed()) for w in clients], timeout=2)
        self.poller.join(timeout=2)

    def request_stop(self) -> None:
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._stop.set)


def _peer(w: asyncio.StreamWriter) -> str:
    p = w.get_extra_info("peername")
    return _fmt(p) if p else "?"


def _fmt(addr) -> str:
    host, port = addr[0], addr[1]
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mp-power-meterd",
                                 description="Share an LP-100A wattmeter's serial port over TCP.")
    ap.add_argument("-d", "--device", default=os.environ.get("MP_POWER_METER_DEVICE"),
                    help="meter serial port; /dev/serial/by-id/... is best (env MP_POWER_METER_DEVICE)")
    ap.add_argument("-b", "--baud", type=int, default=DEFAULT_BAUD)
    ap.add_argument("-l", "--listen", default="",
                    help="address to listen on (default: all interfaces)")
    ap.add_argument("-p", "--port", type=int, default=DEFAULT_TCP_PORT,
                    help=f"TCP port (default {DEFAULT_TCP_PORT})")
    ap.add_argument("-i", "--interval", type=float, default=0.1,
                    help="seconds between polls (default 0.1, i.e. 10 per second)")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--version", action="version", version=f"mp-power-meterd {__version__}")
    args = ap.parse_args(argv)
    if not args.device:
        ap.error("no serial device: use --device or set MP_POWER_METER_DEVICE")

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(message)s" if os.environ.get("JOURNAL_STREAM")
                        else "%(asctime)s %(levelname)s %(message)s")
    d = Daemon(args.device, args.baud, args.listen, args.port, max(args.interval, 0.02))
    try:
        asyncio.run(d.run())
    except OSError as e:
        log.error("%s", e)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
