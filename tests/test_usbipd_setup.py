"""usbipd-win set up from RDP Kit Client (W1b option d): ticking a device offers the step it
needs, each asked first in the PO's words, and a step that can't be done here says the exact
command instead. usbipd-win itself, winget and the UAC prompt are faked here (Windows only);
the window, its dialogs' words and its order of steps are the real ones."""

from types import SimpleNamespace

import pytest

from helpers import log_text, pump

DEVICE = {"id": "0403:6001", "name": "FT232R USB UART", "kind": "serial adapter",
          "winusb": False}
BUSID = "2-3"


def listing(state: str) -> str:
    """`usbipd list` as usbipd-win prints it, with the device in the given state."""
    return ("Connected:\nBUSID  VID:PID    DEVICE                                    STATE\n"
            f"{BUSID}    0403:6001  USB Serial Converter                      {state}\n\n"
            "Persisted:\nGUID                                  DEVICE\n")


class FakeUsbipd:
    """usbipd-win and Windows' answers, scripted; records what was run."""

    USBIPD_INSTALL_HINT = "winget install usbipd"
    USBIPD_LIMIT_HINT = "Disable-NetFirewallRule -DisplayName usbipd"

    def __init__(self, installed=False, install_ok=True, bind=(0, ""), limit=(0, ""),
                 rule_on=True, wsl=False):
        self.installed, self.install_ok, self.bind, self.limit = installed, install_ok, bind, limit
        self.wsl = wsl
        self.state, self.rule_on, self.ran = "Not shared", rule_on, []

    def wsl_installed(self):
        return self.wsl

    def usbipd_exe(self):
        return r"C:\Program Files\usbipd-win\usbipd.exe" if self.installed else None

    def usbipd_listing(self):
        return listing(self.state) if self.installed else None

    def usbipd_firewall_open(self):
        return self.rule_on if self.installed else None

    def usbipd_install(self):
        self.ran.append("install")
        self.installed = self.install_ok
        return self.install_ok, "exit 0: Successfully installed" if self.install_ok else \
            "exit 1: no package found"

    def usbipd_bind(self, busid):
        self.ran.append(f"bind {busid}")
        if self.bind[0] == 0:
            self.state = "Shared"
        return self.bind

    def usbipd_limit(self):
        self.ran.append("limit")
        if self.limit[0] == 0:
            self.rule_on = False
        return self.limit

    @staticmethod
    def usbipd_bind_hint(busid):
        return f"usbipd bind --busid {busid}"


@pytest.fixture
def windows_ui(make_ui, fake_client, monkeypatch):
    """The window of a Windows computer whose client has the usbip backend, the device listed,
    and ask_choice / showinfo recorded (answers scripted by the test)."""
    from rdp_kit_client import app

    def make(fake: FakeUsbipd, answers: list[bool], usbip: bool = True):
        monkeypatch.setenv("FAKE_USB", "1")
        if usbip:
            monkeypatch.setenv("FAKE_USBIP", "1")
        monkeypatch.setattr(app.usbdev, "list_devices", lambda: [dict(DEVICE)])
        asked, told, notes = [], [], []

        def ask_choice(root, text, yes, no, note="", default_no=False):
            asked.append((text, yes, no))
            notes.append((note, default_no))
            return answers.pop(0)

        monkeypatch.setattr(app, "ask_choice", ask_choice)
        monkeypatch.setattr(app.messagebox, "showinfo",
                            lambda title, text, **kw: told.append(text))
        monkeypatch.setattr(app.App, "_usbipd_tools", lambda self: fake)
        ui = make_ui()
        ui.settings_file = ui.settings_file.with_name("settings-usbipd-test.json")
        monkeypatch.setattr(app, "IS_WIN", True)  # after the window: only the USB code reads it
        ui._usb_refresh()
        client = ui._resolve_client(ui.vars["client"].get())
        pump(ui, lambda: client in ui.buildconfigs)
        return SimpleNamespace(ui=ui, asked=asked, told=told, fake=fake, notes=notes)

    return make


def tick(ui):
    ui._usb_tick(DEVICE["id"], True)


def settle(w):
    pump(w.ui, lambda: not w.ui.usbipd_busy)


def test_install_then_limit_then_share(windows_ui):
    """Not installed: 1a, then (its installer's rule on) 1c once, then 1b for the ticked device;
    each yes runs its step, and the device is shared at the end."""
    w = windows_ui(FakeUsbipd(), [True, True, True])
    tick(w.ui)
    pump(w.ui, lambda: len(w.fake.ran) == 3 and not w.ui.usbipd_busy)
    assert w.fake.ran == ["install", "limit", f"bind {BUSID}"]
    assert [a[1:] for a in w.asked] == [("Install", "Not now"),
                                        ("Limit to this computer", "Leave as is"),
                                        ("Share", "Cancel")]
    assert w.asked[0][0].startswith("To share USB devices without changing their drivers")
    assert "(network port 3240)" in w.asked[1][0]
    assert w.asked[2][0].startswith("Share FT232R USB UART with the remote computer?")
    assert w.told == []
    assert w.ui.usb_devices[0]["usbipd"] == "shared" and w.ui.usbipd_firewall is False
    assert w.ui.settings["usbipd_limit_asked"] is True
    assert "USB: usbipd bind --busid 2-3 (0403:6001): exit 0" in log_text(w.ui)


def test_not_now_is_asked_once(windows_ui):
    w = windows_ui(FakeUsbipd(), [False])
    tick(w.ui)
    tick(w.ui)
    settle(w)
    assert len(w.asked) == 1 and w.fake.ran == []


def test_installed_by_hand_asks_the_firewall_once_then_shares(windows_ui):
    """usbipd-win installed by the user: the tick offers 1c once ("Leave as is" is kept, never
    asked again), then 1b."""
    w = windows_ui(FakeUsbipd(installed=True), [False, True, True])
    pump(w.ui, lambda: w.ui.usbipd_firewall is True)  # the refresh asked its rule
    tick(w.ui)
    pump(w.ui, lambda: len(w.asked) == 2 and not w.ui.usbipd_busy)
    assert w.fake.ran == [f"bind {BUSID}"]
    assert [a[1] for a in w.asked] == ["Limit to this computer", "Share"]
    w.fake.state = "Not shared"  # unbound by hand: ticked again, only 1b
    w.ui._usb_refresh()
    w.asked.clear()
    w.ui.usb_devices[0]["usbipd"] = "not shared"
    w.fake.bind = (None, "cancelled")
    tick(w.ui)
    settle(w)
    assert [a[1] for a in w.asked] == ["Share"] and w.told == []  # declined UAC: no hint


@pytest.mark.parametrize("step", ["install", "bind", "limit"])
def test_a_step_that_fails_says_the_command(windows_ui, step):
    """1d: the exact command, in a terminal opened as administrator, except winget's."""
    fake = FakeUsbipd(installed=step != "install", install_ok=False, bind=(1, "Access denied"),
                      limit=(1, "No MSFT_NetFirewallRule objects found"), rule_on=step != "bind")
    w = windows_ui(fake, [True, True, True])
    if step == "limit":
        w.ui.usbipd_firewall = True
        w.ui._usbipd_limit_offer()
    else:
        tick(w.ui)
    settle(w)
    assert len(w.told) == 1
    assert w.told[0] == {
        "install": "Couldn't install usbipd-win automatically. Run this in a terminal, then try "
                   "again: winget install usbipd",
        "bind": "Couldn't share FT232R USB UART automatically. Run this in a terminal opened as "
                "administrator, then try again: usbipd bind --busid 2-3",
        "limit": "Couldn't limit usbipd-win to this computer automatically. Run this in a "
                 "terminal opened as administrator, then try again: Disable-NetFirewallRule "
                 "-DisplayName usbipd"}[step]


def test_nothing_is_offered_for_a_client_without_the_backend(windows_ui):
    w = windows_ui(FakeUsbipd(), [], usbip=False)
    tick(w.ui)
    settle(w)
    assert w.asked == [] and w.fake.ran == []


def test_after_the_session_the_device_is_back(monkeypatch):
    """The log says each device lent through usbipd-win is back on this computer (shared
    again), or what usbipd-win says of it."""
    from rdp_kit_client import app
    said = []
    me = SimpleNamespace(usbip_lent=[("0403:6001", "FT232R USB UART")], say=said.append)
    monkeypatch.setattr(app, "usbipd_listing_now", lambda: listing("Shared"))
    app.Session._usbip_back(me)
    monkeypatch.setattr(app, "usbipd_listing_now", lambda: listing("Attached"))
    app.Session._usbip_back(me)
    monkeypatch.setattr(app, "usbipd_listing_now", lambda: None)
    app.Session._usbip_back(me)
    assert said == ["FT232R USB UART is back on this PC.",
                    "USB: FT232R USB UART (0403:6001): usbipd-win says attached"]


def test_a_step_that_raises_is_said_and_frees_the_next(windows_ui):
    """A step whose code raises (ctypes, say) is logged with the command to run, and the
    next tick can offer again: never left busy."""
    fake = FakeUsbipd(installed=True)

    def broken(busid):
        raise OSError("ShellExecuteEx is gone")

    fake.usbipd_bind = broken
    w = windows_ui(fake, [True, True, True])
    tick(w.ui)
    settle(w)
    assert "failed: ShellExecuteEx is gone" in log_text(w.ui)
    assert w.told[-1].endswith("usbipd bind --busid 2-3")
    tick(w.ui)
    settle(w)
    assert [a[1] for a in w.asked].count("Share") == 2


@pytest.mark.parametrize("wsl", [False, True])
def test_the_firewall_question_warns_about_wsl_only_with_wsl(windows_ui, wsl):
    """1c with a WSL distribution: the PO's line above the buttons, and [Leave as is] the
    default (Return keeps the rule); without WSL neither."""
    w = windows_ui(FakeUsbipd(installed=True, wsl=wsl), [False])
    w.ui.usbipd_firewall = True
    w.ui._usbipd_limit_offer()
    settle(w)
    note, default_no = w.notes[0]
    assert default_no is wsl
    assert note == ("You have WSL: limiting usbipd-win to this computer stops `usbipd attach "
                    "--wsl` from working. If you share devices with WSL, leave it as is."
                    if wsl else "")
    assert w.fake.ran == []


def test_the_list_follows_devices_plugged_in_or_out(windows_ui, monkeypatch):
    """Hot-plug: a device plugged in shows up without Refresh, and goes when unplugged."""
    from rdp_kit_client import app
    monkeypatch.setattr(app, "USB_WATCH_MS", 50)
    w = windows_ui(FakeUsbipd(installed=True), [])
    plugged = [dict(DEVICE)]
    monkeypatch.setattr(app.usbdev, "list_devices", lambda: [dict(d) for d in plugged])
    w.ui._usb_watch()
    stick = {"id": "0781:5581", "name": "Ultra", "kind": "storage", "winusb": False}
    plugged.append(stick)
    pump(w.ui, lambda: [d["id"] for d in w.ui.usb_devices] == ["0403:6001", "0781:5581"])
    plugged.pop(0)
    pump(w.ui, lambda: [d["id"] for d in w.ui.usb_devices] == ["0781:5581"])
    assert "USB devices: a device was plugged in or out, the list follows" in log_text(w.ui)


def test_a_device_shared_by_hand_still_gets_the_firewall_question(windows_ui):
    """usbipd-win and the device both set up by hand: no share step, but 1c is still offered
    once on the tick (the README pointer under the list is gone: the tool asks instead)."""
    fake = FakeUsbipd(installed=True)
    fake.state = "Shared"
    w = windows_ui(fake, [True])
    pump(w.ui, lambda: w.ui.usbipd_firewall is True)
    tick(w.ui)
    settle(w)
    assert [a[1] for a in w.asked] == ["Limit to this computer"] and w.fake.ran == ["limit"]
