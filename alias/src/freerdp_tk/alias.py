"""The freerdp-tk command: rdp-kit-client under its old name.

It starts rdp-kit-client, which says the new name once per user (in its log,
and on stderr). `freerdp-tk --version` always says it.
"""

import json
import os
import sys


def notice() -> str:
    """The notice in the user's language: $RDP_KIT_CLIENT_LANG (or the old
    $FREERDP_TK_LANG), else the window's saved choice, else the system's."""
    from rdp_kit_client import i18n, names
    try:
        saved = json.loads((names.config_dir() / "settings.json").read_text(encoding="utf-8"))
        setting = saved.get("language", i18n.AUTO)
    except (OSError, ValueError, AttributeError):
        setting = i18n.AUTO
    code, _ = i18n.choose(setting, False)
    return i18n.tr_in(code, i18n.NOTICE)


def main() -> None:
    from rdp_kit_client import __version__, names
    if sys.argv[1:] in (["--version"], ["-V"]):
        print(f"freerdp-tk {__version__} (rdp-kit-client {__version__})")
        print(notice())
        return
    os.environ[names.STARTED_AS] = names.OLD_APP  # kept by start.py's second start too
    from rdp_kit_client.start import main as start
    start()
