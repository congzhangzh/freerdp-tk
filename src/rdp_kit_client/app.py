"""The rdp-kit-client window: a small Tkinter launcher for the FreeRDP 3 SDL client.

Runs on Linux, Windows and macOS with the Python standard library and keyring.
It keeps a list of saved connections, builds a FreeRDP command line from a
form and shows each client's output in a log pane. Passwords never go to a
file: they stay in memory, and in the system keyring when a connection is set
to remember its password (see credentials.py).

The "(auto)" client is the first SDL client found on PATH or in a local
FreeRDP build tree. The arguments are piped in with /args-from:stdin, so the
password never shows up in the process list; that needs FreeRDP 3, so older
clients are refused rather than given /p:<password> on the command line.

Each connection can run a command before the client starts (to open an SSH
tunnel, say) and one after it ends. The before command either runs to the end
first, or keeps running beside the session; either way the client can then
wait for a port, for a line of its output or for some seconds. The command is
stopped together with everything it started (its process group, or its
process tree on Windows).
"""

import functools
import json
import math
import os
import platform
import queue
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from rdp_kit_client import __version__, about, codec_list, credentials, i18n
from rdp_kit_client import folders as shared_folders
from rdp_kit_client import cameras as camdev
from rdp_kit_client import usb as usbdev
from rdp_kit_client import server_memory as srvmem
from rdp_kit_client.i18n import tr
from rdp_kit_client.names import NAME, adopt_old_config, config_dir, env, take_notice
from rdp_kit_client.supervise import EXIT_MARK, GRACE

PROJECT = "https://github.com/congzhangzh/rdp-kit-client"
RELEASE_NOTES = Path(__file__).parent / "RELEASE_NOTES.md"  # in the wheel, so they work offline
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
EXE = ".exe" if IS_WIN else ""
AUTO = "(auto: SDL client)"
OLD_AUTO = "(auto: prefer SDL)"  # what older versions saved for auto

# The SDL client: the actively developed one, the same on Linux, Windows and
# macOS. A FreeRDP build names it sdl-freerdp, with "3" appended when binaries
# are versioned, or sdl3-freerdp when it builds the SDL2 client beside it.
CLIENT_NAMES = ["sdl3-freerdp3", "sdl3-freerdp", "sdl-freerdp3", "sdl-freerdp"]
BUILD_GLOB = "client/SDL/SDL3/*freerdp*"
# The wheels of most platforms carry a client (scripts/bundle_client.py); a
# source checkout and the plain wheel have none.
BUNDLED = Path(__file__).parent / "client" / f"sdl-freerdp{EXE}"
# where any wheel keeps it: this name's, and freerdp-tk's (the name until 20261128.5)
BUNDLED_TAILS = {(package, "client", f"sdl-freerdp{EXE}") for package in ("rdp_kit_client", "freerdp_tk")}
HOTKEY_PREFS = '{ "SDL_KeyModMask": ["KMOD_RALT", "KMOD_RSHIFT"] }\n'
# Each entry goes to the client as /gfx:<entry>. AV1, AV2, HEVC: only clients built with them.
# "HEVC:i420,AV1" (the PO, 2026-11-28): H.265 first, AV1 behind it where the server has no
# H.265 (only the Mac host sends it). A /gfx: list is an order of preference since FreeRDP
# 20261128.6; an older client offers both and the server chooses. "HEVC:i444,AV1" (the RM,
# 2026-11-30): H.265 4:4:4, every pixel its own colour, 10-bit where the client decodes it; a
# client without a 4:4:4 H.265 decoder (the Mac's VideoToolbox) or a server without 4:4:4
# H.265 leaves AV1.
GFX_CHOICES = ["(default)", "off", "AVC444", "AVC420", "RFX", "progressive", "HEVC:i420,AV1",
               "HEVC:i444,AV1", "AV1:i444", "AV1:i420", "AV2:i444", "AV2:i420"]
CERT_CHOICES = ["tofu", "ignore", "deny"]
LOG_LEVELS = ["(default)", "OFF", "FATAL", "ERROR", "WARN", "INFO", "DEBUG", "TRACE"]
# The server's codecs and screens come as INFO lines of FreeRDP's statistics channel
# (server_memory.py); a quieter Log level still lets that one tag speak at INFO, merged into the
# user's own /log-filters, where an entry of theirs for the tag wins (the product owner,
# 2026-12-03: "tools do it")
QUIET_LEVELS = ("WARN", "ERROR", "FATAL", "OFF")
MEMORY_LOG_TAG = "com.freerdp.channels.astats.client"
TRANSPORT_LOG_TAG = "com.freerdp.core.transport"  # "connected over QUIC" / "over TCP: QUIC got no answer"
KEPT_LOG_TAGS = (MEMORY_LOG_TAG, TRANSPORT_LOG_TAG)
LOG_FILTERS = "/log-filters:"


def memory_log_filters(level: str, extra: list[str]) -> list[str]:
    """The extra arguments, with the INFO lines the window reads kept at a quiet Log level (the
    statistics channel's, for the server's memory, and the transport's, for QUIC or TCP): their
    filters added to the last /log-filters given (FreeRDP's <tag>:<level>[,<tag>:<level>...]),
    or one of its own; nothing when the level is not quiet. A tag the user's filters already
    name keeps their level."""
    if level not in QUIET_LEVELS:
        return extra
    given = [i for i, a in enumerate(extra) if a.lower().startswith(LOG_FILTERS)]
    named = set()
    for i in given:
        named.update(e.rsplit(":", 1)[0].strip() for e in extra[i][len(LOG_FILTERS):].split(","))
    entries = [f"{tag}:INFO" for tag in KEPT_LOG_TAGS if tag not in named]
    if not entries:
        return extra  # theirs win
    entry = ",".join(entries)
    if not given:
        return [*extra, LOG_FILTERS + entry]
    out = list(extra)
    last = given[-1]
    value = out[last][len(LOG_FILTERS):].rstrip(",")
    out[last] = out[last][:len(LOG_FILTERS)] + (f"{value},{entry}" if value else entry)
    return out


HIDDEN = "********"
CHANGED = "#c2410c"  # readable on the light and the dark themes
# The few characters outside ASCII that the window shows. A Tk built
# without Xft, as in the standalone Pythons that uv and the kit's releases
# bring, draws with X core fonts, which often lack them and show something
# else; use_glyphs() swaps in plain ASCII there.
FANCY_GLYPHS = {"dots": "\u2026", "dot": "\u2022", "arrow": "\u2192", "up": "\u2191",
                "down": "\u2193"}
PLAIN_GLYPHS = {"dots": "...", "dot": "*", "arrow": "->", "up": "^", "down": "v"}
GLYPHS = dict(FANCY_GLYPHS)

WAIT_PORT, WAIT_OUTPUT, WAIT_TIME = "a port answers", "the output shows", "seconds have passed"
# What the remote desktop sees with several monitors: each as its own (/multimon sends the
# layout), or one big monitor over all of them (/span: no layout is sent). Here, each
# monitor shows its part of the remote desktop either way.
SEPARATE, ONE_BIG = "separate screens", "one big screen"
MULTIMON_MODES = (SEPARATE, ONE_BIG)
# Which AV1 decoder goes first in the client (/codec-first): the GPU's, with the software
# one (dav1d) as its fallback, or the software one. Hardware first with any GPU is the
# client's default, so it passes nothing and older clients still connect.
HARDWARE_FIRST, SOFTWARE_FIRST = "Hardware first", "Software first"
DECODINGS = (HARDWARE_FIRST, SOFTWARE_FIRST)
ANY_GPU = "Automatic"  # else a line of the client's /codec-list, which starts with its id
CODEC_FIRST = "/codec-first"
# How a window on a display with more pixels than points (a Retina Mac, a 2x Wayland output,
# Windows at 150 %) asks the server for its session (/sdl-hidpi). Following the OS is the
# client's own default (points: the session in points at each monitor's own scale, which the
# system scales up), so it passes nothing and older clients still connect. Pixels asks for
# every pixel (what clients did before /sdl-hidpi); Scale for the points times N % (50 to
# 400), drawn to fit the window. A monitor of /list:monitor can have a setting of its own
# (Points among them, against a default of Pixels, say); "Same as default" is one that has
# none.
FOLLOW_OS, POINTS, PIXELS, SCALE = "Follow the OS (per monitor)", "Points", "Pixels", "Scale"
HIDPI_MODES = (FOLLOW_OS, PIXELS, SCALE)
SAME_AS_DEFAULT = "Same as default"
OWN_MODES = (SAME_AS_DEFAULT, POINTS, PIXELS, SCALE)
SDL_HIDPI = "/sdl-hidpi"
# a FreeRDP server's screens, picked by number (FreeRDP's SDL client, as its /help prints it:
# "/server-screens: <n>[,<n>...][,windows]"); ",windows" shows each in a window of its own
# (FreeRDP 20261202.21 and newer)
SERVER_SCREENS = "/server-screens"
SCREEN_WINDOWS = "[,windows]"
SCREEN_WINDOWS_SINCE = "20261202.21"
MIN_SCALE, MAX_SCALE = 50, 400
FIELDS = {  # name -> default; everything a saved connection stores
    "client": AUTO, "host": "", "port": "", "user": "", "domain": "", "gateway": "",
    "cert": "tofu", "fullscreen": False, "size": "1600x900", "dynamic": True,
    "multimon": False, "multimon_mode": SEPARATE, "monitors": "", "gfx": "(default)",
    "decoding": HARDWARE_FIRST, "gpu": ANY_GPU, "hidpi": FOLLOW_OS, "hidpi_scale": "150",
    "hidpi_monitors": "", "stats": False, "clipboard": True, "sound": True,
    "microphone": False, "camera": False, "home_drive": False, "drive": "", "log_level": "(default)",
    "udp": False, "quic": False, "extra": "", "proxy": "", "pre": "", "pre_async": False,
    "pre_cleanup": True, "pre_wait_kind": WAIT_PORT, "pre_wait": "", "pre_timeout": "", "post": "",
    "remember_password": True, "usb": "", "folders": "", "cameras": "",
    "server_screens": "", "server_windows": False,
}
PLACEHOLDERS = "%h host   %p port   %u user   %L a free local port   %% a %"
WAIT_KINDS = (WAIT_PORT, WAIT_OUTPUT, WAIT_TIME)
# Choices that the lists show translated; the form and the saved file keep them in English.
SHOWN_CHOICES = (AUTO, *WAIT_KINDS, *MULTIMON_MODES, *DECODINGS, ANY_GPU, *HIDPI_MODES,
                 SAME_AS_DEFAULT, POINTS, "(default)", "off")
WAIT_TIMEOUT = 30  # seconds to wait for the before command when no limit is set
MAX_SECONDS = 86400  # threading's timeouts overflow far above this; nobody waits a day
# Client exit codes that mean "try another password" (SDL3 client,
# sdl_utils.hpp): authentication failed, logon failure, wrong password, no
# or missing credentials. Not a locked, expired or disabled account: another
# password would not help there.
BAD_PASSWORD = {132, 134, 154, 159}
# Client exit codes for a login the server refused (ERRINFO 0x9, insufficient
# privileges): 9 when the refusal comes once the session is up, as from our
# shadow servers after a wrong user name or password (B1 probe, 2026-11-29);
# 144 when it comes while connecting. Its cause may be the user name or the
# account's right to Remote Desktop, not only the password, so the window says
# so and asks for nothing (the PO, B1).
REFUSED_LOGIN = {9, 144}
SUPERVISE = str(Path(__file__).with_name("supervise.py"))


def client_prefs_file() -> Path:
    """The SDL client's own settings file. It is not config_dir(): the client
    keeps it under ~/.config on macOS too (winpr's XDG_CONFIG_HOME lookup)."""
    if IS_WIN:
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "freerdp" / "sdl-freerdp.json"


def move_client_hotkeys() -> None:
    """Move the client's hotkeys off Right Shift alone, where a capital D typed
    with that key ends the session. Only a file that does not exist is written
    (mode "x"): one that does is the user's, whatever it holds. Failing to write
    costs only the better default, so it stops nothing."""
    path = client_prefs_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            f.write(HOTKEY_PREFS)
    except OSError:
        pass


def is_bundled(choice: str) -> bool:
    """A client choice that is the client of a rdp-kit-client wheel: this one's, or
    another's. uvx unpacks each release into a folder of its own in uv's cache,
    and the old folders stay, so a path saved into one of them keeps running the
    client of that old release, which a newer server may no longer understand."""
    choice = choice.strip()
    if not choice:
        return False
    path = Path(choice)
    tail = tuple(part.lower() for part in path.parts[-3:]) if IS_WIN else path.parts[-3:]
    return tail in BUNDLED_TAILS or is_ours(choice)


def is_ours(client: str) -> bool:
    """The client in this rdp-kit-client's own wheel."""
    try:
        return Path(client.strip()).samefile(BUNDLED)
    except OSError:
        return False


def saved_client(choice: str) -> str:
    """What a client choice is saved as. A wheel's client is saved as auto, which
    takes this rdp-kit-client's own client first: a path would outlive the release.
    So is what older versions saved for auto ("" or OLD_AUTO)."""
    if choice.strip() in ("", OLD_AUTO) or is_bundled(choice):
        return AUTO
    return choice


def modifier_name(entry: str) -> str | None:
    """The key cap of one SDL_KeyModMask entry (KMOD_RALT or SDL_KMOD_RALT), in the
    window's language; None for one that names no key to hold (KMOD_NUM, say)."""
    mac = IS_MAC
    names = {
        "LSHIFT": tr("Left Shift"), "RSHIFT": tr("Right Shift"), "SHIFT": tr("Shift"),
        "LCTRL": tr("Left Control") if mac else tr("Left Ctrl"),
        "RCTRL": tr("Right Control") if mac else tr("Right Ctrl"),
        "CTRL": tr("Control") if mac else tr("Ctrl"),
        "LALT": tr("Left Option") if mac else tr("Left Alt"),
        "RALT": tr("Right Option") if mac else tr("Right Alt"),
        "ALT": tr("Option") if mac else tr("Alt"),
        "LGUI": tr("Left Command") if mac else tr("Left Windows"),
        "RGUI": tr("Right Command") if mac else tr("Right Windows"),
        "GUI": tr("Command") if mac else tr("Windows"),
    }
    return names.get(entry.removeprefix("SDL_").removeprefix("KMOD_"))


def stats_keys() -> str | None:
    """The keys that show or hide the client's stats overlay in a session, as the
    client reads them from its settings file (client_prefs_file(), the one
    move_client_hotkeys() writes): the modifiers of SDL_KeyModMask, then the key
    SDL_Info. What the file leaves out is the client's default, Right Shift and I.
    None when that cannot be told for sure: the file cannot be read, or names a
    modifier the client would refuse (it then turns its hotkeys off)."""
    try:
        prefs = json.loads(client_prefs_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        prefs = {}
    except (OSError, ValueError):
        return None
    if not isinstance(prefs, dict):
        return None
    mask = prefs.get("SDL_KeyModMask")
    if not isinstance(mask, list):  # the client's default, as it reads a missing one
        mask = ["KMOD_RSHIFT"]
    names = [modifier_name(m) if isinstance(m, str) else None for m in mask]
    if not names or None in names:
        return None
    key = prefs.get("SDL_Info")
    if not (isinstance(key, str) and key.startswith("SDL_SCANCODE_") and len(key) > 13):
        key = "SDL_SCANCODE_I"  # the client's default, also for a name it does not know
    key = key.removeprefix("SDL_SCANCODE_")
    return " + ".join([*names, key if len(key) == 1 else key.title()])


STATS_ARG = "+sdl-info"
# This computer's cameras for the remote desktop (MS-RDPECAM): the ticked ones in Devices
# (cameras.py), every camera as /dvc:rdpecam, chosen ones as /dvc:rdpecam,device:<id>,... for a
# client that can pick (its /help names /list:camera). Nothing by default.
CAMERA_ARG = camdev.CHANNEL_ARG
# A client has the camera channel when its /buildconfig says so (FreeRDP lists its CHANNEL_
# options there since release-20261128.2); /help does not name channels.
CAMERA_BUILT = "CHANNEL_RDPECAM_CLIENT=ON"
# USB devices (MS-RDPEUSB, FreeRDP's urbdrc): the ticked ones go as /usb:id:<vid>:<pid>#...;
# a client has the channel when its /buildconfig lists it. Nothing is ticked by default.
USB_BUILT = "CHANNEL_URBDRC_CLIENT=ON"
USB_WATCH_MS = 3000  # how often the USB list looks for devices plugged in or out
# urbdrc's usbip backend (/usb:sys:usbip): on Windows, a device usbipd-win shares goes through it
# (no Zadig); the client has it when its /buildconfig lists this
USBIP_BUILT = "WITH_URBDRC_USBIP=ON"
CAMERA_SINCE = "20261128.2"  # the kit's first FreeRDP with the camera channel and that line
# What a FreeRDP server measured, sent over its statistics channel (FreeRDP::Advanced::Stats,
# the kit's FreeRDP since 20261121.5): the overlay's rows Server frames and Server times.
# The flag opens the client's end only; a server without the channel never opens its own,
# and the overlay has no server rows. A client that does not know the flag stops on it
# ("Unexpected keyword", exit 23), so it goes only to a client whose help lists it.
SERVER_STATS_ARG = "+astats"
# RDP's UDP transport (MS-RDPEUDP), offered by Windows' own Remote Desktop, and by the kit's
# Linux host after `rdp-kit-server install --udp`, on a direct connection. A client built with it (/buildconfig lists WITH_RDPEUDP=ON) switches to UDP when
# the server offers it unless told /multitransport:tcp-only: FreeRDP's own default is UDP, the
# kit's clients' (FreeRDP 20261129.3, WITH_RDPEUDP_DEFAULT=OFF) is TCP. So a client with UDP
# gets udp when the box is ticked and tcp-only when it is not: TCP unless ticked, whoever built
# the client. A client without UDP gets neither (its /multitransport takes no value), and the
# box is shown disabled.
# A ticked box also gets +auto-reconnect: the channels that moved onto UDP have no way back to
# TCP ([MS-RDPEDYC] Soft-Sync), so when the UDP path dies the connection ends, and the client
# comes back on TCP by itself; the desktop stays. -auto-reconnect in the extra arguments, which
# come last, still turns it off.
UDP_ARG, TCP_ONLY_ARG = "/multitransport:udp", "/multitransport:tcp-only"
UDP_RECONNECT_ARG = "+auto-reconnect"
UDP_BUILT = "WITH_RDPEUDP=ON"
# RDP over QUIC, the kit's own transport (FreeRDP to FreeRDP only, our fork since 20261203.8):
# offered by the kit's Linux host after `rdp-kit-server install --enable-quic` (UDP 3387), never
# by Windows' own Remote Desktop. A client built with it (/buildconfig lists WITH_QUIC=ON) given
# /quic tries QUIC first and falls back to TCP by itself when nothing answers; the session
# manager starts the user's server on the first TCP connection, so that one may go over TCP.
# Ticked: /quic (the default port); unticked: nothing, TCP as before (no tcp-only counterpart).
# A client without QUIC gets no /quic, and the box is shown disabled. Independent of UDP:
# FreeRDP declines RDP-UDP on a QUIC connection and applies it when it fell back to TCP.
QUIC_ARG = "/quic"
QUIC_BUILT = "WITH_QUIC=ON"
CAMERA_POLL_MS = 3000  # the camera list, asked again while on screen (as the USB list)


def client_help(client: str) -> str | None:
    """What the client's /help says, when it looks like FreeRDP 3's (it lists
    /args-from); None when it cannot be told (no answer in time, another help)."""
    try:
        done = subprocess.run([client, "/help"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=VERSION_TIMEOUT, **no_console())
    except (OSError, subprocess.SubprocessError):
        return None
    text = done.stdout + done.stderr
    return text if STATS_ARG in text or "/args-from" in text else None


def client_buildconfig(client: str) -> str | None:
    """What the client's /buildconfig says (its build options); None when it cannot be told
    (no answer in time, no build configuration in what it said)."""
    try:
        done = subprocess.run([client, "/buildconfig"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=VERSION_TIMEOUT, **no_console())
    except (OSError, subprocess.SubprocessError):
        return None
    text = done.stdout + done.stderr
    return text if "Build configuration:" in text else None


def udp_line(built: bool) -> str:
    """The line under the UDP box: its help, or why it is disabled (the product owner's words)."""
    if built:
        return tr("Can be smoother on Wi-Fi or long distances. It needs a direct connection, not SSH: "
                  "the same network, or your own mesh. Windows' own Remote Desktop offers it, and so "
                  "does our Linux server installed with --udp. If UDP drops, the client reconnects "
                  "over TCP; your desktop stays as it was.")
    return tr("This client was built without UDP, so it always uses TCP.")


def built_with_udp(buildconfig: str | None) -> bool | None:
    """Whether a /buildconfig lists UDP (WITH_RDPEUDP=ON); None when there is none."""
    return None if buildconfig is None else UDP_BUILT in buildconfig.split()


def quic_line(built: bool) -> str:
    """The line under the QUIC box: its help, or why it is disabled."""
    if built:
        return tr("Can be faster on Wi-Fi or long distances. It needs a direct connection, not SSH: "
                  "the same network, or your own mesh. Only our Linux server installed with "
                  "--enable-quic offers it, not Windows' own Remote Desktop. When QUIC gets no "
                  "answer (also the first time, while the server starts your session), the "
                  "client connects over TCP by itself.")
    return tr("This client was built without QUIC, so it connects over TCP.")


def built_with_quic(buildconfig: str | None) -> bool | None:
    """Whether a /buildconfig lists QUIC (WITH_QUIC=ON); None when there is none."""
    return None if buildconfig is None else QUIC_BUILT in buildconfig.split()


# a before command that runs ssh (the "Fill in: SSH tunnel" one, an ssh -L of your own)
SSH_COMMAND = re.compile(r"(?:^|[\s;&|(/\\\"'])ssh(?:\.exe)?(?=\s|$|[\"'])", re.IGNORECASE)


def quic_blocked(v: dict) -> str | None:
    """Why this connection cannot take QUIC, None when it can: QUIC is UDP, which no SSH
    tunnel carries, and FreeRDP never tries it through a proxy. The line under the box."""
    if SSH_COMMAND.search(v.get("pre", "")):
        return tr("QUIC needs a direct connection; this one goes through SSH.")
    if v.get("proxy", "").strip():
        return tr("QUIC needs a direct connection; this one goes through a proxy.")
    return None


# FreeRDP 20261203.8 and newer say how the connection went (libfreerdp/core/transport.c)
QUIC_CONNECTED = re.compile(r"connected over QUIC \((UDP [^)]*)\)")
QUIC_NO_ANSWER = re.compile(r"over TCP: QUIC got no answer at (\S+) in ([\d.]+) s")


def transport_of(line: str) -> tuple[bool, str, str] | None:
    """What a client log line says of the transport, as (QUIC, where, seconds): "connected
    over QUIC (UDP 192.0.2.5:3387, BBRv3)" is (True, "UDP 192.0.2.5:3387, BBRv3", ""); "over
    TCP: QUIC got no answer at 192.0.2.5:3387 in 5.0 s (…)" is (False, "192.0.2.5:3387",
    "5.0"). None for any other line."""
    if said := QUIC_CONNECTED.search(line):
        return True, said[1], ""
    if said := QUIC_NO_ANSWER.search(line):
        return False, said[1], said[2]
    return None


def has_stats(client: str) -> bool | None:
    """Whether the client draws the stats overlay: its /help lists +sdl-info.
    None when it cannot be told."""
    text = client_help(client)
    return None if text is None else STATS_ARG in text


def codec_first_args(v: dict) -> list[str]:
    """The client's /codec-first for Video decoding and its GPU: nothing for the
    client's own default, hardware first on any GPU."""
    if v["decoding"] == SOFTWARE_FIRST:
        return [f"{CODEC_FIRST}:software"]
    gpu = re.match(r"\s*(\d+)(\s|$)", v["gpu"])
    return [f"{CODEC_FIRST}:hardware:{gpu[1]}"] if gpu else []


def scale_ok(scale: str) -> bool:
    """Whether the client takes scale as its N in scale:N: a whole number, 50 to 400."""
    scale = scale.strip()
    return bool(re.fullmatch(r"[0-9]{2,3}", scale)) and MIN_SCALE <= int(scale) <= MAX_SCALE


def hidpi_setting(mode: str, scale: str) -> str:
    """The client's name of a HiDPI choice: points, pixels or scale:N."""
    return {PIXELS: "pixels", SCALE: f"scale:{scale.strip()}"}.get(mode, "points")


HIDPI_OWN = re.compile(r"([0-9]+):(points|pixels|scale:([0-9]+))")


def hidpi_own(text: str) -> dict[str, str]:
    """The monitors with a setting of their own, by their /list:monitor id, from the
    saved "<id>:<setting>,..." (the client's own syntax); a part it would not take is
    left out."""
    own = {}
    for part in text.split(","):
        m = HIDPI_OWN.fullmatch(part.strip())
        if m and (m[3] is None or scale_ok(m[3])):
            own[m[1]] = m[2]
    return own


def hidpi_args(v: dict) -> list[str]:
    """The client's /sdl-hidpi for the HiDPI choice and the monitors' own settings:
    nothing when every monitor follows the OS (the client's default, points). The
    own settings alone keep that default: /sdl-hidpi:2:scale:150."""
    parts = [hidpi_setting(v["hidpi"], v["hidpi_scale"])] if v["hidpi"] in (PIXELS, SCALE) \
        else []
    parts += [f"{i}:{setting}" for i, setting in hidpi_own(v["hidpi_monitors"]).items()]
    return [f"{SDL_HIDPI}:{','.join(parts)}"] if parts else []


def list_decoders(client: str) -> list[str] | None:
    """The hardware video decoders the client's /codec-list names, a line each, its
    id first ("0 D3D11VA NVIDIA GeForce RTX 5070 Laptop GPU (AV1 4:2:0 decode)" on
    Windows, "0 VA-API <driver's vendor string> (/dev/dri/renderD128) (AV1 4:2:0 decode)"
    on Linux, VideoToolbox on a Mac); [] when it says there are none; None when it
    cannot be told (an older client)."""
    try:
        done = subprocess.run([client, "/codec-list"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=VERSION_TIMEOUT, **no_console())
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in done.stdout.splitlines()]
    found = [line for line in lines if re.match(r"\d+ \S", line)]
    if found or (done.returncode == 0 and "no hardware video decoder" in lines):
        return found
    return None


def decoder_of(line: str) -> tuple[bool, str] | None:
    """The AV1 decoder a client log line says runs, as (hardware, its name):
    "AV1 decoder: D3D11VA 1 AMD Radeon(TM) 610M (hardware), dav1d as fallback" is
    (True, "AMD Radeon(TM) 610M (D3D11VA 1)"); VA-API on Linux names the driver's vendor
    string and the render node, "VA-API 0 <vendor> (/dev/dri/renderD128) (hardware)", as
    (True, "<vendor> (/dev/dri/renderD128) (VA-API 0)"). "AV1 decoder: dav1d (software;
    /codec-first:software)" is (False, "dav1d"). None for any other line."""
    said = re.search(r"AV1 decoder: (.+)$", line)
    if not said:
        return None
    text = said[1].strip()
    gpu = re.match(r"(\S+) (\d+) (.+?) \(hardware\)", text)
    if gpu:
        return True, f"{gpu[3]} ({gpu[1]} {gpu[2]})"
    name = text.split(" (", 1)[0].split(",", 1)[0].strip()
    if "(hardware)" in text:  # VideoToolbox: one, with no device to name
        return True, name
    return False, name


# The client's line for each monitor of a layout it sends (FreeRDP 20261123.6 and newer,
# sdl::hidpi::layoutText): "HiDPI: 2 points (display 2x, 1280x832 -> desktop 200/180)"
HIDPI_LINE = re.compile(r"HiDPI: (\d+) (points|pixels|scale:\d+) \(display ([\d.]+)x, "
                        r"(\d+x\d+) -> desktop (\d+)/(\d+)\)")


def hidpi_of(line: str) -> tuple[str, str, str] | None:
    """The HiDPI mode a client log line says one monitor runs in, as (its display id, its
    mode, the rest): "... HiDPI: 2 points (display 2x, 1280x832 -> desktop 200/180)" is
    ("2", "points", "display 2x, 1280x832, desktop 200 %"). None for any other line."""
    said = HIDPI_LINE.search(line)
    if not said:
        return None
    return said[1], said[2], f"display {said[3]}x, {said[4]}, desktop {said[5]} %"


def find_clients() -> list[str]:
    """The client in the wheel, then SDL clients on PATH, then in local FreeRDP
    build trees: the order auto tries them in.

    The wheel's client comes first: it is the one rdp-kit-client was released and
    tested with, and a distribution's client is often older (no AV1, say). A
    client installed by hand stays one pick away, in the Client list. After it
    PATH decides: a client in an earlier folder comes before one in a later
    folder, whatever their names (the kit's pack puts its own bin/ first, and
    its sdl-freerdp must not lose to the system's sdl-freerdp3); CLIENT_NAMES
    orders the clients within one folder. Build trees are searched in
    ~/projects/FreeRDP and in every source tree listed in $RDP_KIT_CLIENT_TREES (or the old $FREERDP_TK_TREES)
    (separated like PATH).
    """
    found = [str(BUNDLED)] if BUNDLED.is_file() else []
    for folder in os.environ.get("PATH", os.defpath).split(os.pathsep):
        if folder:
            found += [p for p in (shutil.which(n, path=folder) for n in CLIENT_NAMES) if p]
    trees = [Path.home() / "projects" / "FreeRDP"]
    extra = env("TREES").split(os.pathsep)
    trees += [Path(t).expanduser() for t in extra if t]
    for tree in dict.fromkeys(trees):
        for build in sorted(tree.glob("build*")):
            for path in sorted(build.glob(BUILD_GLOB)):
                if path.is_file() and os.access(path, os.X_OK) and path.suffix in ("", EXE):
                    found.append(str(path))
    # one program once, under the first path found: /bin and /usr/bin are one
    # folder on merged-/usr systems (Debian, Fedora), and both are on PATH
    unique: dict[str, str] = {}
    for path in found:
        unique.setdefault(os.path.realpath(path), path)
    return list(unique.values())


VERSION_TIMEOUT = 15  # seconds for "/version": a busy computer can take a while to start it


def probe_client(client: str) -> tuple[int | None, str]:
    """Runs "client /version" once: (its major FreeRDP version, None when it cannot
    be told; what it said when it could not start at all, such as a library it
    lacks, else ""). A busy computer can be slow to start a client: slow is
    neither old nor broken, so a timeout gives (None, "")."""
    try:
        done = subprocess.run([client, "/version"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=VERSION_TIMEOUT,
                              **no_console())
    except subprocess.TimeoutExpired:
        return None, ""
    except (OSError, subprocess.SubprocessError) as e:
        return None, str(e)
    match = re.search(r"version (\d+)\.", done.stdout)
    if match:
        return int(match.group(1)), ""
    return None, done.stderr.strip() if done.returncode else ""


def ask_versions(clients: list[str], versions: dict[str, int]) -> tuple[dict, dict, dict]:
    """Auto's walk: the clients in order until one is FreeRDP 3, each asked its version
    unless known. Returns the versions with what it learnt, the clients it could not tell
    (with what each said if it did not start) and those that did not start. Runs the
    clients, so the window calls it on another thread."""
    versions, unknown, cannot_start = dict(versions), {}, {}
    for client in clients:
        if client in versions:
            major = versions[client]
        else:
            major, error = probe_client(client)
            if major is None:
                unknown[client] = error
                if error:
                    cannot_start[client] = error
                    continue
                break
            versions[client] = major
        if major >= 3:
            break
    return versions, unknown, cannot_start


def resolve_client(choice: str, clients: list[str], versions: dict[str, int],
                   cannot_start: dict[str, str]) -> str:
    """The program to run for a client choice; "" when there is none."""
    choice = choice.strip()
    if choice in ("", AUTO):
        usable = [c for c in clients if versions.get(c, 3) >= 3 and c not in cannot_start]
        return next(iter(usable or clients), "")
    return choice if shutil.which(choice) or Path(choice).is_file() else ""


def gather(choice: str, clients: list[str], versions: dict[str, int], helps: dict[str, str],
           cannot_start: dict[str, str], screen: tuple[int, int],
           buildconfigs: dict[str, str] | None = None, camera: bool = False) -> dict:
    """All Connect asks the client programs, each of which can take seconds to start (more
    on a busy computer), so the window asks it on another thread and stays responsive:
    the versions (Auto's walk, or the chosen client's), the client to run, its /help (None
    when it could not be read), its /buildconfig (whether it has the camera channel and UDP:
    asked whatever camera says, which the callers still pass), and whether the desktop has
    no monitor (a 0x0 screen that /list:monitor confirms). The window's caches go in as
    copies; it merges the answers."""
    unknown = {}
    if choice.strip() in ("", AUTO):
        versions, unknown, cannot_start = ask_versions(clients, versions)
    client = resolve_client(choice, clients, versions, cannot_start)
    if client and client not in versions and client not in unknown:
        major, error = probe_client(client)
        if major is None:
            unknown[client] = error
        else:
            versions = {**versions, client: major}
    text = helps.get(client) if client else None
    if client and text is None:
        text = client_help(client)
    built = (buildconfigs or {}).get(client) if client else None
    if client and built is None:
        built = client_buildconfig(client)
    return {"versions": versions, "unknown": unknown, "cannot_start": cannot_start,
            "auto": choice.strip() in ("", AUTO), "client": client, "help": text,
            "buildconfig": built, "no_monitor": bool(client) and no_monitor(screen, client)}


def client_major_version(client: str) -> int | None:
    """Major FreeRDP version of a client, None when it cannot be told (it did not
    start, did not answer in time, or said no version). Unknown is not old."""
    return probe_client(client)[0]


def client_start_error(client: str) -> str:
    """What a client says when it cannot even start; "" when it started or was slow."""
    return probe_client(client)[1]


# "  * [1] [DELL U2720Q] 2560x1440\t+0+0" from sdl_list_monitors(). Fields may follow: the
# monitor's OS scale, "\t150%" (FreeRDP 20261123.5 and newer, SDL_GetDisplayContentScale),
# then its pixel density, "\t2x" (after 20261123.6; 2x on a Retina Mac). Any field is
# optional and one not known here is left alone, so a newer client still lists.
MONITOR_LINE = re.compile(r"^\s*(\*?)\s*\[(\d+)\]\s*\[(.*)\]\s+(\d+x\d+)\s+(\+-?\d+\+-?\d+)"
                          r"((?:\s+\S+)*)\s*$")
SCALE_FIELD = re.compile(r"(?:^|\s)(\d+(?:\.\d+)?)\s*%")
DENSITY_FIELD = re.compile(r"(?:^|\s)(\d+(?:\.\d+)?)x(?=\s|$)")


def parse_monitors(output: str) -> list[dict]:
    """The monitors in the output of the SDL client's /list:monitor; "scale" is the OS
    scale in per cent and "density" the pixels per point, None when the client does not
    say."""
    monitors = []
    for m in map(MONITOR_LINE.match, output.splitlines()):
        if m:
            scale, density = SCALE_FIELD.search(m[6]), DENSITY_FIELD.search(m[6])
            monitors.append({"id": m[2], "name": m[3], "size": m[4], "at": m[5],
                             "primary": m[1] == "*",
                             "scale": round(float(scale[1])) if scale else None,
                             "density": float(density[1]) if density else None})
    return monitors


def dpi_at(x: int, y: int) -> int | None:
    """Windows: the DPI of the monitor under the point (x, y), 96 at 100 %; None when it
    cannot be told (no monitor there, a Windows before 8.1)."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, shcore = ctypes.windll.user32, ctypes.windll.shcore
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        monitor = user32.MonitorFromPoint(wintypes.POINT(x, y), 0)  # MONITOR_DEFAULTTONULL
        dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
        if not monitor or shcore.GetDpiForMonitor(  # MDT_EFFECTIVE_DPI: the OS scale
                monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
            return None
    except (AttributeError, OSError):
        return None
    return dpi_x.value or None


def add_os_scales(monitors: list[dict]) -> list[dict]:
    """Fill in the OS scale the client did not give, on Windows from the monitor under the
    middle of each one (the client's coordinates are pixels there, as rdp-kit-client's once it
    is per-monitor DPI aware). Elsewhere it stays unknown."""
    if not IS_WIN:
        return monitors
    for m in monitors:
        at = re.fullmatch(r"\+(-?\d+)\+(-?\d+)", m["at"])
        if m.get("scale") is None and at:
            width, height = map(int, m["size"].split("x"))
            dpi = dpi_at(int(at[1]) + width // 2, int(at[2]) + height // 2)
            m["scale"] = round(dpi * 100 / 96) if dpi else None
    return monitors


PER_MONITOR_AWARE_V2 = -4  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2


def set_dpi_awareness() -> bool:
    """Windows: tell it that rdp-kit-client draws for each monitor's own DPI, so the window is
    sharp at 150 % rather than drawn at 96 DPI and stretched. Before Tk starts: it reads the
    DPI once. True when it took; nothing off Windows, and a Windows before 10 (1703) without
    the call keeps the old blur."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        return bool(user32.SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2))
    except (AttributeError, OSError):
        return False


def window_dpi(root: tk.Tk) -> int | None:
    """Windows: the DPI of the monitor the window is on, 96 at 100 %; None off Windows, on
    an older Windows, or when it cannot be told."""
    if not IS_WIN:
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetDpiForWindow.restype = ctypes.c_uint
        user32.GetDpiForWindow.argtypes = [ctypes.c_void_p]
        return user32.GetDpiForWindow(root.winfo_id()) or None
    except (AttributeError, OSError):
        return None


def match_tk_scaling(root: tk.Tk) -> float | None:
    """Windows: Tk's points to pixels from the DPI of the monitor the window opens on (1.0
    is 72 DPI; 2.08 is 150 %), so text and widgets have their size there. The factor set,
    None when nothing was set (off Windows, an older Windows)."""
    dpi = window_dpi(root)
    if not dpi:
        return None
    root.tk.call("tk", "scaling", dpi / 72)
    return dpi / 72


def rescale_tk(root: tk.Tk, old: int, new: int) -> bool:
    """What Windows asks of a window whose monitor's DPI went from old to new
    (WM_DPICHANGED, which Tk 8.6 does not handle): Tk's scaling; the fonts, those sized in
    pixels by the ratio, those in points again so Tk works them out anew; the window and its
    smallest size by the ratio (not when maximized: Windows sizes that one). False when Tk
    already went by the new DPI itself, so nothing is scaled twice."""
    if abs(float(root.tk.call("tk", "scaling")) * 72 - new) < 0.5:
        return False
    root.tk.call("tk", "scaling", new / 72)
    ratio = new / old
    for name in font.names(root):
        f = font.nametofont(name, root)
        size = int(f.cget("size"))
        f.configure(size=round(size * ratio) if size < 0 else size)
    if root.wm_state() != "zoomed":
        width, height = root.winfo_width(), root.winfo_height()
        if width > 1 and height > 1:
            root.geometry(f"{round(width * ratio)}x{round(height * ratio)}")
    small = root.wm_minsize()
    if small and all(small):
        root.wm_minsize(round(small[0] * ratio), round(small[1] * ratio))
    return True


DPI_POLL_MS = 500  # how often the window looks at its monitor's DPI (one cheap call)


def follow_dpi(root: tk.Tk) -> bool:
    """Windows: keep Tk at the DPI of the monitor the window is on, when it is moved to a
    monitor of another scale or the scale is changed in Settings. Windows tells a per-monitor
    aware window so with WM_DPICHANGED, which Tk 8.6 ignores, so the window asks for its DPI
    every DPI_POLL_MS instead. True when it follows; nothing off Windows."""
    last = window_dpi(root)
    if not last:
        return False

    def look():
        nonlocal last
        now = window_dpi(root)
        if now and now != last:
            rescale_tk(root, last, now)
            last = now
        root.after(DPI_POLL_MS, look)

    root.after(DPI_POLL_MS, look)
    return True


def list_monitors(client: str) -> tuple[list[dict], str]:
    """The monitors the client sees, and its whole output for when there are none.

    /list:monitor must be on the command line: read from stdin, the client
    prints its usage instead. There is nothing secret in it.
    """
    try:
        done = subprocess.run([client, "/list:monitor"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=15, **no_console())
    except (OSError, subprocess.SubprocessError) as e:
        return [], str(e)
    return parse_monitors(done.stdout), (done.stdout + done.stderr).strip()


# FreeRDP's SDL client returns -1 (255) without a word when SDL cannot start its
# video, such as on a desktop with no monitor: Wayland adds no display then
# ("The video driver did not add any displays"), so SDL_Init fails.
SILENT_EXIT = 255
SILENT_EXIT_NOTE = ("the client ended without a word (code 255): FreeRDP's SDL client does "
                    "that when it cannot open its video, such as on a desktop with no "
                    "monitor right now")


def no_monitor(screen: tuple[int, int], client: str) -> bool:
    """True when the desktop has no monitor, so a client has nowhere to show the
    remote desktop: a screen of 0x0 (as Xwayland reports while a GNOME session
    has no monitor) that the client confirms with /list:monitor. Tk may keep the
    size it saw at start, so 0x0 alone is only a hint and costs no process."""
    if screen[0] > 0 and screen[1] > 0:
        return False
    monitors, _ = list_monitors(client)
    return not monitors


def no_console() -> dict:
    """Keep Windows from opening a console window for every child process."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WIN else {}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def expand(text: str, values: dict | None) -> str:
    """Fill in %h, %p, %u, %L and %%; any other % stays. No values: leave text as it is."""
    return re.sub(r"%([hpuL%])", lambda m: values[m.group(1)], text) if values else text


def seconds(text: str, field: str) -> float:
    """A positive number of seconds from a form field; ValueError names the field."""
    try:
        value = float(text)
    except ValueError:
        value = -1
    if not 0 < value <= MAX_SECONDS:  # also refuses nan and inf
        raise ValueError(f"{field} '{text}': expected seconds")
    return value


def port_answers(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=1).close()
        return True
    except OSError:
        return False


def spawn(command: str) -> subprocess.Popen:
    """Run a command through the shell, as the leader of its own process group."""
    group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
             if IS_WIN else {"start_new_session": True})
    return subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", **group)


def kill_tree(proc: subprocess.Popen, grace: float = 3.0):
    """Stop a command started by spawn() and what is left of its process group.

    POSIX: SIGTERM to the group, SIGKILL after grace seconds. Windows: taskkill
    /T walks the tree by parent process, so it misses orphans. Only a fallback:
    sessions contain their before command in a Helper.
    """
    if IS_WIN:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                       **no_console())
        return
    for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 1.0)):
        deadline = time.monotonic() + wait
        try:
            os.killpg(proc.pid, sig)
            while time.monotonic() < deadline:
                proc.poll()  # reap the shell, or the group never looks empty
                os.killpg(proc.pid, 0)
                time.sleep(0.05)
        except (ProcessLookupError, PermissionError):
            return  # the group is gone


class Helper:
    """A before command: its output, its exit code, and a way to stop it.

    contain=False: a plain process group, left running at the end (stop() is
    only for aborting). contain=True: everything it starts is stopped by stop(),
    or if rdp-kit-client dies. POSIX runs it under supervise.py; Windows puts it in
    a job object that the kernel kills when rdp-kit-client's handle to it closes.
    """

    def __init__(self, command: str, contain: bool):
        self.code: int | None = None
        self.exited = threading.Event()
        self.job = None
        if contain and not IS_WIN:
            self.proc = subprocess.Popen([sys.executable, SUPERVISE, command],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                         errors="replace", start_new_session=True,
                                         env={**os.environ, "PYTHONUTF8": "1"})
        elif contain:
            self.proc = subprocess.Popen(
                command, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=CREATE_SUSPENDED | subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.CREATE_NO_WINDOW)
            self.job = win_job_for(self.proc)  # joins before it runs a single instruction
        else:
            self.proc = spawn(command)
        self.supervised = contain and not IS_WIN
        if not self.supervised:
            threading.Thread(target=self._wait, daemon=True).start()

    def _wait(self):
        self.code = self.proc.wait()
        self.exited.set()

    def lines(self):
        """The command's output, line by line, until no process holds the pipe any more."""
        for line in self.proc.stdout:
            if self.supervised and line.startswith(EXIT_MARK):
                self.code = int(line[len(EXIT_MARK):])
                self.exited.set()
            else:
                yield line.rstrip("\n")
        if self.supervised:  # a supervisor that died without a mark; else _wait has the code
            self.exited.set()

    def wait(self) -> int:
        self.exited.wait()
        return -1 if self.code is None else self.code

    def running(self) -> bool:
        return not self.exited.is_set()

    def stop(self):
        """Stop the command and everything it started; returns once they are gone."""
        if self.supervised:
            try:
                self.proc.stdin.close()  # the supervisor's signal to stop it all
                self.proc.wait(timeout=GRACE + 10)
            except (OSError, subprocess.TimeoutExpired):
                kill_tree(self.proc)
        elif self.job:
            win_kill_job(self.job)
            self.job = None
        else:
            kill_tree(self.proc)


if IS_WIN:
    import ctypes
    from ctypes import wintypes

    CREATE_SUSPENDED = 0x4
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                  wintypes.DWORD]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    class _BasicLimits(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class _ExtendedLimits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("Basic", _BasicLimits), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    def win_job_for(proc: subprocess.Popen):
        """Put a process started with CREATE_SUSPENDED in a new kill-on-close job, then resume it.

        Its children join the job as they are born and cannot leave it (no
        breakaway allowed). Only rdp-kit-client holds the job's handle: when that
        closes, even because rdp-kit-client crashed, the kernel ends the whole job.
        Returns None, after resuming, when the job cannot be set up.
        """
        handle = int(proc._handle)
        job = _kernel32.CreateJobObjectW(None, None)
        info = _ExtendedLimits()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = job and _kernel32.SetInformationJobObject(job, 9, ctypes.byref(info),
                                                       ctypes.sizeof(info))  # 9: extended
        ok = ok and _kernel32.AssignProcessToJobObject(job, handle)
        _ntdll.NtResumeProcess(handle)
        if ok:
            return job
        if job:
            _kernel32.CloseHandle(job)
        return None

    def win_kill_job(job):
        _kernel32.TerminateJobObject(job, 1)
        _kernel32.CloseHandle(job)
else:
    CREATE_SUSPENDED = 0


def split_extra(text: str) -> list[str]:
    """Split the extra arguments like a shell: quotes group words and are removed.

    On Windows a backslash is a path separator, not an escape, so C:\\share stays.
    """
    lexer = shlex.shlex(text, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""  # a # is text, as with shlex.split
    if IS_WIN:
        lexer.escape = ""
    return list(lexer)


def build_args(v: dict, password: str, values: dict | None = None,
               server_stats: bool = True, camera: bool = True, udp: bool = False,
               usb: bool = True, usbip: list[str] | None = None,
               camera_pick: bool = True, screens: str | None = None,
               quic: bool = False) -> list[str]:
    """Client arguments for the connection settings v, without the program name.

    values fills the placeholders in the proxy and the extra arguments. server_stats:
    with live stats, also the server's rows (+astats); False for a client without them.
    camera: False for a client without the camera channel, which then gets none.
    camera_pick: False for a client that cannot choose cameras (no /list:camera): it still
    gets every camera when that is the choice, but chosen ones never (never all instead).
    usb: False for a client without USB (urbdrc), which then gets no /usb.
    usbip: the chosen devices usbipd-win shares (Windows, a client with the usbip backend):
    they go through it (/usb:sys:usbip) and the other chosen ones are not lent.
    udp: True for a client built with UDP, which then gets /multitransport:udp and
    +auto-reconnect when the box is ticked and /multitransport:tcp-only when it is not; any
    other client gets none of them.
    quic: True for a client built with QUIC, which then gets /quic when the box is ticked
    (nothing when it is not: TCP); any other client never gets it.
    screens: what follows /server-screens: (App._screens_arg: the saved pick, checked against
    what the server told last time and what the client knows), None for none.
    """
    v = {**FIELDS, **v}
    args = [f"/v:{v['host'].strip()}"]
    if v["port"].strip():
        args.append(f"/port:{v['port'].strip()}")
    if v["user"].strip():
        args.append(f"/u:{v['user'].strip()}")
    if v["domain"].strip():
        args.append(f"/d:{v['domain'].strip()}")
    if password:
        args.append(f"/p:{password}")
    if v["gateway"].strip():
        args.append(f"/gateway:g:{v['gateway'].strip()}")
    if v["proxy"].strip():
        args.append(f"/proxy:{expand(v['proxy'].strip(), values)}")
    args.append(f"/cert:{v['cert']}")
    if udp:
        args += [UDP_ARG, UDP_RECONNECT_ARG] if v["udp"] else [TCP_ONLY_ARG]
    if quic and v["quic"]:
        args.append(QUIC_ARG)
    if v["fullscreen"]:
        args.append("/f")
    elif v["size"].strip():
        args.append(f"/size:{v['size'].strip()}")
    if v["dynamic"]:
        args.append("/dynamic-resolution")
    monitors = re.findall(r"\d+", v["monitors"])
    # One picked monitor is one monitor: never /multimon. With it, libfreerdp sends the extended
    # monitor block (TS_UD_CS_MONITOR_EX) for one monitor without the monitor block itself
    # (TS_UD_CS_MONITOR, written only for two or more: gcc.c), and a server that checks that the
    # two match ([MS-RDPBCGR] 2.2.1.3.9; ours do) refuses the login: "monitorCount 1 != expected 0".
    # So one monitor in a window gets /size and /dynamic-resolution only; full screen still takes
    # /monitors:<n> to choose the screen (/monitors needs /f or /multimon)
    multimon = (v["multimon"] and len(monitors) != 1) or (len(monitors) > 1 and not v["fullscreen"])
    if multimon:
        args.append("/multimon")
        if v["multimon_mode"] == ONE_BIG:
            args.append("/span")
    if monitors and (multimon or v["fullscreen"]):
        args.append(f"/monitors:{','.join(monitors)}")
    if screens:
        args.append(f"{SERVER_SCREENS}:{screens}")
    if v["gfx"] == "off":
        args.append("-gfx")
    elif v["gfx"] != "(default)":
        args.append(f"/gfx:{v['gfx']}")
        # a list is kept, never swapped for another codec (the owner, 2026-12-02: "once
        # specified, no fallback"): a FreeRDP newer than 20261202.1 keeps it by itself, the
        # 20261201.1 to 20261202.1 clients with the switch (_launch refuses an older one).
        # Default order names nothing: the server chooses.
        args.append(codec_list.STRICT_ARG)
    args += codec_first_args(v)
    args += hidpi_args(v)
    if v["stats"]:  # the SDL3 client's overlay: codec, frames per second, bandwidth, round trip
        args.append(STATS_ARG)
        if server_stats:  # and what the server measured
            args.append(SERVER_STATS_ARG)
    args.append("+clipboard" if v["clipboard"] else "-clipboard")
    if v["sound"]:
        args.append("/sound")
    if v["microphone"]:
        args.append("/microphone")
    camera_arg = camdev.camera_arg(camdev.choice_of(v), camera_pick)
    if camera_arg and camera:
        args.append(camera_arg)
    usb_ids = usbdev.parse_ids(v["usb"])
    if usb_ids and usb:
        args.append(usbdev.usb_arg(usbip, usbip=True) if usbip else usbdev.usb_arg(usb_ids))
    if v["home_drive"]:
        args.append("+home-drive")
    # the ticked shared folders (folders.py), and the old single "drive" field's folder
    args += shared_folders.drive_args(
        shared_folders.with_legacy(shared_folders.parse(v["folders"]), v["drive"]))[0]
    if v["log_level"] != "(default)":
        args.append(f"/log-level:{v['log_level']}")
    return args + memory_log_filters(v["log_level"], split_extra(expand(v["extra"], values)))


def join_command(argv: list[str]) -> str:
    return subprocess.list2cmdline(argv) if IS_WIN else shlex.join(argv)


def pick_monitors(root: tk.Tk, monitors: list[dict], chosen: list[str],
                  own: dict[str, str]) -> tuple[list[str], dict[str, str]] | None:
    """Tick the monitors to use, and give any of them a HiDPI setting of its own (points,
    pixels or scale:N, as the client names them). Returns their IDs and the own settings;
    None when cancelled. A setting saved for a monitor this computer does not list stays."""
    top = tk.Toplevel(root)
    top.title(NAME)
    top.transient(root)
    top.resizable(False, False)
    frame = ttk.Frame(top, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=tr("Full screen on these monitors:")).grid(row=0, column=0,
                                                                    sticky="w", pady=(0, 4))
    ttk.Label(frame, text=tr("OS scale")).grid(row=0, column=1, sticky="w", padx=8)
    ttk.Label(frame, text=tr("HiDPI of its own")).grid(row=0, column=2, columnspan=3,
                                                       sticky="w")
    names = {c: tr(c) for c in OWN_MODES}
    back = {name: c for c, name in names.items()}
    rows = []
    for row, m in enumerate(monitors, start=1):
        var = tk.BooleanVar(value=m["id"] in chosen)
        text = tr("{id}: {name}, {size} at {at}", id=m["id"], name=m["name"] or tr("monitor"),
                  size=m["size"], at=m["at"])
        ttk.Checkbutton(frame, text=tr("{text} (primary)", text=text) if m["primary"] else text,
                        variable=var).grid(row=row, column=0, sticky="w")
        density = m.get("density")
        known = ([f"{m['scale']} %"] if m.get("scale") else []) + \
            ([f"{density:g}x"] if density and density != 1 else [])  # 2x on a Retina Mac
        ttk.Label(frame, text=", ".join(known) or tr("unknown"),
                  foreground="" if known else "gray").grid(row=row, column=1, sticky="w", padx=8)
        setting = own.get(m["id"], "")
        mode = {"points": POINTS, "pixels": PIXELS}.get(setting, SCALE if setting else
                                                         SAME_AS_DEFAULT)
        shown = tk.StringVar(value=names[mode])
        percent = tk.StringVar(value=setting.removeprefix("scale:") if mode == SCALE else "150")
        ttk.Combobox(frame, textvariable=shown, values=list(names.values()), state="readonly",
                     width=16).grid(row=row, column=2, sticky="w", pady=1)
        spin = ttk.Spinbox(frame, textvariable=percent, from_=MIN_SCALE, to=MAX_SCALE,
                           increment=25, width=5)
        spin.grid(row=row, column=3, sticky="w", padx=(4, 0))
        ttk.Label(frame, text="%").grid(row=row, column=4, sticky="w")

        def scale_state(*_, shown=shown, spin=spin):
            spin.state(["!disabled"] if back.get(shown.get()) == SCALE else ["disabled"])

        shown.trace_add("write", scale_state)
        scale_state()
        rows.append((m["id"], var, shown, percent))
    answer = []

    def ok(_=None):
        settings = {i: s for i, s in own.items() if i not in {r[0] for r in rows}}
        for i, _, shown, percent in rows:
            mode = back.get(shown.get(), SAME_AS_DEFAULT)
            if mode == SCALE and not scale_ok(percent.get()):
                messagebox.showerror(NAME, tr("Monitor {id}: the scale is a whole number from "
                                             "50 to 400.", id=i), parent=top)
                return
            if mode != SAME_AS_DEFAULT:
                settings[i] = hidpi_setting(mode, percent.get())
        answer.append(([i for i, var, _, _ in rows if var.get()], settings))
        top.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=len(monitors) + 1, column=0, columnspan=5, sticky="ew", pady=(10, 0))
    ttk.Button(buttons, text=tr("Cancel"), command=top.destroy).pack(side="right")
    ttk.Button(buttons, text=tr("OK"), command=ok).pack(side="right", padx=4)
    top.bind("<Return>", ok)
    top.bind("<Escape>", lambda _: top.destroy())
    top.wait_visibility()
    top.grab_set()
    top.wait_window()
    return answer[0] if answer else None


def ask_choice(root: tk.Tk, text: str, yes: str, no: str, note: str = "",
               default_no: bool = False) -> bool:
    """A question whose two buttons say what they do ([Install] [Not now]); True for yes.
    note: a line above the buttons; default_no: Return answers no (else yes). Escape or
    closing the window is no."""
    top = tk.Toplevel(root)
    top.title(NAME)
    top.transient(root)
    top.resizable(False, False)
    frame = ttk.Frame(top, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=text, wraplength=440, justify="left").pack(anchor="w")
    if note:
        ttk.Label(frame, text=note, wraplength=440, justify="left").pack(anchor="w", pady=(8, 0))
    answer = []

    def pick(value: bool):
        answer.append(value)
        top.destroy()

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(12, 0))
    second = ttk.Button(buttons, text=no, command=lambda: pick(False))
    second.pack(side="right")
    first = ttk.Button(buttons, text=yes, command=lambda: pick(True))
    first.pack(side="right", padx=4)
    (second if default_no else first).focus_set()
    top.bind("<Return>", lambda _: pick(not default_no))
    top.bind("<Escape>", lambda _: pick(False))
    top.wait_visibility()
    top.grab_set()
    top.wait_window()
    return bool(answer and answer[0])


def use_glyphs(root: tk.Tk) -> bool:
    """Plain ASCII glyphs when Tk draws with X core fonts; True when it does."""
    try:
        core = (root.tk.call("tk", "windowingsystem") == "x11"
                and root.tk.call("::tk::pkgconfig", "get", "fontsystem") != "xft")
    except tk.TclError:  # a Tk that does not say
        core = False
    GLYPHS.update(PLAIN_GLYPHS if core else FANCY_GLYPHS)
    return core


def ask_password(root: tk.Tk, prompt: str, remember: bool,
                 problem: str = "") -> tuple[str, bool] | None:
    """Ask for a password, with a box to tick for saving it in the system keyring.

    Returns (password, remember), None when cancelled. With a problem (no
    usable keyring) the box is greyed out, the reason is shown under it and
    remember comes back as it went in.
    """
    top = tk.Toplevel(root)
    top.title(NAME)
    top.transient(root)
    top.resizable(False, False)
    frame = ttk.Frame(top, padding=12)
    frame.pack(fill="both", expand=True)
    password, keep = tk.StringVar(), tk.BooleanVar(value=remember)
    answer = []
    ttk.Label(frame, text=prompt).pack(anchor="w")
    entry = ttk.Entry(frame, textvariable=password, show=GLYPHS["dot"], width=36)
    entry.pack(fill="x", pady=(4, 6))
    box = ttk.Checkbutton(frame, text=tr("Save it in the system keyring"), variable=keep)
    box.pack(anchor="w")
    if problem:
        box.state(["disabled"])
        ttk.Label(frame, text=problem, foreground="gray", wraplength=320).pack(anchor="w")

    def ok(_=None):
        answer.append((password.get(), keep.get()))
        top.destroy()

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(10, 0))
    ttk.Button(buttons, text=tr("Cancel"), command=top.destroy).pack(side="right")
    ttk.Button(buttons, text=tr("OK"), command=ok).pack(side="right", padx=4)
    top.bind("<Return>", ok)
    top.bind("<Escape>", lambda _: top.destroy())
    entry.focus_set()
    top.wait_visibility()
    top.grab_set()  # modal, like simpledialog
    top.wait_window()
    return answer[0] if answer else None


def release_notes() -> str:
    """The release notes, newest first, as the package carries them."""
    try:
        return RELEASE_NOTES.read_text(encoding="utf-8")
    except OSError:
        return ""


def show_text(root: tk.Tk, title: str, text: str):
    """A window with text to read and copy, such as the release notes."""
    top = tk.Toplevel(root)
    top.title(title)
    top.transient(root)
    frame = ttk.Frame(top, padding=8)
    frame.pack(fill="both", expand=True)
    box = tk.Text(frame, wrap="word", width=90, height=30)
    bar = ttk.Scrollbar(frame, command=box.yview)
    box.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    box.pack(side="left", fill="both", expand=True)
    box.insert("1.0", text)
    box.configure(state="disabled")  # read only, still selectable
    ttk.Button(top, text=tr("Close"), command=top.destroy).pack(pady=(0, 8))
    return top


LINK = "#2563eb"  # readable on the light and the dark themes


def short(sha: str) -> str:
    return sha[:7]


def version_date(version: str) -> str | None:
    """The day of a dated version (20261115.6 -> 2026-11-15); None for any other."""
    m = re.match(r"^(\d{4})(\d{2})(\d{2})\.\d+$", version)
    return "-".join(m.groups()) if m else None


def client_says(client: str) -> str | None:
    """What a client says it is (/version), its own words; None when it says nothing.
    Starts the client, so never on the Tk thread."""
    try:
        done = subprocess.run([client, "/version"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=VERSION_TIMEOUT,
                              **no_console())
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    return " / ".join(lines[:2]) or None


class About(tk.Toplevel):
    """Who this is and what it runs: rdp-kit-client's version and commit, the client in
    use (bundled or installed; for the bundled one, from MANIFEST, its FreeRDP release
    and commit, the kit release it came from, and under Details what it was built from),
    and what the window runs on. Each commit links to its page; Copy gives all of it as
    text, the home folder as ~. What takes time (git, the client's /version, keyring)
    is asked off the Tk thread and filled in when it comes; what is not known is left
    out, never guessed."""

    def __init__(self, root: tk.Tk, client: str | None, core_fonts: bool | None = None):
        super().__init__(root)
        self.root = root
        self.title(tr("About"))
        self.transient(root)
        self.resizable(False, False)
        self.client = client
        self.bundled = bool(client) and is_ours(client)
        self.manifest = about.read_manifest(client) if client else None
        self.commit: str | None = None
        self.says: str | None = None
        self.keyring_text: str | None = None
        self.core_fonts = core_fonts
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        heading = font.nametofont("TkDefaultFont").copy()
        heading.configure(size=heading.cget("size") + 4, weight="bold")
        self.heading_font = heading  # keep it alive with the window
        ttk.Label(frame, text=f"{NAME} {__version__}", font=heading).pack(anchor="w")
        ttk.Label(frame, text=tr("Remote desktops, low cost and high performance.")).pack(
            anchor="w")
        when = version_date(__version__)
        ttk.Label(frame, text=tr("released {date}", date=when) if when
                  else tr("development build"), foreground="gray").pack(anchor="w")
        self.grid_frame = ttk.Frame(frame)
        self.grid_frame.pack(fill="x", pady=(8, 0))
        self.grid_frame.columnconfigure(1, weight=1)
        self.details = ttk.Frame(frame)
        self.details_shown = False
        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        self.details_button = ttk.Button(buttons, text=tr("Details"), command=self._toggle_details)
        self.details_button.pack(side="left")
        ttk.Button(buttons, text=tr("Release notes"),
                   command=lambda: show_text(root, tr("Release notes"), release_notes())
                   ).pack(side="left", padx=4)
        ttk.Button(buttons, text=tr("Copy"), command=self.copy).pack(side="left")
        ttk.Button(buttons, text=tr("Close"), command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda _: self.destroy())
        self._fill()
        self._ask()

    # ---- the rows ----------------------------------------------------------

    def _row(self, label: str, *parts):
        """One row: a gray label, then texts and (text, url) links side by side."""
        row = self.grid_frame.grid_size()[1]
        ttk.Label(self.grid_frame, text=label, foreground="gray").grid(
            row=row, column=0, sticky="nw", padx=(0, 10), pady=1)
        cell = ttk.Frame(self.grid_frame)
        cell.grid(row=row, column=1, sticky="w", pady=1)
        for part in parts:
            if isinstance(part, tuple):
                link_label(cell, *part).pack(side="left", padx=(0, 6))
            elif part:
                ttk.Label(cell, text=part).pack(side="left", padx=(0, 6))

    def _section(self, title: str):
        row = self.grid_frame.grid_size()[1]
        ttk.Label(self.grid_frame, text=title, font="TkHeadingFont").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(8, 2))

    def _fill(self):
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self._row(tr("Commit"), (short(self.commit), about.commit_link(self.commit))
                  if self.commit else tr("not known"))
        self._row(tr("License"), "Apache-2.0")
        self._row(tr("Project"), (PROJECT, PROJECT))
        self._section(tr("Client in use"))
        if not self.client:
            self._row(tr("Program"), tr("<no client found>"))
        else:
            self._row(tr("Program"), about.home_as_tilde(self.client))
            self._row(tr("Kind"), tr("bundled with RDP Kit Client") if self.bundled
                      else tr("installed on this computer"))
            m = self.manifest
            if m:
                freerdp = m.source("freerdp")
                link = freerdp.commit_link() if freerdp else None
                self._row("FreeRDP", m.release or (freerdp.version if freerdp else ""),
                          (short(freerdp.commit), link) if freerdp and freerdp.commit and link
                          else (short(freerdp.commit) if freerdp and freerdp.commit else ""))
                if m.upstream:
                    branch, sha, ahead, date = m.upstream
                    self._row(tr("Based on"), f"FreeRDP {branch}",
                              (short(sha), about.upstream_link(m)),
                              (f"({date}) " if date else "")
                              + tr("+ {count} of our commits", count=ahead))
                if m.kit_release or m.kit_commit:
                    page, commit = about.kit_links(m)
                    self._row(tr("From"), (f"rdp-release-kit {m.kit_release}", page)
                              if m.kit_release else "rdp-release-kit",
                              (short(m.kit_commit), commit) if m.kit_commit else "")
                if m.built:
                    self._row(tr("Built"), tr("{date} for {platform}", date=m.built,
                                              platform=m.platform or "?"))
            elif not self.bundled:
                self._row(tr("Says"), self.says or tr("(asking the client{dots})",
                                                      dots=GLYPHS["dots"]))
        self._section(tr("Runs on"))
        self._row("Python", platform.python_version())
        tk_text = str(self.root.tk.call("info", "patchlevel"))
        if self.core_fonts is not None and not (IS_WIN or IS_MAC):
            tk_text += " " + (tr("(X core fonts, no Xft)") if self.core_fonts else tr("(with Xft)"))
        self._row("Tk", tk_text)
        self._row("keyring", self.keyring_text or tr("(asking{dots})", dots=GLYPHS["dots"]))

    def _toggle_details(self):
        self.details_shown = not self.details_shown
        if not self.details_shown:
            self.details.pack_forget()
            return
        for child in self.details.winfo_children():
            child.destroy()
        sources = self.manifest.client_sources if self.manifest else []
        ttk.Label(self.details, text=tr("Built from") if sources
                  else tr("Built from: not known for this client"),
                  font="TkHeadingFont").grid(row=0, column=0, columnspan=4, sticky="w",
                                             pady=(8, 2))
        for row, src in enumerate(sources, 1):
            ttk.Label(self.details, text=src.name).grid(row=row, column=0, sticky="w",
                                                        padx=(0, 10))
            ttk.Label(self.details, text=src.version).grid(row=row, column=1, sticky="w",
                                                           padx=(0, 10))
            link = src.commit_link()
            if link:
                link_label(self.details, short(src.commit), link).grid(row=row, column=2,
                                                                       sticky="w", padx=(0, 10))
            elif src.hash:
                ttk.Label(self.details, text=f"sha256 {src.hash[:12]}" if src.digest
                          else short(src.hash) if src.commit else src.hash[:12],
                          foreground="gray").grid(row=row, column=2,
                                                                      sticky="w", padx=(0, 10))
            if src.url:
                link_label(self.details, about.url_name(src.url), src.url).grid(
                    row=row, column=3, sticky="w")
        self.details.pack(fill="x", before=self.details_button.master)

    # ---- what takes time ---------------------------------------------------

    def _ask(self):
        """git and the client's /version on a thread of their own; keyring on its worker,
        through ask_keyring (App passes its own)."""
        answers: queue.Queue = queue.Queue()
        client = self.client if self.client and not self.bundled and not self.manifest else None

        def work():
            answers.put(("commit", about.build_commit()))
            if client:
                answers.put(("says", client_says(client) or tr("nothing (it gave no version)")))

        threading.Thread(target=work, daemon=True).start()

        def collect():
            if not self.winfo_exists():
                return
            changed = False
            while True:
                try:
                    name, value = answers.get_nowait()
                except queue.Empty:
                    break
                setattr(self, name, value)
                changed = True
            if changed:
                self._fill()
            self.after(100, collect)

        self.after(50, collect)

    def keyring_said(self, text: str):
        if self.winfo_exists():
            self.keyring_text = text
            self._fill()

    # ---- Copy ---------------------------------------------------------------

    def report(self) -> str:
        """All of it as text, full commits, the home folder as ~: for a bug report."""
        lines = [f"{NAME} {__version__}" + (f" (commit {self.commit})" if self.commit else "")]
        if not self.client:
            lines.append("client: none found")
        else:
            lines.append(f"client: {self.client} ("
                         + ("bundled" if self.bundled else "installed") + ")")
            m = self.manifest
            if m:
                freerdp = m.source("freerdp")
                lines.append(f"FreeRDP {m.release or '?'}"
                             + (f" (commit {freerdp.commit})" if freerdp and freerdp.commit else ""))
                if m.upstream:
                    branch, sha, ahead, date = m.upstream
                    lines.append(f"based on FreeRDP {branch} {sha}"
                                 + (f" ({date})" if date else "") + f" + {ahead} of our commits")
                if m.kit_release or m.kit_commit:
                    lines.append(f"rdp-release-kit {m.kit_release or '?'}"
                                 + (f" (commit {m.kit_commit})" if m.kit_commit else ""))
                if m.built:
                    lines.append(f"built {m.built} for {m.platform or '?'}"
                                 + (f" ({m.environment})" if m.environment else ""))
                for src in m.client_sources:
                    lines.append("  " + "  ".join(x for x in (src.name, src.version, src.hash,
                                                             src.url) if x))
            elif self.says:
                lines.append(f"client says: {self.says}")
        tk_text = str(self.root.tk.call("info", "patchlevel"))
        if self.core_fonts is not None and not (IS_WIN or IS_MAC):
            tk_text += " (X core fonts, no Xft)" if self.core_fonts else " (with Xft)"
        lines.append(f"Python {platform.python_version()}, Tk {tk_text}, "
                     f"{sys.platform} {platform.machine()}")
        if self.keyring_text:
            lines.append(self.keyring_text)
        return about.home_as_tilde("\n".join(lines)) + "\n"

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.report())


def link_label(parent, text: str, url: str) -> ttk.Label:
    """Text that opens url in the browser when clicked, and only then."""
    label = ttk.Label(parent, text=text, foreground=LINK, cursor="hand2")
    label.url = url  # what it opens, for the tests
    label.bind("<Button-1>", lambda _: webbrowser.open(url))
    return label


def show_about(root: tk.Tk, client: str | None, core_fonts: bool | None = None) -> About:
    return About(root, client, core_fonts)


def ask_unsaved(root: tk.Tk, question: str, changed: list[str]) -> str | None:
    """Ask what to do with changes that are about to go: "save", "discard", None to stay."""
    top = tk.Toplevel(root)
    top.title(NAME)
    top.transient(root)
    top.resizable(False, False)
    frame = ttk.Frame(top, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=question).pack(anchor="w")
    ttk.Label(frame, text=tr("Changed: {fields}", fields=", ".join(changed)), foreground="gray",
              wraplength=360).pack(anchor="w", pady=(4, 0))
    answer = []

    def choose(choice: str):
        answer.append(choice)
        top.destroy()

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(10, 0))
    ttk.Button(buttons, text=tr("Cancel"), command=top.destroy).pack(side="right")
    ttk.Button(buttons, text=tr("Discard"), command=lambda: choose("discard")).pack(side="right",
                                                                                    padx=4)
    save = ttk.Button(buttons, text=tr("Save"), command=lambda: choose("save"))
    save.pack(side="right")
    top.bind("<Return>", lambda _: choose("save"))
    top.bind("<Escape>", lambda _: top.destroy())
    save.focus_set()
    top.wait_visibility()
    top.grab_set()
    top.wait_window()
    return answer[0] if answer else None


SUDO = "/usr/bin/sudo"  # macOS's own, never one found on PATH
# sudo's askpass on a Mac: shows sudo's prompt ($1) in a dialog, prints what is typed; a
# Cancel prints nothing and fails, so sudo runs nothing
MAC_ASKPASS = """#!/bin/sh
# RDP Kit Client: the password sudo asks for (SUDO_ASKPASS), never kept
exec /usr/bin/osascript -e 'on run argv' \\
  -e 'text returned of (display dialog (item 1 of argv) default answer "" with hidden answer with title "RDP Kit Client" with icon caution)' \\
  -e 'end run' "$1"
"""


def usbipd_listing_now() -> str | None:
    """`usbipd list`, from any thread (Windows only; None elsewhere or without usbipd-win)."""
    if not IS_WIN:
        return None
    from rdp_kit_client import usb_windows
    return usb_windows.usbipd_listing()


class Session:
    """One connection, run from start to end by its own thread.

    The steps: the before command, the client, stopping the before command,
    the after command. Every line of output goes to the queue, and (self, None)
    when the session is over.
    """

    count = 0

    def __init__(self, name: str, v: dict, values: dict, argv: list[str], stdin: str,
                 notes: list[str], out: queue.Queue, env: dict | None = None,
                 usbip_lent: list[tuple[str, str]] | None = None):
        Session.count += 1
        self.name = name
        self.label = f"{name} [{Session.count}]"
        self.v, self.values, self.argv, self.stdin, self.notes = v, values, argv, stdin, notes
        quote = (lambda x: x) if IS_WIN else shlex.quote
        self.shell_values = {k: quote(x) if k in "hu" else x for k, x in values.items()}
        self.out = out
        self.client: subprocess.Popen | None = None
        self.helper: subprocess.Popen | None = None  # the before command
        self.stopping = False
        self.wanted: re.Pattern | None = None  # the output line the wait looks for
        self.seen = threading.Event()  # it came by
        self.wait_began = 0.0
        self.code: int | None = None  # the client's exit code
        self.decoding = ""  # the kind of video decoder it says it runs, once it says so
        self.transport = ""  # QUIC, or TCP when QUIC was asked and got no answer (it says so)
        self.hidpi: dict[str, tuple[str, str]] = {}  # display id -> (mode, the rest), as said
        self.no_server_rows = False  # live stats, but the client has no +astats
        self.no_camera = False  # the camera ticked, but the client has no camera channel
        # Windows: the devices lent through usbipd-win, (id, name); the log says when each is
        # back on this computer after the session
        self.usbip_lent = list(usbip_lent or [])
        self.env = env  # the client's environment: None for ours (sudo's askpass on a Mac)
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, text: str):
        self.out.put((self, text))

    def stop(self):
        """Disconnect: end the client, or the before command it is still waiting for."""
        self.stopping = True
        if self.client and self.client.poll() is None:
            self.client.terminate()
        elif self.helper and not self.v["pre_async"]:
            threading.Thread(target=self.helper.stop, daemon=True).start()

    def stop_helper(self):
        if self.helper and self.v["pre_cleanup"]:
            self.helper.stop()
            self.say("before: stopped")
            self.helper = None

    def _pump(self, proc: subprocess.Popen, prefix: str = "") -> int:
        """Log what proc says, line by line; returns how many lines it said."""
        said = 0
        for line in proc.stdout:
            self.say(prefix + line.rstrip("\n"))
            said += 1
        return said

    def _pump_helper(self, helper: Helper):
        for line in helper.lines():
            self.say("before: " + line)
            if self.wanted and self.wanted.search(line):
                self.seen.set()

    def _run(self):
        try:
            if self._before() and not self.stopping:
                self._connect()
        finally:
            self.stop_helper()
            self._after()
            self.out.put((self, None))

    def _before(self) -> bool:
        command = expand(self.v["pre"].strip(), self.shell_values)
        if not command:
            return True
        try:  # before anything starts: a typing mistake must not leave a tunnel behind
            limit = self.v["pre_timeout"].strip()
            limit = seconds(limit, "give up after") if limit else None
            wait = self._wait_plan()
        except ValueError as e:
            self.say(f"before: {e}, not connecting")
            return False
        self.say(f"before: {command}")
        started = time.monotonic()
        try:
            self.helper = Helper(command, contain=self.v["pre_cleanup"])
        except OSError as e:
            self.say(f"before: cannot start: {e}")
            return False
        pump = threading.Thread(target=self._pump_helper, args=(self.helper,), daemon=True)
        pump.start()
        if not self.v["pre_async"]:
            if not self.helper.exited.wait(limit):
                self.say(f"before: still running after {limit:g} s, not connecting")
                self.helper.stop()
                return False
            code = self.helper.wait()
            pump.join(timeout=1)  # its last lines first, unless something it left holds the pipe
            if code:
                self.say(f"before: failed with code {code}, not connecting")
                return False
        if not wait:
            return True
        what, ready = wait
        if self.v["pre_wait_kind"] == WAIT_TIME:  # waiting is the point, nothing to give up on
            return self._wait_for(what, ready, math.inf, 0)
        if limit:  # all the before step may take, so what the command took counts
            return self._wait_for(what, ready, started + limit, limit)
        return self._wait_for(what, ready, time.monotonic() + WAIT_TIMEOUT, WAIT_TIMEOUT)

    def _wait_plan(self) -> tuple | None:
        """What "Then wait until" asks for: (a name for it, a check), or None for nothing."""
        text = self.v["pre_wait"].strip()
        if not text:
            return None
        kind = self.v["pre_wait_kind"]
        if kind == WAIT_OUTPUT:
            escaped = {k: re.escape(x) for k, x in self.values.items()}
            try:
                self.wanted = re.compile(expand(text, escaped))
            except re.error as e:
                raise ValueError(f"wait for output '{text}': {e}") from None
            return f"output '{text}'", self.seen.is_set
        if kind == WAIT_TIME:
            delay = seconds(text, "wait for")
            return f"{delay:g} s", lambda: time.monotonic() - self.wait_began >= delay
        address = expand(text, self.values)
        host, _, port = address.rpartition(":")
        if not host or not port.isdigit():
            raise ValueError(f"wait for '{address}': expected host:port")
        return address, functools.partial(port_answers, host.strip("[]"), int(port))

    def _wait_for(self, what: str, ready, deadline: float, limit: float) -> bool:
        self.say(f"before: waiting for {what}")
        self.wait_began = time.monotonic()
        while not self.stopping:
            if self.v["pre_async"] and not self.helper.running():  # else it was meant to end
                self.say(f"before: exited with code {self.helper.wait()} while waiting "
                         f"for {what}, not connecting")
                return False
            if ready():
                return True
            if time.monotonic() >= deadline:
                self.say(f"before: gave up waiting for {what} after {limit:g} s, not connecting")
                return False
            time.sleep(0.1)
        return False

    def _connect(self):
        try:
            self.client = subprocess.Popen(self.argv, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           text=True, encoding="utf-8", errors="replace",
                                           env=self.env, **no_console())
        except OSError as e:
            self.say(f"cannot start {self.argv[0]}: {e}")
            return
        self.client.stdin.write(self.stdin)
        self.client.stdin.close()  # nothing is left to answer prompts, so they fail fast
        for note in self.notes:
            self.say(note)
        said = self._pump(self.client)
        self.code = self.client.wait()
        self.say(f"exited with code {self.code}")
        if self.code == SILENT_EXIT and not said:
            self.say(SILENT_EXIT_NOTE)
        if self.usbip_lent:
            self._usbip_back()

    def _usbip_back(self):
        """After the session: each device lent through usbipd-win, back on this computer
        (usbipd-win shares it again, for the next session) or what usbipd-win says of it."""
        listing = usbipd_listing_now()
        if listing is None:
            return
        states = usbdev.parse_usbipd_list(listing)
        for device, name in self.usbip_lent:
            state = states.get(device, {}).get("usbipd")
            if state == "shared":
                self.say(tr("{device} is back on this PC.", device=name))
            else:
                self.say(f"USB: {name} ({device}): usbipd-win says {state or 'not connected'}")

    def _after(self):
        command = expand(self.v["post"].strip(), self.shell_values)
        if not command:
            return
        self.say(f"after: {command}")
        try:
            proc = spawn(command)
        except OSError as e:
            self.say(f"after: cannot start: {e}")
            return
        self._pump(proc, "after: ")
        self.say(f"after: exited with code {proc.wait()}")


class Tip:
    """A short text under a widget while the pointer is on it (Tk has no tooltips): the
    codec list's arrows and its greyed 8-bit."""

    def __init__(self, widget, text: str):
        self.widget, self.text, self.window = widget, text, None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _event=None):
        if self.window is not None:
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 2
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{x}+{y}")
        ttk.Label(self.window, text=self.text, relief="solid", borderwidth=1,
                  padding=(4, 2)).pack()

    def hide(self, _event=None):
        if self.window is not None:
            self.window.destroy()
            self.window = None


# the screen height a window at its own size leaves to the title bar and the taskbar (Windows),
# the menu bar and the dock (macOS) or the panels (Linux), and the least a tab page asks for
SCREEN_MARGIN = 120
PAGE_MIN = 240


class App(ttk.Frame):
    def __init__(self, root: tk.Tk):
        super().__init__(root, padding=8)
        self.root = root
        core_fonts = self.core_fonts = use_glyphs(root)
        adopted = adopt_old_config()  # freerdp-tk's connections, on the first start under this name
        self.settings_file = config_dir() / "settings.json"
        self.settings = self._load_settings()
        code, language_note = i18n.choose(self.settings.get("language", i18n.AUTO), core_fonts)
        i18n.use(code)
        try:  # the buttons of Tk's own dialogs on X11, where Tk has words for them
            root.tk.call("::msgcat::mclocale", code)
        except tk.TclError:
            pass
        self.vars = {k: tk.BooleanVar(value=v) if isinstance(v, bool) else tk.StringVar(value=v)
                     for k, v in FIELDS.items()}
        self.name = tk.StringVar()
        self.password = tk.StringVar()
        self.filter = tk.StringVar()
        self.store = config_dir() / "profiles.json"
        self.load_notes: list[str] = [adopted] if adopted else []  # logged once the log is up
        self.saved = self._load_saved()
        self.passwords: dict[str, str] = {}  # per saved connection, memory only
        self.sessions: list[Session] = []
        self.output: queue.Queue = queue.Queue()
        self.versions: dict[str, int] = {}  # known versions only: an unknown one is asked again
        self.cannot_start: dict[str, str] = {}  # auto passes over these; asked at each Connect
        self.helps: dict[str, str] = {}  # client -> its /help, once it could be read
        self.decoders: dict[str, list[str]] = {}  # client -> its /codec-list, once known
        self.asking: set[str] = set()  # connections whose client programs are being asked
        self.buildconfigs: dict[str, str] = {}  # client -> its /buildconfig, once read
        self.asking_decoders: set[str] = set()  # clients asked for /codec-list right now
        self.asking_builds: set[str] = set()  # clients asked for /buildconfig right now
        self.decoder_session: Session | None = None  # whose decoder the live view shows
        self.hidpi_session: Session | None = None  # whose HiDPI modes it shows
        self.rows_session: Session | None = None  # whose missing server rows it shows
        self.camera_session: Session | None = None  # whose missing camera it shows
        self.clients = find_clients()
        self.keyring = credentials.Worker()  # keyring calls, off the Tk thread
        self.keyring_problem: str | None = None  # "" when passwords can be saved; None: unknown
        self.reading: set[str] = set()  # connections waiting for their saved password
        self.current: str | None = None  # the saved connection in the form; None: a new one
        # what each server said of itself last time: codecs and screens (server_memory.py)
        self.memory = srvmem.Memory(config_dir() / "servers.json")
        self.marks: list[tuple[ttk.Widget, set[str]]] = []  # what lights up, for which fields
        self.tab_titles: dict[ttk.Frame, str] = {}

        self._build()
        self.original = self._values()  # what counts as changed, and what Reset goes back to
        self.pack(fill="both", expand=True)
        for var in (*self.vars.values(), self.password):
            var.trace_add("write", lambda *_: self._refresh_preview())
        for var in (*self.vars.values(), self.password, self.name):
            var.trace_add("write", lambda *_: self._refresh_changes())
        self.filter.trace_add("write", lambda *_: self._refresh_saved())
        self._refresh_saved()
        self._refresh_preview()
        self._log(f"clients found: {', '.join(self.clients) or 'none'}")
        for note in self.load_notes:
            self._log(note)
        if language_note:
            self._log(language_note)
        if i18n.language in i18n.NEEDS_CJK and core_fonts:  # chosen by hand, can't be drawn
            self._cjk_tk_hint(i18n.language)
        if take_notice():  # started as freerdp-tk: say the new name, once per user
            self._log(tr(i18n.NOTICE))
            print(i18n.NOTICE, file=sys.stderr)
        self.keyring.run(credentials.problem, lambda problem, _: self._keyring_checked(problem))
        self.after(100, self._drain_output)
        root.protocol("WM_DELETE_WINDOW", self._quit)

    # ---- layout -----------------------------------------------------------

    def _build(self):
        # A change lights up the label, not the field: the native themes of Windows and
        # macOS ignore a field's background. Tk drops the font along with this object.
        self.bold = font.Font(root=self.root, font="TkDefaultFont", weight="bold")
        for widget in ("TLabel", "TCheckbutton"):
            ttk.Style(self.root).configure(f"Changed.{widget}", foreground=CHANGED, font=self.bold)
        upper = ttk.Frame(self)
        upper.pack(fill="x")

        side = ttk.Frame(upper)
        side.pack(side="left", fill="y", padx=(0, 8))
        ttk.Label(side, text=tr("Saved connections")).pack(anchor="w")
        ttk.Entry(side, textvariable=self.filter).pack(fill="x", pady=(2, 4))
        self.saved_list = tk.Listbox(side, width=26, height=14, selectmode="extended",
                                     exportselection=False)
        self.saved_list.pack(fill="both", expand=True)
        self.saved_list.bind("<<ListboxSelect>>", lambda _: self._on_select())
        self.saved_list.bind("<Double-Button-1>", lambda _: self._connect())
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(4, 0))
        self.new_menu = tk.Menu(row, tearoff=0)
        self.new_menu.add_command(label=tr("Empty connection"), command=self._new)
        self.new_menu.add_command(label=tr("Copy of this connection"), command=self._copy)
        ttk.Menubutton(row, text=tr("New"), width=-5, menu=self.new_menu).pack(side="left")
        ttk.Button(row, text=tr("Save"), width=-6, command=self._save).pack(side="left", padx=2)
        ttk.Button(row, text=tr("Delete"), width=-6, command=self._delete).pack(side="left")

        form = ttk.Frame(upper)
        form.pack(side="left", fill="both", expand=True)
        self.tabs = ttk.Notebook(form)
        self.tabs.pack(fill="both", expand=True)
        for title, tab in ((tr("Connection"), self._connection_tab),
                           (tr("Display"), self._display_tab),
                           (tr("Devices"), self._devices_tab),
                           (tr("Before / after"), self._hooks_tab),
                           (tr("Advanced"), self._advanced_tab)):
            frame = tab(self.tabs)
            self.tabs.add(frame.tab_page, text=title)
            self.tab_titles[frame] = title
        self.after_idle(self._fit_to_screen)
        # the GPU list asks the client ahead, in the background, once Display shows
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.tabs.select() == str(
            self.gpu_box.master.tab_page) and self._fill_gpus(background=True), add="+")
        # and the UDP box its client's build, once Advanced shows
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.tabs.select() == str(
            self.udp_box.master.tab_page) and self._udp_state(background=True), add="+")
        # and, once the window is built, on every platform: the client's build (/buildconfig,
        # on another thread); the preview's camera and /usb, the UDP box and the USB list follow
        # its answer (the USB section's refresh asks it too)
        self.after_idle(lambda: self.winfo_exists() and self._udp_state(background=True))
        row = ttk.Frame(form)
        row.pack(fill="x", pady=(4, 0))
        self.reset_button = ttk.Button(row, text=tr("Reset"), width=-6, command=self._reset)
        self.reset_button.pack(side="right")
        self.change_note = ttk.Label(row, style="Changed.TLabel")
        self.change_note.pack(side="left")

        ttk.Label(self, text=tr("Command")).pack(anchor="w", pady=(8, 0))
        self.preview = tk.Text(self, height=3, wrap="word", relief="flat",
                               background=self.root.cget("background"))
        self.preview.pack(fill="x")

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=6)
        self.connect_button = ttk.Button(buttons, text=tr("Connect"), command=self._connect)
        self.connect_button.pack(side="left")
        ttk.Button(buttons, text=tr("Disconnect"), command=self._disconnect).pack(side="left", padx=4)
        ttk.Button(buttons, text=tr("Copy command"), command=self._copy_command).pack(side="left")
        ttk.Button(buttons, text=tr("Clear log"),
                   command=lambda: self.log.delete("1.0", "end")).pack(side="right")
        ttk.Button(buttons, text=tr("About"), command=self._about).pack(side="right")
        self._language_button(buttons).pack(side="right", padx=4)

        panes = ttk.PanedWindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True)
        left = ttk.Frame(panes)
        ttk.Label(left, text=tr("Running")).pack(anchor="w")
        self.running_list = tk.Listbox(left, width=26, selectmode="extended",
                                       exportselection=False)
        self.running_list.pack(fill="both", expand=True)
        # which video decoder the newest session that said so runs: the GPU's or the software one
        self.decoder_note = ttk.Label(left, text="", wraplength=200, justify="left")
        self.decoder_note.pack(anchor="w", fill="x")
        # the HiDPI mode of each monitor of the newest session that said so
        self.hidpi_live = ttk.Label(left, text="", wraplength=200, justify="left")
        self.hidpi_live.pack(anchor="w", fill="x")
        # live stats without the server's rows: the client is too old for them. rdp-kit-client
        # cannot add a row to the client's own overlay, so it says so here, where Running is
        self.rows_note = ttk.Label(left, text="", wraplength=200, justify="left")
        self.rows_note.pack(anchor="w", fill="x")
        # the camera ticked, but the client cannot share one: said here, not left silent
        self.camera_note = ttk.Label(left, text="", wraplength=200, justify="left")
        self.camera_note.pack(anchor="w", fill="x")
        # QUIC asked: whether the newest session that said so got it, or TCP and why (never a
        # silent fallback)
        self.transport_note = ttk.Label(left, text="", wraplength=200, justify="left")
        self.transport_note.pack(anchor="w", fill="x")
        self.transport_session = None
        panes.add(left, weight=0)
        right = ttk.Frame(panes)
        ttk.Label(right, text=tr("Log")).pack(anchor="w")
        self.log = tk.Text(right, height=10, wrap="none", font="TkFixedFont")
        scroll = ttk.Scrollbar(right, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)
        panes.add(right, weight=1)

        self.root.bind("<Return>", lambda _: self._connect())

    def _grid(self, parent) -> ttk.Frame:
        """A tab's form, in a page (frame.tab_page, what the notebook shows) that scrolls when
        the form is taller than the window: the Display tab with the codec list needs about
        790 pixels, more than a window on a 13-inch Mac shows (20261201.4 cut its bottom half
        off). The page asks for the form's height up to 60 % of the screen, the window can be
        made taller, and the scroll bar shows only while some rows are out of sight. Once the
        window is built, _fit_to_screen lowers that height when the window would not fit."""
        page = ttk.Frame(parent)
        page.rowconfigure(0, weight=1)
        page.columnconfigure(0, weight=1)
        background = ttk.Style(page).lookup("TFrame", "background") or None
        canvas = tk.Canvas(page, highlightthickness=0, borderwidth=0, background=background)
        bar = ttk.Scrollbar(page, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        frame = ttk.Frame(canvas, padding=8)
        frame.columnconfigure(1, weight=1)
        item = canvas.create_window(0, 0, window=frame, anchor="nw")

        def scrolls() -> bool:
            return frame.winfo_reqheight() > canvas.winfo_height() > 1

        def fit(_=None):
            need = frame.winfo_reqheight()
            cap = getattr(self, "_page_cap", None) or int(page.winfo_screenheight() * 0.6)
            canvas.configure(scrollregion=(0, 0, frame.winfo_reqwidth(), need),
                             width=frame.winfo_reqwidth(), height=min(need, cap))
            if scrolls():
                bar.grid(row=0, column=1, sticky="ns")
            else:
                bar.grid_remove()
                canvas.yview_moveto(0)

        def resized(event):
            canvas.itemconfigure(item, width=event.width)
            fit()

        def wheel(event):
            if not scrolls():
                return
            if event.num in (4, 5):  # X11
                step = -1 if event.num == 4 else 1
            else:  # Windows (120 a notch) and macOS (a few a notch)
                step = -1 if event.delta > 0 else 1
            canvas.yview_scroll(step, "units")

        def hover(inside: bool):
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                if inside:
                    page.bind_all(sequence, wheel)
                else:
                    page.unbind_all(sequence)

        frame.bind("<Configure>", fit)
        canvas.bind("<Configure>", resized)
        if not hasattr(self, "_page_fits"):
            self._page_fits = []
        self._page_fits.append((frame, fit))
        page.bind("<Enter>", lambda _: hover(True))
        page.bind("<Leave>", lambda _: hover(False))
        frame.tab_page = page
        return frame

    def _fit_to_screen(self):
        """The window at its own size must fit the screen, with room for the title bar and the
        taskbar, dock or menu bar (SCREEN_MARGIN): else its bottom, the Running list among it,
        was off the screen (20261201.4 asked for 1131 pixels on a 900-pixel screen, and the
        client demo's Disconnect found no session to pick). The tab pages ask for less then,
        down to PAGE_MIN, and scroll."""
        if not self.winfo_exists():
            return
        root = self.winfo_toplevel()
        root.update_idletasks()
        excess = root.winfo_reqheight() - (root.winfo_screenheight() - SCREEN_MARGIN)
        if excess <= 0:
            return
        tallest = max(min(frame.winfo_reqheight(), int(root.winfo_screenheight() * 0.6))
                      for frame, _ in self._page_fits)
        self._page_cap = max(PAGE_MIN, tallest - excess)
        for _, fit in self._page_fits:
            fit()

    def _row(self, frame, row, label, widget, *keys):
        text = ttk.Label(frame, text=label)
        text.grid(row=row, column=0, sticky="w", pady=2, padx=(0, 8))
        widget.grid(row=row, column=1, sticky="ew", pady=2)
        self.marks.append((text, set(keys)))

    def _check(self, frame, row, label, key):
        box = ttk.Checkbutton(frame, text=label, variable=self.vars[key])
        box.grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        self.marks.append((box, {key}))

    def _choices(self, parent, key: str, choices: list[str], **options) -> ttk.Combobox:
        """A list that shows its choices in the window's language, while the form keeps
        them in English, as they are saved and compared. Anything else, a client's
        path say, shows as it is. The two variables follow each other."""
        var, shown = self.vars[key], tk.StringVar()
        names = {c: tr(c) for c in choices if c in SHOWN_CHOICES}
        back = {name: c for c, name in names.items()}

        def show(*_):
            text = names.get(var.get(), var.get())
            if shown.get() != text:
                shown.set(text)

        def keep(*_):
            value = back.get(shown.get(), shown.get())
            if var.get() != value:
                var.set(value)

        var.trace_add("write", show)
        shown.trace_add("write", keep)
        show()
        return ttk.Combobox(parent, textvariable=shown, values=[names.get(c, c) for c in choices],
                            **options)

    def _about(self):
        self.about = show_about(self.root, self._resolve_client(self.vars["client"].get()) or None,
                                self.core_fonts)
        window = self.about
        self.keyring.run(credentials.describe,
                         lambda text, error: window.keyring_said(text or str(error)))

    def _language_button(self, parent) -> ttk.Menubutton:
        """The language of the window: the system's, or one chosen here, from the next start.
        Each language is named in itself and in English, so a font without Chinese or
        Japanese still leaves the way back readable."""
        self.language = tk.StringVar(value=self.settings.get("language", i18n.AUTO))
        menu = tk.Menu(parent, tearoff=0)
        menu.add_radiobutton(label=tr("Same as the system"), value=i18n.AUTO,
                             variable=self.language, command=self._choose_language)
        for code, name in i18n.LANGUAGES.items():
            menu.add_radiobutton(label=name, value=code, variable=self.language,
                                 command=self._choose_language)
        self.language_menu = menu
        return ttk.Menubutton(parent, text=i18n.LANGUAGES[i18n.language], menu=menu)

    def _choose_language(self):
        choice = self.language.get()
        if choice == self.settings.get("language", i18n.AUTO):
            return
        self.settings["language"] = choice
        self._write_settings()
        coming = choice if choice in i18n.LANGUAGES else i18n.system_language() or "en"
        if coming in i18n.NEEDS_CJK and self.core_fonts:
            # this Tk can't draw it: say how to get one that can, in English, which it draws
            messagebox.showinfo(NAME, self._cjk_tk_hint(coming))
        elif coming != i18n.language:  # said in the language that is coming
            messagebox.showinfo(NAME, i18n.tr_in(
                coming, "RDP Kit Client shows this language the next time it starts."))

    def _cjk_tk_hint(self, code: str) -> str:
        """Chinese or Japanese on a Tk without Xft: the line that says how to start the client with
        the system's Python, in the log (English) and the terminal (code's language, then
        English, as the terminal draws both). Returns the English line for the window."""
        package = i18n.tk_package()
        english = i18n.cjk_tk_hint("en", package)
        print(i18n.cjk_tk_hint(code, package), file=sys.stderr)
        print(english, file=sys.stderr)
        self._log(english)
        return english

    def _load_settings(self) -> dict:
        """The window's own settings (the language), apart from the saved connections."""
        try:
            data = json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_settings(self):
        try:
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            self.settings_file.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        except OSError as e:
            self._log(f"cannot save the settings: {e}")

    def _connection_tab(self, parent):
        f = self._grid(parent)
        self._row(f, 0, tr("Name"), ttk.Entry(f, textvariable=self.name), "name")
        client = ttk.Frame(f)
        self._choices(client, "client", [AUTO, *self.clients]).pack(side="left", fill="x",
                                                                    expand=True)
        ttk.Button(client, text=GLYPHS["dots"], width=3,
                   command=self._browse_client).pack(side="left")
        self._row(f, 1, tr("Client"), client, "client")
        host = ttk.Entry(f, textvariable=self.vars["host"])
        self._row(f, 2, tr("Host"), host, "host")
        host.focus_set()
        self._row(f, 3, tr("Port"), ttk.Entry(f, textvariable=self.vars["port"], width=8), "port")
        self.user_entry = ttk.Entry(f, textvariable=self.vars["user"])
        self._row(f, 4, tr("User"), self.user_entry, "user")
        self._row(f, 5, tr("Domain"), ttk.Entry(f, textvariable=self.vars["domain"]), "domain")
        password = ttk.Frame(f)
        ttk.Entry(password, textvariable=self.password, show=GLYPHS["dot"]).pack(
            side="left", fill="x", expand=True)
        self.forget = ttk.Button(password, text=tr("Forget"), width=-7, command=self._forget_password)
        self.forget.pack(side="left")
        self._row(f, 6, tr("Password"), password, "password")
        self.remember = ttk.Checkbutton(f, text=tr("Remember it in the system keyring"),
                                        variable=self.vars["remember_password"])
        self.remember.grid(row=7, column=1, sticky="w")
        self.marks.append((self.remember, {"remember_password"}))
        self.no_keyring = ttk.Label(  # shown once the keyring turns out to be unusable
            f, text=tr("No system keyring: passwords stay in memory (the log says why)"),
            foreground="gray")
        self._row(f, 9, tr("Gateway"), ttk.Entry(f, textvariable=self.vars["gateway"]), "gateway")
        self._row(f, 10, tr("Certificate"), ttk.Combobox(f, textvariable=self.vars["cert"],
                                                         values=CERT_CHOICES, state="readonly"),
                  "cert")
        return f

    def _display_tab(self, parent):
        f = self._grid(parent)
        self._check(f, 0, tr("Full screen"), "fullscreen")
        self._row(f, 1, tr("Window size"), ttk.Combobox(
            f, textvariable=self.vars["size"],
            values=["1280x720", "1600x900", "1920x1080", "2560x1440", "80%", "100%"]), "size")
        self._check(f, 2, tr("Resize the remote desktop with the window"), "dynamic")
        self._check(f, 3, tr("Use all monitors"), "multimon")
        self._row(f, 4, tr("Several monitors as"),
                  self._choices(f, "multimon_mode", list(MULTIMON_MODES), state="readonly"),
                  "multimon_mode")
        monitors = ttk.Frame(f)
        ttk.Entry(monitors, textvariable=self.vars["monitors"]).pack(
            side="left", fill="x", expand=True)
        self.list_monitors = ttk.Button(monitors, text=tr("List{dots}", dots=GLYPHS["dots"]),
                                        command=self._pick_monitors)
        self.list_monitors.pack(side="left")
        self._row(f, 5, tr("Monitors"), monitors, "monitors")
        ttk.Label(f, text=tr("Full screen on just these (IDs from List{dots}); empty: as above",
                             dots=GLYPHS["dots"]),
                  foreground="gray").grid(row=6, column=1, sticky="w")
        hidpi = ttk.Frame(f)
        self.hidpi_box = self._choices(hidpi, "hidpi", list(HIDPI_MODES), state="readonly",
                                       width=28)
        self.hidpi_box.pack(side="left")
        self.hidpi_scale = ttk.Spinbox(hidpi, textvariable=self.vars["hidpi_scale"],
                                       from_=MIN_SCALE, to=MAX_SCALE, increment=25, width=5)
        self.hidpi_scale.pack(side="left", padx=(4, 0))
        ttk.Label(hidpi, text="%").pack(side="left")
        self._row(f, 7, tr("HiDPI"), hidpi, "hidpi", "hidpi_scale", "hidpi_monitors")
        self.hidpi_note = ttk.Label(f, text="", foreground="gray")
        self.hidpi_note.grid(row=8, column=1, sticky="w")
        for key in ("hidpi", "hidpi_monitors"):
            self.vars[key].trace_add("write", lambda *_: self._hidpi_state())
        self._hidpi_state()
        self._codec_section(f, 9)
        self._row(f, 10, tr("Video decoding"), self._choices(f, "decoding", list(DECODINGS),
                                                             state="readonly"),
                  "decoding")
        self.gpu_box = self._choices(f, "gpu", [ANY_GPU], state="readonly",
                                     postcommand=lambda: self._fill_gpus(background=True))
        self._row(f, 11, tr("GPU"), self.gpu_box, "gpu")
        self.gpu_note = ttk.Label(f, text="", foreground="gray")
        self.gpu_note.grid(row=12, column=1, sticky="w")
        self.vars["decoding"].trace_add("write", lambda *_: self._gpu_state())
        self._gpu_state()
        self._check(f, 13, tr("Show live stats"), "stats")
        keys = stats_keys()
        if keys:  # nothing rather than keys that may be wrong
            ttk.Label(f, text=tr("Show or hide them in a session: {keys}", keys=keys),
                      foreground="gray").grid(row=14, column=1, sticky="w")
        self._screens_section(f, 15)
        # the memory follows the connection in the form: its name, or its server
        for var in (self.name, self.vars["host"], self.vars["port"]):
            var.trace_add("write", lambda *_: self._memory_show())
        return f

    # ---- what the server said last time (server_memory.py) -----------------

    def _memory_name(self) -> str:
        """The name the form's connection is remembered under: as Connect names it."""
        return self.name.get().strip() or self.vars["host"].get().strip()

    def _memory_show(self):
        """The codec rows' marks and the screens, for the connection in the form."""
        self._codecs_show()
        self._screens_show()

    def _remember(self, session: "Session", what: str, text: str):
        """A list the server just told a session: kept for its connection, and shown when that
        connection is the one in the form."""
        if self.memory.remember(session.name, session.v, what, text, datetime.now()):
            self._log(f"{session.name}: remembered what {srvmem.server_of(session.v)} said "
                      f"of its {'codecs' if what == srvmem.CAN else 'screens'} "
                      f"(in {self.memory.path})")
        if session.name == self._memory_name() and \
                srvmem.server_of(session.v) == srvmem.server_of(self._form()):
            self._memory_show()

    def _screens_section(self, f, row: int):
        """The server's screens: a tick per screen the server told last time; the ticked ones
        are shown (/server-screens), none ticked shows all of them as before. A hint, never a
        block: a pick the server no longer has is left out at Connect, with a line in the log.
        Each tick is named screen-<n>, for outside drivers."""
        box = ttk.Frame(f)
        self._row(f, row, tr("Server's screens"), box, "server_screens", "server_windows")
        self.marks[-1][0].grid_configure(sticky="nw", pady=(4, 2))
        self.screen_rows = ttk.Frame(box)
        self.screen_rows.pack(fill="x")
        ttk.Checkbutton(box, text=tr("Each in a window of its own"), name="screen-windows",
                        variable=self.vars["server_windows"]).pack(anchor="w")
        self.screens_note = ttk.Label(box, text="", foreground="gray", wraplength=460,
                                      justify="left")
        self.screens_note.pack(anchor="w")
        self.vars["server_screens"].trace_add("write", lambda *_: self._screens_show())
        self._screens_show()

    def _screens_show(self):
        """A tick per screen the server told last time, and one per picked number it did not
        tell (left out at Connect); the note says when and what none ticked means."""
        if not hasattr(self, "screen_rows"):
            return  # the codec section, built first, asks before this one exists
        for child in self.screen_rows.winfo_children():
            child.destroy()
        picked = srvmem.pick_numbers(self.vars["server_screens"].get())
        told = self.memory.screens(self._memory_name(), self._form())
        screens = told[0] if told else []
        rows = [(sc.number, tr("{number}: {width}x{height} at {x},{y}", number=sc.number,
                                width=sc.width, height=sc.height, x=sc.x, y=sc.y)
                 + (" " + tr("(primary)") if sc.primary else "")) for sc in screens]
        rows += [(n, tr("{number}: not in its list last time", number=n))
                 for n in picked if n not in {sc.number for sc in screens}]
        for i, (n, text) in enumerate(rows):
            on = tk.BooleanVar(value=n in picked)
            ttk.Checkbutton(self.screen_rows, text=text, variable=on, name=f"screen-{n}",
                            command=lambda n=n, on=on: self._screens_tick(n, on.get())).grid(
                row=i, column=0, sticky="w")
        when = told[1].strftime("%Y-%m-%d") if told else ""
        if told:
            note = tr("What {server} said last time ({date}). None ticked: all of them. A "
                      "screen it no longer has is left out when you connect.",
                      server=srvmem.server_of(self._form()), date=when)
        else:
            note = tr("Connect once: a FreeRDP server tells its screens, and they show here. "
                      "None ticked: all of them.")
        self.screens_note.configure(text=note)

    def _screens_tick(self, number: int, on: bool):
        picked = [n for n in srvmem.pick_numbers(self.vars["server_screens"].get()) if n != number]
        if on:
            picked.append(number)
        self.vars["server_screens"].set(",".join(map(str, sorted(picked))))

    def _screens_arg(self, name: str, v: dict, client: str,
                     log: bool = False) -> str | None:
        """What follows /server-screens: for Connect, None for none. The saved pick, less the
        numbers the server did not tell last time (it may have changed: a hint, never a block);
        ",windows" only for a client that has it. log: say in the log what was left out."""
        if not srvmem.pick_numbers(v["server_screens"]) and not v["server_windows"]:
            return None  # all of them, in one window: as before
        if not self._knows(client, SERVER_SCREENS):
            if log:
                self._log(f"{name}: {client} cannot pick the server's screens (no "
                          f"{SERVER_SCREENS} in its help); connecting with all of them")
            return None
        told = self.memory.screens(name, v)
        value, dropped, no_windows = srvmem.screens_value(
            v["server_screens"], v["server_windows"], told[0] if told else None,
            self._knows(client, SCREEN_WINDOWS))
        if log and dropped:
            self._log(f"{name}: the server had no screen {', '.join(map(str, dropped))} last "
                      f"time ({told[1]:%Y-%m-%d}); "
                      + ("showing all of them" if value in (None, "windows") else
                         f"showing {value.removesuffix(',windows')}"))
        if log and no_windows:
            self._log(f"{name}: {client} cannot show each screen in a window of its own "
                      f"(FreeRDP {SCREEN_WINDOWS_SINCE} and newer); one window")
        return value

    def _codec_section(self, f, row: int):
        """Graphics codec: freerdp-web's list (codec_list.py). A row per video codec, ticked or
        not, its Colour and HEVC's Bit depth, moved with its arrows; the client offers the ticked
        ones in this order. Saved as the /gfx value it always was, so an older connection opens
        as its rows; "Default order" goes back to the client's own choice. Each row's widgets
        are named codec-<id>-on, -colour, -bits, -up, -down (codec_list.VIDEO's ids), for
        outside drivers such as the kit's client demo."""
        box = ttk.Frame(f)
        self._row(f, row, tr("Graphics codec"), box, "gfx")
        self.marks[-1][0].grid_configure(sticky="nw", pady=(4, 2))  # beside the first row
        self.codec_rows = ttk.Frame(box)
        self.codec_rows.pack(fill="x")
        ttk.Label(box, text=tr("Planar, ClearCodec and uncompressed: always there, for what the "
                               "others leave"),
                  foreground="gray", wraplength=460, justify="left").pack(anchor="w")
        tools = ttk.Frame(box)
        tools.pack(fill="x", pady=(2, 0))
        ttk.Button(tools, text=tr("Default order"),
                   command=lambda: self.vars["gfx"].set(codec_list.DEFAULT_SETTING)).pack(
            side="left")
        self.codec_note = ttk.Label(box, text="", foreground="gray", wraplength=460,
                                    justify="left")  # under the button: a whole line to wrap in
        self.codec_note.pack(anchor="w")
        # what the server said it can encode, last time: marks beside the rows, a hint only
        self.codec_memory = ttk.Label(box, text="", foreground="gray", wraplength=460,
                                      justify="left", name="codec-memory")
        self.codec_memory.pack(anchor="w")
        # two ways only (the product owner, 2026-12-02): a list of your own is kept or the
        # session ends with the reason; Default order lets the server choose. A connection saved
        # with the old "use what it sends" opens as its list, kept like any other.
        ttk.Label(box, text=tr("Change any row and the client insists on your list; Default "
                               "order lets the server choose."),
                  name="codec-insist", foreground="gray", wraplength=460, justify="left").pack(
            anchor="w", pady=(4, 0))
        ttk.Label(box, text=tr("The client offers the ticked codecs in this order; the server "
                               "picks the first it can send. 4:4:4 keeps coloured text sharp; "
                               "10-bit gives smoother gradients."),
                  foreground="gray", wraplength=460, justify="left").pack(anchor="w")
        self.vars["gfx"].trace_add("write", lambda *_: self._codecs_show())
        self._codecs_show()

    def _codecs_show(self):
        """The rows for vars["gfx"], and the note that says what it is when it is no list."""
        rows, kind = codec_list.rows_of(self.vars["gfx"].get())
        notes = {
            "auto": tr("Automatic: the client's default order. Change any row to make the list "
                       "your own."),
            "off": tr("Off: the older picture mode, without these codecs (an earlier setting). "
                      "Change any row to use the list."),
            "other": tr("Saved as /gfx:{value}, which this list can't show. Change any row to "
                        "replace it.", value=self.vars["gfx"].get()),
        }
        self.codec_note.configure(text=notes.get(kind, ""))
        for child in self.codec_rows.winfo_children():
            child.destroy()
        told = self.memory.abilities(self._memory_name(), self._form())
        colours = {True: "4:4:4", False: "4:2:0"}
        bits = {"auto": tr("Automatic"), "10": tr("10-bit"), "8": tr("8-bit")}
        for i, r in enumerate(rows):
            rank, chroma, depth = codec_list.VIDEO[r.id]
            on = tk.BooleanVar(value=r.on)
            ttk.Checkbutton(self.codec_rows, text=codec_list.NAMES[r.id], variable=on,
                            name=f"codec-{r.id}-on",
                            command=lambda i=i, on=on: self._codecs_set(i, on=on.get())).grid(
                row=i, column=0, sticky="w")
            if chroma:
                box = ttk.Combobox(self.codec_rows, values=list(colours.values()), width=6,
                                   name=f"codec-{r.id}-colour",
                                   state="readonly" if r.on else "disabled")
                box.set(colours[r.i444])
                box.bind("<<ComboboxSelected>>", lambda e, i=i, box=box:
                         self._codecs_set(i, i444=box.get() == colours[True]))
                box.grid(row=i, column=1, padx=(4, 0), pady=1)
            if depth is True:
                box = ttk.Combobox(self.codec_rows, values=list(bits.values()), width=10,
                                   name=f"codec-{r.id}-bits",
                                   state="readonly" if r.on else "disabled")
                box.set(bits[r.bits])
                box.bind("<<ComboboxSelected>>", lambda e, i=i, box=box: self._codecs_set(
                    i, bits=next(k for k, t in bits.items() if t == box.get())))
                box.grid(row=i, column=2, padx=(4, 0), pady=1)
            elif depth == "later":  # 8-bit, greyed, until the client decodes their 10-bit form
                box = ttk.Combobox(self.codec_rows, values=[bits["8"]], width=10,
                                   name=f"codec-{r.id}-bits", state="disabled")
                box.set(bits["8"])
                box.grid(row=i, column=2, padx=(4, 0), pady=1)
                Tip(box, tr("10-bit comes later"))
            up = ttk.Button(self.codec_rows, text=GLYPHS["up"], width=2, name=f"codec-{r.id}-up",
                            command=lambda i=i: self._codecs_move(i, -1))
            up.grid(row=i, column=3, padx=(6, 0))
            down = ttk.Button(self.codec_rows, text=GLYPHS["down"], width=2,
                              name=f"codec-{r.id}-down",
                              command=lambda i=i: self._codecs_move(i, 1))
            down.grid(row=i, column=4)
            if i == 0:
                up.state(["disabled"])
            if i == len(rows) - 1:
                down.state(["disabled"])
            Tip(up, tr("Earlier"))
            Tip(down, tr("Later"))
            ttk.Label(self.codec_rows, text=tr("offered") if r.on else tr("off"),
                      foreground="gray").grid(row=i, column=5, sticky="w", padx=(8, 0))
            if told:
                ttk.Label(self.codec_rows, text=self._codec_hint(r, told[0]),
                          name=f"codec-{r.id}-server", foreground="gray").grid(
                    row=i, column=6, sticky="w", padx=(8, 0))
        self.codec_memory.configure(text=tr(
            "Beside each codec: what {server} said it can encode, last time ({date}). A hint: "
            "every row stays yours to choose, the server may have changed.",
            server=srvmem.server_of(self._form()), date=told[1].strftime("%Y-%m-%d"))
            if told else "")

    def _codec_hint(self, row: codec_list.Row, abilities: list[srvmem.Ability]) -> str:
        said, other = srvmem.codec_hint(row.id, row.i444, abilities)
        return {"could": tr("this server could, last time"),
                "other": tr("this server: {colour} only, last time", colour=other),
                "off": tr("this server had it off, last time"),
                "couldn't": tr("this server couldn't, last time")}.get(said, "")

    def _codecs_list(self) -> list[codec_list.Row]:
        return codec_list.rows_of(self.vars["gfx"].get())[0]

    def _codecs_set(self, i: int, **change):
        rows = self._codecs_list()
        rows[i] = replace(rows[i], **change)
        self.vars["gfx"].set(codec_list.gfx_value(rows))

    def _codecs_move(self, i: int, step: int):
        rows = self._codecs_list()
        j = i + step
        if 0 <= j < len(rows):
            rows[i], rows[j] = rows[j], rows[i]
            self.vars["gfx"].set(codec_list.gfx_value(rows))

    def _hidpi_state(self):
        """The scale is only Scale's; the note says which monitors have a setting of
        their own, given under Monitors, List{dots}."""
        scale = self.vars["hidpi"].get() == SCALE
        self.hidpi_scale.state(["!disabled"] if scale else ["disabled"])
        own = hidpi_own(self.vars["hidpi_monitors"].get())
        if own:
            text = tr("Monitors with their own: {list}",
                      list=", ".join(f"{i}: {setting}" for i, setting in own.items()))
        else:
            text = tr("Each monitor goes by its own density; List{dots} above gives one a "
                      "setting of its own", dots=GLYPHS["dots"])
        self.hidpi_note.configure(text=text)

    def _gpu_state(self):
        """The GPU picks a hardware decoder, so it has nothing to pick with Software first."""
        software = self.vars["decoding"].get() == SOFTWARE_FIRST
        self.gpu_box.configure(state="disabled" if software else "readonly")

    def _fill_gpus(self, background: bool = False):
        """Fill the GPU list from the client's /codec-list, and say when there is nothing
        to pick. In the background (the window's own calls: Display shown, the list
        opened) the client is asked on another thread, and the list fills when it answers;
        until then the note says so."""
        client = self._resolve_client(self.vars["client"].get())
        if client and client not in self.decoders and background:
            if client not in self.asking_decoders:
                self.asking_decoders.add(client)
                result = []
                threading.Thread(target=lambda: result.append(list_decoders(client)),
                                 daemon=True).start()

                def wait():
                    if not result:
                        self.after(50, wait)
                        return
                    self.asking_decoders.discard(client)
                    if result[0] is not None:
                        self.decoders[client] = result[0]
                    if self._resolve_client(self.vars["client"].get()) == client:
                        self._show_gpus(result[0])

                wait()
            self.gpu_note.configure(text=tr("Asking the client for its video decoders{dots}",
                                            dots=GLYPHS["dots"]))
            return
        if not client:
            found = None
        elif client in self.decoders:
            found = self.decoders[client]
        else:
            found = list_decoders(client)
            if found is not None:
                self.decoders[client] = found
        self._show_gpus(found)

    def _show_gpus(self, found: list[str] | None):
        """The GPU list and its note for what /codec-list said (None: it could not)."""
        gpus, chosen = list(found or []), self.vars["gpu"].get()
        if chosen != ANY_GPU and chosen not in gpus:  # saved on another computer, say
            gpus.append(chosen)
        self.gpu_box.configure(values=[tr(ANY_GPU), *gpus])
        if found is None:
            note = tr("The client cannot list its video decoders (it needs FreeRDP 20261122.2 "
                      "or newer).")
        elif not found:
            note = tr("The client lists no GPU to pick here; Hardware first still takes any "
                      "it can use.")
        else:
            note = ""
        self.gpu_note.configure(text=note)

    def _devices_tab(self, parent):
        f = self._grid(parent)
        self._check(f, 0, tr("Clipboard"), "clipboard")
        self._check(f, 1, tr("Play remote sound here"), "sound")
        self._check(f, 2, tr("Microphone"), "microphone")
        self._camera_section(f, 3)
        self._check(f, 5, tr("Share home folder"), "home_drive")
        self._folders_section(f, 6)
        self._usb_section(f, 7)
        return f

    def _folders_section(self, f, row: int):
        """Shared folders: one tick per folder this connection may offer the remote computer
        as a drive, nothing ticked by default, saved per connection (folders.py)."""
        box = ttk.Frame(f)
        box.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(8, 2))
        head = ttk.Frame(box)
        head.pack(fill="x")
        title = ttk.Label(head, text=tr("Shared folders"))
        title.pack(side="left")
        self.marks.append((title, {"folders", "drive"}))
        ttk.Button(head, text=tr("Add a folder…"), command=self._folders_add).pack(side="right")
        self.folder_rows = ttk.Frame(box)
        self.folder_rows.pack(fill="x", pady=2)
        ttk.Label(box, text=tr("The folders you add here appear on the remote computer while "
                               "you're connected (on our Linux server, in ~/RemoteDrives). "
                               "Anything there can read and change them."),
                  foreground="gray", wraplength=460, justify="left").pack(anchor="w")
        self.vars["folders"].trace_add("write", lambda *_: self._folders_show())
        self._folders_show()

    def _folders_show(self):
        """The rows for the listed folders, ticked as the connection saved them."""
        if getattr(self, "folders_showing", False):
            return
        self.folders_showing = True  # ticking writes vars["folders"], which calls this again
        try:
            for child in self.folder_rows.winfo_children():
                child.destroy()
            entries = shared_folders.parse(self.vars["folders"].get())
            if not entries:
                ttk.Label(self.folder_rows, text=tr("No folder is shared. Add one to use your "
                                                    "files on the remote computer."),
                          foreground="gray", wraplength=440, justify="left").pack(anchor="w")
            # the names the ticked ones go with (they depend on which are ticked)
            named = {path: name for name, path in shared_folders.drive_args(entries)[1]}
            for on, path in entries:
                row = ttk.Frame(self.folder_rows)
                row.pack(fill="x")
                var = tk.BooleanVar(value=on)
                text = f"{named.get(path, Path(path).name or path)} ({path})"
                if shared_folders.sendable(path):
                    ttk.Checkbutton(row, text=text, variable=var, command=lambda p=path, var=var:
                                    self._folders_tick(p, var.get())).pack(side="left")
                else:  # FreeRDP can't be given it: no tick, only the folder and why (below)
                    ttk.Label(row, text=text).pack(side="left", padx=(24, 0))
                ttk.Button(row, text=tr("Remove"), command=lambda p=path:
                           self._folders_remove(p)).pack(side="right")
                hint = None
                if not shared_folders.sendable(path):
                    hint = tr("This folder can't be shared: its name or path contains a double "
                              "quote (\"). Rename it, or pick another folder.")
                elif not os.path.isdir(path):
                    hint = tr("This folder isn't there any more; it won't be shared.")
                elif on and shared_folders.is_whole(path):
                    hint = tr("This shares everything in it with the remote computer. A smaller "
                              "folder is safer.")
                if hint:
                    ttk.Label(self.folder_rows, text=hint, foreground="gray", wraplength=440,
                              justify="left").pack(anchor="w", padx=(24, 0))
        finally:
            self.folders_showing = False

    def _folders_set(self, entries: list[tuple[bool, str]]):
        self.vars["folders"].set(shared_folders.format(entries))

    def _folders_tick(self, path: str, on: bool):
        self._folders_set([(on if p == path else o, p)
                           for o, p in shared_folders.parse(self.vars["folders"].get())])

    def _folders_remove(self, path: str):
        self._folders_set([(o, p) for o, p in shared_folders.parse(self.vars["folders"].get())
                           if p != path])

    def _folders_add(self):
        """A folder picked with the system's dialog joins the list, ticked."""
        path = filedialog.askdirectory(title=tr("Folder to share"))
        if not path:
            return
        path = str(Path(path))  # the system's own separators (C:\Users\..., not C:/Users/...)
        entries = shared_folders.parse(self.vars["folders"].get())
        if any(p == path for _, p in entries):
            self._folders_tick(path, True)  # already listed: ticked now
        else:
            self._folders_set([*entries, (True, path)])

    def _usb_section(self, f, row: int):
        """USB devices (preview): one tick per device this computer could lend the remote
        computer, nothing ticked by default, saved per connection as vid:pid. Keyboards, mice,
        hubs and the startup disk are never listed (usb.py)."""
        self.usb_rows = None
        head = ttk.Frame(f)
        head.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        title = ttk.Label(head, text=tr("USB devices (preview)"))
        title.pack(side="left")
        self.marks.append((title, {"usb"}))
        ttk.Button(head, text=tr("Refresh"), command=self._usb_refresh).pack(side="right")
        ttk.Label(f, text=tr("Tick a device to lend it to the remote computer while you're "
                             "connected; it disappears from this computer until you "
                             "disconnect. Not yet tried on real devices."),
                  foreground="gray", wraplength=460, justify="left").grid(
            row=row + 1, column=0, columnspan=2, sticky="w")
        self.usb_rows = ttk.Frame(f)
        self.usb_rows.grid(row=row + 2, column=0, columnspan=2, sticky="w", pady=2)
        self.usb_state_note = ttk.Label(f, text="", wraplength=460, justify="left")
        self.usb_state_note.grid(row=row + 3, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text=tr("Keyboards, mice, hubs and the startup disk are not listed."),
                  foreground="gray").grid(row=row + 4, column=0, columnspan=2, sticky="w")
        if sys.platform == "darwin":
            ttk.Label(f, text=tr("On a Mac, a device macOS uses itself (a USB stick, for example) "
                                 "can be shared only when the connection runs as administrator. "
                                 "RDP Kit Client asks you first."),
                      foreground="gray", wraplength=460, justify="left").grid(
                row=row + 5, column=0, columnspan=2, sticky="w")
        if sys.platform == "win32":
            # libusb's Windows hotplug is off in the kit's client: it sees what was there first
            ttk.Label(f, text=tr("On Windows, plug a device in before you connect."),
                      foreground="gray", wraplength=460, justify="left").grid(
                row=row + 5, column=0, columnspan=2, sticky="w")
        self.usbipd_listed = False  # whether usbipd-win answered `usbipd list` (Windows)
        self.usbipd_firewall = None  # its firewall rule on: True / False / None (unknown)
        self.usbipd_busy = False  # a step of ours (install, share, limit) is under way
        self.usbipd_declined = False  # "Not now" to the install, in this window
        self.vars["usb"].trace_add("write", lambda *_: self._usb_show())
        self.usb_devices = []
        self._usb_refresh()
        self.after(USB_WATCH_MS, self._usb_watch)

    def _usb_watch(self):
        """Hot-plug: every few seconds the devices are listed again, on another thread (macOS's
        system_profiler takes a second); when another device is there, or one is gone, the list
        is refreshed (Refresh stays, for a change the ids don't show). Not while a usbipd-win
        step runs: that step refreshes the list itself."""
        if not self.winfo_exists():
            return

        def listed(devices):
            if devices is not None and not self.usbipd_busy and \
                    sorted(d["id"] for d in devices) != sorted(d["id"] for d in self.usb_devices):
                self._log("USB devices: a device was plugged in or out, the list follows")
                self._usb_refresh()
            self.after(USB_WATCH_MS, self._usb_watch)

        self._off_thread(usbdev.list_devices, listed, busy=False)

    def _usb_refresh(self):
        """Look at the devices again (they are plugged in and out)."""
        if self.usb_rows is None:
            return
        try:
            self.usb_devices = usbdev.list_devices() or []
        except Exception as e:  # noqa: BLE001 (Windows' ctypes path may raise more than OSError)
            self._log(f"USB devices: cannot list them: {e}")
            self.usb_devices = []
        if IS_WIN:
            self._usbipd_refresh()
        self._usb_show()
        # whether the client has USB: its /buildconfig, asked on another thread (as for UDP)
        # once the window is built; its answer greys the list out or not
        self.after_idle(lambda: self.winfo_exists() and self._udp_state(background=True))

    def _usbipd_refresh(self):
        """Windows: what usbipd-win says of each device (shared, in use, not shared), when it is
        installed; its firewall rule is asked once, on another thread (PowerShell is slow)."""
        usb_windows = self._usbipd_tools()
        try:
            listing = usb_windows.usbipd_listing()
        except Exception as e:  # noqa: BLE001 (a broken install must not stop the list)
            self._log(f"USB devices: usbipd-win did not answer: {e}")
            listing = None
        self.usbipd_listed = listing is not None
        self.usb_devices = usbdev.with_usbipd(
            self.usb_devices, usbdev.parse_usbipd_list(listing) if listing is not None else None)
        if self.usbipd_listed and self.usbipd_firewall is None:
            # never Tk from that thread: it only keeps the answer, the Tk thread looks for it
            self.usbipd_firewall = False  # asked once
            self._off_thread(usb_windows.usbipd_firewall_open, self._usbipd_firewall,
                              busy=False)

    def _usbipd_firewall(self, open_: bool | None):
        self.usbipd_firewall = open_
        self._usb_show()

    def _usb_show(self):
        """The rows for the listed devices, ticked as the connection saved them."""
        if self.usb_rows is None or getattr(self, "usb_showing", False):
            return
        self.usb_showing = True  # ticking writes vars["usb"], which calls this again
        try:
            for child in self.usb_rows.winfo_children():
                child.destroy()
            chosen = usbdev.parse_ids(self.vars["usb"].get())
            client = self._resolve_client(self.vars["client"].get())
            without = bool(client) and self._has_usb(client) is False
            if not self.usb_devices:
                ttk.Label(self.usb_rows, text=tr("No USB device to share. Plug one in, then "
                                                 "click Refresh."), foreground="gray").pack(
                    anchor="w")
            for d in self.usb_devices:
                var = tk.BooleanVar(value=d["id"] in chosen)
                text = tr("{name} [{kind}] ({id})", name=d["name"] or tr("Unknown device"),
                          kind=tr(d["kind"]), id=d["id"])
                through = (d.get("usbipd") == "shared" and client
                           and self._has_usbip(client) is True)
                if through:
                    text += " " + tr("(through usbipd-win)")
                box = ttk.Checkbutton(self.usb_rows, text=text, variable=var,
                                      command=lambda d=d, var=var: self._usb_tick(d["id"],
                                                                                  var.get()))
                box.pack(anchor="w")
                if without:
                    box.configure(state="disabled")
                if d.get("access") is False and d["id"] in chosen:
                    ttk.Label(self.usb_rows, text=tr(
                        "This computer doesn't let the client use this device yet: see \"USB "
                        "devices\" in the README (one command, once)."),
                        foreground="gray", wraplength=440, justify="left").pack(
                        anchor="w", padx=(24, 0))
                hint = None
                if d["id"] in chosen and d.get("usbipd") == "attached":
                    hint = tr("In use by another usbipd-win client (for example WSL).")
                elif (d["id"] in chosen and d.get("usbipd") == "not shared" and d.get("busid")
                      and d.get("winusb") is False):
                    hint = tr("To share this device without Zadig, run once as administrator: "
                              "usbipd bind --busid {busid}", busid=d["busid"])
                elif d.get("winusb") is False and d["id"] in chosen and not through:
                    hint = tr("This device still uses its Windows driver. To share it, give it "
                              "WinUSB once with Zadig: see \"USB devices\" in the README.")
                if hint:
                    ttk.Label(self.usb_rows, text=hint, foreground="gray", wraplength=440,
                              justify="left").pack(anchor="w", padx=(24, 0))
            self.usb_state_note.configure(text=tr(
                "This client was built without USB, so it can't share devices.")
                if without else "")
        finally:
            self.usb_showing = False

    def _usb_tick(self, device: str, on: bool):
        """A device ticked or unticked: the saved list follows (devices not plugged in stay)."""
        ids = [i for i in usbdev.parse_ids(self.vars["usb"].get()) if i != device]
        if on:
            ids.append(device)
        self.vars["usb"].set(",".join(ids))
        if on:
            self._usbipd_offer(device)

    # ---- usbipd-win, set up from here (W1b option d; Windows) -----------------------------
    # Ticking a device offers the next step it needs, each asked first in the PO's words:
    # install usbipd-win (1a), limit it to this computer (1c, offered once), share the device
    # (1b). Windows asks for administrator rights itself. A step that can't be done here says
    # the exact command to run instead (1d). Only for a client with the usbip backend.

    def _usbipd_tools(self):
        from rdp_kit_client import usb_windows
        return usb_windows

    def _usbipd_ready(self) -> bool:
        client = self._resolve_client(self.vars["client"].get())
        return IS_WIN and bool(client) and self._has_usbip(client) is True

    def _usbipd_offer(self, device: str):
        """The step the ticked device needs next, if any; one step at a time."""
        if self.usbipd_busy or not self._usbipd_ready():
            return
        d = next((x for x in self.usb_devices if x["id"] == device), None)
        if d is None:
            return
        tools = self._usbipd_tools()
        if not self.usbipd_listed:
            if tools.usbipd_exe() is None and not self.usbipd_declined:
                if ask_choice(self.root, tr(
                        "To share USB devices without changing their drivers, RDP Kit Client "
                        "uses usbipd-win, a free Windows service. It isn't installed yet. "
                        "Install it now? Windows will ask for administrator rights."),
                        tr("Install"), tr("Not now")):
                    self._usbipd_install(device)
                else:
                    self.usbipd_declined = True  # asked once per window
            return
        # 1c first, once (also for usbipd-win and devices shared by hand), then 1b if needed
        self._usbipd_limit_offer(lambda: d.get("usbipd") == "not shared" and d.get("busid")
                                 and self._usbipd_share(d))

    def _off_thread(self, work, then, busy: bool = True):
        """work() on another thread (a step waits on winget or the UAC prompt, a question on
        PowerShell), then then(result) on the Tk thread; the steps (busy) never overlap. A
        step that raises gives (None, what it raised): never a step left busy for good."""
        if busy:
            self.usbipd_busy = True
        result = []

        def run():
            try:
                result.append(work())
            except Exception as e:  # noqa: BLE001 (ctypes, a broken install: said, not raised)
                result.append((None, f"failed: {e}") if busy else None)

        threading.Thread(target=run, daemon=True).start()

        def wait():
            if not result:
                self.after(100, wait)
                return
            if busy:
                self.usbipd_busy = False
            if self.winfo_exists():
                then(result[0])

        wait()

    def _usbipd_hint(self, step: str, command: str, admin: bool = True):
        """1d: the step could not be done from here; the exact command to run instead (the
        message box text can be copied with Ctrl+C on Windows; the log has it too)."""
        self._log(f"USB: usbipd-win: run this instead: {command}")
        messagebox.showinfo(NAME, tr(
            "Couldn't {step} automatically. Run this in a terminal opened as administrator, "
            "then try again: {command}", step=step, command=command) if admin else tr(
            "Couldn't {step} automatically. Run this in a terminal, then try again: {command}",
            step=step, command=command), parent=self.root)

    def _usbipd_install(self, device: str):
        tools = self._usbipd_tools()
        self._log("USB: installing usbipd-win (winget)...")

        def done(result):
            installed, said = result
            self._log(f"USB: usbipd-win {'installed' if installed else 'not installed'}: {said}")
            if not installed:
                self._usbipd_hint(tr("install usbipd-win"), tools.USBIPD_INSTALL_HINT,
                                  admin=False)
                return
            self.usbipd_firewall = False  # asked just below, not by the refresh as well
            self._usb_refresh()

            def asked(open_):  # its installer has just added its rule: 1c, then 1b
                self._usbipd_firewall(open_)
                self._usbipd_limit_offer(lambda: self._usbipd_offer(device))

            self._off_thread(tools.usbipd_firewall_open, asked)

        self._off_thread(tools.usbipd_install, done)

    def _usbipd_limit_offer(self, then=lambda: None):
        """1c, offered once (saved), when usbipd-win's firewall rule is on; then then()."""
        if not self.usbipd_firewall or self.settings.get("usbipd_limit_asked"):
            then()
            return
        self.settings["usbipd_limit_asked"] = True
        self._write_settings()
        tools = self._usbipd_tools()
        wsl = tools.wsl_installed()
        if not ask_choice(self.root, tr(
                "usbipd-win lets other computers on your local network reach the devices you "
                "share (network port 3240). RDP Kit Client only needs this computer. Limit it to "
                "this computer? Windows will ask for administrator rights."),
                tr("Limit to this computer"), tr("Leave as is"), note=tr(
                    "You have WSL: limiting usbipd-win to this computer stops `usbipd attach "
                    "--wsl` from working. If you share devices with WSL, leave it as is.")
                if wsl else "", default_no=wsl):
            then()
            return

        def done(result):
            code, said = result
            self._log(f"USB: usbipd-win's firewall rule off: exit {code}: {said}")
            if code == 0:
                self._usbipd_firewall(False)
            elif said != "cancelled":
                self._usbipd_hint(tr("limit usbipd-win to this computer"),
                                  tools.USBIPD_LIMIT_HINT)
            then()

        self._off_thread(tools.usbipd_limit, done)

    def _usbipd_share(self, d: dict):
        """1b: share the device (once: usbipd-win keeps it shared)."""
        name = d["name"] or tr("Unknown device")
        if not ask_choice(self.root, tr(
                "Share {device} with the remote computer? It keeps its own Windows driver. "
                "While the remote computer uses it, programs on this PC can't. Windows will ask "
                "for administrator rights once.", device=name), tr("Share"), tr("Cancel")):
            return
        tools = self._usbipd_tools()

        def done(result):
            code, said = result
            self._log(f"USB: usbipd bind --busid {d['busid']} ({d['id']}): exit {code}: {said}")
            if code == 0:
                self._usb_refresh()
            elif said != "cancelled":
                self._usbipd_hint(tr("share {device}", device=name),
                                  tools.usbipd_bind_hint(d["busid"]))

        self._off_thread(lambda: tools.usbipd_bind(d["busid"]), done)

    def _camera_section(self, f, row: int):
        """Cameras: one tick per camera of this computer, as the client itself lists them
        (`/list:camera`, with the ids it takes), and one for every camera; nothing ticked
        by default, saved per connection (cameras.py). The list is asked of the client on
        another thread, when the window opens and on Refresh."""
        box = ttk.Frame(f)
        box.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(8, 2))
        head = ttk.Frame(box)
        head.pack(anchor="w", fill="x")
        title = ttk.Label(head, text=tr("Cameras"))
        title.pack(side="left")
        self.marks.append((title, {"camera", "cameras"}))
        ttk.Button(head, text=tr("Refresh"), command=self._camera_refresh).pack(side="right")
        ttk.Label(box, text=tr("Tick a camera to let the remote computer use it while you're "
                               "connected. Nothing is shared until you tick one."),
                  foreground="gray", wraplength=460, justify="left").pack(anchor="w")
        self.camera_rows = ttk.Frame(box)
        self.camera_rows.pack(anchor="w", pady=2)
        self.camera_state_note = ttk.Label(box, text="", wraplength=460, justify="left")
        self.camera_state_note.pack(anchor="w")
        self.camera_lists: dict[str, list[dict] | None] = {}  # client -> its /list:camera
        self.asking_cameras: set[str] = set()  # clients asked for their list right now
        for key in ("cameras", "camera", "client"):
            self.vars[key].trace_add("write", lambda *_: self._camera_show())
        self._camera_refresh()
        self.after(CAMERA_POLL_MS, self._camera_poll)

    def _camera_poll(self):
        """Cameras are plugged in and out: while the list is on screen, ask the client again
        every few seconds (one ask at a time), so a camera shows up by itself; Refresh asks at
        once. Hidden (another tab), nothing runs."""
        if not self.winfo_exists():
            return
        if self.camera_rows.winfo_viewable():
            self._camera_refresh()
        self.after(CAMERA_POLL_MS, self._camera_poll)

    def _camera_refresh(self):
        """Ask the chosen client for its cameras again (they are plugged in and out), on
        another thread; the rows follow its answer."""
        if getattr(self, "camera_rows", None) is None:
            return
        client = self._resolve_client(self.vars["client"].get())
        if client and client not in self.asking_cameras:
            self.asking_cameras.add(client)
            result = []
            threading.Thread(target=lambda: result.append(
                camdev.list_cameras(client, **no_console())), daemon=True).start()

            def wait():
                if not result:
                    self.after(50, wait)
                    return
                self.asking_cameras.discard(client)
                before = self.camera_lists.get(client, ())
                self.camera_lists[client] = result[0]
                if result[0] is None and before is not None:  # said once, not every poll
                    self._log(f"cameras: {client} cannot list them ({camdev.LIST_ARG})")
                if self.winfo_exists() and result[0] != before:
                    self._camera_show()
                    self._refresh_preview()

            wait()
            if client not in self.camera_lists:  # "Looking for cameras…" the first time only
                self._camera_show()
        # whether the client has the camera channel: its /buildconfig, as for UDP and USB
        self.after_idle(lambda: self.winfo_exists() and self._udp_state(background=True))

    def _camera_pick(self, client: str) -> bool | None:
        """Whether the client can choose cameras (device:<id>): it listed them, or its /help
        names /list:camera; None when neither is known yet."""
        if getattr(self, "camera_lists", {}).get(client) is not None:
            return True
        return camdev.can_pick(self.helps.get(client))

    def _camera_show(self):
        """The rows: every camera, then each camera the client listed, then the chosen ones
        it did not list (unplugged now), ticked as the connection saved them."""
        if getattr(self, "camera_rows", None) is None or getattr(self, "camera_showing", False):
            return
        self.camera_showing = True  # ticking writes vars["cameras"], which calls this again
        try:
            for child in self.camera_rows.winfo_children():
                child.destroy()
            choice = camdev.choice_of(self._form())
            client = self._resolve_client(self.vars["client"].get())
            without = bool(client) and self._has_camera(client) is False
            listed = self.camera_lists.get(client) if client else None
            asking = client in self.asking_cameras
            every = tk.BooleanVar(value=choice == camdev.ALL)
            box = ttk.Checkbutton(self.camera_rows, text=tr("All cameras (also ones plugged "
                                                            "in later)"),
                                  variable=every, command=lambda: self._camera_tick(
                                      camdev.ALL, every.get()))
            box.pack(anchor="w")
            if without:
                box.configure(state="disabled")
            names = {c["id"]: c["name"] for c in listed or []}
            ids = list(names) + [i for i in (choice if choice != camdev.ALL else [])
                                 if i not in names]
            for cam in ids:
                var = tk.BooleanVar(value=choice == camdev.ALL or cam in choice)
                text = tr("{name} ({id})", name=names[cam] or tr("Unknown camera"), id=cam) \
                    if cam in names else tr("{id} (not plugged in now)", id=cam)
                row = ttk.Checkbutton(self.camera_rows, text=text, variable=var,
                                      command=lambda cam=cam, var=var: self._camera_tick(
                                          cam, var.get()))
                row.pack(anchor="w", padx=(16, 0))
                if without or choice == camdev.ALL:
                    row.configure(state="disabled")
            if without:
                note = tr("This client was built without the camera channel, so it can't "
                          "share a camera.")
            elif asking and listed is None:
                note = tr("Looking for cameras…")
            elif client and client in self.camera_lists and listed is None:
                note = tr("The FreeRDP program this connection uses is too old to share only "
                          "the cameras you tick: update it, or tick \"All cameras\".")
            elif listed == []:
                note = tr("No camera found. Plug one in; it shows up here by itself.")
            else:
                note = ""
            self.camera_state_note.configure(text=note)
        finally:
            self.camera_showing = False

    def _camera_tick(self, camera: str, on: bool):
        """A row ticked or unticked: the saved choice follows. Every camera is one choice;
        unticking it chooses none. The old "camera" field follows (any camera at all)."""
        choice = camdev.choice_of(self._form())
        if camera == camdev.ALL:
            choice = camdev.ALL if on else []
        else:
            ids = [i for i in (choice if choice != camdev.ALL else []) if i != camera]
            choice = ids + [camera] if on else ids
        self.camera_showing = True  # one redraw, after both are written
        try:
            self.vars["cameras"].set(camdev.saved_text(choice))
            self.vars["camera"].set(bool(choice))
        finally:
            self.camera_showing = False
        self._camera_show()

    def _advanced_tab(self, parent):
        f = self._grid(parent)
        self._row(f, 0, tr("Log level"), self._choices(f, "log_level", LOG_LEVELS,
                                                       state="readonly"),
                  "log_level")
        self._row(f, 1, tr("Extra arguments"), ttk.Entry(f, textvariable=self.vars["extra"]), "extra")
        ttk.Label(f, text=tr("e.g.  {example}", example="/scale:140 +auto-reconnect /kbd:layout:0x409"),
                  foreground="gray").grid(row=2, column=1, sticky="w")
        # UDP, off by default: disabled for a client built without it (_udp_state)
        self.udp_box = ttk.Checkbutton(f, text=tr("Use UDP when the server offers it"),
                                       variable=self.vars["udp"])
        self.udp_box.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 2))
        self.marks.append((self.udp_box, {"udp"}))
        self.udp_note = ttk.Label(f, text=udp_line(True), foreground="gray", wraplength=420,
                                  justify="left")
        self.udp_note.grid(row=4, column=1, sticky="w")
        # QUIC, off by default: disabled for a client built without it (_udp_state, as UDP)
        self.quic_box = ttk.Checkbutton(f, text=tr("Use QUIC when the server offers it"),
                                        variable=self.vars["quic"])
        self.quic_box.grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 2))
        self.marks.append((self.quic_box, {"quic"}))
        self.quic_note = ttk.Label(f, text=quic_line(True), foreground="gray", wraplength=420,
                                   justify="left")
        self.quic_note.grid(row=6, column=1, sticky="w")
        # an SSH tunnel or a proxy in Before/after: no QUIC through it (quic_blocked)
        for key in ("pre", "proxy"):
            self.vars[key].trace_add("write", lambda *_: self._udp_state())
        return f

    def _udp_state(self, background: bool = False):
        """The UDP and QUIC boxes for the chosen client: each disabled, with a line that says
        why, when its /buildconfig lists no UDP (no QUIC); enabled with the help line otherwise
        (also while its build is unknown). In the background (Advanced shown) a client not
        asked yet is asked on another thread, and the boxes follow its answer."""
        client = self._resolve_client(self.vars["client"].get())
        if client and client not in self.buildconfigs and background \
                and client not in self.asking_builds:
            self.asking_builds.add(client)
            result = []
            threading.Thread(target=lambda: result.append(client_buildconfig(client)),
                             daemon=True).start()

            def wait():
                if not result:
                    self.after(50, wait)
                    return
                self.asking_builds.discard(client)
                if result[0] is not None:
                    self.buildconfigs[client] = result[0]
                if self.winfo_exists():
                    self._udp_state()
                    self._usb_show()  # greyed out when the client has no USB
                    self._camera_show()  # and when it has no camera channel
                    self._refresh_preview()  # tcp-only or udp, now that the build is known

            wait()
        without = client is not None and self._has_udp(client) is False
        self.udp_box.configure(state="disabled" if without else "normal")
        self.udp_note.configure(text=udp_line(not without))
        without = client is not None and self._has_quic(client) is False
        blocked = None if without else quic_blocked(self._form())
        self.quic_box.configure(state="disabled" if without or blocked else "normal")
        self.quic_note.configure(text=blocked or quic_line(not without))

    def _hooks_tab(self, parent):
        f = self._grid(parent)
        self._row(f, 0, tr("Before connecting"), ttk.Entry(f, textvariable=self.vars["pre"]), "pre")
        self._check(f, 1, tr("Keep it running during the session (don't wait for it to end)"),
                    "pre_async")
        self._check(f, 2, tr("Stop it, and all it started, when the session ends"),
                    "pre_cleanup")
        wait = ttk.Frame(f)
        self._choices(wait, "pre_wait_kind", WAIT_KINDS, state="readonly", width=18).pack(
            side="left", padx=(0, 4))
        ttk.Entry(wait, textvariable=self.vars["pre_wait"]).pack(
            side="left", fill="x", expand=True)
        self._row(f, 3, tr("Then wait until"), wait, "pre_wait_kind", "pre_wait")
        limit = ttk.Frame(f)
        ttk.Entry(limit, textvariable=self.vars["pre_timeout"], width=8).pack(side="left")
        ttk.Label(limit, text=tr("seconds (empty: {timeout} for the wait, no limit on the "
                                 "command)", timeout=WAIT_TIMEOUT),
                  foreground="gray").pack(side="left", padx=(6, 0))
        self._row(f, 4, tr("Give up after"), limit, "pre_timeout")
        self._row(f, 5, tr("Client proxy"), ttk.Entry(f, textvariable=self.vars["proxy"]), "proxy")
        self._row(f, 6, tr("After disconnecting"), ttk.Entry(f, textvariable=self.vars["post"]), "post")
        ttk.Label(f, text=tr(PLACEHOLDERS), foreground="gray").grid(row=7, column=1, sticky="w")
        ttk.Button(f, text=tr("Fill in: SSH tunnel{dots}", dots=GLYPHS["dots"]),
                   command=self._ssh_tunnel).grid(row=8, column=1, sticky="w", pady=(6, 0))
        return f

    def _ssh_tunnel(self):
        """The common case in one step: a SOCKS tunnel through an SSH jump host."""
        jump = simpledialog.askstring(
            NAME, tr("SSH jump host: user@host[:port], or a Host from ~/.ssh/config"),
            parent=self.root)
        if not jump or not jump.strip():
            return
        self.vars["pre"].set("ssh -N -D 127.0.0.1:%L -o ExitOnForwardFailure=yes "
                             f"-o BatchMode=yes {jump.strip()}")
        self.vars["pre_async"].set(True)
        self.vars["pre_cleanup"].set(True)
        self.vars["pre_wait_kind"].set(WAIT_PORT)
        self.vars["pre_wait"].set("127.0.0.1:%L")
        self.vars["proxy"].set("socks5://127.0.0.1:%L")

    # ---- command line -----------------------------------------------------

    def _form(self) -> dict:
        return {k: var.get() for k, var in self.vars.items()}

    def _resolve_client(self, choice: str) -> str:
        """The program to run for a client choice; "" when there is none."""
        return resolve_client(choice, self.clients, self.versions, self.cannot_start)

    def _knows(self, client: str, arg: str) -> bool:
        """False only when the client's own help does not list arg: an older client
        stops on an unknown argument ("Unexpected keyword", exit 23) a second after
        Connect. Unknown is tried; a help that could be read is kept (gather() asks)."""
        text = self.helps.get(client)
        return True if text is None else arg in text

    def _ask_versions(self) -> dict[str, str]:
        """Auto takes the first client that is FreeRDP 3 and starts: a FreeRDP 2
        client must not hide one further down, nor one that cannot start (the
        wheel's, say, on a system without a library it needs) an installed one.
        Only before connecting: _resolve_client runs on every key press, for the
        command preview, and must not start programs. Returns the clients it
        could not tell, with what each said if it did not start, so Connect asks
        none a second time; auto takes the first that started, since unknown is
        not old. Those that did not start are asked again at the next Connect."""
        self.versions, unknown, self.cannot_start = ask_versions(self.clients, self.versions)
        return unknown

    def _gather_args(self, v: dict) -> tuple:
        """gather()'s arguments for the connection v: copies of the window's caches as they
        are now, read on the Tk thread."""
        return (v["client"], list(self.clients), dict(self.versions), dict(self.helps),
                dict(self.cannot_start), (self.winfo_screenwidth(), self.winfo_screenheight()),
                dict(self.buildconfigs), bool(camdev.choice_of(v)))

    def _take(self, asked: dict):
        """Keep what gather() learnt: the versions it could tell, the clients Auto passed
        over this time, a /help that could be read."""
        self.versions.update(asked["versions"])
        if asked["auto"]:
            self.cannot_start = dict(asked["cannot_start"])
        if asked["client"] and asked["help"] is not None:
            self.helps[asked["client"]] = asked["help"]
            self._camera_show()
        if asked["client"] and asked.get("buildconfig") is not None:
            self.buildconfigs[asked["client"]] = asked["buildconfig"]
            self._udp_state()
            self._usb_show()
            self._camera_show()

    def _has_camera(self, client: str) -> bool | None:
        """Whether the client has the camera channel, by its /buildconfig; None when that
        could not be read. Unknown is NOT tried, unlike _knows: a client without the
        channel given /dvc:rdpecam fails to connect ("Failed to load channel rdpecam",
        then ERRCONNECT_POST_CONNECT_FAILED; seen with FreeRDP 20261127.3)."""
        text = self.buildconfigs.get(client)
        return None if text is None else CAMERA_BUILT in text

    def _has_usb(self, client: str) -> bool | None:
        """Whether the client has USB (urbdrc), by its /buildconfig; None when that could not
        be read. Unknown is not tried, as for the camera: a client without the channel given
        /usb does not connect."""
        text = self.buildconfigs.get(client)
        return None if text is None else USB_BUILT in text

    def _has_usbip(self, client: str) -> bool | None:
        """Whether the client has urbdrc's usbip backend (usbipd-win), by its /buildconfig."""
        text = self.buildconfigs.get(client)
        return None if text is None else USBIP_BUILT in text

    def _usbip_ids(self, v: dict, client: str) -> list[str] | None:
        """The chosen devices to lend through usbipd-win, None for the usual way (libusb):
        Windows only, a client with the backend, at least one chosen device shared."""
        if not IS_WIN or self._has_usbip(client) is not True:
            return None
        return usbdev.usbip_ids(usbdev.parse_ids(v["usb"]),
                                getattr(self, "usb_devices", [])) or None

    def _has_udp(self, client: str) -> bool | None:
        """Whether the client was built with UDP, by its /buildconfig; None when that could
        not be read (it then gets no /multitransport at all: a client without UDP refuses a
        value there)."""
        return built_with_udp(self.buildconfigs.get(client))

    def _has_quic(self, client: str) -> bool | None:
        """Whether the client was built with QUIC, by its /buildconfig; None when that could
        not be read (it then gets no /quic: a client without QUIC stops on it)."""
        return built_with_quic(self.buildconfigs.get(client))

    def _command_text(self) -> str:
        v = self._form()
        client = self._resolve_client(v["client"]) or tr("<no client found>")
        try:
            # as Connect: the camera and /usb only when the build lists them (unknown is not
            # tried: a client without the channel, given its argument, does not connect)
            args = build_args(v, HIDDEN if self.password.get() else "",
                              server_stats=self._knows(client, SERVER_STATS_ARG),
                              camera=self._has_camera(client) is True,
                              udp=self._has_udp(client) is True,
                              usb=self._has_usb(client) is True,
                              usbip=self._usbip_ids(v, client),
                              camera_pick=self._camera_pick(client) is True,
                              screens=self._screens_arg(self._memory_name(), v, client),
                              quic=self._has_quic(client) is True and not quic_blocked(v))
        except ValueError as e:  # unbalanced quotes in the extra arguments
            return tr("error in extra arguments: {error}", error=e)
        return join_command([client, *args])

    def _refresh_preview(self):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", self._command_text())
        self.preview.configure(state="disabled")

    def _copy_command(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self._command_text())
        self._log("command copied (password hidden)")

    # ---- sessions ---------------------------------------------------------

    def _connect(self):
        names = self._selected_names()
        if len(names) > 1:  # several saved connections: start each one as saved, in turn
            def one(i: int):
                if i < len(names):
                    self._launch_soon(names[i], self.saved[names[i]],
                                      self.passwords.get(names[i]),
                                      lambda started: started and one(i + 1))
            one(0)
            return
        name = self.name.get().strip() or self.vars["host"].get().strip()
        typed, v = self.password.get(), self._form()

        def started(ok: bool):
            if ok and typed:
                if typed != self.passwords.get(name) and v["remember_password"]:
                    self._store_password(v, typed)  # a new one, typed into the form
                self.passwords[name] = typed
                if name == self.current:  # kept now, as a Save would have kept it
                    self.original["password"] = typed
                    self._refresh_changes()

        self._launch_soon(name, v, typed or self.passwords.get(name), started)

    def _launch_soon(self, name: str, v: dict, password: str | None, then=None):
        """Connect from the window: gather() on another thread, so the window never
        freezes while the client programs start, then _launch with its answers and
        then(started). Connect clicked again meanwhile for the same name does nothing."""
        if name in self.asking:
            return
        self.asking.add(name)
        v = {**FIELDS, **v}
        result = []
        caches = self._gather_args(v)

        def ask():
            try:
                result.append(gather(*caches))
            except Exception as e:  # noqa: BLE001 - said in the log, never a dead thread
                result.append(e)

        threading.Thread(target=ask, daemon=True).start()

        def wait():
            if not result:
                self.after(50, wait)
                return
            self.asking.discard(name)
            if isinstance(result[0], Exception):
                self._log(f"{name}: could not ask the client: {result[0]}")
                started = False
            else:
                started = self._launch(name, v, password, result[0])
            if then:
                then(started)

        wait()

    def _launch(self, name: str, v: dict, password: str | None,
                asked: dict | None = None) -> bool:
        """Start one client; False when it did not start and the user was told why.

        asked: gather()'s answers; without them it asks here, on this thread (the
        window's Connect asks on another, _launch_soon). Without a password: the one
        saved in the system keyring, else ask. The keyring is read in the background,
        so then True means the client is on its way, not that it started.
        """
        v = {**FIELDS, **v}
        if asked is None:
            asked = gather(*self._gather_args(v))
        self._take(asked)
        unknown, client = asked["unknown"], asked["client"]
        if not client:
            messagebox.showerror(NAME, tr("{name}: no FreeRDP SDL client found. Install FreeRDP 3 "
                                         "with its SDL client, or choose one under Connection "
                                         "{arrow} Client.", name=name, arrow=GLYPHS["arrow"]))
            return False
        if client not in self.versions:
            error = unknown.get(client, "")
            if error:  # it cannot start at all, such as a library it lacks
                messagebox.showerror(NAME, tr("{name}: {client} did not start:\n{error}",
                                             name=name, client=client, error=error))
                return False
            # tried anyway: a FreeRDP 2 client then fails on /args-from:stdin, in its
            # own words in the log, and the next Connect asks again
            self._log(f"{name}: could not tell {client}'s version; trying it "
                      "(RDP Kit Client needs FreeRDP 3)")
        if self.versions.get(client, 3) < 3:
            messagebox.showerror(NAME, tr("{name}: {client} is not a FreeRDP 3 client. RDP Kit Client "
                                         "passes the password on standard input "
                                         "(/args-from:stdin), which needs FreeRDP 3.",
                                         name=name, client=client))
            return False
        if not v["host"].strip():
            messagebox.showerror(NAME, tr("Enter a host to connect to."))
            return False
        if v["stats"] and not self._knows(client, STATS_ARG):
            messagebox.showerror(NAME, tr("{name}: {client} has no live stats. Untick Display "
                                         "{arrow} Show live stats, or pick the bundled client.",
                                         name=name, client=client, arrow=GLYPHS["arrow"])
                                 if BUNDLED.is_file() else
                                 tr("{name}: {client} has no live stats. Untick Display "
                                    "{arrow} Show live stats, or pick a newer client.",
                                    name=name, client=client, arrow=GLYPHS["arrow"]))
            return False
        chosen = camdev.choice_of(v)
        if chosen and self._has_camera(client) is None:
            # given the camera, a client without the channel would not connect at all
            self._log(f"{name}: could not tell whether {client} has the camera channel "
                      "(no answer to /buildconfig); connecting without the camera")
        elif chosen and self._has_camera(client) is False:
            # without the channel the client would get an argument it cannot use
            self._log(f"{name}: {client} has no camera channel (FreeRDP {CAMERA_SINCE} and "
                      "newer); connecting without the camera")
        elif chosen == camdev.ALL:
            self._log(f"{name}: cameras: every camera ({camdev.CHANNEL_ARG})")
        elif chosen and self._camera_pick(client) is not True:
            # an older client ignores device:<id> and would announce every camera: the
            # chosen ones are honoured or refused, never widened to all
            self._log(f"{name}: cameras: {len(chosen)} chosen, but {client} cannot choose "
                      f"cameras (no {camdev.LIST_ARG} in its help); connecting without the "
                      "camera")
        elif chosen:
            self._log(f"{name}: cameras: {len(chosen)} chosen ({', '.join(chosen)})")
        if usbdev.parse_ids(v["usb"]) and self._has_usb(client) is None:
            self._log(f"{name}: could not tell whether {client} has USB (no answer to "
                      "/buildconfig); connecting without the USB devices")
        elif usbdev.parse_ids(v["usb"]) and self._has_usb(client) is False:
            self._log(f"{name}: {client} was built without USB; connecting without the USB "
                      "devices")
        if v["udp"] and self._has_udp(client) is None:
            self._log(f"{name}: could not tell whether {client} has UDP (no answer to "
                      "/buildconfig); connecting without /multitransport")
        elif v["udp"] and self._has_udp(client) is False:
            self._log(f"{name}: {client} was built without UDP; connecting over TCP")
        if v["quic"] and self._has_quic(client) is None:
            self._log(f"{name}: could not tell whether {client} has QUIC (no answer to "
                      "/buildconfig); connecting without /quic")
        elif v["quic"] and self._has_quic(client) is False:
            self._log(f"{name}: {client} was built without QUIC; connecting over TCP")
        elif v["quic"] and (blocked := quic_blocked(v)):
            self._log(f"{name}: {blocked} Connecting over TCP")
        if v["stats"] and not self._knows(client, SERVER_STATS_ARG):
            # the overlay without the server's rows: the client would stop on the argument
            self._log(f"{name}: {client} has no {SERVER_STATS_ARG} (FreeRDP 20261121.5 and "
                      "newer); live stats without the server's rows")
        if codec_first_args(v) and not self._knows(client, CODEC_FIRST):
            messagebox.showerror(NAME, tr("{name}: {client} cannot choose its video decoder. Set "
                                         "Display {arrow} Video decoding to Hardware first and "
                                         "its GPU to Automatic, or pick the bundled client.",
                                         name=name, client=client, arrow=GLYPHS["arrow"])
                                 if BUNDLED.is_file() else
                                 tr("{name}: {client} cannot choose its video decoder. Set "
                                    "Display {arrow} Video decoding to Hardware first and "
                                    "its GPU to Automatic, or pick a newer client.",
                                    name=name, client=client, arrow=GLYPHS["arrow"]))
            return False
        if v["hidpi"] == SCALE and not scale_ok(v["hidpi_scale"]):
            messagebox.showerror(NAME, tr("{name}: the HiDPI scale is a whole number from 50 to "
                                         "400.", name=name))
            return False
        if hidpi_args(v) and not self._knows(client, SDL_HIDPI):
            # its windows ask for every pixel, as Pixels does; it would stop on the argument
            self._log(f"{name}: {client} has no {SDL_HIDPI} (FreeRDP 20261123.4 and newer); "
                      "connecting without the HiDPI settings")
            v = {**v, "hidpi": FOLLOW_OS, "hidpi_monitors": ""}
        if (v["gfx"] not in (codec_list.DEFAULT_SETTING, codec_list.OFF_SETTING)
                and not self._knows(client, codec_list.STRICT_HELP)):
            # an older client can't keep a list (no +gfx-codec-strict, nor HEVC's bit depth):
            # refused, never connected without it (the owner, 2026-12-02: "once specified, no
            # fallback"); Default order names nothing and still connects
            messagebox.showerror(NAME, tr("{name}: {client} is too old to keep the codec list "
                                         "you chose (FreeRDP 20261201.1 and newer can), so it "
                                         "did not connect: a list you choose is never swapped "
                                         "for another codec. Update the client, or choose "
                                         "Default order to let the server choose.",
                                         name=name, client=client))
            return False
        if asked["no_monitor"]:
            messagebox.showerror(NAME, tr("{name}: this desktop has no monitor right now (its "
                                         "screen is 0x0), so the client has nowhere to show "
                                         "the remote desktop. Connect again once a monitor "
                                         "or a remote session is attached.", name=name))
            return False
        if password is not None or not v["user"].strip():
            return self._start(name, v, client, password)
        if not v["remember_password"] or self.keyring_problem:
            return self._ask_and_start(name, v, client)
        if name not in self.reading:  # not twice when Connect is clicked again meanwhile
            self.reading.add(name)
            self.keyring.run(functools.partial(credentials.load, v),
                             lambda found, error: self._loaded(name, v, client, found, error))
        return True

    def _loaded(self, name: str, v: dict, client: str, password: str | None, error):
        """The keyring answered: connect with the saved password, or ask for one."""
        self.reading.discard(name)
        if error:
            self._log(f"{name}: cannot read the saved password: {error}")
        if password is None:
            self._ask_and_start(name, v, client)
            return
        self.passwords[name] = password  # read the keyring once per window
        self._start(name, v, client, password)

    def _ask_and_start(self, name: str, v: dict, client: str) -> bool:
        password = self._ask_password(name, v, tr("Password for {user} on {name}",
                                                       user=v["user"], name=name))
        return password is not None and self._start(name, v, client, password)

    def _start(self, name: str, v: dict, client: str, password: str | None) -> bool:
        values = {"h": v["host"].strip(), "p": v["port"].strip() or "3389",
                  "u": v["user"].strip(), "L": str(free_port()), "%": "%"}
        try:
            server_stats = self._knows(client, SERVER_STATS_ARG)
            has_camera = self._has_camera(client)
            camera = has_camera is True
            udp = self._has_udp(client) is True
            quic = self._has_quic(client) is True and not quic_blocked(v)
            usb = self._has_usb(client) is True
            usbip = self._usbip_ids(v, client)
            pick = self._camera_pick(client) is True
            screens = self._screens_arg(name, v, client, log=True)
            args = build_args(v, password or "", values, server_stats, camera, udp, usb, usbip,
                              camera_pick=pick, screens=screens, quic=quic)
        except ValueError as e:
            messagebox.showerror(NAME, tr("{name}: extra arguments: {error}", name=name, error=e))
            return False
        if any("\n" in a or "\r" in a for a in args):
            messagebox.showerror(NAME, tr("{name}: values must not contain line breaks.", name=name))
            return False

        shown = build_args(v, HIDDEN if password else "", values, server_stats, camera, udp, usb,
                           usbip, camera_pick=pick, screens=screens, quic=quic)
        notes = [f"started: {join_command([client, *shown])}"]
        named = shared_folders.drive_args(
            shared_folders.with_legacy(shared_folders.parse(v["folders"]), v["drive"]))[1]
        if named:
            # where they show up: our shadow server mounts each one in the session's home
            notes.append("shared folders: " + "; ".join(f"{name} = {path}" for name, path in named)
                         + " (on the kit's Linux server: ~/RemoteDrives/<name>; other servers "
                         "show them their own way)")
        if usbip:
            # one USB backend per connection: the chosen devices usbipd-win doesn't share stay
            left = [i for i in usbdev.parse_ids(v["usb"]) if i not in usbip]
            if left:
                notes.append(f"USB: lent through usbipd-win: {', '.join(usbip)}; not lent "
                             f"(not shared by usbipd-win): {', '.join(left)}")
        argv, env, lent = [client, "/args-from:stdin"], None, []
        devices = {d["id"]: d for d in getattr(self, "usb_devices", [])}
        if usbip:
            lent = [(i, devices.get(i, {}).get("name") or i) for i in usbip]
        held = [devices[i] for i in usbdev.parse_ids(v["usb"])
                if usb and IS_MAC and devices.get(i, {}).get("held")]
        if held:  # a device a macOS driver holds: only the client as root can take it
            device = ", ".join(d["name"] or d["id"] for d in held)
            if not ask_choice(self.root, tr(
                    "{device} is held by a macOS driver. To use it in the remote session, RDP "
                    "Kit Client must run this connection as administrator (root): the whole "
                    "client, its network code included, then runs with full rights on this Mac. "
                    "Run as administrator? macOS will ask for your password.", device=device),
                    tr("Run as administrator"), tr("Cancel")):
                self._log(f"{name}: not connected: not run as administrator ({device})")
                return False
            argv, env = self._as_administrator(argv, device)
            notes.append(f"USB: this connection runs as administrator (sudo) for {device}")
        stdin = "".join(a + "\n" for a in args)
        session = Session(name, v, values, argv, stdin, notes, self.output, env, lent)
        self.sessions.append(session)
        self.running_list.insert("end", session.label)
        chosen = camdev.choice_of(v)
        if chosen and not camera:  # asked for, but this client cannot share one
            session.no_camera = True
            self._relabel(session)
            if has_camera is False:  # known to lack it; unknown: the log says why
                self.camera_session = session
                self.camera_note.configure(text=tr(
                    "{session}: no camera (this client cannot share one; it needs FreeRDP "
                    "{version} or newer)", session=session.label, version=CAMERA_SINCE))
        elif chosen and chosen != camdev.ALL and not pick:  # chosen cameras, a client that
            session.no_camera = True                           # would share every one
            self._relabel(session)
            self.camera_session = session
            self.camera_note.configure(text=tr(
                "{session}: no camera (its FreeRDP program is too old to share only the "
                "cameras you ticked; update it, or tick \"All cameras\")", session=session.label))
        if v["stats"] and not server_stats:  # where the overlay's server rows would be
            session.no_server_rows = True
            self._relabel(session)
            self.rows_session = session
            self.rows_note.configure(text=tr(
                "{session}: live stats without the server's rows; they need FreeRDP "
                "20261121.5 or newer", session=session.label))
        return True

    def _as_administrator(self, argv: list[str], device: str) -> tuple[list[str], dict]:
        """macOS: argv run as root by sudo, its password asked by a dialog (sudo -A: our
        askpass, macOS's own dialog through osascript; nothing kept). -H: root's own home, so
        no file of root's lands in this user's. Disconnect still works: sudo passes the
        signal on to the client."""
        askpass = self.settings_file.parent / "sudo-askpass.sh"
        askpass.parent.mkdir(parents=True, exist_ok=True)
        askpass.write_text(MAC_ASKPASS, encoding="utf-8")
        askpass.chmod(0o700)
        prompt = tr("RDP Kit Client needs your Mac password to run this connection as "
                    "administrator, so it can share {device}.", device=device).replace(
            "%", "%%")  # sudo -p expands %u, %h
        return ([SUDO, "-A", "-H", "-p", prompt, "--", *argv],
                {**os.environ, "SUDO_ASKPASS": str(askpass)})

    def _ask_password(self, name: str, v: dict, prompt: str) -> str | None:
        """Ask for the password of v, and save it if the box is left ticked."""
        answer = ask_password(self.root, prompt, v["remember_password"],
                              self.keyring_problem or "")
        if answer is None:
            return None
        password, remember = answer
        self.passwords[name] = password
        self._set_remember(name, remember)
        if remember:
            self._store_password(v, password)
        return password

    def _rejected(self, session: Session):
        """The server turned the password down: ask for another one and connect again."""
        name, v = session.name, session.v
        self.passwords.pop(name, None)  # neither memory nor the keyring has the right one
        if not v["user"].strip():
            return
        self._log(f"{name}: the server did not accept the password")
        password = self._ask_password(
            name, {**v, "remember_password": self._remembers(name, v)},
            tr("The server did not accept the password for {user} on {name}.\nTry another one:",
               user=v["user"], name=name))
        if password is not None:
            self._launch(name, v, password)

    def _refused(self, session: Session):
        """The server refused the login: say what to check, then show that connection
        with the cursor in its user name, where the fix most often is. No password
        box and no new try: the same login would be refused again."""
        name = session.name
        self.passwords.pop(name, None)  # the next try reads the keyring or asks again
        self._log(f"{name}: the server refused the login")
        messagebox.showerror(NAME, f"{name}\n\n{tr(i18n.REFUSED_LOGIN)}")
        if name in self.saved and name != self.current and self._may_leave():
            self.current = name
            self._fill(name, self.saved[name], self.passwords.get(name, ""))
            self._select_current()
        if name in (self.current, self.name.get()):  # in the form, saved or not
            self.user_entry.focus_set()
            self.user_entry.icursor("end")

    def _remembers(self, name: str, v: dict) -> bool:
        """The remember box of a connection as it is now, which the dialog may have changed."""
        return self.saved.get(name, v).get("remember_password", v["remember_password"])

    def _disconnect(self):
        for index in self.running_list.curselection():
            self.sessions[index].stop()

    def _drain_output(self):
        try:
            while True:
                session, line = self.output.get_nowait()
                if line is not None:
                    self._log(line, session)
                    if (decoder := decoder_of(line)) and session in self.sessions:
                        self._show_decoder(session, *decoder)
                    if (hidpi := hidpi_of(line)) and session in self.sessions:
                        self._show_hidpi(session, *hidpi)
                    if (transport := transport_of(line)) and session in self.sessions:
                        self._show_transport(session, *transport)
                    if said := srvmem.read_line(line):
                        self._remember(session, *said)
                elif session in self.sessions:
                    index = self.sessions.index(session)
                    self.sessions.pop(index)
                    self.running_list.delete(index)
                    if self.decoder_session is session:
                        self.decoder_session = None
                        self.decoder_note.configure(text="")
                    if self.rows_session is session:
                        self.rows_session = None
                        self.rows_note.configure(text="")
                    if self.camera_session is session:
                        self.camera_session = None
                        self.camera_note.configure(text="")
                    if self.hidpi_session is session:
                        self.hidpi_session = None
                        self.hidpi_live.configure(text="")
                    if self.transport_session is session:
                        self.transport_session = None
                        self.transport_note.configure(text="")
                    if session.code in BAD_PASSWORD and not session.stopping:
                        self.after_idle(self._rejected, session)
                    elif session.code in REFUSED_LOGIN and not session.stopping:
                        self.after_idle(self._refused, session)
        except queue.Empty:
            pass
        for done in self.keyring.finished():
            self.after_idle(done)  # not here: a password dialog would hold up the output
        self.after(100, self._drain_output)

    def _show_decoder(self, session: Session, hardware: bool, name: str):
        """The live view of the decoder: its kind beside the session in Running, and
        the whole of it under the list."""
        session.decoding = tr("hardware") if hardware else tr("software")
        self._relabel(session)
        self.decoder_session = session
        self.decoder_note.configure(
            text=tr("{session}: hardware decoding on {gpu}", session=session.label, gpu=name)
            if hardware else
            tr("{session}: software decoding ({decoder})", session=session.label, decoder=name))

    def _show_transport(self, session: Session, quic: bool, where: str, seconds: str):
        """QUIC or TCP beside the session in Running, and the whole of it under the list: the
        user asked for QUIC, so a fallback to TCP is said, with why."""
        session.transport = "QUIC" if quic else tr("TCP (no QUIC answer)")
        self._relabel(session)
        self.transport_session = session
        self.transport_note.configure(text=tr(
            "{session}: connected over QUIC ({detail})", session=session.label, detail=where)
            if quic else tr(
            "{session}: over TCP: QUIC got no answer at {where} in {seconds} s. If this was the "
            "first connection since the server started, the next one can use QUIC; otherwise the "
            "server doesn't offer QUIC here (its doctor shows it).",
            session=session.label, where=where, seconds=seconds))

    def _show_hidpi(self, session: Session, display: str, mode: str, rest: str):
        """The live view of HiDPI: each monitor's mode beside the session in Running (one
        word when they agree), and the whole of it under the list. A monitor keeps the mode
        of the last layout sent for it."""
        session.hidpi[display] = (mode, rest)
        self._relabel(session)
        self.hidpi_session = session
        self.hidpi_live.configure(text=tr(
            "{session}: HiDPI {monitors}", session=session.label,
            monitors="; ".join(f"{i} {m} ({r})" for i, (m, r) in sorted(
                session.hidpi.items(), key=lambda item: int(item[0])))))

    def _relabel(self, session: Session):
        """A session's line in Running: its name, then what it said of its decoder and of
        its monitors' HiDPI modes, and "no server rows" for live stats without them."""
        monitors = sorted(session.hidpi.items(), key=lambda item: int(item[0]))
        modes = {mode for _, (mode, _) in monitors}
        hidpi = modes.pop() if len(modes) == 1 else ", ".join(f"{i} {m}" for i, (m, _) in monitors)
        index = self.sessions.index(session)
        picked = index in self.running_list.curselection()
        self.running_list.delete(index)
        self.running_list.insert(index, f" {GLYPHS['dot']} ".join(
            part for part in (session.label, session.transport, session.decoding, hidpi,
                              tr("no server rows") if session.no_server_rows else "",
                              tr("no camera") if session.no_camera else "") if part))
        if picked:
            self.running_list.selection_set(index)

    def _log(self, text: str, session: Session | None = None):
        prefix = f"[{session.label}] " if session else ""
        at_end = self.log.yview()[1] >= 0.999
        self.log.insert("end", prefix + text + "\n")
        if at_end:
            self.log.see("end")

    def _quit(self):
        if not self._may_leave():
            return
        running = self.sessions
        if running and not messagebox.askyesno(
                NAME, tr("{count} session(s) still running. Close them and quit?", count=len(running))):
            return
        for s in running:  # their after commands do not run: the window is going away
            s.stop()
            s.stop_helper()
        self.keyring.close(timeout=3)  # let a password being saved get there
        self.root.destroy()

    # ---- saved connections ------------------------------------------------

    def _load_saved(self) -> dict:
        try:
            data = json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        for name, v in data.items():
            client = v.get("client", "")
            v["client"] = saved_client(client)
            if v["client"] != client and is_bundled(client) and not is_ours(client):
                self.load_notes.append(
                    f"'{name}': its client {client} came with another RDP Kit Client or freerdp-tk; it uses "
                    f"auto now, this RDP Kit Client's own client (saved at the next Save)")
        return data

    def _write_saved(self, refresh: bool = True):
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_text(json.dumps(self.saved, indent=2), encoding="utf-8")
        if refresh:
            self._refresh_saved()

    def _refresh_saved(self):
        needle = self.filter.get().strip().lower()
        self.visible = [n for n in sorted(self.saved, key=str.lower)
                        if needle in n.lower() or needle in self.saved[n].get("host", "").lower()]
        self.saved_list.delete(0, "end")
        for name in self.visible:
            self.saved_list.insert("end", name)
        self._select_current()
        self._refresh_changes()

    def _select_current(self):
        self.saved_list.selection_clear(0, "end")
        if self.current in self.visible:
            self.saved_list.selection_set(self.visible.index(self.current))
        self._update_connect_label()

    def _selected_names(self) -> list[str]:
        return [self.visible[i] for i in self.saved_list.curselection()]

    def _update_connect_label(self):
        count = len(self._selected_names())
        self.connect_button.configure(text=tr("Connect {count}", count=count) if count > 1
                                      else tr("Connect"))

    def _values(self) -> dict:
        """The whole form: the password counts too, a Save would keep it."""
        return {"name": self.name.get(), "password": self.password.get(), **self._form()}

    def _changed(self) -> set[str]:
        return {k for k, v in self._values().items() if v != self.original[k]}

    def _refresh_changes(self):
        """Light up what differs from the saved connection: the label of each field, the
        tab it is on (it may be out of sight), the connection in the list, and a count."""
        changed = self._changed()
        lit = [widget for widget, keys in self.marks if keys & changed]
        for widget, _ in self.marks:
            style = f"Changed.{widget.winfo_class()}" if widget in lit else ""
            if widget.cget("style") != style:
                widget.configure(style=style)
        for tab, title in self.tab_titles.items():
            self.tabs.tab(tab.tab_page,
                          text=f"{title} *" if any(w.master is tab for w in lit) else title)
        for i, name in enumerate(self.visible):
            dirty = changed and name == self.current
            self.saved_list.itemconfigure(i, foreground=CHANGED if dirty else "",
                                          selectbackground=CHANGED if dirty else "",
                                          selectforeground="white" if dirty else "")
        if changed:
            note = (tr("{count} unsaved changes", count=len(changed)) if len(changed) > 1
                    else tr("1 unsaved change"))
        else:
            note = tr("Not saved yet") if self.current is None and self.name.get() else ""
        self.change_note.configure(text=note)
        self.reset_button.state(["!disabled" if changed else "disabled"])

    def _may_leave(self) -> bool:
        """Whether the form may stop showing this connection; asks when that loses changes."""
        changed = self._changed()
        if not changed:
            return True
        labels = [widget.cget("text") for widget, keys in self.marks if keys & changed]
        answer = ask_unsaved(self.root, tr("Save the changes to {name}?", name=self.current)
                             if self.current else tr("Save this new connection?"), labels)
        return self._save() if answer == "save" else answer == "discard"

    def _fill(self, name: str, data: dict, password: str):
        """Put a connection in the form; it is what the form now counts changes from."""
        self.name.set(name)
        for key, default in FIELDS.items():
            self.vars[key].set(data.get(key, default))
        # the old single "drive" folder moves into the list, ticked (saved so on the next Save)
        if self.vars["drive"].get().strip():
            self.vars["folders"].set(shared_folders.format(shared_folders.with_legacy(
                shared_folders.parse(self.vars["folders"].get()), self.vars["drive"].get())))
            self.vars["drive"].set("")
        self.password.set(password)
        self.original = self._values()
        self._refresh_changes()

    def _on_select(self):
        names = self._selected_names()
        self._update_connect_label()
        if len(names) != 1 or names[0] == self.current:
            return  # the one in the form: clicking it again must not undo the edits
        if self._may_leave():
            self.current = names[0]
            self._fill(self.current, self.saved[self.current],
                       self.passwords.get(self.current, ""))
        self._select_current()  # the one that stayed, after Cancel

    def _new(self):
        if self._may_leave():
            self.current = None
            self._fill("", {}, "")
            self._select_current()

    def _copy(self):
        """A new connection from the form as it stands. Nothing is lost, so nothing is asked:
        changes go along, the connection they came from stays as saved, and the changes
        still show, against that connection."""
        base = self.name.get().strip() or self.vars["host"].get().strip()
        if not base:
            return
        name, n = f"{base} copy", 1
        while name in self.saved:
            n += 1
            name = f"{base} copy {n}"
        self.current = None
        self.original["name"] = name
        self.name.set(name)
        self._select_current()

    def _reset(self):
        self._fill(self.original["name"], self.original, self.original["password"])

    def _save(self) -> bool:
        name = self.name.get().strip() or self.vars["host"].get().strip()
        if not name:
            messagebox.showerror(NAME, tr("Enter a name or a host first."))
            return False
        client = saved_client(self.vars["client"].get())
        if self.vars["client"].get() != client:  # the form shows what is saved
            self.vars["client"].set(client)
        old, v = self.saved.get(name), self._form()
        self.saved[name] = v
        self.current = name
        self.name.set(name)
        if self.password.get():
            self.passwords[name] = self.password.get()
        self.original = self._values()
        self._write_saved()
        if old and (credentials.key(old) != credentials.key(v) or not v["remember_password"]):
            self._release_password(old)  # it logs in elsewhere now, or is not to be kept
        password = self.passwords.get(name)
        if v["remember_password"] and password:
            self._store_password(v, password)
        self._log(f"saved '{name}' to {self.store}")
        return True

    def _delete(self):
        names = self._selected_names()
        if names and messagebox.askyesno(NAME, tr("Delete {names}?", names=", ".join(names))):
            gone = [self.saved.pop(name) for name in names if name in self.saved]
            for name in names:
                self.passwords.pop(name, None)
                self.memory.forget(name)  # what its server said goes with it
            if self.current in names:  # gone: the form must not look like it is still saved
                self.current = None
                self._fill("", {}, "")
            self._write_saved()
            for v in gone:
                self._release_password(v)

    # ---- the system keyring -----------------------------------------------

    def _keyring_checked(self, problem: str):
        self.keyring_problem = problem
        if problem:
            self._log(f"passwords are not saved: {problem}")
            for widget in (self.forget, self.remember):
                widget.state(["disabled"])
            self.no_keyring.grid(row=8, column=1, sticky="w")

    def _store_password(self, v: dict, password: str):
        """Save the password of v in the background; a warning says when that fails."""
        k = credentials.key(v)
        if self.keyring_problem or not k:
            return

        def done(_, error):
            if error:
                messagebox.showwarning(NAME, tr("The password was not saved.\n\n{error}", error=error))
            else:
                self._log(f"saved the password of {k[1]} on {v['host'].strip()} "
                          "in the system keyring")

        self.keyring.run(functools.partial(credentials.save, dict(v), password), done)

    def _forget(self, v: dict, done=None):
        """Remove the saved password of v in the background; then done(), if it worked."""
        def finished(_, error):
            if error:
                self._log(f"cannot remove the saved password: {error}")
            elif done:
                done()

        self.keyring.run(functools.partial(credentials.forget, dict(v)), finished)

    def _release_password(self, v: dict):
        """Forget the saved password of a connection that is gone or changed, unless
        another saved connection still uses the same one."""
        v = {**FIELDS, **v}
        k = credentials.key(v)
        if not v["remember_password"] or not k or self.keyring_problem:
            return
        if not any(credentials.key(other) == k and {**FIELDS, **other}["remember_password"]
                   for other in self.saved.values()):
            self._forget(v)

    def _forget_password(self):
        """The Forget button: remove the saved password of the account in the form."""
        v = self._form()
        if not credentials.key(v):
            messagebox.showerror(NAME, tr("Enter the host and the user whose password to forget."))
            return
        self.original["password"] = ""
        self.password.set("")
        self.passwords.pop(self.name.get().strip() or v["host"].strip(), None)
        self._forget(v, lambda: self._log(f"forgot the saved password of {credentials.key(v)[1]} "
                                          f"on {v['host'].strip()}"))

    def _set_remember(self, name: str, remember: bool):
        """Keep the remember box of a connection as the password dialog left it."""
        if name == self.current:
            self.original["remember_password"] = remember
        if self.name.get().strip() == name:
            self.vars["remember_password"].set(remember)
        saved = self.saved.get(name)
        if saved is not None and saved.get("remember_password", True) != remember:
            saved["remember_password"] = remember
            self._write_saved(refresh=False)  # keep the selection, mid-connect

    # ---- file pickers -----------------------------------------------------

    def _browse_client(self):
        path = filedialog.askopenfilename(title=tr("FreeRDP client"))
        if path:
            self.vars["client"].set(path)

    def _pick_monitors(self):
        """List…: ask the client which monitors it sees, then tick the ones to use and
        give any its own HiDPI setting."""
        client = self._resolve_client(self.vars["client"].get())
        if not client:
            messagebox.showerror(NAME, tr("No FreeRDP SDL client found to list the monitors."))
            return
        result = []
        thread = threading.Thread(target=lambda: result.append(list_monitors(client)),
                                  daemon=True)  # SDL can take a while to start
        thread.start()
        self.list_monitors.state(["disabled"])

        def wait():
            if thread.is_alive():
                self.after(50, wait)
                return
            self.list_monitors.state(["!disabled"])
            monitors, output = result[0]
            if not monitors:
                self._log(f"{client} /list:monitor: {output or 'no output'}")
                messagebox.showerror(NAME, tr("The client found no monitors (the log has its "
                                             "output)."))
                return
            chosen = re.findall(r"\d+", self.vars["monitors"].get())
            own = hidpi_own(self.vars["hidpi_monitors"].get())
            picked = pick_monitors(self.root, add_os_scales(monitors), chosen, own)
            if picked is not None:
                self.vars["monitors"].set(",".join(picked[0]))
                self.vars["hidpi_monitors"].set(",".join(f"{i}:{setting}"
                                                         for i, setting in picked[1].items()))

        wait()



def main():
    move_client_hotkeys()
    set_dpi_awareness()  # Windows, before Tk reads the DPI
    root = tk.Tk()
    match_tk_scaling(root)
    root.title(f"{NAME} {__version__}")  # not "FreeRDP": the session window's ("FreeRDP: host")
    root.minsize(760, 640)
    follow_dpi(root)  # Windows: a monitor of another scale, or the scale changed
    style = ttk.Style(root)
    if not (IS_WIN or IS_MAC) and "clam" in style.theme_names():
        style.theme_use("clam")  # the default X11 theme looks dated
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
