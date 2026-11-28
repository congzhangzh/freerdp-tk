"""freerdp-tk is now rdp-kit-client: this package only forwards to it.

`import freerdp_tk.app` (or any other module) loads rdp-kit-client's own file:
its folder is on this package's path, after this folder (which has only the
alias's own modules: alias.py, __main__.py).
"""

import rdp_kit_client
from rdp_kit_client import __version__  # noqa: F401 - the same release, by the dependency

__path__ = [*__path__, *rdp_kit_client.__path__]
