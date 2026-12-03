"""What a server said last time: its codecs and screens per saved connection (server_memory.py),
the Display tab's marks and ticks, and /server-screens at Connect."""

import json
from datetime import datetime

import pytest
from helpers import log_text, pump

from rdp_kit_client import server_memory as srvmem

# copied from a real run's client log (FreeRDP 20261202.21's SDL client against the kit's X11
# shadow server with three screens: freerdp-comp-sdl-g4 runs/windows-all.v4/client.log)
REAL_CAN = ("[22:19:56:344] [1481446:00169b32] [INFO][com.freerdp.channels.astats.client] - "
            "[astats_on_data_received]: server can: AV1 4:2:0 8-bit: libaom (software); "
            "AV1 4:4:4 8-bit: libaom (software)")
REAL_SCREENS = ("[22:19:56:344] [1481446:00169b32] [INFO][com.freerdp.channels.astats.client] - "
                "[astats_on_data_received]: server screens: 1: 1280x720 at 0,0 (primary, shared); "
                "2: 1280x720 at 1280,0 (shared); 3: 1280x720 at 2560,0 (shared)")
WHEN = datetime(2026, 12, 3, 9, 30)
LAB = {"host": "rdp.example.com", "port": ""}


def test_the_real_lines_read():
    what, text = srvmem.read_line(REAL_CAN)
    assert what == srvmem.CAN
    assert srvmem.parse_abilities(text) == [
        srvmem.Ability("AV1", 420, 8, "libaom", "software", False),
        srvmem.Ability("AV1", 444, 8, "libaom", "software", False)]
    what, text = srvmem.read_line(REAL_SCREENS)
    assert what == srvmem.SCREENS
    assert srvmem.parse_screens(text) == [srvmem.Screen(1, 1280, 720, 0, 0, True),
                                          srvmem.Screen(2, 1280, 720, 1280, 0, False),
                                          srvmem.Screen(3, 1280, 720, 2560, 0, False)]


@pytest.mark.parametrize("line", [
    "[INFO][fake] - connected",
    "[INFO][com.freerdp.client.SDL] - [x]: /server-screens: the server has no screen 3 (it has 2)",
    "this server can: AV1 4:2:0 8-bit",  # the overlay's own words, not the channel's
])
def test_other_lines_are_not_lists(line):
    assert srvmem.read_line(line) is None


def test_odd_entries_are_left_out_the_rest_kept():
    text = ("HEVC 4:4:4 10-bit: Kvazaar (hardware, off); garbage; H.264 4:2:0 8-bit OpenH264 "
            "(software); H.264 4:2:0 8-bit: Media Foundation (hardware); AV2 4:4:4 8-bit: libavm")
    assert srvmem.parse_abilities(text) == [
        srvmem.Ability("HEVC", 444, 10, "Kvazaar", "hardware", True),
        srvmem.Ability("H.264", 420, 8, "Media Foundation", "hardware", False)]
    assert srvmem.parse_abilities("no video codec") == []
    assert srvmem.parse_screens("none") == []
    # negative places (a screen left of the primary), one number once, 0 is no screen
    assert srvmem.parse_screens("2: 800x600 at -800,0; 2: 1x1 at 0,0; 0: 1x1 at 0,0; x") == [
        srvmem.Screen(2, 800, 600, -800, 0, False)]


@pytest.mark.parametrize("row, i444, said", [
    ("av1", False, ("could", "")),
    ("av1", True, ("could", "")),
    ("hevc", True, ("off", "")),          # every HEVC entry is off
    ("h264", True, ("other", "4:2:0")),   # only 4:2:0 told
    ("av2", True, ("couldn't", "")),      # not named at all
    ("rfx", True, ("", "")),              # the list never names RemoteFX
])
def test_codec_hints(row, i444, said):
    abilities = srvmem.parse_abilities(
        "AV1 4:2:0 8-bit: libaom (software); AV1 4:4:4 8-bit: libaom (software); "
        "HEVC 4:4:4 8-bit: Kvazaar (software, off); H.264 4:2:0 8-bit: OpenH264 (software)")
    assert srvmem.codec_hint(row, i444, abilities) == said


@pytest.mark.parametrize("pick, windows, windows_ok, value, dropped, no_windows", [
    ("1,3", False, True, "1,3", [], False),
    ("3, 1,3", True, True, "3,1,windows", [], False),   # each once, in the order picked
    ("1,4", False, True, "1", [4], False),              # 4 was not in the list: left out
    ("4", False, True, None, [4], False),               # nothing left: all of them
    ("4", True, True, "windows", [4], False),           # all of them, each in a window
    ("", True, True, "windows", [], False),
    ("1,3", True, False, "1,3", [], True),              # a client before ",windows"
    ("", False, True, None, [], False),
])
def test_screens_value(pick, windows, windows_ok, value, dropped, no_windows):
    told = srvmem.parse_screens("1: 1280x720 at 0,0; 2: 1280x720 at 1280,0; 3: 1x1 at 9,9")
    assert srvmem.screens_value(pick, windows, told, windows_ok) == (value, dropped, no_windows)


def test_never_told_sends_the_pick_as_it_is():
    """No memory: every number goes; the client checks it against the live list."""
    assert srvmem.screens_value("1,7", False, None, True) == ("1,7", [], False)


def test_a_saved_memory_round_trips(tmp_path):
    path = tmp_path / "cfg" / "servers.json"
    memory = srvmem.Memory(path)
    name = "实验室 lab"  # any name a user gives, kept in UTF-8
    assert memory.remember(name, LAB, srvmem.CAN, REAL_CAN.split("server can: ")[1], WHEN)
    assert memory.remember(name, LAB, srvmem.SCREENS, "1: 1280x720 at 0,0 (primary)", WHEN)
    assert "实验室" in path.read_text(encoding="utf-8")

    again = srvmem.Memory(path)
    abilities, when = again.abilities(name, LAB)
    assert [a.chroma for a in abilities] == [420, 444] and when == WHEN
    assert again.screens(name, {"host": "RDP.example.com ", "port": "3389"})[0][0].primary
    # the same list the same day: no new write; another day: the time moves on
    assert not again.remember(name, LAB, srvmem.CAN, REAL_CAN.split("server can: ")[1], WHEN)
    later = datetime(2026, 12, 4, 8, 0)
    assert again.remember(name, LAB, srvmem.CAN, REAL_CAN.split("server can: ")[1], later)
    assert srvmem.Memory(path).abilities(name, LAB)[1] == later


def test_another_server_under_the_name_has_no_memory(tmp_path):
    memory = srvmem.Memory(tmp_path / "servers.json")
    memory.remember("lab", LAB, srvmem.CAN, "AV1 4:2:0 8-bit: libaom (software)", WHEN)
    moved = {"host": "rdp.example.com", "port": "3390"}
    assert memory.abilities("lab", moved) is None
    memory.remember("lab", moved, srvmem.SCREENS, "none", WHEN)  # it spoke: a new memory
    assert memory.abilities("lab", moved) is None and memory.screens("lab", moved) == ([], WHEN)
    assert memory.abilities("lab", LAB) is None  # the old one is gone with it


@pytest.mark.parametrize("text", ["", "not json", "[1, 2]", '{"lab": "x"}',
                                  '{"lab": {"server": "rdp.example.com:3389", "abilities": 1}}'])
def test_a_broken_file_is_no_memory(tmp_path, text):
    path = tmp_path / "servers.json"
    path.write_text(text, encoding="utf-8")
    memory = srvmem.Memory(path)
    assert memory.abilities("lab", LAB) is None and memory.screens("lab", LAB) is None


# ---- the window ----------------------------------------------------------------------------

def named(widget, name):
    for child in widget.winfo_children():
        if child.winfo_name() == name:
            return child
        found = named(child, name)
        if found is not None:
            return found
    return None


def saved_memory(home, screens="1: 1280x720 at 0,0 (primary); 2: 1280x720 at 1280,0"):
    """A memory on disk as an earlier session left it: AV1 both colours, two screens."""
    from rdp_kit_client.names import config_dir
    path = config_dir() / "servers.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"lab": {
        "server": "rdp.example.com:3389",
        "abilities": "AV1 4:2:0 8-bit: libaom (software); AV1 4:4:4 8-bit: libaom (software)",
        "abilities_at": "2026-12-03T09:30:00", "screens": screens,
        "screens_at": "2026-12-03T09:30:00"}}), encoding="utf-8")
    return path


def open_lab(ui, **fields):
    ui._fill("lab", {"host": "rdp.example.com", **fields}, "")
    ui.root.update()


def test_the_codec_rows_show_what_the_server_could(make_ui, fake_client, home):
    saved_memory(home)
    ui = make_ui()
    open_lab(ui)
    assert named(ui.root, "codec-av1-server").cget("text") == "this server could, last time"
    assert named(ui.root, "codec-hevc-server").cget("text") == "this server couldn't, last time"
    assert named(ui.root, "codec-rfx-server").cget("text") == ""
    note = named(ui.root, "codec-memory").cget("text")
    assert "rdp.example.com:3389" in note and "2026-12-03" in note
    # a hint, never a block: the row the server couldn't stays choosable
    assert named(ui.root, "codec-hevc-on").instate(["!disabled"])
    # another server in the form: no marks
    ui.vars["port"].set("3390")
    ui.root.update()
    assert named(ui.root, "codec-av1-server") is None
    assert named(ui.root, "codec-memory").cget("text") == ""


def test_the_screens_show_and_tick_into_the_pick(make_ui, fake_client, home):
    saved_memory(home)
    ui = make_ui()
    open_lab(ui)
    one = named(ui.root, "screen-1")
    assert one.cget("text") == "1: 1280x720 at 0,0 (primary)"
    assert named(ui.root, "screen-2").cget("text") == "2: 1280x720 at 1280,0"
    named(ui.root, "screen-2").invoke()
    assert ui.vars["server_screens"].get() == "2"
    assert "/server-screens:2" in ui.preview.get("1.0", "end")
    named(ui.root, "screen-windows").invoke()
    assert "/server-screens:2,windows" in ui.preview.get("1.0", "end")


def test_no_memory_says_how_to_get_one(make_ui, fake_client, home):
    ui = make_ui()
    open_lab(ui)
    assert named(ui.root, "screen-1") is None
    assert "Connect once" in ui.screens_note.cget("text")
    assert "/server-screens" not in ui.preview.get("1.0", "end")  # nothing picked: as before


def test_connect_leaves_out_a_screen_the_server_did_not_have(make_ui, fake_client, home):
    """The saved pick 1,3 against a memory of screens 1 and 2: 3 is left out with a line in
    the log; 3 still shows, unticked-able, as not in its list."""
    saved_memory(home)
    ui = make_ui()
    open_lab(ui, server_screens="1,3", server_windows=True)
    assert named(ui.root, "screen-3").cget("text") == "3: not in its list last time"
    assert ui._launch("lab", {"host": "rdp.example.com", "server_screens": "1,3",
                              "server_windows": True}, "s3cret!") is True
    pump(ui, lambda: fake_client.exists() and not ui.sessions)
    lines = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert "/server-screens:1,windows" in lines
    assert "lab: the server had no screen 3 last time (2026-12-03); showing 1" in log_text(ui)


def test_a_client_before_windows_gets_one_window(make_ui, fake_client, home, monkeypatch):
    monkeypatch.setenv("FAKE_NO_SCREEN_WINDOWS", "1")
    saved_memory(home)
    ui = make_ui()
    assert ui._launch("lab", {"host": "rdp.example.com", "server_screens": "2",
                              "server_windows": True}, "s3cret!") is True
    pump(ui, lambda: fake_client.exists() and not ui.sessions)
    lines = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert "/server-screens:2" in lines
    assert "cannot show each screen in a window of its own (FreeRDP 20261202.21" in log_text(ui)


def test_a_client_before_server_screens_connects_with_all(make_ui, fake_client, home,
                                                         monkeypatch):
    monkeypatch.setenv("FAKE_NO_SERVER_SCREENS", "1")
    ui = make_ui()
    assert ui._launch("lab", {"host": "rdp.example.com", "server_screens": "2"},
                      "s3cret!") is True
    pump(ui, lambda: fake_client.exists() and not ui.sessions)
    lines = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert not any(a.startswith("/server-screens") for a in lines)
    assert "cannot pick the server's screens" in log_text(ui)


def test_a_session_remembers_what_its_server_said(make_ui, fake_client, home, monkeypatch):
    """The client's real lines, said in a session: kept for the connection, shown at once
    when it is the one in the form; deleting the connection forgets them."""
    monkeypatch.setenv("FAKE_SAY", "\n".join([REAL_CAN, REAL_SCREENS]))
    ui = make_ui()
    open_lab(ui)
    ui.saved["lab"] = ui._form()
    ui._write_saved()
    assert ui._launch("lab", {"host": "rdp.example.com"}, "s3cret!") is True
    pump(ui, lambda: named(ui.root, "screen-3") is not None)
    assert named(ui.root, "codec-av1-server").cget("text") == "this server could, last time"
    stored = json.loads(ui.memory.path.read_text(encoding="utf-8"))
    assert stored["lab"]["server"] == "rdp.example.com:3389"
    assert stored["lab"]["screens"].startswith("1: 1280x720 at 0,0 (primary, shared)")
    assert "lab: remembered what rdp.example.com:3389 said of its screens" in log_text(ui)
    pump(ui, lambda: not ui.sessions)

    ui.saved_list.selection_clear(0, "end")
    ui.saved_list.selection_set(list(ui.saved_list.get(0, "end")).index("lab"))
    monkeypatch.setattr("tkinter.messagebox.askyesno", lambda *a, **k: True)
    ui._delete()
    assert "lab" not in json.loads(ui.memory.path.read_text(encoding="utf-8"))
