"""This computer's cameras for the remote desktop (MS-RDPECAM, FreeRDP's rdpecam channel).

The client lists them itself (`<client> /list:camera`), with the ids its
/dvc:rdpecam,device:<id> takes: the window never makes an id up, so the list and what the
client announces always agree. A client from before the list (no /list:camera in its /help)
ignores device:<id> and would announce every camera, so it is never given one.

A connection saves its choice in "cameras": "" none (the default), "*" every camera (one
plugged in later too), or the ids, ","-joined. A connection saved before the list had a
single "Camera" tick (camera: True), which meant every camera: it still does.
"""

import re
import subprocess

LIST_ARG = "/list:camera"
# the line FreeRDP prints above the cameras (channels/rdpecam/client/camera_device_enum_main.c)
HEADER = "Cameras for /dvc:rdpecam"
CHANNEL_ARG = "/dvc:rdpecam"
DEVICE = "device:"
ALL = "*"
LIST_TIMEOUT = 20  # seconds: a camera driver can be slow to answer
# one camera: two spaces, its id (no space or comma: it goes into /dvc's comma list), a tab
CAMERA_LINE = re.compile(r"^  ([^\s,]+)\t(.*)$")


def parse_list(text: str) -> list[dict] | None:
    """The cameras in what `/list:camera` printed, as {"id", "name"}; None when it printed no
    list (an older client, which does not know /list:camera). Log lines around it are
    skipped."""
    lines = text.splitlines()
    for at, line in enumerate(lines):
        if line.startswith(HEADER):
            break
    else:
        return None
    found, seen = [], set()
    for line in lines[at + 1:]:
        m = CAMERA_LINE.match(line)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            found.append({"id": m.group(1), "name": m.group(2).strip()})
    return found


def list_cameras(client: str, **options) -> list[dict] | None:
    """The client's cameras (parse_list); None when it has no list, or did not answer.
    options go to subprocess.run (no_console() on Windows)."""
    try:
        done = subprocess.run([client, LIST_ARG], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=LIST_TIMEOUT,
                              **options)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return parse_list(done.stdout)


def can_pick(help_text: str | None) -> bool | None:
    """Whether a client takes device:<id> (its /help names /list:camera); None when its help
    could not be read."""
    return None if help_text is None else LIST_ARG in help_text


def parse_ids(text: str) -> list[str]:
    """The ids of a saved choice, in order, without repeats ("*" is not an id)."""
    ids = []
    for part in text.split(","):
        part = part.strip()
        if part and part != ALL and part not in ids:
            ids.append(part)
    return ids


def choice_of(v: dict) -> str | list[str]:
    """A connection's cameras: ALL, the ids, or [] for none. An old "Camera" tick (camera
    True, no "cameras" saved) is every camera."""
    saved = (v.get("cameras") or "").strip()
    if saved:
        return ALL if ALL in [p.strip() for p in saved.split(",")] else parse_ids(saved)
    return ALL if v.get("camera") else []


def saved_text(choice: str | list[str]) -> str:
    """What "cameras" saves for a choice."""
    return ALL if choice == ALL else ",".join(choice)


def camera_arg(choice: str | list[str], pick: bool) -> str | None:
    """The client's argument for a choice: every camera is /dvc:rdpecam, which any client
    with the channel understands; chosen cameras need a client that can pick (pick), and get
    none otherwise: never every camera instead."""
    if choice == ALL:
        return CHANNEL_ARG
    if not choice or not pick:
        return None
    return CHANNEL_ARG + "".join(f",{DEVICE}{i}" for i in choice)
