"""freerdp-tk became rdp-kit-client (2026-11-28): what a user kept under the old name
comes along, and the old copy stays where it was (names.py)."""

import json

import pytest

from helpers import log_text
from rdp_kit_client import credentials, i18n, names

LAB = {"host": "rdp.example.com", "port": "", "user": "alice", "domain": ""}
OLD_SERVICE = "freerdp-tk/alice@rdp.example.com:3389"
NEW_SERVICE = "rdp-kit-client/alice@rdp.example.com:3389"


def old_folder(home):
    """freerdp-tk's config folder with one connection and a language."""
    old = names.old_config_dir()
    old.mkdir(parents=True)
    (old / "profiles.json").write_text(json.dumps({"lab": {"host": "rdp.example.com"}}),
                                       encoding="utf-8")
    (old / "settings.json").write_text(json.dumps({"language": "fr"}), encoding="utf-8")
    return old


def test_the_old_folder_is_copied_once_and_kept(home):
    old = old_folder(home)
    before = {p.name: p.read_bytes() for p in old.iterdir()}
    line = names.adopt_old_config()
    assert "copied from" in line and "kept" in line
    new = names.config_dir()
    assert new.name == "rdp-kit-client" and new.parent == old.parent
    assert {p.name: p.read_bytes() for p in new.iterdir()} == before
    assert {p.name: p.read_bytes() for p in old.iterdir()} == before  # untouched
    (new / "profiles.json").write_text("{}", encoding="utf-8")
    assert names.adopt_old_config() is None  # once: the new folder is the user's now
    assert (new / "profiles.json").read_text(encoding="utf-8") == "{}"


def test_nothing_to_copy_without_the_old_folder(home):
    assert names.adopt_old_config() is None
    assert not names.config_dir().exists()


def test_a_failed_copy_leaves_no_half_folder(home, monkeypatch):
    old = old_folder(home)

    def half(src, dst):
        dst.mkdir()
        (dst / "profiles.json").write_text("{", encoding="utf-8")
        raise OSError("disk full")

    monkeypatch.setattr(names.shutil, "copytree", half)
    line = names.adopt_old_config()
    assert "could not copy" in line and "disk full" in line and str(old) in line
    assert sorted(p.name for p in old.parent.iterdir()) == ["freerdp-tk"]  # no half copy left
    assert (old / "profiles.json").exists()


def test_a_password_saved_by_freerdp_tk_is_read_and_copied(memory_keyring):
    memory_keyring.items[(OLD_SERVICE, "alice")] = "s3cret"
    assert credentials.load(LAB) == "s3cret"
    assert memory_keyring.items == {(OLD_SERVICE, "alice"): "s3cret",  # kept
                                    (NEW_SERVICE, "alice"): "s3cret"}


def test_the_new_name_wins_and_save_writes_only_it(memory_keyring):
    memory_keyring.items[(OLD_SERVICE, "alice")] = "old"
    credentials.save(LAB, "new")
    assert credentials.load(LAB) == "new"
    assert memory_keyring.items[(OLD_SERVICE, "alice")] == "old"


def test_forget_removes_both_names_or_the_old_one_would_come_back(memory_keyring):
    memory_keyring.items[(OLD_SERVICE, "alice")] = "s3cret"
    assert credentials.load(LAB) == "s3cret"
    credentials.forget(LAB)
    assert memory_keyring.items == {}
    assert credentials.load(LAB) is None


def test_a_copy_that_cannot_be_written_still_gives_the_password(memory_keyring, monkeypatch):
    memory_keyring.items[(OLD_SERVICE, "alice")] = "s3cret"

    def refuse(service, username, password):
        raise RuntimeError("locked")

    monkeypatch.setattr(memory_keyring, "set_password", refuse)
    assert credentials.load(LAB) == "s3cret"


@pytest.mark.parametrize("new, old, read", [
    (None, None, ""), (None, "fr", "fr"), ("ja", "fr", "ja"), ("", "fr", "")])
def test_an_old_variable_is_read_when_the_new_one_is_not_set(monkeypatch, new, old, read):
    for name, value in (("RDP_KIT_CLIENT_LANG", new), ("FREERDP_TK_LANG", old)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    assert names.env("LANG") == read


def test_the_old_language_variable_picks_the_language(monkeypatch):
    monkeypatch.delenv("RDP_KIT_CLIENT_LANG", raising=False)
    monkeypatch.setenv("FREERDP_TK_LANG", "ja")
    assert i18n.choose(i18n.AUTO, False)[0] == "ja"


def test_old_build_trees_are_still_searched(home, monkeypatch):
    from rdp_kit_client import app
    tree = home / "elsewhere"
    client = tree / "build" / "client" / "SDL" / "SDL3" / f"sdl-freerdp{app.EXE}"
    client.parent.mkdir(parents=True)
    client.write_text("", encoding="utf-8")
    client.chmod(0o755)
    monkeypatch.setenv("FREERDP_TK_TREES", str(tree))
    monkeypatch.setenv("PATH", "")
    assert str(client) in app.find_clients()


@pytest.mark.parametrize("package", ["freerdp_tk", "rdp_kit_client"])
def test_a_client_of_either_name_s_wheel_is_saved_as_auto(home, package):
    from rdp_kit_client import app
    site = home / ".cache" / "uv" / "archive-v0" / "Q1" / "lib" / "site-packages"
    client = site / package / "client" / f"sdl-freerdp{app.EXE}"
    assert app.saved_client(str(client)) == app.AUTO


def test_the_notice_is_due_once_per_user_when_started_as_freerdp_tk(home, monkeypatch):
    assert not names.take_notice()  # started as rdp-kit-client: nothing to say
    monkeypatch.setenv(names.STARTED_AS, "freerdp-tk")
    assert names.take_notice()
    assert (names.config_dir() / names.NOTICE_SHOWN).exists()
    assert not names.take_notice()


def test_the_notice_has_the_po_words_in_every_language():
    for code in ("zh", "ja", "fr"):
        text = i18n.tr_in(code, i18n.NOTICE)
        assert text != i18n.NOTICE and "freerdp-tk" in text and "rdp-kit-client" in text


def test_the_window_takes_the_old_connections_and_says_so(make_ui, fake_client, home, monkeypatch):
    old_folder(home)
    monkeypatch.setenv(names.STARTED_AS, "freerdp-tk")
    ui = make_ui()
    assert "lab" in ui.saved
    log = log_text(ui)
    assert f"connections and settings copied from {names.old_config_dir()}" in log
    assert i18n.NOTICE in log  # English: the tests fix the language (conftest.english)
    again = make_ui()
    log = log_text(again)
    assert "copied from" not in log and i18n.NOTICE not in log
