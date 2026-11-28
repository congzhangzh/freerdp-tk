"""rdp-kit-client: a small cross-platform Tkinter launcher for the FreeRDP 3 SDL client."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("rdp-kit-client")
except PackageNotFoundError:  # running from a source checkout
    __version__ = "0.0.0"
