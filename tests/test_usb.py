"""The USB device list (usb.py): what is offered, what never is, and the /usb argument."""

import os
import sys

import pytest

from rdp_kit_client import app, usb

# sysfs is Linux's, and its interface names (1-1:1.0) are no valid file names on Windows
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="the fake sysfs is Linux's (':' in its names)")


def device(root, name, vid, pid, product="", maker="", cls="00", interfaces=(), bus=1, dev=2):
    """A device in a fake /sys/bus/usb/devices: interfaces are (class, sub, protocol, inputs),
    inputs a list of (children, ev) for its HID input devices."""
    d = root / name
    d.mkdir()
    for f, text in (("idVendor", vid), ("idProduct", pid), ("bDeviceClass", cls),
                    ("product", product), ("manufacturer", maker), ("busnum", str(bus)),
                    ("devnum", str(dev))):
        if text:
            (d / f).write_text(text + "\n", encoding="utf-8")
    for n, (c, s, p, inputs) in enumerate(interfaces):
        i = d / f"{name}:1.{n}"
        i.mkdir()
        for f, text in (("bInterfaceClass", c), ("bInterfaceSubClass", s),
                        ("bInterfaceProtocol", p)):
            (i / f).write_text(text + "\n", encoding="utf-8")
        for k, (children, ev) in enumerate(inputs):
            node = i / f"0003:{vid.upper()}:{pid.upper()}.000{n}" / "input" / f"input{k}"
            (node / "capabilities").mkdir(parents=True)
            (node / "capabilities" / "ev").write_text(ev + "\n", encoding="utf-8")
            for child in children:
                (node / child).mkdir()
    return d


@linux_only
def test_offered_and_never_offered(tmp_path):
    root = tmp_path / "devices"
    root.mkdir()
    (root / "usb1").mkdir()  # a root hub
    device(root, "1-1", "046d", "c31c", "USB Keyboard", "Logitech",
           interfaces=[("03", "01", "01", [])])                      # boot keyboard
    device(root, "1-2", "0627", "0001", "QEMU USB Tablet", "QEMU",
           interfaces=[("03", "00", "00", [(["mouse2", "event4"], "1f")])])  # a pointer
    device(root, "1-3", "05e3", "0610", "USB2.0 Hub", cls="09")         # a hub
    stick = device(root, "1-4", "0781", "5581", "Ultra", "SanDisk",
                   interfaces=[("08", "06", "50", [])], dev=7)       # the startup disk
    device(root, "1-5", "1050", "0407", "YubiKey OTP+FIDO+CCID", "Yubico",
           interfaces=[("03", "00", "00", []), ("0b", "00", "00", [])])  # no input device
    device(root, "1-6", "0781", "5583", "Ultra Fit", "SanDisk",
           interfaces=[("08", "06", "50", [])], dev=9)
    device(root, "1-7", "0403", "6001", interfaces=[("ff", "ff", "ff", [])])  # no name
    device(root, "1-6:1.0", "0781", "5583")  # an interface directory: skipped
    dev_root = tmp_path / "dev"
    (dev_root / "001").mkdir(parents=True)
    (dev_root / "001" / "009").write_text("", encoding="utf-8")
    boot = [os.path.realpath(stick) + "/1-4:1.0/host0/target0:0:0/0:0:0:0/block/sda/sda1"]

    found = usb.sysfs_devices(str(root), boot, str(dev_root))
    assert [d["id"] for d in found] == ["1050:0407", "0781:5583", "0403:6001"]
    by_id = {d["id"]: d for d in found}
    assert by_id["1050:0407"] == {"id": "1050:0407", "name": "Yubico YubiKey OTP+FIDO+CCID",
                                  "kind": usb.SECURITY_KEY, "access": False}
    assert by_id["0781:5583"]["kind"] == usb.STORAGE
    assert by_id["0781:5583"]["access"] is True  # /dev/bus/usb/001/009 is ours
    assert by_id["0403:6001"]["name"] == "" and by_id["0403:6001"]["kind"] == usb.OTHER


@linux_only
def test_a_keyboard_without_boot_protocol_is_known_by_its_key_repeat(tmp_path):
    root = tmp_path / "devices"
    root.mkdir()
    device(root, "2-1", "1234", "5678", "Gaming Keyboard",
           interfaces=[("03", "00", "00", [(["event7"], "120013")])])  # EV_REP set
    assert usb.sysfs_devices(str(root), [], str(tmp_path)) == []


def test_kinds():
    assert usb.kind_of({(0x01, 1, 0), (0x01, 2, 0)}) == usb.AUDIO
    assert usb.kind_of({(0x02, 2, 1), (0x0A, 0, 0)}) == usb.SERIAL
    assert usb.kind_of({(0x07, 1, 2)}) == usb.PRINTER
    assert usb.kind_of({(0x0E, 1, 0), (0x01, 1, 0)}) == usb.CAMERA
    assert usb.kind_of({(0x06, 1, 1)}) == usb.PHONE
    assert usb.kind_of({(0xFF, 0, 0)}) == usb.OTHER
    assert set(usb.KINDS) == {usb.STORAGE, usb.PRINTER, usb.SECURITY_KEY, usb.SERIAL,
                              usb.CAMERA, usb.AUDIO, usb.PHONE, usb.OTHER}


def test_macos_system_profiler():
    data = {"SPUSBDataType": [{"_name": "USB31Bus", "_items": [
        {"_name": "Magic Keyboard", "vendor_id": "0x05ac (Apple Inc.)", "product_id": "0x029c"},
        {"_name": "USB2.0 Hub", "vendor_id": "0x05e3", "product_id": "0x0610", "_items": [
            {"_name": "Ultra", "vendor_id": "0x0781", "product_id": "0x5581",
             "Media": [{"_name": "SanDisk Ultra"}]},
            {"_name": "FT232R USB UART", "vendor_id": "0x0403", "product_id": "0x6001"}]}]}]}
    # the keyboard and the hub by name; the disk because macOS holds it (and it may be the
    # startup disk)
    assert usb.profiler_devices(data) == [
        {"id": "0403:6001", "name": "FT232R USB UART", "kind": usb.OTHER}]


def test_ids_and_the_argument():
    assert usb.parse_ids("0781:5581, 0403:6001,0781:5581 xyz:1234 1d6b:104") == \
        ["0781:5581", "0403:6001"]
    assert usb.parse_ids("") == [] and usb.usb_arg([]) is None
    assert usb.usb_arg(["0781:5581", "0403:6001"]) == "/usb:id:0781:5581#0403:6001"


def test_build_args_shares_the_ticked_devices_only_when_the_client_has_usb():
    v = {**app.FIELDS, "host": "pc", "usb": "0781:5581,0403:6001"}
    assert "/usb:id:0781:5581#0403:6001" in app.build_args(v, "")
    assert not any(a.startswith("/usb") for a in app.build_args(v, "", usb=False))
    assert not any(a.startswith("/usb") for a in app.build_args({**v, "usb": ""}, ""))
    assert app.FIELDS["usb"] == ""  # nothing ticked by default


# --- Windows: a device tree as usb_windows.device_nodes() gives it (runs on every system)

KEYBOARD_CLASS = "{4d36e96b-e325-11ce-bfc1-08002be10318}"
MOUSE_CLASS = "{4d36e96f-e325-11ce-bfc1-08002be10318}"
HID_CLASS = "{745a17a0-74d3-11d0-b6fe-00a0c90f57da}"


def node(id_, parent="", compatible=(), class_guid="", service="", name=""):
    return {"id": id_, "parent": parent, "compatible": list(compatible),
            "class_guid": class_guid, "service": service, "name": name}


def win_tree():
    hub = "USB\\ROOT_HUB30\\4&1"
    return [
        node(hub, service="USBHUB3"),
        # an external hub: never offered
        node("USB\\VID_05E3&PID_0610\\5&1", hub, ["USB\\DevClass_09&SubClass_00&Prot_02"],
             service="USBHUB3", name="Generic USB Hub"),
        # a keyboard on a composite device (its HID child is in the Keyboard class)
        node("USB\\VID_046D&PID_C52B\\5&2", hub, ["USB\\DevClass_00&SubClass_00&Prot_00",
                                                 "USB\\COMPOSITE"], service="usbccgp",
             name="USB Receiver"),
        node("USB\\VID_046D&PID_C52B&MI_00\\6&1", "USB\\VID_046D&PID_C52B\\5&2",
             ["USB\\Class_03&SubClass_00&Prot_00"], HID_CLASS, "HidUsb"),
        node("HID\\VID_046D&PID_C52B&MI_00\\7&1", "USB\\VID_046D&PID_C52B&MI_00\\6&1",
             ["HID_DEVICE_SYSTEM_KEYBOARD"], KEYBOARD_CLASS, "kbdhid"),
        # a non-boot pointer (a tablet): its HID child is a Mouse
        node("USB\\VID_056A&PID_0374\\5&3", hub, ["USB\\Class_03&SubClass_00&Prot_00"],
             HID_CLASS, "HidUsb", "Wacom Tablet"),
        node("HID\\VID_056A&PID_0374\\7&2", "USB\\VID_056A&PID_0374\\5&3", [], MOUSE_CLASS, "mouhid"),
        # the USB disk Windows runs from (Windows To Go)
        node("USB\\VID_0781&PID_5581\\SERIAL1", hub, ["USB\\Class_08&SubClass_06&Prot_50"],
             service="USBSTOR", name="SanDisk Extreme"),
        node("USBSTOR\\DISK&VEN_SANDISK\\SERIAL1&0", "USB\\VID_0781&PID_5581\\SERIAL1",
             service="disk"),
        # another USB stick: offered, but it still has Windows' driver
        node("USB\\VID_0951&PID_1666\\SERIAL2", hub, ["USB\\Class_08&SubClass_06&Prot_50"],
             service="USBSTOR", name="Kingston DataTraveler"),
        node("USBSTOR\\DISK&VEN_KINGSTON\\SERIAL2&0", "USB\\VID_0951&PID_1666\\SERIAL2",
             service="disk"),
        # a vendor device already given WinUSB with Zadig
        node("USB\\VID_1D6B&PID_0104\\6&4", hub, ["USB\\Class_FF&SubClass_00&Prot_00"],
             service="WinUSB", name="Test Gadget"),
        # a composite whose second interface has WinUSB, and a security key (HID, no keyboard)
        node("USB\\VID_2341&PID_8036\\5&5", hub, ["USB\\COMPOSITE"], service="usbccgp",
             name="Arduino"),
        node("USB\\VID_2341&PID_8036&MI_00\\6&5", "USB\\VID_2341&PID_8036\\5&5",
             ["USB\\Class_02&SubClass_02&Prot_01"], service="usbser"),
        node("USB\\VID_2341&PID_8036&MI_02\\6&6", "USB\\VID_2341&PID_8036\\5&5",
             ["USB\\Class_FF&SubClass_00&Prot_00"], service="WINUSB"),
        node("USB\\VID_1050&PID_0407\\5&6", hub, ["USB\\Class_03&SubClass_00&Prot_00"],
             HID_CLASS, "HidUsb", "YubiKey"),
    ]


def test_windows_offers_what_it_should_and_never_the_rest():
    got = {d["id"]: d for d in usb.windows_devices(win_tree(),
                                                    {"USBSTOR\\DISK&VEN_SANDISK\\SERIAL1&0"})}
    assert set(got) == {"0951:1666", "1d6b:0104", "2341:8036", "1050:0407"}
    assert got["0951:1666"] == {"id": "0951:1666", "name": "Kingston DataTraveler",
                                "kind": usb.STORAGE, "winusb": False}
    assert got["1d6b:0104"]["winusb"] is True
    assert got["2341:8036"]["winusb"] is True  # one interface has it (WINUSB, any case)
    assert got["2341:8036"]["kind"] == usb.SERIAL
    assert got["1050:0407"]["kind"] == usb.OTHER


def test_windows_without_the_boot_disk_offers_no_storage():
    """When the disk Windows runs from can't be found, no storage device is offered at all."""
    got = {d["id"] for d in usb.windows_devices(win_tree(), None)}
    assert got == {"1d6b:0104", "2341:8036", "1050:0407"}


def test_windows_one_row_per_id():
    tree = win_tree() + [node("USB\\VID_1D6B&PID_0104\\6&9", "USB\\ROOT_HUB30\\4&1",
                              ["USB\\Class_FF&SubClass_00&Prot_00"], service="WinUSB",
                              name="Test Gadget")]
    ids = [d["id"] for d in usb.windows_devices(tree, set())]
    assert ids.count("1d6b:0104") == 1


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="SetupAPI is Windows'")


@windows_only
def test_windows_real_device_tree():
    """The real SetupAPI on this machine (a CI runner): the tree reads, the list builds, and
    no hub, keyboard or mouse is in it."""
    from rdp_kit_client import usb_windows
    nodes = usb_windows.device_nodes()
    assert nodes and all(n["id"] for n in nodes)
    assert any(n["id"].upper().startswith("ACPI\\") or n["id"].upper().startswith("ROOT\\")
               for n in nodes)
    for d in usb.list_devices():
        assert usb.ID.match(d["id"]) and isinstance(d["winusb"], bool)


@windows_only
def test_windows_finds_the_disk_it_runs_from():
    from rdp_kit_client import usb_windows
    boot = usb_windows.boot_disks()
    assert boot, "the disk of %SystemDrive% was not found"


# --- usbipd-win (W1b): `usbipd list` as its Usbipd/CommandHandlersCli.cs prints it

USBIPD_LIST = """Connected:
BUSID  VID:PID    DEVICE                                                        STATE
1-1    046d:c52b  Logitech USB Input Device, USB Input Device                  Not shared
1-3    1d6b:0104  Kit Test Device                                               Shared
1-4    0403:6001  USB Serial Converter                                          Attached
2-1    0403:6001  USB Serial Converter                                          Allowed
       0bda:5411  Generic USB Hub                                               Incompatible hub
3-2    abcd:0001  A  name  with  double  spaces                                 Shared (forced)
4-1    1234:5678  Another, Not shared in its name                               Attached

Persisted:
GUID                                  DEVICE
3a1f5c2e-0000-4000-8000-000000000001  An old device, Shared
"""


def test_usbipd_list_states():
    got = usb.parse_usbipd_list(USBIPD_LIST)
    assert got["046d:c52b"] == {"busid": "1-1", "usbipd": "not shared"}
    assert got["1d6b:0104"] == {"busid": "1-3", "usbipd": "shared"}
    # two with one id: the one that can be lent counts ("Allowed": a policy rule lets it in)
    assert got["0403:6001"] == {"busid": "2-1", "usbipd": "shared"}
    assert got["abcd:0001"] == {"busid": "3-2", "usbipd": "shared"}  # forced, spaces in the name
    assert got["1234:5678"]["usbipd"] == "attached"  # the state column, not the name
    assert "0bda:5411" not in got  # a hub it can't share has no busid
    assert len(got) == 5  # nothing from Persisted:
    assert usb.parse_usbipd_list("") == {} and usb.parse_usbipd_list("Connected:\n") == {}


def test_usbipd_devices_and_what_goes_through_it():
    devices = [{"id": "1d6b:0104", "winusb": False}, {"id": "0403:6001", "winusb": True},
               {"id": "046d:c52b", "winusb": False}, {"id": "0781:5581", "winusb": False}]
    listed = usb.with_usbipd(devices, usb.parse_usbipd_list(USBIPD_LIST))
    assert [d["usbipd"] for d in listed] == ["shared", "shared", "not shared", "not shared"]
    assert listed[3]["busid"] is None  # not in usbipd-win's list at all
    assert all(d["usbipd"] is None for d in usb.with_usbipd(devices, None))  # not installed
    # one backend per connection: the shared ones go through usbipd-win, in the chosen order
    assert usb.usbip_ids(["046d:c52b", "0403:6001", "1d6b:0104"], listed) == \
        ["0403:6001", "1d6b:0104"]
    assert usb.usbip_ids(["046d:c52b"], listed) == []
    assert usb.usb_arg(["0403:6001", "1d6b:0104"], usbip=True) == \
        "/usb:sys:usbip,id:0403:6001#1d6b:0104"


def test_build_args_lends_through_usbipd_when_given_its_devices():
    v = {**app.FIELDS, "host": "pc", "usb": "0781:5581,0403:6001"}
    usb_args = [a for a in app.build_args(v, "", usbip=["0403:6001"]) if a.startswith("/usb")]
    assert usb_args == ["/usb:sys:usbip,id:0403:6001"]
    assert not any(a.startswith("/usb") for a in app.build_args(v, "", usb=False,
                                                                usbip=["0403:6001"]))
    assert "/usb:id:0781:5581#0403:6001" in app.build_args(v, "", usbip=None)
    assert "/usb:id:0781:5581#0403:6001" in app.build_args(v, "", usbip=[])


@windows_only
def test_windows_usbipd_reads_do_not_fail():
    """On a runner without usbipd-win: nothing installed, the rule unknown or off; never an
    exception (the list must still build)."""
    from rdp_kit_client import usb_windows
    if usb_windows.usbipd_exe() is None:
        assert usb_windows.usbipd_listing() is None
    assert usb_windows.usbipd_firewall_open() in (None, False, True)
    assert usb_windows.wsl_installed() in (False, True)


def test_the_app_lends_through_usbipd_only_on_windows_with_the_backend(monkeypatch):
    """App._usbip_ids: Windows, a client whose /buildconfig lists the usbip backend, a chosen
    device usbipd-win shares; anything else keeps the usual way (None)."""
    from types import SimpleNamespace
    devices = usb.with_usbipd([{"id": "1d6b:0104", "winusb": False},
                               {"id": "046d:c52b", "winusb": False}],
                              usb.parse_usbipd_list(USBIPD_LIST))
    me = SimpleNamespace(usb_devices=devices, buildconfigs={
        "new": "Build configuration: CHANNEL_URBDRC_CLIENT=ON WITH_URBDRC_USBIP=ON",
        "old": "Build configuration: CHANNEL_URBDRC_CLIENT=ON"})
    me._has_usbip = lambda client: app.App._has_usbip(me, client)
    v = {**app.FIELDS, "usb": "046d:c52b,1d6b:0104"}
    monkeypatch.setattr(app, "IS_WIN", True)
    assert app.App._usbip_ids(me, v, "new") == ["1d6b:0104"]
    assert app.App._usbip_ids(me, v, "old") is None  # a client without the backend
    assert app.App._usbip_ids(me, v, "unknown") is None  # its build could not be read
    assert app.App._usbip_ids(me, {**v, "usb": "046d:c52b"}, "new") is None  # none shared
    monkeypatch.setattr(app, "IS_WIN", False)
    assert app.App._usbip_ids(me, v, "new") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' ShellExecuteEx")
def test_windows_run_elevated_gives_the_exit_code_and_the_output():
    """The elevated runner of the usbipd-win steps (ShellExecuteEx "runas" of cmd.exe): the
    command's exit code, and what it said, read back from its file. On a CI runner, whose user
    is an administrator, Windows runs it without a prompt."""
    from rdp_kit_client import usb_windows
    assert usb_windows.run_elevated("echo hello from the elevated side") == (
        0, "hello from the elevated side")
    assert usb_windows.run_elevated("exit /b 3")[0] == 3


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("RDP_KIT_CLIENT_REAL_USBIPD"),
                    reason="installs the real usbipd-win: a Windows runner with "
                           "RDP_KIT_CLIENT_REAL_USBIPD=1 only")
def test_windows_real_usbipd_install_limit_and_bind():
    """The steps of W1b option d against the real usbipd-win, on a throwaway runner: winget
    installs it, its firewall rule is found on, then off, and `usbipd bind` of a busid that
    doesn't exist fails with usbipd-win's own words read back (no device on a runner)."""
    from rdp_kit_client import usb_windows
    if usb_windows.shutil.which("winget") is None:
        pytest.skip("no winget on this runner")
    installed, said = usb_windows.usbipd_install()
    assert installed, said
    assert usb_windows.usbipd_listing() is not None
    assert usb_windows.usbipd_firewall_open() is True
    assert usb_windows.usbipd_limit()[0] == 0
    assert usb_windows.usbipd_firewall_open() is False
    code, said = usb_windows.usbipd_bind("9-9")
    assert code not in (0, None) and "9-9" in said, (code, said)


# --- macOS: a disk macOS holds is offered only when the startup disk is known, and never it
DISKUTIL_APFS = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>APFSPhysicalStores</key><array><dict><key>APFSPhysicalStore</key><string>disk0s2</string></dict></array>
<key>DeviceIdentifier</key><string>disk3s1s1</string>
<key>ParentWholeDisk</key><string>disk3</string>
</dict></plist>"""


def test_macos_boot_disks():
    assert usb.mac_boot_disks(DISKUTIL_APFS) == {"disk0"}  # the physical store, not disk3
    hfs = DISKUTIL_APFS.replace(b"<key>APFSPhysicalStores</key><array><dict><key>APFSPhysical"
                                b"Store</key><string>disk0s2</string></dict></array>", b"")
    assert usb.mac_boot_disks(hfs) == {"disk3"}
    assert usb.mac_boot_disks(b"not a plist") is None
    assert usb.mac_boot_disks(b"") is None


def test_macos_a_stick_is_offered_held_unless_it_may_be_the_startup_disk():
    def data(bsd):
        media = [{"_name": "SanDisk Ultra", **({"bsd_name": bsd} if bsd else {})}]
        return {"SPUSBHostDataType": [{"_name": "Ultra", "vendor_id": "0x0781",
                                       "product_id": "0x5581", "Media": media}]}
    stick = {"id": "0781:5581", "name": "Ultra", "kind": usb.STORAGE, "held": True}
    assert usb.profiler_devices(data("disk4"), {"disk0"}) == [stick]
    assert usb.profiler_devices(data("disk4"), None) == []  # startup disk unknown: no disk
    assert usb.profiler_devices(data("disk0"), {"disk0"}) == []  # the startup disk itself
    assert usb.profiler_devices(data(None), {"disk0"}) == []  # a disk without its name
