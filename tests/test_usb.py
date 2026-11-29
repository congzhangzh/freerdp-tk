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
