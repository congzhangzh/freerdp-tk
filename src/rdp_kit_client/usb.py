"""The USB devices this computer could share with the remote desktop (FreeRDP's /usb:id).

Each device is listed by the system's own name for it and a kind (storage, printer...).
Never offered, so they can't be taken away by a slip: hubs, every keyboard and mouse (a USB
HID boot interface, or on Linux any HID that Linux uses as a pointer or keyboard: the ones the
computer is driven with), and the disk the system started from. Linux reads sysfs; macOS asks system_profiler; Windows asks
SetupAPI (usb_windows.py), and a device there opens only once it has the WinUSB driver (Zadig).

A device is saved per connection as "vvvv:pppp" (vendor:product, hex), so the same device
is found again on any port; FreeRDP then takes every plugged-in device with that id.
"""

import json
import os
import plistlib
import re
import subprocess
import sys

ID = re.compile(r"^[0-9a-f]{4}:[0-9a-f]{4}$")

# the kinds a row shows, in English (the window translates them)
STORAGE, PRINTER, SECURITY_KEY, SERIAL, CAMERA, AUDIO, PHONE, OTHER = (
    "storage", "printer", "security key", "serial adapter", "camera", "audio", "phone",
    "other")
KINDS = (STORAGE, PRINTER, SECURITY_KEY, SERIAL, CAMERA, AUDIO, PHONE, OTHER)

HUB, HID, BOOT_SUBCLASS, KEYBOARD, MOUSE = 0x09, 0x03, 0x01, 0x01, 0x02


def kind_of(classes: set[tuple[int, int, int]]) -> str:
    """A device's kind from its (class, subclass, protocol) triples, device and interfaces."""
    found = {c for c, _, _ in classes}
    for cls, kind in ((0x08, STORAGE), (0x07, PRINTER), (0x0B, SECURITY_KEY), (0x0E, CAMERA),
                      (0x01, AUDIO), (0x06, PHONE), (0x02, SERIAL), (0x0A, SERIAL)):
        if cls in found:
            return kind
    return OTHER


def never_offered(classes: set[tuple[int, int, int]]) -> bool:
    """A hub, or anything with a keyboard or mouse in it."""
    return any(c == HUB or (c == HID and s == BOOT_SUBCLASS and p in (KEYBOARD, MOUSE))
               for c, s, p in classes)


EV_REP = 1 << 20  # an input device that repeats held keys: a keyboard


def drives_input(interface: str) -> bool:
    """Linux: whether a HID interface is a pointer or a keyboard the computer is driven with,
    by its input devices (<interface>/<hid>/input/inputN): a mouse handler (mouseN: every
    pointer, tablets and touchpads too, boot protocol or not), or key repeat (a keyboard). A
    security key has no input device and is not one of them."""
    try:
        hids = os.listdir(interface)
    except OSError:
        return False
    for hid in hids:
        base = os.path.join(interface, hid, "input")
        try:
            inputs = os.listdir(base)
        except OSError:
            continue
        for name in inputs:
            node = os.path.join(base, name)
            try:
                children = os.listdir(node)
            except OSError:
                continue
            if any(c.startswith("mouse") for c in children):
                return True
            if _hex(_read(os.path.join(node, "capabilities", "ev"))) & EV_REP:
                return True
    return False


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _int(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        return 0


def _hex(text: str) -> int:
    try:
        return int(text, 16)
    except ValueError:
        return 0


def boot_disk_paths(mounts: str = "/proc/mounts") -> list[str]:
    """The sysfs paths of the block devices the system started from: the one / is on (by its
    device number), and the /dev/... sources of /, /boot and /boot/efi in the mount table (for
    when / is not a plain block device: ZFS, btrfs, an overlay)."""
    paths = []
    try:
        dev = os.stat("/").st_dev
        link = f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}"
        if os.path.exists(link):
            paths.append(os.path.realpath(link))
    except OSError:
        pass
    try:
        with open(mounts, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2 and parts[1] in ("/", "/boot", "/boot/efi") \
                        and parts[0].startswith("/dev/"):
                    block = os.path.join("/sys/class/block",
                                         os.path.basename(os.path.realpath(parts[0])))
                    if os.path.exists(block):
                        paths.append(os.path.realpath(block))
    except OSError:
        pass
    return paths


def sysfs_devices(root: str = "/sys/bus/usb/devices", boot: list[str] | None = None,
                  dev_root: str = "/dev/bus/usb") -> list[dict]:
    """Linux: the devices under root, each {"id", "name", "kind", "access"}, one per id.
    access: whether this user may open it (/dev/bus/usb/BBB/DDD: the README's udev rule)."""
    try:
        entries = sorted(os.listdir(root))
    except OSError:
        return []
    found: dict[str, dict] = {}
    for name in entries:
        if ":" in name or name.startswith("usb"):  # an interface, or a root hub
            continue
        d = os.path.join(root, name)
        vid, pid = _read(os.path.join(d, "idVendor")).lower(), _read(os.path.join(d, "idProduct")).lower()
        if not ID.match(f"{vid}:{pid}"):
            continue
        classes = set()
        device_class = _hex(_read(os.path.join(d, "bDeviceClass")))
        if device_class:
            classes.add((device_class, 0, 0))
        try:
            interfaces = [e for e in os.listdir(d) if e.startswith(name + ":")]
        except OSError:
            interfaces = []
        drives = False
        for i in interfaces:
            triple = tuple(_hex(_read(os.path.join(d, i, f)))
                           for f in ("bInterfaceClass", "bInterfaceSubClass",
                                     "bInterfaceProtocol"))
            classes.add(triple)
            drives = drives or (triple[0] == HID and drives_input(os.path.join(d, i)))
        if drives or never_offered(classes):
            continue
        real = os.path.realpath(d)
        if any(b == real or b.startswith(real + os.sep) for b in boot or []):
            continue  # the system started from it
        title = " ".join(p for p in (_read(os.path.join(d, "manufacturer")),
                                     _read(os.path.join(d, "product"))) if p)
        node = os.path.join(dev_root, f"{_int(_read(os.path.join(d, 'busnum'))):03d}",
                            f"{_int(_read(os.path.join(d, 'devnum'))):03d}")
        found.setdefault(f"{vid}:{pid}", {"id": f"{vid}:{pid}", "name": title,
                                          "kind": kind_of(classes),
                                          "access": os.access(node, os.R_OK | os.W_OK)})
    return list(found.values())


MAC_HIDDEN = re.compile(r"keyboard|mouse|trackpad|\bhub\b", re.IGNORECASE)


def mac_boot_disks(text: bytes | None = None) -> set[str] | None:
    """macOS: the whole disks the startup volume lives on ("disk0"): its APFS physical stores,
    else the disk it is on, from `diskutil info -plist /` (text, when given, is its output);
    None when that can't be told, and then no disk is offered at all."""
    if text is None:
        try:
            text = subprocess.run(["diskutil", "info", "-plist", "/"], capture_output=True,
                                  timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            return None
    try:
        info = plistlib.loads(text)
    except (plistlib.InvalidFileException, ValueError, TypeError):
        return None
    if not isinstance(info, dict):
        return None
    names = [str(s.get("APFSPhysicalStore", "")) for s in info.get("APFSPhysicalStores") or []
             if isinstance(s, dict)] or [str(info.get("ParentWholeDisk", ""))]
    disks = {m.group(1) for n in names if (m := re.match(r"^(disk\d+)", n))}
    return disks or None


def profiler_devices(data: dict, boot: set[str] | None = None) -> list[dict]:
    """macOS: the devices in system_profiler's JSON (SPUSBHostDataType or SPUSBDataType).
    It gives no USB classes: a keyboard, mouse, trackpad or hub is known by its name. A disk
    (a Media entry) is one macOS holds itself: listed as storage, "held" (sharing it needs the
    connection to run as administrator), only when the startup disks (boot, mac_boot_disks)
    are known and it is none of them; never without its disk's name."""
    found: dict[str, dict] = {}

    def walk(items):
        for item in items or []:
            vid = re.search(r"0x([0-9a-fA-F]{4})", str(item.get("vendor_id", "")))
            pid = re.search(r"0x([0-9a-fA-F]{4})", str(item.get("product_id", "")))
            title = str(item.get("_name", ""))
            media = item.get("Media")
            disks = {str(m.get("bsd_name", "")) for m in media or [] if isinstance(m, dict)}
            offered = not media or (boot is not None and "" not in disks and not disks & boot)
            if vid and pid and not MAC_HIDDEN.search(title) and offered:
                key = f"{vid.group(1).lower()}:{pid.group(1).lower()}"
                found.setdefault(key, {"id": key, "name": title, "kind": STORAGE, "held": True}
                                 if media else {"id": key, "name": title, "kind": OTHER})
            walk(item.get("_items"))

    for key in ("SPUSBHostDataType", "SPUSBDataType"):
        walk(data.get(key))
    return list(found.values())


# Windows: an instance id of a USB device (its interfaces add &MI_nn before the backslash)
WIN_DEVICE = re.compile(r"^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\", re.IGNORECASE)
# a compatible id with a class: USB\Class_08&SubClass_06&Prot_50 (interfaces), USB\DevClass_..
WIN_CLASS = re.compile(r"^USB\\(?:Dev)?Class_([0-9A-F]{2})&SubClass_([0-9A-F]{2})&Prot_([0-9A-F]{2})$",
                       re.IGNORECASE)
# the device setup classes of what drives the computer: Keyboard and Mouse (every pointer)
WIN_INPUT = {"{4d36e96b-e325-11ce-bfc1-08002be10318}", "{4d36e96f-e325-11ce-bfc1-08002be10318}"}


def windows_devices(nodes: list[dict], boot: set[str] | None) -> list[dict]:
    """Windows: the USB devices in a device tree (usb_windows.device_nodes()), each {"id",
    "name", "kind", "winusb"}, one per id. Never offered: a hub, a device with a keyboard or
    mouse anywhere below it (a Keyboard or Mouse device class: boot protocol or not, as Linux's
    drives_input), and the device that carries a disk of the Windows volume (boot: those disks'
    instance ids; None when unknown, and then no storage device is offered). winusb: whether the
    device, or one of its interfaces, has the WinUSB driver, so libusb can open it."""
    children: dict[str, list[dict]] = {}
    for n in nodes:
        children.setdefault(n.get("parent", "").upper(), []).append(n)

    def below(node: dict) -> list[dict]:
        out, todo, seen = [], [node], set()
        while todo:
            cur = todo.pop()
            key = cur["id"].upper()
            if key in seen:
                continue
            seen.add(key)
            out.append(cur)
            todo.extend(children.get(key, []))
        return out

    boot_ids = {b.upper() for b in boot or ()}
    found: dict[str, dict] = {}
    for n in nodes:
        m = WIN_DEVICE.match(n["id"])
        if not m:
            continue
        tree = below(n)
        usb_nodes = [t for t in tree if t["id"].upper().startswith("USB\\")]
        classes = set()
        for t in usb_nodes:
            for c in t.get("compatible", []):
                cm = WIN_CLASS.match(c)
                if cm and int(cm.group(1), 16):
                    classes.add(tuple(int(g, 16) for g in cm.groups()))
        if never_offered(classes) or any(t.get("class_guid", "").lower() in WIN_INPUT for t in tree):
            continue
        kind = kind_of(classes)
        if boot is None and kind == STORAGE:
            continue  # the Windows disk can't be told apart: no storage at all
        if any(t["id"].upper() in boot_ids for t in tree):
            continue  # Windows runs from it
        key = f"{m.group(1).lower()}:{m.group(2).lower()}"
        found.setdefault(key, {"id": key, "name": n.get("name", ""), "kind": kind,
                               "winusb": any(t.get("service", "").lower() == "winusb"
                                             for t in usb_nodes)})
    return list(found.values())


def list_devices() -> list[dict] | None:
    """The devices this computer could share; None where USB is not offered."""
    if sys.platform == "win32":
        from rdp_kit_client import usb_windows  # ctypes on Windows' own DLLs
        return windows_devices(usb_windows.device_nodes(), usb_windows.boot_disks())
    if sys.platform.startswith("linux"):
        return sysfs_devices(boot=boot_disk_paths())
    if sys.platform == "darwin":
        boot = mac_boot_disks()
        for data_type in ("SPUSBHostDataType", "SPUSBDataType"):
            try:
                done = subprocess.run(["system_profiler", "-json", data_type],
                                      capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=20)
                devices = profiler_devices(json.loads(done.stdout or "{}"), boot)
            except (OSError, subprocess.SubprocessError, ValueError):
                continue
            if devices:
                return devices
        return []
    return None


def parse_ids(text: str) -> list[str]:
    """The saved ids ("vvvv:pppp", comma separated), the valid ones, each once, in order."""
    ids = []
    for part in re.split(r"[,\s]+", (text or "").lower()):
        if ID.match(part) and part not in ids:
            ids.append(part)
    return ids


def usb_arg(ids: list[str], usbip: bool = False) -> str | None:
    """FreeRDP's /usb argument for these devices ("#" between them), None for none. usbip: lend
    them through usbipd-win (urbdrc's usbip backend, /usb:sys:usbip) instead of libusb."""
    if not ids:
        return None
    return f"/usb:sys:usbip,id:{'#'.join(ids)}" if usbip else f"/usb:id:{'#'.join(ids)}"


# usbipd-win's `usbipd list` (its Usbipd/CommandHandlersCli.cs): under "Connected:", one line per
# device, "BUSID  VID:PID  DEVICE  STATE", the device's description padded to 60 characters; the
# state is always in English. A hub it can't share has no busid.
USBIPD_LINE = re.compile(r"^(\d+-\d+)\s+([0-9A-Fa-f]{4}):([0-9A-Fa-f]{4})\s.*?\s"
                         r"(Attached|Shared \(forced\)|Shared|Allowed|Not shared)\s*$")
# what the client can import: bound ("Shared"), or let in by a policy rule ("Allowed")
USBIPD_READY = {"Shared", "Shared (forced)", "Allowed"}


def parse_usbipd_list(text: str) -> dict[str, dict]:
    """usbipd-win's devices by id ("vvvv:pppp"): {"busid", "usbipd"}, usbipd one of "shared"
    (it can be lent through usbipd-win), "attached" (another client of usbipd-win has it, WSL
    for example) or "not shared". Of several devices with one id, the readiest counts."""
    rank = {"shared": 2, "attached": 1, "not shared": 0}
    out: dict[str, dict] = {}
    connected = False
    for line in (text or "").splitlines():
        if line.startswith("Connected:"):
            connected = True
            continue
        if line.startswith("Persisted:"):
            break
        m = USBIPD_LINE.match(line.rstrip()) if connected else None
        if not m:
            continue
        state = ("shared" if m[4] in USBIPD_READY else
                 "attached" if m[4] == "Attached" else "not shared")
        key = f"{m[2].lower()}:{m[3].lower()}"
        if key not in out or rank[state] > rank[out[key]["usbipd"]]:
            out[key] = {"busid": m[1], "usbipd": state}
    return out


def with_usbipd(devices: list[dict], listing: dict[str, dict] | None) -> list[dict]:
    """The devices with what usbipd-win says of each ("usbipd", "busid"); "usbipd" is None for
    all when usbipd-win is not installed (listing None), "not shared" when it doesn't list one."""
    return [{**d, **(listing.get(d["id"], {"busid": None, "usbipd": "not shared"})
                     if listing is not None else {"busid": None, "usbipd": None})}
            for d in devices]


def usbip_ids(chosen: list[str], devices: list[dict]) -> list[str]:
    """Of the chosen devices, the ones usbipd-win shares (lent through it, no Zadig). The
    client takes one USB backend per connection (FreeRDP keeps the first /usb and ignores
    another, cmdline.c): when any chosen device is shared, the shared
    ones go through usbipd-win and the others are not lent (their rows say how to share them)."""
    shared = {d["id"] for d in devices if d.get("usbipd") == "shared"}
    return [i for i in chosen if i in shared]
