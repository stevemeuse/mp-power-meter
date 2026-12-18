"""Entry point for the Windows and macOS bundles (PyInstaller): runs ``python -m power_meter``."""

import power_meter.__main__  # noqa: F401  (parses the arguments and runs the window)
