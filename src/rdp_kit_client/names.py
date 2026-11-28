"""The names of this program, and the one it had before (freerdp-tk until 20261128.5).

What a user kept under the old name comes along and stays where it was: nothing
of it is moved or deleted (the PO's rule for the rename, 2026-11-28):
- the folder of connections and settings is copied once, on the first start
  under the new name (adopt_old_config);
- a saved password is read under the old name when the new one has none, and
  then saved under the new name as well (credentials.load);
- an environment variable is read under the old name when the new one is not set.
Standard library only, and no Tk: start.py, credentials.py and i18n.py use it.
"""

import os
import shutil
import sys
from pathlib import Path

APP = "rdp-kit-client"  # the command, the package, the config folder, the keyring's prefix
NAME = "RDP Kit Client"  # what the window and its dialogs are called, in every language
OLD_APP = "freerdp-tk"  # the name until 20261128.5
ENV, OLD_ENV = "RDP_KIT_CLIENT_", "FREERDP_TK_"
STARTED_AS = ENV + "STARTED_AS"  # set by the freerdp-tk command (the alias, 20261129.1 only)
NOTICE_SHOWN = "freerdp-tk-notice-shown"  # in config_dir(): the alias's notice, once per user


def env(name: str, default: str = "") -> str:
    """$RDP_KIT_CLIENT_<name>, else $FREERDP_TK_<name>, else default."""
    for prefix in (ENV, OLD_ENV):
        value = os.environ.get(prefix + name)
        if value is not None:
            return value
    return default


def config_base() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home()))
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def config_dir() -> Path:
    return config_base() / APP


def old_config_dir() -> Path:
    return config_base() / OLD_APP


def adopt_old_config() -> str | None:
    """On the first start under the new name, copy the old name's folder (saved
    connections, settings) to config_dir(), leaving the old one as it was. A copy,
    not a move: an older freerdp-tk still installed keeps its own. The copy is made
    beside the new folder, then renamed to it, so a failed copy leaves no half
    folder that would hide the old one next time. Returns a line for the log, or
    None when there was nothing to do."""
    new, old = config_dir(), old_config_dir()
    if new.exists() or not old.is_dir():
        return None
    partial = new.with_name(f"{new.name}.copying-{os.getpid()}")
    try:
        shutil.copytree(old, partial)
        partial.rename(new)
    except OSError as e:
        shutil.rmtree(partial, ignore_errors=True)  # our own half copy; the old folder is untouched
        return f"could not copy the connections of {OLD_APP} from {old}: {e}; they are still there"
    return f"connections and settings copied from {old} ({OLD_APP}); the old folder is kept as it was"


def take_notice() -> bool:
    """True once per user when the program was started by its old name: the alias's
    notice is then due. Marks it shown; a folder that cannot be written shows it
    again next time, which is better than never."""
    if os.environ.get(STARTED_AS) != OLD_APP:
        return False
    marker = config_dir() / NOTICE_SHOWN
    if marker.exists():
        return False
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("", encoding="utf-8")
    except OSError:
        pass
    return True
