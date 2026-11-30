"""Shared folders: the folders a connection offers the remote computer (FreeRDP's /drive).

A connection keeps them in one text field, one folder per line: "+<path>" when it is shared
(ticked), "-<path>" when it is kept in the list but not shared. Nothing is shared by default.
The old single "drive" field (one folder, always shared) still works: it counts as one more
ticked folder.

Each shared folder goes to the client as /drive:<name>,<path>. FreeRDP splits that value on
commas (WinPR's CommandLineParseCommaSeparatedValuesEx): a path with a comma or an apostrophe is
sent in double quotes, which the parser takes off again; a path with a double quote can't be
sent at all and is refused here. The name is what the remote computer shows (our shadow server
mounts it at ~/RemoteDrives/<name>): the folder's own name, made safe and unique.
"""

import os
import re
from pathlib import Path, PureWindowsPath, PurePosixPath

# characters that would change how FreeRDP reads /drive:<name>,<path> in a name, or that a
# file name on the server can't carry
NAME_UNSAFE = re.compile(r"[,\"'\\/:*?<>|\x00-\x1f]")
MAX_NAME = 32


def parse(text: str) -> list[tuple[bool, str]]:
    """(shared, path) per folder, in order, each path once (the first one counts)."""
    out: list[tuple[bool, str]] = []
    seen = set()
    for line in (text or "").splitlines():
        if len(line) < 2 or line[0] not in "+-":
            continue
        path = line[1:].strip()
        if path and path not in seen:
            seen.add(path)
            out.append((line[0] == "+", path))
    return out


def format(entries: list[tuple[bool, str]]) -> str:  # noqa: A001 (the module's own verb)
    """The field's text for these folders."""
    return "\n".join(("+" if on else "-") + path for on, path in entries)


def with_legacy(entries: list[tuple[bool, str]], drive: str) -> list[tuple[bool, str]]:
    """The folders with the old "drive" field's one folder (shared) when it isn't listed."""
    drive = (drive or "").strip()
    if not drive or any(path == drive for _, path in entries):
        return entries
    return [*entries, (True, drive)]


def sendable(path: str) -> bool:
    """Whether FreeRDP can be given this path: no double quote, no line break."""
    return bool(path) and not any(c in path for c in "\"\r\n")


def is_whole(path: str, home: str | None = None) -> bool:
    """Whether the folder is a whole disk (/, C:\\, a network share's root) or the home folder:
    it shares everything in it, and the list warns."""
    p = Path(path)
    home = os.path.expanduser("~") if home is None else home
    try:
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(home)):
            return True
    except (OSError, ValueError):
        pass
    return p.parent == p or PureWindowsPath(path).name == "" and bool(PureWindowsPath(path).drive)


def folder_name(path: str, taken: set[str]) -> str:
    """The name the remote computer shows for this folder: its own name ("C" for the root of
    C:), unsafe characters as "_", at most 32 characters, "-2", "-3"... when already taken
    (compared without case, as Windows and our server's names are)."""
    # PureWindowsPath reads "/home/me/x" too; a root has no name, only a drive ("C:", or
    # "\\server\share" for a network share)
    windows = PureWindowsPath(path)
    if windows.name:
        base = windows.name
    elif windows.drive:
        base = windows.drive.rstrip(":").strip("\\/")
    else:
        base = PurePosixPath(path).name or "share"
    base = NAME_UNSAFE.sub("_", base).strip(" .") or "share"
    base = base[:MAX_NAME]
    lower = {t.lower() for t in taken}
    name, n = base, 2
    while name.lower() in lower:
        suffix = f"-{n}"
        name = base[:MAX_NAME - len(suffix)] + suffix
        n += 1
    return name


def drive_args(entries: list[tuple[bool, str]], exists=os.path.isdir
               ) -> tuple[list[str], list[tuple[str, str]]]:
    """The /drive arguments for the shared folders, and (name, path) for each, in order.
    Left out (the list says why): a folder that isn't there any more (deleted, or its disk
    unplugged since it was saved), and a path FreeRDP can't be given."""
    args: list[str] = []
    named: list[tuple[str, str]] = []
    taken: set[str] = set()
    for on, path in entries:
        if not on or not sendable(path) or not exists(path):
            continue
        name = folder_name(path, taken)
        taken.add(name)
        if "," in path or "'" in path:
            # quoted; a trailing backslash would escape the closing quote ("D:\a,b\"), and
            # such a path is never a drive's root (that has no comma or apostrophe)
            value = '"' + path.rstrip("\\/") + '"'
        else:
            value = path
        args.append(f"/drive:{name},{value}")
        named.append((name, path))
    return args, named
