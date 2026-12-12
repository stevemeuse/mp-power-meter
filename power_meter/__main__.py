"""``python3 -m power_meter`` runs the GUI; ``--cli`` / ``--daemon`` pick the other tools."""

import sys

from . import __version__

args = sys.argv[1:]
if args[:1] == ["--daemon"]:
    from .daemon import main
    raise SystemExit(main(args[1:]))
if args[:1] == ["--cli"]:
    from .cli import main
    raise SystemExit(main(args[1:]))
if "--version" in args:
    print(f"mp-power-meter {__version__}")
    raise SystemExit(0)

from .app import main  # noqa: E402

raise SystemExit(main())
