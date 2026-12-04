"""The real window, driven like a user, with the fake client recording what it gets."""

import json
import sys
import os
from pathlib import Path

import pytest

from helpers import (button, click, entry_for, has_xdotool, log_text, pump, type_into, widgets,
                     xdo_click, xdo_type)


def check_session(ui, record):
    pump(ui, lambda: ui.running_list.size() == 0)
    got = json.loads(record.read_text(encoding="utf-8"))
    assert got["argv"][1:] == ["/args-from:stdin"]  # nothing secret in the process list
    lines = got["stdin"].splitlines()
    assert {"/v:rdp.example.com", "/u:alice", "/p:s3cret!"} <= set(lines)
    log = log_text(ui)
    assert "connected" in log and "s3cret" not in log  # client output, password hidden
    assert ui.running_list.size() == 0  # the finished session was reaped


def test_connect_with_tk_events(make_ui, fake_client):
    ui = make_ui()
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    type_into(ui, entry_for(ui, ui.vars["user"]), "alice")
    type_into(ui, entry_for(ui, ui.password), "s3cret!")

    preview = ui.preview.get("1.0", "end")
    assert "/v:rdp.example.com" in preview and "s3cret" not in preview

    click(ui, button(ui, "Connect"))
    check_session(ui, fake_client)


@pytest.mark.skipif(not has_xdotool(), reason="needs xdotool")
def test_connect_with_the_x_pointer(make_ui, fake_client):
    ui = make_ui()
    xdo_type(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    xdo_type(ui, entry_for(ui, ui.vars["user"]), "alice")
    xdo_type(ui, entry_for(ui, ui.password), "s3cret!")
    xdo_click(ui, button(ui, "Connect"))
    check_session(ui, fake_client)


def test_save_and_reload_a_connection(make_ui, fake_client, home):
    ui = make_ui()
    type_into(ui, entry_for(ui, ui.name), "lab")
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    type_into(ui, entry_for(ui, ui.password), "s3cret!")
    click(ui, button(ui, "Save"))
    assert ui.saved_list.get(0, "end") == ("lab",)
    stored = ui.store.read_text(encoding="utf-8")
    assert ui.store.is_relative_to(home)  # the throwaway one, not the real profiles
    assert "rdp.example.com" in stored and "s3cret" not in stored  # never on disk

    again = make_ui()  # a second window reads the same file
    assert again.saved_list.get(0, "end") == ("lab",)


def program(path):
    """An empty executable at path (with .exe on Windows)."""
    from rdp_kit_client import app
    path = path.with_name(path.name + app.EXE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_only_sdl_clients_are_found(home, monkeypatch):
    from rdp_kit_client import app
    on_path = [program(home / "bin" / n) for n in ("xfreerdp3", "wfreerdp", "sdl-freerdp3")]
    build = home / "projects" / "FreeRDP" / "build" / "client"
    program(build / "SDL" / "SDL2" / "sdl2-freerdp")
    sdl3 = program(build / "SDL" / "SDL3" / "sdl3-freerdp")
    monkeypatch.setenv("PATH", str(home / "bin"))
    found = [os.path.normcase(c) for c in app.find_clients()]  # which() gives PATHEXT's .EXE
    assert found == [os.path.normcase(on_path[2]), os.path.normcase(sdl3)]


def test_the_first_folder_on_path_wins(home, monkeypatch):
    from rdp_kit_client import app
    # a release's launcher puts its own bin/ before the system's folders;
    # its sdl-freerdp must come before the system's sdl-freerdp3, which
    # comes first by name
    own = program(home / "release" / "bin" / "sdl-freerdp")
    system = program(home / "usr" / "bin" / "sdl-freerdp3")
    monkeypatch.setenv("PATH", os.pathsep.join([str(home / "release" / "bin"),
                                                str(home / "usr" / "bin")]))
    found = [os.path.normcase(c) for c in app.find_clients()]
    assert found == [os.path.normcase(own), os.path.normcase(system)]


@pytest.mark.skipif(os.name == "nt", reason="symlinks need extra rights on Windows")
def test_one_program_is_listed_once(home, monkeypatch):
    from rdp_kit_client import app
    # merged /usr: /bin is a link to /usr/bin, and PATH has both
    real = program(home / "usr" / "bin" / "sdl-freerdp3")
    (home / "bin").symlink_to(home / "usr" / "bin")
    monkeypatch.setenv("PATH", os.pathsep.join([str(home / "usr" / "bin"), str(home / "bin")]))
    assert app.find_clients() == [real]


def test_the_client_in_the_wheel_comes_first(home, monkeypatch):
    """Auto tries the wheel's client before an installed one (a distribution's is
    often older); the installed one stays in the list, one pick away."""
    from rdp_kit_client import app
    own = program(home / "wheel" / "client" / "sdl-freerdp")
    monkeypatch.setattr(app, "BUNDLED", Path(own))
    monkeypatch.setenv("PATH", str(home / "bin"))
    assert app.find_clients() == [own]
    installed = program(home / "bin" / "sdl-freerdp3")
    found = [os.path.normcase(c) for c in app.find_clients()]
    assert found == [os.path.normcase(own), os.path.normcase(installed)]


def test_auto_passes_over_a_wheel_client_that_cannot_start(make_ui, fake_client, monkeypatch,
                                                          home):
    """The wheel's client first must not block a working installed one, on a
    system that lacks a library it needs."""
    from rdp_kit_client import app
    own = program(home / "wheel" / "client" / "sdl-freerdp")
    real = app.probe_client
    monkeypatch.setattr(app, "probe_client",
                        lambda c: (None, "no libpulse.so.0") if c == own else real(c))
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    ui = make_ui()
    ui.clients = [own, ui.clients[0]]  # the fake one stands for the installed client
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    type_into(ui, entry_for(ui, ui.password), "s3cret!")
    click(ui, button(ui, "Connect"))
    pump(ui, fake_client.exists)
    assert errors == [] and fake_client.exists()
    assert ui._resolve_client(app.AUTO) == ui.clients[1]  # the preview agrees


def test_when_no_client_starts_connect_says_why(make_ui, fake_client, monkeypatch, home):
    from rdp_kit_client import app
    own = program(home / "wheel" / "client" / "sdl-freerdp")
    monkeypatch.setattr(app, "probe_client", lambda c: (None, "no libpulse.so.0"))
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    ui = make_ui()
    ui.clients = [own, ui.clients[0]]
    assert ui._launch("demo", {"host": "rdp.example.com"}, "s3cret!") is False
    assert len(errors) == 1 and "did not start" in errors[0] and own in errors[0]
    assert not fake_client.exists()


def test_auto_passes_over_an_old_client(make_ui, fake_client, monkeypatch, home):
    from rdp_kit_client import app
    own = program(home / "wheel" / "client" / "sdl-freerdp")
    monkeypatch.setattr(app, "BUNDLED", Path(own))
    monkeypatch.setenv("FAKE_VERSION", "2.11.7")
    real = app.probe_client
    monkeypatch.setattr(app, "probe_client", lambda c: (3, "") if c == own else real(c))
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    ui = make_ui()
    old = next(c for c in ui.clients if c != own)  # the fake one, not a real client
    ui.clients = [old, own]  # an old client first, as when the wheel has none of its own
    ui.vars["client"].set(app.AUTO)
    assert ui._resolve_client(app.AUTO) != own  # the preview starts no program to learn it
    ui._ask_versions()
    assert ui._resolve_client(app.AUTO) == own
    assert not errors


def test_a_client_that_cannot_start_says_why(make_ui, fake_client, monkeypatch):
    from rdp_kit_client import app
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    monkeypatch.setattr(app, "probe_client", lambda client: (None, "no libpulse.so.0"))
    ui = make_ui()
    assert ui._launch("demo", {"host": "rdp.example.com"}, None) is False
    assert len(errors) == 1 and "did not start" in errors[0] and "libpulse" in errors[0]


def test_an_old_client_is_refused(make_ui, fake_client, monkeypatch):
    from rdp_kit_client import app
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    monkeypatch.setenv("FAKE_VERSION", "2.11.7")
    ui = make_ui()
    ui.clients = ui.clients[:1]  # the fake one alone: auto would pass over it to a real one
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    type_into(ui, entry_for(ui, ui.password), "s3cret!")
    click(ui, button(ui, "Connect"))
    assert len(errors) == 1 and "is not a FreeRDP 3 client" in errors[0]
    assert not fake_client.exists()  # never started: the password stays off the command line


def test_a_client_of_unknown_version_is_tried(make_ui, fake_client, monkeypatch):
    """A client whose /version cannot be read (too slow on a busy computer, or no
    version in its answer) is started all the same, with a word in the log: unknown
    is not old (kit run 41180196907 refused a FreeRDP 3 client that way)."""
    from rdp_kit_client import app
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    monkeypatch.setenv("FAKE_VERSION", "unknown")
    ui = make_ui()
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    type_into(ui, entry_for(ui, ui.password), "s3cret!")
    click(ui, button(ui, "Connect"))
    pump(ui, fake_client.exists)
    assert errors == [] and fake_client.exists()
    assert "could not tell" in log_text(ui)


def test_auto_asks_an_unknown_client_once(make_ui, fake_client, monkeypatch):
    """Auto with a client it cannot tell: one /version per Connect, not one for auto
    and one more for Connect, since each can wait VERSION_TIMEOUT on the Tk thread."""
    from rdp_kit_client import app
    asked = []
    monkeypatch.setattr(app, "probe_client", lambda c: asked.append(c) or (None, ""))
    ui = make_ui()
    ui.clients = ui.clients[:1]
    ui.vars["client"].set(app.AUTO)
    ui._launch("demo", {"host": "rdp.example.com", "client": app.AUTO}, "s3cret!")
    pump(ui, fake_client.exists)
    assert asked == ui.clients and fake_client.exists()
    assert ui.clients[0] not in ui.versions  # unknown is asked again next time


def test_auto_saved_by_an_older_version_is_still_auto(make_ui, fake_client):
    from rdp_kit_client import app
    ui = make_ui()
    ui.store.parent.mkdir(parents=True, exist_ok=True)
    ui.store.write_text(json.dumps({"lab": {"host": "h", "client": app.OLD_AUTO}}),
                        encoding="utf-8")
    assert make_ui().saved["lab"]["client"] == app.AUTO


def old_wheel_client(home):
    """The client of an older rdp-kit-client, in the folder uvx unpacked that release into."""
    site = home / ".cache" / "uv" / "archive-v0" / "CiSoZQU4" / "lib" / "site-packages"
    return program(site / "rdp_kit_client" / "client" / "sdl-freerdp")


def test_a_wheel_client_is_saved_as_auto(home, monkeypatch):
    """Any rdp-kit-client's own client, this one's or an older release's, is auto: a path
    into a release's folder would run that release's client after the next upgrade.
    A client the user chose elsewhere stays as chosen."""
    from rdp_kit_client import app
    own = program(home / "wheel" / "client" / "sdl-freerdp")
    monkeypatch.setattr(app, "BUNDLED", Path(own))
    for auto in (old_wheel_client(home), own, f" {own} ", "", app.OLD_AUTO, app.AUTO):
        assert app.saved_client(auto) == app.AUTO, auto
    build = program(home / "projects" / "FreeRDP" / "build" / "client" / "SDL" / "SDL3"
                    / "sdl-freerdp")
    for chosen in ("/usr/bin/sdl-freerdp3", "sdl-freerdp3", build,
                   str(home / "rdp_kit_client" / "sdl-freerdp")):
        assert app.saved_client(chosen) == chosen


def test_a_client_saved_from_an_older_release_becomes_auto(make_ui, fake_client, home):
    """Seen on macOS (2026-11-12): profiles held the client of 20261106.3 in an old uv
    cache folder; it could not read the server's AV2 and the session closed at once."""
    from rdp_kit_client import app
    old = old_wheel_client(home)
    ui = make_ui()
    ui.store.parent.mkdir(parents=True, exist_ok=True)
    ui.store.write_text(json.dumps({"lab": {"host": "h", "client": old},
                                    "mine": {"host": "h", "client": "/usr/bin/sdl-freerdp3"}}),
                        encoding="utf-8")
    again = make_ui()
    assert again.saved["lab"]["client"] == app.AUTO
    assert again.saved["mine"]["client"] == "/usr/bin/sdl-freerdp3"
    log = log_text(again)
    assert f"'lab': its client {old} came with another RDP Kit Client or freerdp-tk" in log
    assert "'mine'" not in log
    again.saved_list.selection_set(again.visible.index("lab"))
    again._on_select()
    assert again.name.get() == "lab"
    assert again.vars["client"].get() == app.AUTO and not again._changed()
    click(again, button(again, "Save"))
    assert json.loads(again.store.read_text(encoding="utf-8"))["lab"]["client"] == app.AUTO


def test_choosing_the_wheel_client_saves_auto(make_ui, fake_client, home, monkeypatch):
    """The Client list shows the wheel's client as its path; picking it must not save
    that path, which the next release would leave behind."""
    from rdp_kit_client import app
    own = program(home / "wheel" / "client" / "sdl-freerdp")
    monkeypatch.setattr(app, "BUNDLED", Path(own))
    ui = make_ui()
    from tkinter import ttk
    box = next(w for w in widgets(ui) if isinstance(w, ttk.Combobox)
               and own in w.cget("values"))
    box.set(own)
    pump(ui, lambda: ui.vars["client"].get() == own)
    type_into(ui, entry_for(ui, ui.name), "lab")
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    click(ui, button(ui, "Save"))
    assert json.loads(ui.store.read_text(encoding="utf-8"))["lab"]["client"] == app.AUTO
    assert ui.vars["client"].get() == app.AUTO and not ui._changed()
    assert ui._resolve_client(app.AUTO) == own  # auto still runs it


def test_the_window_is_called_rdp_kit_client(home, monkeypatch):
    """Not "FreeRDP": a window list then shows which window is this one, and the
    session's own window ("FreeRDP: host", which the kit's demo looks for) stays apart."""
    import tkinter as tk
    from rdp_kit_client import app
    titles = []

    def instead_of_the_loop(root):
        titles.append(root.title())
        for child in root.winfo_children():
            if isinstance(child, app.App):
                child.keyring.close(timeout=5)
        root.destroy()

    monkeypatch.setattr(tk.Tk, "mainloop", instead_of_the_loop)
    app.main()
    assert titles == [f"RDP Kit Client {app.__version__}"]


def test_about_shows_the_version_and_the_release_notes(make_ui):
    from tkinter import ttk
    from rdp_kit_client import app
    ui = make_ui()
    click(ui, button(ui, "About"))
    pump(ui, lambda: getattr(ui, "about", None) is not None)
    labels = []

    def walk(widget):
        for child in widget.winfo_children():
            if isinstance(child, ttk.Label):
                labels.append(child.cget("text"))
            walk(child)

    walk(ui.about)
    assert f"RDP Kit Client {app.__version__}" in labels
    assert "Client in use" in labels and "Runs on" in labels
    notes = app.show_text(ui.root, "Release notes", app.release_notes())
    text = next(c for c in notes.winfo_children()[0].winfo_children()
                if c.winfo_class() == "Text").get("1.0", "end")
    assert "## 20261107.3" in text
    notes.destroy()
    ui.about.destroy()


def test_the_codec_rows_are_found_by_name(make_ui):
    """Outside drivers (the kit's demo, hook/drive.py) find a codec's row by its widgets'
    names, codec-<id>-on/-colour/-bits/-up/-down, in any language. The client's own order at
    first; AV1's arrow up makes AV1 first, its list sent as written."""
    from rdp_kit_client import app
    ui = make_ui()
    assert ui.vars["gfx"].get() == "(default)"

    def named(widget, name):
        for child in widget.winfo_children():
            if child.winfo_name() == name:
                return child
            found = named(child, name)
            if found is not None:
                return found
        return None

    named(ui.root, "codec-av1-up").invoke()
    pump(ui, lambda: ui.vars["gfx"].get() == "AV1:i444,HEVC:i420,AV2:i444,AVC444,AVC420,RFX,"
                                              "progressive")
    named(ui.root, "codec-av2-on").invoke()  # untick AV2: named off, or FreeRDP keeps it on
    pump(ui, lambda: ui.vars["gfx"].get().endswith(",AV2:off"))
    assert "/gfx:" + ui.vars["gfx"].get() in app.build_args({**ui._values(), "host": "h"}, "")
    assert named(ui.root, "codec-av1-up").instate(["disabled"])  # first: no arrow up
    assert named(ui.root, "codec-av1-bits").instate(["disabled"])  # AV1 10-bit comes later


@pytest.mark.parametrize("saved", [{}, {"gfx_strict": False}, {"gfx_strict": True}])
def test_a_list_is_kept_default_order_lets_the_server_choose(saved):
    """Two ways only (the owner, 2026-12-02: "once specified, no fallback"): a list of your own
    is kept, whatever an earlier version saved as "use what it sends"; Default order (and the
    older Off) names nothing to keep."""
    from rdp_kit_client import app
    assert "gfx_strict" not in app.FIELDS  # no setting to swap the list for another codec
    base = {**app.FIELDS, "host": "h", **saved}
    assert app.codec_list.STRICT_ARG not in app.build_args(base, "")  # Default order
    assert app.codec_list.STRICT_ARG in app.build_args({**base, "gfx": "HEVC:i444:10"}, "")
    assert app.codec_list.STRICT_ARG not in app.build_args({**base, "gfx": "off"}, "")
    assert not any(a.startswith("-gfx-codec-strict") for a in
                   app.build_args({**base, "gfx": "AV1:i444"}, ""))


def test_the_display_tab_has_no_fallback_choice(make_ui):
    """The old "If the server sends none of these: use what it sends / disconnect" is gone; one
    note under the list says what a change does."""
    from tkinter import ttk
    ui = make_ui()
    texts = {str(w.cget("text")) for w in widgets(ui) if isinstance(w, (ttk.Label,
                                                                       ttk.Radiobutton))}
    assert not {t for t in texts if "use what it sends" in t or "none of these" in t}
    assert ("Change any row and the client insists on your list; Default order lets the "
            "server choose.") in texts


def test_list_and_pick_monitors(make_ui, fake_client, monkeypatch):
    from rdp_kit_client import app
    shown = []

    def pick(root, monitors, chosen, own):
        shown.append(([(m["id"], m["name"], m["primary"]) for m in monitors], chosen, own))
        return ["2"], {"2": "scale:150", "7": "pixels"}

    monkeypatch.setattr(app, "pick_monitors", pick)
    ui = make_ui()
    ui.vars["monitors"].set("1")
    ui.vars["hidpi_monitors"].set("7:pixels")  # saved for a monitor not here now
    click(ui, button(ui, f"List{app.GLYPHS['dots']}"))
    pump(ui, lambda: ui.vars["monitors"].get() == "2")
    assert shown == [([("1", "Built-in Retina Display", True), ("2", "DELL U2720Q", False)],
                      ["1"], {"7": "pixels"})]
    assert ui.vars["hidpi_monitors"].get() == "2:scale:150,7:pixels"
    # one monitor in a window: no /multimon, so no /monitors either (see build_args)
    assert "/monitors" not in ui.preview.get("1.0", "end")
    assert "/multimon" not in ui.preview.get("1.0", "end")
    assert "/sdl-hidpi:2:scale:150,7:pixels" in ui.preview.get("1.0", "end")
    assert ui.hidpi_note.cget("text") == "Monitors with their own: 2: scale:150, 7: pixels"
    assert button(ui, f"List{app.GLYPHS['dots']}").instate(["!disabled"])


def test_several_monitors_as_one_big_screen(make_ui, fake_client):
    """The choice shows in the preview, and a saved connection from before it keeps
    separate screens, the old behaviour."""
    from rdp_kit_client import app
    ui = make_ui()
    ui._fill("old", {"host": "h", "multimon": True}, "")
    assert ui.vars["multimon_mode"].get() == app.SEPARATE
    preview = lambda: ui.preview.get("1.0", "end")
    pump(ui, lambda: "/multimon" in preview())
    assert "/span" not in preview()
    ui.vars["multimon_mode"].set(app.ONE_BIG)
    pump(ui, lambda: "/multimon /span" in preview())


def test_no_monitors_listed(make_ui, fake_client, monkeypatch):
    from rdp_kit_client import app
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    monkeypatch.setenv("FAKE_MONITORS", "listing 0 monitors:")
    ui = make_ui()
    click(ui, button(ui, f"List{app.GLYPHS['dots']}"))
    pump(ui, lambda: errors)
    assert "found no monitors" in errors[0] and "listing 0 monitors:" in log_text(ui)


def in_rows(widgets, kind):
    """The dialog's widgets of a kind, top row first."""
    return sorted((w for w in widgets if w.winfo_class() == kind),
                  key=lambda w: int(w.grid_info()["row"]))


def closing_on_failure(ui, answer, failed):
    """Run answer; a failure closes the dialog (else it waits for ever) and is kept."""
    def run():
        try:
            answer()
        except Exception as e:  # noqa: BLE001 - reported by the test
            failed.append(e)
            for w in widgets(ui):
                if w.winfo_class() == "Toplevel":
                    w.destroy()
    return run


def test_the_monitor_dialog(make_ui):
    from rdp_kit_client import app
    ui = make_ui()
    failed = []
    monitors = app.parse_monitors("  * [1] [A] 1920x1080\t+0+0\t100%\t2x\n"
                                  "    [3] [B] 1920x1080\t+1920+0")

    def answer():
        dialog = next(w for w in widgets(ui) if w.winfo_class() == "Toplevel")
        mine = [w for w in widgets(ui) if w.winfo_toplevel() is dialog]
        texts = [w.cget("text") for w in mine if w.winfo_class() == "TLabel"]
        assert "100 %, 2x" in texts and "unknown" in texts  # a Retina Mac; 3 said nothing
        boxes = [w for w in mine if w.winfo_class() == "TCheckbutton"]
        click(ui, next(b for b in boxes if b.cget("text").startswith("3:")))  # tick 3
        click(ui, next(b for b in boxes if b.cget("text").startswith("1:")))  # untick 1
        own, spins = in_rows(mine, "TCombobox"), in_rows(mine, "TSpinbox")
        assert [o.get() for o in own] == ["Pixels", "Same as default"]
        assert [s.instate(["disabled"]) for s in spins] == [True, True]
        own[0].set("Same as default")  # 1 goes back to the default
        own[1].set("Scale")  # 3 gets scale:175
        ui.root.update()
        assert spins[1].instate(["!disabled"])
        spins[1].set("175")
        click(ui, next(w for w in mine if w.winfo_class() == "TButton"
                       and w.cget("text") == "OK"))

    ui.root.after(200, closing_on_failure(ui, answer, failed))
    picked = app.pick_monitors(ui.root, monitors, ["1"], {"1": "pixels", "9": "points"})
    assert not failed, failed
    assert picked == (["3"], {"9": "points", "3": "scale:175"})  # 9, not here, keeps its own


def test_the_monitor_dialog_keeps_a_scale_it_cannot_pass(make_ui, monkeypatch):
    """A scale outside 50 to 400 says so and keeps the dialog open."""
    from rdp_kit_client import app
    ui = make_ui()
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror",
                        lambda title, text, **_: errors.append(text))
    monitors = app.parse_monitors("  * [1] [A] 1920x1080\t+0+0")
    failed = []

    def answer():
        dialog = next(w for w in widgets(ui) if w.winfo_class() == "Toplevel")
        mine = [w for w in widgets(ui) if w.winfo_toplevel() is dialog]
        ok = next(w for w in mine if w.winfo_class() == "TButton" and w.cget("text") == "OK")
        next(w for w in mine if w.winfo_class() == "TCombobox").set("Scale")
        next(w for w in mine if w.winfo_class() == "TSpinbox").set("500")
        click(ui, ok)
        assert errors == ["Monitor 1: the scale is a whole number from 50 to 400."]
        assert dialog.winfo_exists()
        next(w for w in mine if w.winfo_class() == "TSpinbox").set("400")
        click(ui, ok)

    ui.root.after(200, closing_on_failure(ui, answer, failed))
    picked = app.pick_monitors(ui.root, monitors, [], {})
    assert not failed, failed
    assert picked == ([], {"1": "scale:400"})


@pytest.mark.parametrize("mac, keys", [(False, "Right Alt + Right Shift + I"),
                                       (True, "Right Option + Right Shift + I")])
def test_show_live_stats_is_saved_per_connection(make_ui, fake_client, monkeypatch, mac, keys):
    """The Display tab's Show live stats passes +sdl-info, names the keys that show or
    hide the overlay in a session, and is kept with each saved connection."""
    from rdp_kit_client import app
    monkeypatch.setattr(app, "IS_MAC", mac)
    app.move_client_hotkeys()  # as main() does before the window
    ui = make_ui()
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() in ("TLabel", "TCheckbutton")]
    assert "Show live stats" in texts
    assert f"Show or hide them in a session: {keys}" in texts
    box = next(w for w in widgets(ui) if w.winfo_class() == "TCheckbutton"
               and w.cget("text") == "Show live stats")
    type_into(ui, entry_for(ui, ui.name), "lab")
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    ui.tabs.select(box.master.tab_page)  # the Display tab, as a user would open it
    ui.root.update()
    click(ui, box)
    pump(ui, lambda: ui.vars["stats"].get())
    assert "+sdl-info" in ui.preview.get("1.0", "end")
    click(ui, button(ui, "Save"))
    ui.name.set("other")
    click(ui, box)
    pump(ui, lambda: not ui.vars["stats"].get())
    assert "+sdl-info" not in ui.preview.get("1.0", "end")
    click(ui, button(ui, "Save"))
    stored = json.loads(ui.store.read_text(encoding="utf-8"))
    assert stored["lab"]["stats"] is True and stored["other"]["stats"] is False
    again = make_ui()
    again.saved_list.selection_set(again.visible.index("lab"))
    again._on_select()
    assert again.vars["stats"].get() is True


def test_no_keys_shown_when_the_client_settings_cannot_be_read(make_ui):
    from rdp_kit_client import app
    path = app.client_prefs_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{ not json", encoding="utf-8")
    ui = make_ui()
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"]
    assert "Show live stats" in [w.cget("text") for w in widgets(ui)
                                 if w.winfo_class() == "TCheckbutton"]
    assert not any(t.startswith("Show or hide them") for t in texts)


@pytest.mark.parametrize("bundled", [True, False])
def test_connect_says_when_the_client_has_no_live_stats(make_ui, fake_client, monkeypatch,
                                                        home, bundled):
    """An older client stops on the unknown +sdl-info a second after it starts; its
    own help tells beforehand, so Connect says why instead."""
    from rdp_kit_client import app
    monkeypatch.setenv("FAKE_NO_STATS", "1")
    if bundled:  # a wheel's client to pick instead; it stays out of auto here
        own = program(home / "wheel" / "client" / "sdl-freerdp")
        monkeypatch.setattr(app, "BUNDLED", Path(own))
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    ui = make_ui()
    client = next(c for c in ui.clients if Path(c).parent == home / "bin")  # the fake one
    v = {"host": "rdp.example.com", "client": client, "stats": True}
    assert ui._launch("demo", v, "s3cret!") is False
    arrow = app.GLYPHS["arrow"]
    assert errors == [f"demo: {client} has no live stats. Untick Display {arrow} Show live stats, "
                      + ("or pick the bundled client." if bundled else "or pick a newer client.")]
    assert not fake_client.exists()
    monkeypatch.delenv("FAKE_NO_STATS")
    assert ui._launch("demo", v, "s3cret!") is False  # the answer is kept, not asked again
    ui.helps.clear()
    assert ui._launch("demo", v, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert "+sdl-info" in json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()


NVIDIA = "0 D3D11VA NVIDIA GeForce RTX 5070 Laptop GPU (AV1 4:2:0 decode)"
AMD = "1 D3D11VA AMD Radeon(TM) 610M (AV1 4:2:0 decode)"
# Linux: the render nodes with a VA-API AV1 decoder, the driver's vendor string first
INTEL_NODE = "Intel iHD driver for Intel(R) Gen Graphics - 25.3.4 () (/dev/dri/renderD129)"
VAAPI = ["0 VA-API Mesa Gallium driver 25.2.3 for AMD Radeon 780M (radeonsi, phoenix) "
         "(/dev/dri/renderD128) (AV1 4:2:0 decode)",
         f"1 VA-API {INTEL_NODE} (AV1 4:2:0 decode)"]


def test_video_decoding_and_its_gpu(make_ui, fake_client, monkeypatch):
    """Display: Video decoding (Hardware first | Software first) and the GPU under it,
    filled from the client's /codec-list as it opens; no GPU to pick with Software first,
    and a word when the client lists none."""
    from rdp_kit_client import app
    monkeypatch.setenv("FAKE_DECODERS", f"{NVIDIA}\n{AMD}")
    ui = make_ui()
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"]
    assert "Video decoding" in texts and "GPU" in texts
    assert ui.gpu_box.get() == "Automatic" and str(ui.gpu_box.cget("state")) == "readonly"
    ui._fill_gpus()  # what opening the list does
    assert list(ui.gpu_box.cget("values")) == ["Automatic", NVIDIA, AMD]
    assert ui.gpu_note.cget("text") == ""
    ui.gpu_box.set(AMD)
    ui.root.update()
    assert ui.vars["gpu"].get() == AMD
    assert "/codec-first:hardware:1" in ui.preview.get("1.0", "end")
    ui.vars["decoding"].set(app.SOFTWARE_FIRST)
    ui.root.update()
    assert str(ui.gpu_box.cget("state")) == "disabled"
    assert "/codec-first:software" in ui.preview.get("1.0", "end")
    assert "/codec-first:hardware" not in ui.preview.get("1.0", "end")
    ui.vars["decoding"].set(app.HARDWARE_FIRST)
    ui.root.update()
    assert str(ui.gpu_box.cget("state")) == "readonly"

    monkeypatch.delenv("FAKE_DECODERS")  # a computer with no hardware decoder, as Linux here
    ui.decoders.clear()
    ui._fill_gpus()
    assert list(ui.gpu_box.cget("values")) == ["Automatic", AMD]  # the saved choice stays
    assert ui.gpu_note.cget("text") == "The client lists no GPU to pick here; Hardware first still takes any it can use."


def test_the_gpu_list_on_linux_comes_from_va_api(make_ui, fake_client, monkeypatch):
    """The GPU list is the same on Linux: the render nodes /codec-list names, one picked
    by its id."""
    monkeypatch.setenv("FAKE_DECODERS", "\n".join(VAAPI))
    ui = make_ui()
    ui._fill_gpus()
    assert list(ui.gpu_box.cget("values")) == ["Automatic", *VAAPI]
    assert ui.gpu_note.cget("text") == ""
    ui.gpu_box.set(VAAPI[1])
    ui.root.update()
    assert "/codec-first:hardware:1" in ui.preview.get("1.0", "end")


@pytest.mark.parametrize("bundled", [True, False])
def test_connect_says_when_the_client_cannot_choose_its_decoder(make_ui, fake_client,
                                                                monkeypatch, home, bundled):
    """A client from before /codec-first would stop on it: Connect says why instead. The
    default passes nothing, so that client still connects with it."""
    from rdp_kit_client import app
    monkeypatch.setenv("FAKE_NO_CODEC_FIRST", "1")
    if bundled:
        own = program(home / "wheel" / "client" / "sdl-freerdp")
        monkeypatch.setattr(app, "BUNDLED", Path(own))
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    ui = make_ui()
    client = next(c for c in ui.clients if Path(c).parent == home / "bin")
    v = {"host": "rdp.example.com", "client": client, "decoding": app.SOFTWARE_FIRST}
    assert ui._launch("demo", v, "s3cret!") is False
    arrow = app.GLYPHS["arrow"]
    assert errors == [f"demo: {client} cannot choose its video decoder. Set Display {arrow} Video "
                      "decoding to Hardware first and its GPU to Automatic, or pick "
                      + ("the bundled client." if bundled else "a newer client.")]
    ui._fill_gpus()
    assert ui.gpu_note.cget("text").startswith("The client cannot list its video decoders")
    assert ui._launch("demo", {**v, "decoding": app.HARDWARE_FIRST}, "s3cret!") is True
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"]
    assert not any(a.startswith("/codec-first") for a in stdin.splitlines())


@pytest.mark.parametrize("said, kind, note", [
    ("D3D11VA 1 AMD Radeon(TM) 610M (hardware), dav1d as fallback",
     "hardware", "hardware decoding on AMD Radeon(TM) 610M (D3D11VA 1)"),
    (f"VA-API 1 {INTEL_NODE} (hardware), dav1d as fallback",
     "hardware", f"hardware decoding on {INTEL_NODE} (VA-API 1)"),
    ("dav1d (software, no GPU with a VA-API AV1 decoder)",  # Linux without one
     "software", "software decoding (dav1d)"),
])
def test_the_live_view_shows_the_decoder_that_runs(make_ui, fake_client, monkeypatch,
                                                   said, kind, note):
    """The client's own line on its AV1 decoder: its kind beside the session in Running,
    the GPU's name under the list; gone with the session."""
    monkeypatch.setenv("FAKE_SAY",
                       f"[INFO][com.freerdp.codec.av1] - [av1_init]: AV1 decoder: {said}")
    monkeypatch.setenv("FAKE_STAY", "3")  # then it ends by itself
    ui = make_ui()
    assert ui._launch("lab", {"host": "rdp.example.com"}, "s3cret!") is True
    session = ui.sessions[0]
    pump(ui, lambda: ui.decoder_note.cget("text"))
    from rdp_kit_client import app
    dot = app.GLYPHS["dot"]
    assert ui.running_list.get(0) == f"{session.label} {dot} {kind}"
    assert ui.decoder_note.cget("text") == f"{session.label}: {note}"
    pump(ui, lambda: not ui.sessions)
    assert ui.decoder_note.cget("text") == ""


def test_the_hidpi_choice(make_ui, fake_client):
    """Display: HiDPI follows the OS by default and passes nothing; Pixels and Scale N %
    pass /sdl-hidpi, the scale only taken with Scale."""
    from rdp_kit_client import app
    ui = make_ui()
    preview = lambda: ui.preview.get("1.0", "end")
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"]
    assert "HiDPI" in texts
    assert ui.hidpi_box.get() == "Follow the OS (per monitor)"
    assert list(ui.hidpi_box.cget("values")) == ["Follow the OS (per monitor)", "Pixels", "Scale"]
    assert ui.hidpi_scale.instate(["disabled"])
    assert ui.hidpi_note.cget("text").startswith("Each monitor goes by its own density")
    pump(ui, lambda: "/v:" in preview() or "/cert:" in preview())
    assert "/sdl-hidpi" not in preview()
    ui.hidpi_box.set("Pixels")
    pump(ui, lambda: "/sdl-hidpi:pixels" in preview())
    assert ui.vars["hidpi"].get() == app.PIXELS
    ui.hidpi_box.set("Scale")
    ui.hidpi_scale.set("175")
    pump(ui, lambda: "/sdl-hidpi:scale:175" in preview())
    assert ui.hidpi_scale.instate(["!disabled"])


def test_connect_says_when_the_hidpi_scale_cannot_be_passed(make_ui, fake_client, monkeypatch):
    from rdp_kit_client import app
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    ui = make_ui()
    v = {"host": "rdp.example.com", "hidpi": app.SCALE, "hidpi_scale": "40"}
    assert ui._launch("demo", v, "s3cret!") is False
    assert errors == ["demo: the HiDPI scale is a whole number from 50 to 400."]
    assert not fake_client.exists()


@pytest.mark.parametrize("old", [False, True])
def test_hidpi_reaches_the_client_unless_it_is_too_old(make_ui, fake_client, monkeypatch,
                                                       old):
    """The client gets /sdl-hidpi; one from before it would stop on it, so it connects
    without, as before (every pixel), and the log says so."""
    from rdp_kit_client import app
    if old:
        monkeypatch.setenv("FAKE_NO_HIDPI", "1")
    ui = make_ui()
    v = {"host": "rdp.example.com", "hidpi": app.PIXELS, "hidpi_monitors": "2:scale:150"}
    assert ui._launch("demo", v, "s3cret!") is True
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    hidpi = [a for a in stdin if a.startswith("/sdl-hidpi")]
    assert hidpi == ([] if old else ["/sdl-hidpi:pixels,2:scale:150"])
    said = "has no /sdl-hidpi (FreeRDP 20261123.4 and newer); connecting without the HiDPI"
    assert (said in log_text(ui)) is old


@pytest.mark.parametrize("old", [False, True])
def test_a_list_needs_a_client_that_keeps_it(make_ui, fake_client, monkeypatch, old):
    """+gfx-codec-strict and HEVC:<chroma>:10 came with FreeRDP 20261201.1. An older client can't
    keep a list, so it is refused, never connected without it (the owner, 2026-12-02: "once
    specified, no fallback"); Default order still connects with it."""
    from rdp_kit_client import app
    errors = []
    monkeypatch.setattr(app.messagebox, "showerror", lambda title, text: errors.append(text))
    if old:
        monkeypatch.setenv("FAKE_NO_STRICT", "1")
    ui = make_ui()
    v = {"host": "rdp.example.com", "gfx": "HEVC:i444:10,AV1:i444"}
    assert ui._launch("demo", v, "s3cret!") is (not old)
    if old:
        assert not fake_client.exists() and len(errors) == 1
        assert "is too old to keep the codec list you chose" in errors[0]
        assert "Default order" in errors[0]
        # Default order names nothing to keep: it connects
        assert ui._launch("demo", {**v, "gfx": app.codec_list.DEFAULT_SETTING}, "s3cret!") is True
        pump(ui, fake_client.exists)
        return
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert [a for a in stdin if a.startswith(("/gfx", "+gfx", "-gfx"))] == \
        ["/gfx:HEVC:i444:10,AV1:i444", "+gfx-codec-strict"]
    assert errors == []


@pytest.mark.parametrize("said, shown, note", [
    (["HiDPI: 1 points (display 2x, 1280x832 -> desktop 200/180)",
      "HiDPI: 2 points (display 1x, 1920x1080 -> desktop 100/100)"],
     "points", "1 points (display 2x, 1280x832, desktop 200 %); "
               "2 points (display 1x, 1920x1080, desktop 100 %)"),
    (["HiDPI: 2 scale:150 (display 1x, 2880x1620 -> desktop 100/100)",
      "HiDPI: 1 points (display 2x, 1280x832 -> desktop 200/180)"],
     "1 points, 2 scale:150", "1 points (display 2x, 1280x832, desktop 200 %); "
                              "2 scale:150 (display 1x, 2880x1620, desktop 100 %)"),
])
def test_the_live_view_shows_each_monitors_hidpi(make_ui, fake_client, monkeypatch,
                                                 said, shown, note):
    """The client's line for each monitor of a layout it sends: the modes beside the
    session in Running, after its decoder, one word when they agree; each monitor under
    the list; gone with the session."""
    lines = ["[INFO][com.freerdp.codec.av1] - [av1_init]: AV1 decoder: dav1d (software)",
             *(f"[INFO][com.freerdp.client.SDL] - [sendLayout]: {s}" for s in said)]
    monkeypatch.setenv("FAKE_SAY", "\n".join(lines))
    monkeypatch.setenv("FAKE_STAY", "3")
    ui = make_ui()
    assert ui._launch("lab", {"host": "rdp.example.com"}, "s3cret!") is True
    session = ui.sessions[0]
    pump(ui, lambda: ui.hidpi_live.cget("text").count("(display") == 2)
    from rdp_kit_client import app
    dot = app.GLYPHS["dot"]
    assert ui.running_list.get(0) == f"{session.label} {dot} software {dot} {shown}"
    assert ui.hidpi_live.cget("text") == f"{session.label}: HiDPI {note}"
    pump(ui, lambda: not ui.sessions)
    assert ui.hidpi_live.cget("text") == ""


def test_a_new_monitor_dpi_rescales_the_window(make_ui):
    """What WM_DPICHANGED asks, done by hand (Tk 8.6 ignores it): from 96 to 144 DPI (100 %
    to 150 %), Tk's scaling, the fonts in pixels by the ratio, the fonts in points worked out
    anew at the new scaling, the window and its smallest size by the ratio.

    Sizes stay small enough for a 1024x768 CI screen: Tk keeps a window within the screen
    (its default maxsize), so 1200x900 came out 1028x749 on windows-latest. The fonts in
    points are worked out anew from Tk's scaling on X11 and Windows, where this runs (it
    passed on windows-latest); Tk on macOS sizes them in Quartz points whatever the scaling,
    and rdp-kit-client follows the DPI on Windows only."""
    from tkinter import font

    from rdp_kit_client import app
    ui = make_ui()
    root = ui.root
    screen = (root.winfo_screenwidth(), root.winfo_screenheight())
    assert screen[0] >= 600 and screen[1] >= 450, f"screen {screen} too small for the test"
    root.tk.call("tk", "scaling", 96 / 72)
    pixels = font.Font(root, name="dpi_test_pixels", family="TkDefaultFont", size=-12)
    points = font.Font(root, name="dpi_test_points", family="TkDefaultFont", size=10)
    points.configure(size=10)  # measured at 96 DPI
    tall = points.metrics("linespace")
    root.wm_minsize(200, 150)
    root.geometry("400x300")
    root.update()
    assert (root.winfo_width(), root.winfo_height()) == (400, 300)
    assert app.rescale_tk(root, 96, 144) is True
    root.update()
    assert float(root.tk.call("tk", "scaling")) == pytest.approx(2.0, abs=0.01)  # Tk keeps px/mm
    assert int(pixels.cget("size")) == -18 and int(points.cget("size")) == 10
    if root.tk.call("tk", "windowingsystem") != "aqua":
        assert points.metrics("linespace") > tall  # 10 points are more pixels at 144 DPI
    assert (root.winfo_width(), root.winfo_height()) == (600, 450), \
        f"screen {screen}, maxsize {root.wm_maxsize()}"
    assert root.wm_minsize() == (300, 225)
    assert app.rescale_tk(root, 96, 144) is False  # Tk is there already: not twice
    assert int(pixels.cget("size")) == -18


def test_the_window_follows_its_monitor_dpi(make_ui, monkeypatch):
    """Windows: the window asks for its DPI every DPI_POLL_MS and rescales on a change;
    nothing off Windows."""
    from rdp_kit_client import app
    ui = make_ui()
    asked, changes = [], []
    dpis = iter([96, 96, 144, 144])
    monkeypatch.setattr(app, "window_dpi", lambda root: asked.append(1) or next(dpis, 144))
    monkeypatch.setattr(app, "rescale_tk", lambda root, old, new: changes.append((old, new)))
    monkeypatch.setattr(app, "DPI_POLL_MS", 20)
    assert app.follow_dpi(ui.root) is True
    pump(ui, lambda: len(asked) >= 5)
    assert changes == [(96, 144)]  # once, when the window got to the 150 % monitor
    monkeypatch.setattr(app, "window_dpi", lambda root: None)  # off Windows
    assert app.follow_dpi(ui.root) is False


def responsive_while(ui, busy, seconds=1.0) -> float:
    """The longest the Tk event loop went without running a 10 ms timer while busy()
    held, over about seconds: small when nothing blocks the window."""
    import time
    ticks = []

    def tick():
        ticks.append(time.monotonic())
        if busy():
            ui.root.after(10, tick)

    ui.root.after(10, tick)
    end = time.monotonic() + seconds
    while time.monotonic() < end and busy():
        ui.root.update()
        time.sleep(0.005)
    return max((b - a for a, b in zip(ticks, ticks[1:])), default=0.0)


def test_connect_does_not_freeze_the_window(make_ui, fake_client, monkeypatch):
    """A client that takes 2 s to answer /version and /help: Connect asks it on another
    thread, the window keeps running, a second Connect meanwhile starts nothing more,
    and the session starts once it has answered."""
    monkeypatch.setenv("FAKE_SLOW", "2")
    ui = make_ui()
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    type_into(ui, entry_for(ui, ui.password), "s3cret!")
    import time
    start = time.monotonic()
    ui._connect()
    assert time.monotonic() - start < 0.5  # it used to wait the 2 s for each question
    assert ui.asking  # asked in the background
    ui._connect()  # clicked again while it asks
    assert responsive_while(ui, lambda: bool(ui.asking)) < 0.5
    pump(ui, fake_client.exists, timeout=20)
    pump(ui, lambda: not ui.asking)
    assert len(ui.sessions) <= 1 and ui.running_list.size() <= 1


def test_the_gpu_list_asks_the_client_in_the_background(make_ui, fake_client, monkeypatch):
    """Opening the GPU list does not wait for /codec-list: the note says it is asking,
    the window keeps running, and the list fills when the client answers."""
    monkeypatch.setenv("FAKE_SLOW", "2")
    monkeypatch.setenv("FAKE_DECODERS", f"{NVIDIA}\n{AMD}")
    ui = make_ui()
    ui._fill_gpus(background=True)  # what opening the list does
    assert ui.gpu_note.cget("text") == "Asking the client for its video decoders..." or \
        ui.gpu_note.cget("text") == "Asking the client for its video decoders\u2026"
    assert responsive_while(ui, lambda: bool(ui.asking_decoders)) < 0.5
    pump(ui, lambda: list(ui.gpu_box.cget("values")) == ["Automatic", NVIDIA, AMD], timeout=20)
    assert ui.gpu_note.cget("text") == ""
    ui._fill_gpus(background=True)  # known now: no second question
    assert not ui.asking_decoders


@pytest.mark.parametrize("old", [False, True])
def test_live_stats_get_the_server_rows_unless_the_client_is_too_old(make_ui, fake_client,
                                                                     monkeypatch, old):
    """The client gets +astats beside +sdl-info; one from before it would stop on it, so
    it gets the overlay without the server's rows, and the log says so. The command
    preview shows what is sent."""
    if old:
        monkeypatch.setenv("FAKE_NO_ASTATS", "1")
    monkeypatch.setenv("FAKE_SAY", "[INFO][fake] - session up")
    monkeypatch.setenv("FAKE_STAY", "3")  # then it ends by itself
    ui = make_ui()
    assert ui._launch("demo", {"host": "rdp.example.com", "stats": True}, "s3cret!") is True
    session = ui.sessions[0]
    from rdp_kit_client import app
    dot = app.GLYPHS["dot"]
    # where the overlay's server rows would be, rdp-kit-client says why they are not
    assert ui.running_list.get(0) == (f"{session.label} {dot} no server rows" if old
                                      else session.label)
    assert ui.rows_note.cget("text") == (
        f"{session.label}: live stats without the server's rows; they need FreeRDP "
        "20261121.5 or newer" if old else "")
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert "+sdl-info" in stdin and ("+astats" in stdin) is not old
    said = "has no +astats (FreeRDP 20261121.5 and newer); live stats without the server's rows"
    assert (said in log_text(ui)) is old
    pump(ui, lambda: not ui.sessions)
    assert ui.rows_note.cget("text") == ""  # gone with the session
    ui.vars["host"].set("rdp.example.com")
    ui.vars["stats"].set(True)
    pump(ui, lambda: "+sdl-info" in ui.preview.get("1.0", "end"))
    assert ("+astats" in ui.preview.get("1.0", "end")) is not old


def camera_box(ui, text):
    """The Cameras row with this text."""
    return next(w for w in widgets(ui) if w.winfo_class() == "TCheckbutton"
                and w.cget("text") == text)


ALL_CAMERAS = "All cameras (also ones plugged in later)"
CAM_1 = "Integrated Camera (usb-0000:00:14.0-1)"
CAM_2 = "Logitech C920 (usb-0000:00:14.0-2)"


def test_the_cameras_are_saved_per_connection(make_ui, fake_client):
    """Devices: the client's own camera list, nothing ticked by default; a ticked camera
    goes as /dvc:rdpecam,device:<id>, every camera as /dvc:rdpecam; each saved connection
    keeps its choice, and it reaches the client."""
    ui = make_ui()
    pump(ui, lambda: any(w.winfo_class() == "TCheckbutton" and w.cget("text") == CAM_2
                         for w in widgets(ui)))  # the client listed its cameras
    assert ui.vars["cameras"].get() == "" and ui.vars["camera"].get() is False
    type_into(ui, entry_for(ui, ui.name), "lab")
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    box = camera_box(ui, CAM_2)
    ui.tabs.select(box.master.master.master.tab_page)  # the Devices tab, as a user opens it
    ui.root.update()
    assert "/dvc:rdpecam" not in ui.preview.get("1.0", "end")
    click(ui, box)
    pump(ui, lambda: ui.vars["cameras"].get() == "usb-0000:00:14.0-2")
    assert ui.vars["camera"].get() is True
    # in the preview once the client's build is known to have the channel, as Connect sends it
    pump(ui, lambda: "/dvc:rdpecam,device:usb-0000:00:14.0-2" in ui.preview.get("1.0", "end"))
    click(ui, button(ui, "Save"))
    ui.name.set("other")
    click(ui, camera_box(ui, CAM_2))  # off again
    click(ui, camera_box(ui, ALL_CAMERAS))
    pump(ui, lambda: ui.vars["cameras"].get() == "*")
    assert str(camera_box(ui, CAM_1).cget("state")) == "disabled"  # every camera: all of them
    click(ui, button(ui, "Save"))
    ui.name.set("none")
    click(ui, camera_box(ui, ALL_CAMERAS))
    pump(ui, lambda: ui.vars["cameras"].get() == "" and not ui.vars["camera"].get())
    click(ui, button(ui, "Save"))
    stored = json.loads(ui.store.read_text(encoding="utf-8"))
    assert stored["lab"]["cameras"] == "usb-0000:00:14.0-2"
    assert stored["other"]["cameras"] == "*"
    assert stored["none"]["cameras"] == "" and stored["none"]["camera"] is False
    again = make_ui()
    again.saved_list.selection_set(again.visible.index("lab"))
    again._on_select()
    assert again.vars["cameras"].get() == "usb-0000:00:14.0-2"
    pump(again, lambda: again._camera_pick(again._resolve_client(
        again.vars["client"].get())) is True)
    assert again._launch("lab", again._form(), "s3cret!") is True
    pump(again, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert "/dvc:rdpecam,device:usb-0000:00:14.0-2" in stdin
    assert "cameras: 1 chosen (usb-0000:00:14.0-2)" in log_text(again)


def test_an_old_camera_tick_is_every_camera(make_ui, fake_client):
    """A connection saved before the list (camera: True) still shares every camera: All is
    ticked, the cameras with it."""
    ui = make_ui()
    pump(ui, lambda: any(w.winfo_class() == "TCheckbutton" and w.cget("text") == CAM_1
                         for w in widgets(ui)))
    ui.vars["host"].set("rdp.example.com")
    ui.vars["camera"].set(True)
    ui.root.update()
    assert camera_box(ui, ALL_CAMERAS).instate(["selected"])
    assert camera_box(ui, CAM_1).instate(["selected", "disabled"])
    pump(ui, lambda: "/dvc:rdpecam" in ui.preview.get("1.0", "end"))
    assert "device:" not in ui.preview.get("1.0", "end")


def test_a_chosen_camera_not_plugged_in_stays_chosen(make_ui, fake_client, monkeypatch):
    """A saved camera the client does not list now is shown, ticked, so it can be unticked;
    it is still sent (FreeRDP warns that no camera has it)."""
    monkeypatch.setenv("FAKE_CAMERAS", "  usb-0000:00:14.0-1\tIntegrated Camera")
    ui = make_ui()
    pump(ui, lambda: any(w.winfo_class() == "TCheckbutton" and w.cget("text") == CAM_1
                         for w in widgets(ui)))
    ui.vars["cameras"].set("usb-0000:00:14.0-1,usb-gone")
    ui.root.update()
    assert camera_box(ui, "usb-gone (not plugged in now)").instate(["selected"])
    assert camera_box(ui, CAM_1).instate(["selected"])
    click(ui, camera_box(ui, "usb-gone (not plugged in now)"))
    pump(ui, lambda: ui.vars["cameras"].get() == "usb-0000:00:14.0-1")


def test_a_camera_plugged_in_shows_up_by_itself(make_ui, fake_client, monkeypatch):
    """While Devices is open the list is asked again every few seconds: a camera plugged in
    shows up without Refresh (the product owner's hot-plug rule)."""
    monkeypatch.setenv("FAKE_CAMERAS", "none")
    ui = make_ui()
    ui.tabs.select(ui.camera_rows.master.master.tab_page)
    pump(ui, lambda: ui.camera_state_note.cget("text") ==
         "No camera found. Plug one in; it shows up here by itself.")
    monkeypatch.setenv("FAKE_CAMERAS", "  usb-0000:00:14.0-1\tIntegrated Camera")
    pump(ui, lambda: any(w.winfo_class() == "TCheckbutton" and w.cget("text") == CAM_1
                         for w in widgets(ui)), timeout=2 * app_poll_seconds() + 10)
    assert ui.camera_state_note.cget("text") == ""


def app_poll_seconds() -> float:
    from rdp_kit_client import app
    return app.CAMERA_POLL_MS / 1000


def test_no_camera_is_said(make_ui, fake_client, monkeypatch):
    monkeypatch.setenv("FAKE_CAMERAS", "none")
    ui = make_ui()
    pump(ui, lambda: ui.camera_state_note.cget("text") ==
         "No camera found. Plug one in; it shows up here by itself.")


def test_an_old_client_shares_every_camera_but_never_widens_a_choice(make_ui, fake_client,
                                                                      monkeypatch):
    """A client from before the list ignores device:<id> and would share every camera: given
    chosen cameras it gets no camera at all, and the window says why; every camera still
    works (plain /dvc:rdpecam, as before)."""
    from rdp_kit_client import app
    monkeypatch.setenv("FAKE_NO_CAMERA_LIST", "1")
    monkeypatch.setenv("FAKE_SAY", "[INFO][fake] - session up")
    monkeypatch.setenv("FAKE_STAY", "3")
    ui = make_ui()
    pump(ui, lambda: ui.camera_state_note.cget("text") ==
         "The FreeRDP program this connection uses is too old to share only the cameras you "
         "tick: update it, or tick \"All cameras\".")
    assert ui._launch("demo", {"host": "rdp.example.com", "camera": True,
                               "cameras": "usb-0000:00:14.0-1"}, "s3cret!") is True
    session = ui.sessions[0]
    assert ui.running_list.get(0) == f"{session.label} {app.GLYPHS['dot']} no camera"
    assert ui.camera_note.cget("text") == (
        f"{session.label}: no camera (its FreeRDP program is too old to share only the cameras "
        "you ticked; update it, or tick \"All cameras\")")
    assert "cannot choose cameras (no /list:camera in its help); connecting without the " \
        "camera" in log_text(ui)
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"]
    assert "rdpecam" not in stdin
    pump(ui, lambda: not ui.sessions)
    fake_client.unlink()
    assert ui._launch("demo", {"host": "rdp.example.com", "camera": True, "cameras": "*"},
                      "s3cret!") is True
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert "/dvc:rdpecam" in stdin
    assert "cameras: every camera (/dvc:rdpecam)" in log_text(ui)


def test_the_build_is_asked_without_a_usb_section(make_ui, fake_client, monkeypatch):
    """The client's /buildconfig is asked once the window is built on every platform, not only
    by the USB list's refresh: with nothing else asking, the
    preview still shows the camera once the build is known to have it."""
    from rdp_kit_client import app
    monkeypatch.setattr(app.App, "_usb_refresh", lambda self: None)  # no list asking
    ui = make_ui()
    ui.vars["host"].set("rdp.example.com")
    ui.vars["camera"].set(True)
    pump(ui, lambda: "/dvc:rdpecam" in ui.preview.get("1.0", "end"))
    assert ui._has_camera(ui._resolve_client(ui.vars["client"].get())) is True


@pytest.mark.parametrize("old", [False, True])
def test_the_camera_needs_a_client_with_the_channel(make_ui, fake_client, monkeypatch, old):
    """The client gets /dvc:rdpecam when its /buildconfig lists the camera channel; one
    without it connects without the camera, and the log and Running say so (never
    silent, never refused). The command preview shows what is sent."""
    from rdp_kit_client import app
    if old:
        monkeypatch.setenv("FAKE_NO_CAMERA", "1")
    monkeypatch.setenv("FAKE_SAY", "[INFO][fake] - session up")
    monkeypatch.setenv("FAKE_STAY", "3")
    ui = make_ui()
    assert ui._launch("demo", {"host": "rdp.example.com", "camera": True}, "s3cret!") is True
    session = ui.sessions[0]
    dot = app.GLYPHS["dot"]
    assert ui.running_list.get(0) == (f"{session.label} {dot} no camera" if old
                                      else session.label)
    assert ui.camera_note.cget("text") == (
        f"{session.label}: no camera (this client cannot share one; it needs FreeRDP "
        "20261128.2 or newer)" if old else "")
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert ("/dvc:rdpecam" in stdin) is not old
    said = "has no camera channel (FreeRDP 20261128.2 and newer); connecting without the camera"
    assert (said in log_text(ui)) is old
    pump(ui, lambda: not ui.sessions)
    assert ui.camera_note.cget("text") == ""  # gone with the session
    ui.vars["host"].set("rdp.example.com")
    ui.vars["camera"].set(True)
    pump(ui, lambda: "rdp.example.com" in ui.preview.get("1.0", "end"))
    assert ("/dvc:rdpecam" in ui.preview.get("1.0", "end")) is not old


USB_DEVICES = [{"id": "0781:5583", "name": "SanDisk Ultra Fit", "kind": "storage",
                "access": True},
               {"id": "0403:6001", "name": "", "kind": "other", "access": False}]


def usb_boxes(ui) -> dict:
    return {w.cget("text"): w for w in widgets(ui) if w.winfo_class() == "TCheckbutton"
            and w.master is ui.usb_rows}


@pytest.mark.parametrize("built", [True, False])
def test_the_usb_list(make_ui, fake_client, monkeypatch, built):
    """USB devices (preview): one tick per device, nothing ticked by default, saved as
    vid:pid; the ticked ones go as one /usb:id. A client built without USB shows them greyed
    out with the line that says why, and connects without them; the log says so."""
    from rdp_kit_client import app
    monkeypatch.setattr(app.usbdev, "list_devices", lambda: [dict(d) for d in USB_DEVICES])
    if built:
        monkeypatch.setenv("FAKE_USB", "1")
    ui = make_ui()
    ui._usb_refresh()
    boxes = usb_boxes(ui)
    assert sorted(boxes) == ["SanDisk Ultra Fit [storage] (0781:5583)",
                             "Unknown device [other] (0403:6001)"]
    assert ui.vars["usb"].get() == ""  # nothing ticked by default
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"]
    assert "Keyboards, mice, hubs and the startup disk are not listed." in texts
    if not built:
        pump(ui, lambda: str(usb_boxes(ui)["Unknown device [other] (0403:6001)"].cget(
            "state")) == "disabled")
        assert ui.usb_state_note.cget("text") == (
            "This client was built without USB, so it can't share devices.")
    ui.vars["usb"].set("0403:6001,0781:5583")
    pump(ui, lambda: "rdp.example.com" in ui.preview.get("1.0", "end") or
         ui.vars["host"].set("rdp.example.com") or False)
    # the preview shows what Connect sends: /usb only once the build is known to list USB
    pump(ui, lambda: (client_answered(ui) and
                      ("/usb:id:0403:6001#0781:5583" in ui.preview.get("1.0", "end")) is built))
    # the device without access gets its line, once ticked
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"]
    assert any(t.startswith("This computer doesn't let the client use this device yet") for t in
               texts)
    assert ui._launch("demo", {"host": "rdp.example.com", "usb": "0403:6001,0781:5583"},
                      "s3cret!") is True
    pump(ui, fake_client.exists)
    usb_args = [a for a in sent(fake_client) if a.startswith("/usb")]
    assert usb_args == (["/usb:id:0403:6001#0781:5583"] if built else [])
    assert ("was built without USB; connecting without the USB devices" in log_text(ui)) is \
        (not built)


def test_windows_shows_the_usb_list(make_ui, fake_client, monkeypatch):
    """Windows has the USB section too (an early return hid it from 20261130.1 to .6, while
    its release notes promised the list): the devices, and the line to plug them in first."""
    from rdp_kit_client import app
    monkeypatch.setattr(app.usbdev, "list_devices", lambda: [dict(d) for d in USB_DEVICES])
    ui = make_ui()
    with monkeypatch.context() as m:  # the section built again as on Windows (sys.platform
        m.setattr(app.sys, "platform", "win32")  # only while it is built: shutil reads it too)
        ui._usb_section(ui.usb_rows.master, 7)
    ui._usb_refresh()
    assert sorted(usb_boxes(ui)) == ["SanDisk Ultra Fit [storage] (0781:5583)",
                                     "Unknown device [other] (0403:6001)"]
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"]
    assert "On Windows, plug a device in before you connect." in texts


def client_answered(ui) -> bool:
    """The chosen client's /buildconfig was asked and answered (or gave no answer)."""
    client = ui._resolve_client(ui.vars["client"].get())
    return bool(client) and not ui.asking_builds and (
        client in ui.buildconfigs or ui._has_usb(client) is None)


def test_a_client_whose_build_is_unknown_gets_no_usb_in_the_preview(make_ui, fake_client,
                                                                     monkeypatch):
    """No answer to /buildconfig: the list stays usable, but neither the preview nor Connect
    gives the client /usb (a client without the channel given /usb does not connect)."""
    from rdp_kit_client import app
    monkeypatch.setattr(app.usbdev, "list_devices", lambda: [dict(d) for d in USB_DEVICES])
    monkeypatch.setattr(app, "client_buildconfig", lambda client: None)
    ui = make_ui()
    ui._usb_refresh()
    ui.vars["host"].set("rdp.example.com")
    ui.vars["usb"].set("0781:5583")
    pump(ui, lambda: client_answered(ui) and "rdp.example.com" in ui.preview.get("1.0", "end"))
    client = ui._resolve_client(ui.vars["client"].get())
    assert ui._has_usb(client) is None
    assert str(usb_boxes(ui)["SanDisk Ultra Fit [storage] (0781:5583)"].cget("state")) != \
        "disabled"
    assert "/usb" not in ui.preview.get("1.0", "end")
    assert ui._launch("demo", {"host": "rdp.example.com", "usb": "0781:5583"}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/usb")]
    assert "could not tell whether" in log_text(ui)


def udp_box(ui):
    return next(w for w in widgets(ui) if w.winfo_class() == "TCheckbutton"
                and w.cget("text") == "Use UDP when the server offers it")


def sent(fake_client) -> list[str]:
    return json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()


def test_the_udp_box_is_saved_per_connection(make_ui, fake_client, monkeypatch):
    """Advanced: Use UDP when the server offers it, off by default, kept with each saved
    connection. A client built with UDP gets /multitransport:udp when it is ticked and
    /multitransport:tcp-only when it is not."""
    monkeypatch.setenv("FAKE_UDP", "1")
    ui = make_ui()
    box = udp_box(ui)
    assert ui.vars["udp"].get() is False
    type_into(ui, entry_for(ui, ui.name), "lab")
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    ui.tabs.select(box.master.tab_page)  # Advanced, as a user would open it: the client's build is asked
    pump(ui, lambda: "/multitransport:tcp-only" in ui.preview.get("1.0", "end"))
    assert str(box.cget("state")) == "normal"
    assert ui.udp_note.cget("text").startswith("Can be smoother on Wi-Fi")
    click(ui, box)
    pump(ui, lambda: "/multitransport:udp" in ui.preview.get("1.0", "end"))
    click(ui, button(ui, "Save"))
    ui.name.set("other")
    click(ui, box)
    pump(ui, lambda: not ui.vars["udp"].get())
    click(ui, button(ui, "Save"))
    stored = json.loads(ui.store.read_text(encoding="utf-8"))
    assert stored["lab"]["udp"] is True and stored["other"]["udp"] is False
    again = make_ui()
    again.saved_list.selection_set(again.visible.index("lab"))
    again._on_select()
    assert again.vars["udp"].get() is True
    assert again._launch("lab", again._form(), "s3cret!") is True
    pump(again, fake_client.exists)
    assert [a for a in sent(fake_client) if a.startswith("/multitransport")] == ["/multitransport:udp"]


def test_an_unticked_udp_box_sends_tcp_only(make_ui, fake_client, monkeypatch):
    """Unticked, a client built with UDP is told tcp-only: a client whose own default is UDP
    (upstream's) stays on TCP too."""
    monkeypatch.setenv("FAKE_UDP", "1")
    ui = make_ui()
    assert ui._launch("demo", {"host": "rdp.example.com"}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert [a for a in sent(fake_client) if a.startswith("/multitransport")] == \
        ["/multitransport:tcp-only"]


def test_the_udp_box_is_disabled_for_a_client_without_udp(make_ui, fake_client):
    """A client built without UDP (the Windows client): the box is shown disabled with the
    line that says why, and the client gets no /multitransport, even from a connection saved
    with the box ticked; the log says so."""
    ui = make_ui()
    box = udp_box(ui)
    ui.tabs.select(box.master.tab_page)
    pump(ui, lambda: str(box.cget("state")) == "disabled")
    assert ui.udp_note.cget("text") == "This client was built without UDP, so it always uses TCP."
    assert ui._launch("demo", {"host": "rdp.example.com", "udp": True}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/multitransport")]
    assert "was built without UDP; connecting over TCP" in log_text(ui)


def test_udp_is_not_tried_when_the_client_cannot_be_asked(make_ui, fake_client, monkeypatch):
    """A /buildconfig that cannot be read: no /multitransport (a client without UDP refuses a
    value there), the box stays usable, and the log says why."""
    monkeypatch.setenv("FAKE_NO_BUILDCONFIG", "1")
    ui = make_ui()
    box = udp_box(ui)
    ui.tabs.select(box.master.tab_page)
    ui.root.update()
    assert str(box.cget("state")) == "normal"
    assert ui._launch("demo", {"host": "rdp.example.com", "udp": True}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/multitransport")]
    assert "could not tell whether" in log_text(ui) and "has UDP" in log_text(ui)


def quic_box(ui):
    return next(w for w in widgets(ui) if w.winfo_class() == "TCheckbutton"
                and w.cget("text") == "Use QUIC when the server offers it")


def test_the_quic_box_is_saved_per_connection(make_ui, fake_client, monkeypatch):
    """Advanced: Use QUIC when the server offers it, right below the UDP box, off by default,
    kept with each saved connection. A client built with QUIC gets /quic when it is ticked and
    nothing when it is not."""
    monkeypatch.setenv("FAKE_QUIC", "1")
    ui = make_ui()
    box = quic_box(ui)
    assert ui.vars["quic"].get() is False
    assert box.master is udp_box(ui).master
    assert int(box.grid_info()["row"]) > int(udp_box(ui).grid_info()["row"])
    type_into(ui, entry_for(ui, ui.name), "lab")
    type_into(ui, entry_for(ui, ui.vars["host"]), "rdp.example.com")
    ui.tabs.select(box.master.tab_page)  # Advanced: the client's build is asked
    pump(ui, lambda: ui._has_quic(ui._resolve_client(ui.vars["client"].get())) is True)
    assert str(box.cget("state")) == "normal"
    assert ui.quic_note.cget("text").startswith("Can be faster on Wi-Fi")
    assert "/quic" not in ui.preview.get("1.0", "end").split()
    click(ui, box)
    pump(ui, lambda: "/quic" in ui.preview.get("1.0", "end").split())
    click(ui, button(ui, "Save"))
    ui.name.set("other")
    click(ui, box)
    pump(ui, lambda: not ui.vars["quic"].get())
    click(ui, button(ui, "Save"))
    stored = json.loads(ui.store.read_text(encoding="utf-8"))
    assert stored["lab"]["quic"] is True and stored["other"]["quic"] is False
    again = make_ui()
    again.saved_list.selection_set(again.visible.index("lab"))
    again._on_select()
    assert again.vars["quic"].get() is True
    assert again._launch("lab", again._form(), "s3cret!") is True
    pump(again, fake_client.exists)
    assert [a for a in sent(fake_client) if a.startswith("/quic")] == ["/quic"]


def test_an_unticked_quic_box_sends_nothing(make_ui, fake_client, monkeypatch):
    """Unticked, a client built with QUIC gets no /quic: TCP, as before."""
    monkeypatch.setenv("FAKE_QUIC", "1")
    ui = make_ui()
    assert ui._launch("demo", {"host": "rdp.example.com"}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/quic")]


def test_the_quic_box_is_disabled_for_a_client_without_quic(make_ui, fake_client):
    """A client built without QUIC: the box is shown disabled with the line that says why, and
    the client gets no /quic, even from a connection saved with the box ticked; the log says so."""
    ui = make_ui()
    box = quic_box(ui)
    ui.tabs.select(box.master.tab_page)
    pump(ui, lambda: str(box.cget("state")) == "disabled")
    assert ui.quic_note.cget("text") == "This client was built without QUIC, so it connects over TCP."
    assert ui._launch("demo", {"host": "rdp.example.com", "quic": True}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/quic")]
    assert "was built without QUIC; connecting over TCP" in log_text(ui)


def test_quic_is_not_tried_when_the_client_cannot_be_asked(make_ui, fake_client, monkeypatch):
    """A /buildconfig that cannot be read: no /quic (a client without QUIC stops on it), the
    box stays usable, and the log says why."""
    monkeypatch.setenv("FAKE_NO_BUILDCONFIG", "1")
    ui = make_ui()
    box = quic_box(ui)
    ui.tabs.select(box.master.tab_page)
    ui.root.update()
    assert str(box.cget("state")) == "normal"
    assert ui._launch("demo", {"host": "rdp.example.com", "quic": True}, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/quic")]
    assert "could not tell whether" in log_text(ui) and "has QUIC" in log_text(ui)


def test_the_camera_is_not_tried_when_the_client_cannot_be_asked(make_ui, fake_client,
                                                                monkeypatch):
    """A /buildconfig that cannot be read: connect without the camera, since a client
    without the channel, given /dvc:rdpecam, does not connect at all (FreeRDP 20261127.3:
    "Failed to load channel rdpecam", ERRCONNECT_POST_CONNECT_FAILED). Running says "no
    camera"; the log says why; no "needs FreeRDP" note, as the client may be new."""
    from rdp_kit_client import app
    monkeypatch.setenv("FAKE_NO_BUILDCONFIG", "1")
    monkeypatch.setenv("FAKE_SAY", "[INFO][fake] - session up")
    monkeypatch.setenv("FAKE_STAY", "3")
    ui = make_ui()
    # the preview shows what Connect sends: no /dvc:rdpecam for a build it cannot tell
    ui.vars["host"].set("rdp.example.com")
    ui.vars["camera"].set(True)
    pump(ui, lambda: client_answered(ui) and "rdp.example.com" in ui.preview.get("1.0", "end"))
    assert ui._has_camera(ui._resolve_client(ui.vars["client"].get())) is None
    assert "/dvc:rdpecam" not in ui.preview.get("1.0", "end")
    assert ui._launch("demo", {"host": "rdp.example.com", "camera": True}, "s3cret!") is True
    session = ui.sessions[0]
    assert ui.running_list.get(0) == f"{session.label} {app.GLYPHS['dot']} no camera"
    assert ui.camera_note.cget("text") == ""
    pump(ui, fake_client.exists)
    stdin = json.loads(fake_client.read_text(encoding="utf-8"))["stdin"].splitlines()
    assert "/dvc:rdpecam" not in stdin
    assert "could not tell whether" in log_text(ui)
    assert "connecting without the camera" in log_text(ui)


def folder_boxes(ui) -> dict:
    return {w.cget("text"): w for w in widgets(ui) if w.winfo_class() == "TCheckbutton"
            and w.master.master is ui.folder_rows}


def test_shared_folders(make_ui, tmp_path):
    """Shared folders: one tick per listed folder, nothing listed by default; the ticked ones
    go as /drive:<name>,<path>, an unticked one stays listed, Remove takes one out."""
    a, b = tmp_path / "Projects", tmp_path / "Photos"
    a.mkdir()
    b.mkdir()
    ui = make_ui()
    ui.vars["host"].set("rdp.example.com")
    assert folder_boxes(ui) == {}
    ui.vars["folders"].set(f"+{a}\n-{b}")
    boxes = folder_boxes(ui)
    assert sorted(boxes) == [f"Photos ({b})", f"Projects ({a})"]
    pump(ui, lambda: f"/drive:Projects,{a}" in ui.preview.get("1.0", "end"))
    assert "/drive:Photos" not in ui.preview.get("1.0", "end")
    boxes[f"Photos ({b})"].invoke()  # ticked
    assert ui.vars["folders"].get() == f"+{a}\n+{b}"
    pump(ui, lambda: f"/drive:Photos,{b}" in ui.preview.get("1.0", "end"))
    remove = {w.master: w for w in widgets(ui) if w.winfo_class() == "TButton"
              and w.master.master is ui.folder_rows}
    remove[folder_boxes(ui)[f"Projects ({a})"].master].invoke()  # the Projects row's Remove
    assert ui.vars["folders"].get() == f"+{b}"


def test_the_old_drive_field_moves_into_the_list(make_ui, tmp_path):
    """A connection saved with the old single folder shows it ticked in the list, and the form
    does not count that as a change. A folder that is gone says so and is not sent."""
    ui = make_ui()
    ui._fill("old", {"host": "h", "drive": str(tmp_path / "share")}, "")
    assert ui.vars["folders"].get() == f"+{tmp_path / 'share'}" and ui.vars["drive"].get() == ""
    assert ui._values() == ui.original
    assert sorted(folder_boxes(ui)) == [f"share ({tmp_path / 'share'})"]
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"
             and w.master is ui.folder_rows]
    assert "This folder isn't there any more; it won't be shared." in texts
    assert "/drive" not in ui.preview.get("1.0", "end")


@pytest.mark.skipif(sys.platform == "win32", reason='Windows forbids " in a folder name')
def test_folders_that_need_a_word(make_ui, tmp_path):
    """A whole disk warns while ticked; a path with a double quote gets no tick, only why."""
    quoted = tmp_path / 'say "hi"'
    quoted.mkdir()
    ui = make_ui()
    ui.vars["host"].set("rdp.example.com")
    ui.vars["folders"].set(f"+/\n+{quoted}")
    texts = [w.cget("text") for w in widgets(ui) if w.winfo_class() == "TLabel"
             and w.master is ui.folder_rows]
    assert ("This shares everything in it with the remote computer. A smaller folder is safer."
            in texts)
    assert ("This folder can't be shared: its name or path contains a double quote (\"). "
            "Rename it, or pick another folder." in texts)
    assert sorted(folder_boxes(ui)) == ["share (/)"]  # no tick for the quoted one
    pump(ui, lambda: "/drive:share,/" in ui.preview.get("1.0", "end"))
    assert "hi" not in ui.preview.get("1.0", "end")


FAKE_SUDO = """#!/bin/sh
# records how it was run, then runs what follows "--" (as the real sudo would, as root)
printf '%s\\n' "$@" > "$FAKE_SUDO_LOG"
printf 'SUDO_ASKPASS=%s\\n' "$SUDO_ASKPASS" >> "$FAKE_SUDO_LOG"
while [ "$1" != "--" ]; do shift; done
shift
exec "$@"
"""


@pytest.mark.skipif(sys.platform == "win32", reason="its fake sudo is a shell script")
@pytest.mark.parametrize("yes", [True, False])
def test_mac_a_held_device_runs_the_connection_as_administrator(make_ui, fake_client,
                                                                monkeypatch, tmp_path, yes):
    """macOS: a ticked device a macOS driver holds asks first (the PO's prompt 2: the whole
    client as root); yes runs the client through sudo -A -H with our askpass, the arguments
    still on its stdin; Cancel starts nothing and the log says why."""
    from rdp_kit_client import app
    stick = {"id": "0781:5581", "name": "Ultra", "kind": "storage", "held": True}
    monkeypatch.setattr(app.usbdev, "list_devices", lambda: [dict(stick)])
    monkeypatch.setenv("FAKE_USB", "1")
    sudo, log = tmp_path / "sudo", tmp_path / "sudo.log"
    sudo.write_text(FAKE_SUDO, encoding="utf-8")
    sudo.chmod(0o755)
    monkeypatch.setattr(app, "SUDO", str(sudo))
    monkeypatch.setenv("FAKE_SUDO_LOG", str(log))
    asked = []
    monkeypatch.setattr(app, "ask_choice",
                        lambda root, text, y, n: asked.append((text, y, n)) or yes)
    ui = make_ui()
    ui._usb_refresh()
    pump(ui, lambda: client_answered(ui))
    monkeypatch.setattr(app, "IS_MAC", True)
    started = ui._launch("mac", {"host": "rdp.example.com", "usb": "0781:5581"}, "s3cret!")
    assert asked and asked[0][1:] == ("Run as administrator", "Cancel")
    assert asked[0][0].startswith("Ultra is held by a macOS driver.")
    assert "the whole client, its network code included" in asked[0][0]
    if not yes:
        assert started is False and not ui.sessions and not log.exists()
        assert "mac: not connected: not run as administrator (Ultra)" in log_text(ui)
        return
    assert started is True
    pump(ui, fake_client.exists)
    assert "/usb:id:0781:5581" in sent(fake_client)  # the arguments came through sudo's stdin
    ran = log.read_text(encoding="utf-8").splitlines()
    assert ran[:3] == ["-A", "-H", "-p"]
    assert ran[3] == ("RDP Kit Client needs your Mac password to run this connection as "
                      "administrator, so it can share Ultra.")
    assert ran[4:7] == ["--", ui._resolve_client(ui.vars["client"].get()), "/args-from:stdin"]
    askpass = Path(ran[7].removeprefix("SUDO_ASKPASS="))
    assert askpass.read_text(encoding="utf-8") == app.MAC_ASKPASS
    assert askpass.stat().st_mode & 0o777 == 0o700
    pump(ui, lambda: "USB: this connection runs as administrator (sudo) for Ultra" in
         log_text(ui))  # the session's notes come through its queue


@pytest.mark.parametrize("said, word, note", [
    ("connected over QUIC (UDP 192.0.2.5:3387, BBRv3)", "QUIC",
     "connected over QUIC (UDP 192.0.2.5:3387, BBRv3)"),
    (("over TCP: QUIC got no answer at 192.0.2.5:3387 in 5.0 s (if this was the first connection "
      "since the server started, the next one can use QUIC; otherwise the server doesn't offer it here)"),
     "TCP (no QUIC answer)",
     ("over TCP: QUIC got no answer at 192.0.2.5:3387 in 5.0 s. If this was the first connection since "
      "the server started, the next one can use QUIC; otherwise the server doesn't offer QUIC here (its "
      "doctor shows it).")),
])
def test_running_says_quic_or_tcp_and_why(make_ui, fake_client, monkeypatch, said, word, note):
    """QUIC asked: the client's own line on how it connected beside the session in Running, and
    the whole of it under the list (never a silent fallback); gone with the session."""
    monkeypatch.setenv("FAKE_SAY", f"[INFO][com.freerdp.core.transport] - [transport_connect_quic]: {said}")
    monkeypatch.setenv("FAKE_STAY", "3")
    ui = make_ui()
    assert ui._launch("lab", {"host": "rdp.example.com"}, "s3cret!") is True
    session = ui.sessions[0]
    pump(ui, lambda: ui.transport_note.cget("text"))
    from rdp_kit_client import app
    assert ui.running_list.get(0) == f"{session.label} {app.GLYPHS['dot']} {word}"
    assert ui.transport_note.cget("text") == f"{session.label}: {note}"
    pump(ui, lambda: not ui.sessions)
    assert ui.transport_note.cget("text") == ""


def test_the_quic_box_is_disabled_through_ssh(make_ui, fake_client, monkeypatch):
    """An SSH tunnel in Before/after (or a proxy): UDP doesn't pass it, so the box is shown
    disabled with the line that says why, the client gets no /quic and the log says so; taking
    the tunnel out gives the box back."""
    monkeypatch.setenv("FAKE_QUIC", "1")
    ui = make_ui()
    box = quic_box(ui)
    ui.tabs.select(box.master.tab_page)
    pump(ui, lambda: ui._has_quic(ui._resolve_client(ui.vars["client"].get())) is True)
    assert str(box.cget("state")) == "normal"
    ui.vars["pre"].set("ssh -N -L 13389:rdp.lan:3389 jump")
    ui.root.update()
    assert str(box.cget("state")) == "disabled"
    assert ui.quic_note.cget("text") == "QUIC needs a direct connection; this one goes through SSH."
    ui.vars["quic"].set(True)
    assert "/quic" not in ui.preview.get("1.0", "end").split()
    ui.vars["pre"].set("")
    ui.vars["proxy"].set("http://proxy.lan:3128")
    ui.root.update()
    assert ui.quic_note.cget("text") == "QUIC needs a direct connection; this one goes through a proxy."
    ui.vars["proxy"].set("")
    ui.root.update()
    assert str(box.cget("state")) == "normal" and ui.quic_note.cget("text").startswith("Can be faster")
    # a saved connection with the box ticked: no /quic, and the log says why (the before command
    # reads as ssh, and runs nothing: no real tunnel is opened here)
    v = {"host": "rdp.example.com", "quic": True, "pre": "true ssh -N -L 13389:rdp.lan:3389 jump"}
    assert ui._launch("tunnel", v, "s3cret!") is True
    pump(ui, fake_client.exists)
    assert not [a for a in sent(fake_client) if a.startswith("/quic")]
    assert "QUIC needs a direct connection; this one goes through SSH. Connecting over TCP" in log_text(ui)
