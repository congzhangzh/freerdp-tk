"""The window's languages: every text has its translations, and the window shows them."""

import ast
import json
import string
from pathlib import Path

import pytest
from helpers import widgets

from rdp_kit_client import app, i18n

SOURCE = Path(app.__file__)


def keys_in_source() -> set[str]:
    """The English texts the window passes to tr() and tr_in(), plus the list choices."""
    keys = {app.PLACEHOLDERS, *app.SHOWN_CHOICES, i18n.NOTICE, i18n.REFUSED_LOGIN,  # tr(i18n.X)
            i18n.CJK_TK_HINT, i18n.CJK_TK_HINT_FOR,  # tr_in(code, i18n.X)
            *app.usbdev.KINDS}  # tr(d["kind"]) in the USB list
    for node in ast.walk(ast.parse(SOURCE.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        arg = {"tr": 0, "tr_in": 1}.get(name)
        if arg is not None and len(node.args) > arg and isinstance(node.args[arg], ast.Constant):
            keys.add(node.args[arg].value)
    return keys


def fields(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


def test_the_source_uses_tr():
    assert {"Connect", "Save", "Password for {user} on {name}", "(auto: SDL client)"} <= \
        keys_in_source()


@pytest.mark.parametrize("code", ["zh", "ja", "fr"])
def test_every_text_has_a_translation(code):
    table, keys = i18n.TEXTS[code], keys_in_source()
    assert sorted(keys - table.keys()) == [], "not translated"
    assert sorted(table.keys() - keys) == [], "translated, but not used"
    for key, text in table.items():
        assert fields(text) == fields(key), key
        assert text.strip(), key


def test_the_languages_are_the_four():
    assert set(i18n.LANGUAGES) == {"en", "zh", "ja", "fr"} and set(i18n.TEXTS) == {"zh", "ja", "fr"}


@pytest.mark.parametrize("name, code", [
    ("zh_CN.UTF-8", "zh"), ("zh-Hans-CN", "zh"), ("ja_JP.UTF-8", "ja"), ("fr_FR", "fr"),
    ("fr_CA:en", "fr"), ("en_US.UTF-8", "en"), ("C", ""), ("de_DE.UTF-8", ""), ("", ""),
])
def test_code_of(name, code):
    assert i18n.code_of(name) == code


def test_tr_fills_in_and_falls_back():
    i18n.use("fr")
    assert i18n.tr("Delete {names}?", names="a, b") == "Supprimer a, b ?"
    assert i18n.tr("not a key") == "not a key"
    assert i18n.tr_in("zh", "Connect") == "连接"
    i18n.use("xx")
    assert i18n.language == "en" and i18n.tr("Connect") == "Connect"


@pytest.fixture
def system(monkeypatch):
    """Set the system's language through the environment, as gettext reads it."""
    monkeypatch.delenv("RDP_KIT_CLIENT_LANG", raising=False)
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(var, raising=False)
    return lambda value: monkeypatch.setenv("LANG", value)


def test_choose(system, monkeypatch):
    system("ja_JP.UTF-8")
    assert i18n.choose(i18n.AUTO, core_fonts=False) == ("ja", "")
    assert i18n.choose("fr", core_fonts=False) == ("fr", "")  # chosen beats the system
    code, note = i18n.choose(i18n.AUTO, core_fonts=True)  # no fonts for it: English, and why
    assert code == "en" and "core fonts" in note
    assert i18n.choose("ja", core_fonts=True) == ("ja", "")  # chosen by hand: tried anyway
    system("fr_FR.UTF-8")
    assert i18n.choose(i18n.AUTO, core_fonts=True) == ("fr", "")
    system("de_DE.UTF-8")
    assert i18n.choose(i18n.AUTO, core_fonts=False) == ("en", "")
    monkeypatch.setenv("RDP_KIT_CLIENT_LANG", "zh")
    assert i18n.choose("fr", core_fonts=False) == ("zh", "")


def combobox_with(ui, value):
    return next(w for w in widgets(ui)
                if w.winfo_class() == "TCombobox" and value in w.cget("values"))


def test_the_window_in_chinese(make_ui, home, system):
    system("en_US.UTF-8")
    settings = app.config_dir() / "settings.json"  # ~/Library/Application Support on macOS
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"language": "zh"}), encoding="utf-8")
    ui = make_ui()
    assert ui.connect_button.cget("text") == "连接"
    assert [ui.tabs.tab(t, "text") for t in ui.tabs.tabs()] == [
        "连接", "显示", "设备", "连接前后", "高级"]

    # the list shows Chinese, the form keeps English, both ways
    kinds = combobox_with(ui, "端口有响应")
    ui.vars["pre_wait_kind"].set(app.WAIT_TIME)
    assert kinds.get() == "过了若干秒"
    kinds.set("输出中出现")
    assert ui.vars["pre_wait_kind"].get() == app.WAIT_OUTPUT
    client = combobox_with(ui, "（自动：SDL 客户端）")
    assert client.get() == "（自动：SDL 客户端）" and ui.vars["client"].get() == app.AUTO
    client.set("/opt/freerdp/sdl-freerdp")  # typed in: kept as it is
    assert ui.vars["client"].get() == "/opt/freerdp/sdl-freerdp"

    ui.name.set("lab")
    ui.vars["host"].set("rdp.example.com")
    assert ui.change_note.cget("text") == "4 处更改未保存"  # name, host, wait, client
    assert ui._save()
    saved = json.loads(ui.store.read_text(encoding="utf-8"))["lab"]
    assert saved["pre_wait_kind"] == app.WAIT_OUTPUT and saved["gfx"] == "(default)"
    stored = ui.store.read_text(encoding="utf-8")
    assert "过了" not in stored and "默认" not in stored
    assert "saved 'lab'" in ui.log.get("1.0", "end")  # the log stays English


def test_the_language_button(make_ui, home, monkeypatch):
    told = []
    monkeypatch.setattr(app.messagebox, "showinfo", lambda title, text: told.append(text))
    ui = make_ui()
    menu = ui.language_menu
    labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
    assert labels == ["Same as the system", *i18n.LANGUAGES.values()]
    menu.invoke(labels.index(i18n.LANGUAGES["fr"]))
    settings = app.config_dir() / "settings.json"  # ~/Library/Application Support on macOS
    assert json.loads(settings.read_text(encoding="utf-8")) == {"language": "fr"}
    assert told == ["RDP Kit Client affichera cette langue à son prochain démarrage."]
    assert ui.connect_button.cget("text") == "Connect"  # from the next start
    menu.invoke(labels.index("English"))  # the language it shows now: nothing to say
    assert json.loads(settings.read_text(encoding="utf-8")) == {"language": "en"} and len(told) == 1


@pytest.mark.parametrize("text, package", [
    ('ID=debian\nVERSION_ID="13"\n', ("python3-tk", "sudo apt install python3-tk")),
    ('ID=ubuntu\nID_LIKE=debian\n', ("python3-tk", "sudo apt install python3-tk")),
    ('ID=linuxmint\nID_LIKE="ubuntu debian"\n', ("python3-tk", "sudo apt install python3-tk")),
    ('ID="fedora"\n', ("python3-tkinter", "sudo dnf install python3-tkinter")),
    ('ID="almalinux"\nID_LIKE="rhel centos fedora"\n',
     ("python3-tkinter", "sudo dnf install python3-tkinter")),
    ("ID=arch\n", ("tk", "sudo pacman -S tk")),
    ("ID=gentoo\n", None),
])
def test_tk_package_from_os_release(tmp_path, text, package):
    release = tmp_path / "os-release"
    release.write_text(text, encoding="utf-8")
    assert i18n.tk_package(str(release)) == package


def test_tk_package_without_os_release(tmp_path):
    assert i18n.tk_package(str(tmp_path / "none")) is None


def test_the_cjk_tk_hint():
    """The PO's line as written where the distribution is unknown; else the package named."""
    assert i18n.cjk_tk_hint("en", None) == i18n.CJK_TK_HINT
    assert "uvx --python /usr/bin/python3 rdp-kit-client" in i18n.CJK_TK_HINT
    fedora = i18n.cjk_tk_hint("en", ("python3-tkinter", "sudo dnf install python3-tkinter"))
    assert fedora.endswith("(it needs the package python3-tkinter: "
                           "sudo dnf install python3-tkinter).")
    zh = i18n.cjk_tk_hint("zh", ("python3-tk", "sudo apt install python3-tk"))
    assert zh.startswith("这个窗口的 Tk 画不出中文和日文") and "sudo apt install python3-tk" in zh
    assert "`" not in i18n.CJK_TK_HINT + zh  # plain text, not the draft's backticks


@pytest.mark.parametrize("core_fonts", [True, False])
def test_picking_chinese_on_a_tk_without_xft_says_how(make_ui, home, monkeypatch, capsys,
                                                      core_fonts):
    """A Tk drawing with X core fonts can't show Chinese: the window says, in English, how to
    start with the system's Python; the terminal says it in Chinese, then English. A Tk with
    Xft says only that the language comes at the next start."""
    told = []
    monkeypatch.setattr(app.messagebox, "showinfo", lambda title, text: told.append(text))
    monkeypatch.setattr(i18n, "tk_package", lambda *a: ("python3-tk", "sudo apt install python3-tk"))
    ui = make_ui()
    ui.core_fonts = core_fonts
    capsys.readouterr()
    menu = ui.language_menu
    labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
    menu.invoke(labels.index(i18n.LANGUAGES["zh"]))
    english = i18n.cjk_tk_hint("en", ("python3-tk", "sudo apt install python3-tk"))
    err = capsys.readouterr().err.splitlines()
    if core_fonts:
        assert told == [english]
        assert err[-2:] == [i18n.cjk_tk_hint("zh", ("python3-tk", "sudo apt install python3-tk")),
                            english]
    else:
        assert told == ["RDP Kit Client 下次启动时会显示这种语言。"]
        assert english not in err
