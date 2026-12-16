"""``python3 -m power_meter`` runs the GUI; ``--cli`` / ``--daemon`` pick the other tools."""

import argparse
import sys

from . import __version__

args = sys.argv[1:]
if args[:1] == ["--daemon"]:
    from .daemon import main
    raise SystemExit(main(args[1:]))
if args[:1] == ["--cli"]:
    from .cli import main
    raise SystemExit(main(args[1:]))

ap = argparse.ArgumentParser(
    prog="mp-power-meter",
    description="Qt window for the TelePost LP-100A wattmeter: forward and reflected power, SWR "
                "and logging, from the meter's serial port or from mp-power-meterd. "
                "The connection is chosen in Main > Setup.",
    epilog="See also mp-power-meterd(8) and mp-power-meter-cli. From the source tree, "
           "'python3 -m power_meter --daemon ...' and '--cli ...' run those.")
ap.add_argument("--version", action="version", version=f"mp-power-meter {__version__}")
ap.parse_known_args(args)            # anything else (Qt's own -style, -platform ...) goes to Qt

from .app import main  # noqa: E402

raise SystemExit(main())
