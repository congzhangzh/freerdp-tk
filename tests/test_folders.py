"""Shared folders (folders.py): the saved list, the names, the /drive arguments."""

from rdp_kit_client import folders
from rdp_kit_client.app import FIELDS, build_args


def test_the_saved_list():
    text = "+/home/me/Projects\n-/srv/old\nbad line\n\n+/home/me/Projects\n+  \n-C:\\Users\\me"
    assert folders.parse(text) == [(True, "/home/me/Projects"), (False, "/srv/old"),
                                   (False, "C:\\Users\\me")]  # each once, the first counts
    assert folders.parse(folders.format(folders.parse(text))) == folders.parse(text)
    assert folders.parse("") == [] and folders.format([]) == ""
    assert FIELDS["folders"] == ""  # nothing shared by default


def test_the_old_drive_field_counts_as_one_more_ticked_folder():
    assert folders.with_legacy([], "/srv/share") == [(True, "/srv/share")]
    assert folders.with_legacy([(False, "/srv/share")], "/srv/share") == [(False, "/srv/share")]
    assert folders.with_legacy([(True, "/a")], "  ") == [(True, "/a")]


def test_names():
    assert folders.folder_name("/home/me/Projects", set()) == "Projects"
    assert folders.folder_name("C:\\Users\\me\\Docs", set()) == "Docs"
    assert folders.folder_name("C:/", set()) == "C"
    assert folders.folder_name("D:\\", set()) == "D"
    assert folders.folder_name("\\\\nas\\photos", set()) == "nas_photos"
    assert folders.folder_name("/", set()) == "share"
    assert folders.folder_name("/x/Bob's, files", set()) == "Bob_s_ files"
    assert folders.folder_name("/x/a*b?c", set()) == "a_b_c"
    assert len(folders.folder_name("/x/" + "n" * 80, set())) == 32
    # taken (without case): -2, -3...
    assert folders.folder_name("/y/projects", {"Projects"}) == "projects-2"
    assert folders.folder_name("/z/Projects", {"Projects", "projects-2"}) == "Projects-3"
    long_taken = "n" * 32
    assert folders.folder_name("/x/" + "n" * 80, {long_taken}) == "n" * 30 + "-2"


def test_drive_args():
    entries = [(True, "/home/me/Projects"), (False, "/srv/old"), (True, "/x/Projects"),
               (True, "C:\\Users\\me\\Bob's, files\\"), (True, 'C:\\bad"name'), (True, "D:\\")]
    args, named = folders.drive_args(entries, exists=lambda path: True)
    assert args == ["/drive:Projects,/home/me/Projects", "/drive:Projects-2,/x/Projects",
                    "/drive:Bob_s_ files,\"C:\\Users\\me\\Bob's, files\"", "/drive:D,D:\\"]
    assert named == [("Projects", "/home/me/Projects"), ("Projects-2", "/x/Projects"),
                     ("Bob_s_ files", "C:\\Users\\me\\Bob's, files\\"), ("D", "D:\\")]
    assert not folders.sendable('C:\\bad"name') and folders.sendable("C:\\ok")


def test_a_folder_that_is_gone_is_not_shared(tmp_path):
    here = tmp_path / "here"
    here.mkdir()
    args, named = folders.drive_args([(True, str(here)), (True, str(tmp_path / "gone"))])
    assert args == [f"/drive:here,{here}"] and named == [("here", str(here))]


def test_whole_disks_and_the_home_folder(tmp_path):
    home = str(tmp_path / "me")
    assert folders.is_whole("/") and folders.is_whole("C:\\") and folders.is_whole("D:/")
    assert folders.is_whole(home, home=home) and folders.is_whole(home + "/", home=home)
    assert not folders.is_whole(home + "/Projects", home=home)
    assert not folders.is_whole("C:\\Users\\me\\Docs", home=home)


def test_build_args_shares_the_ticked_folders_and_the_old_one(tmp_path):
    a, b, old = (tmp_path / n for n in ("a", "b", "share"))
    for d in (a, b, old):
        d.mkdir()
    v = {**FIELDS, "host": "h", "folders": f"+{a}\n-{b}", "drive": str(old)}
    drives = [x for x in build_args(v, "") if x.startswith("/drive")]
    assert drives == [f"/drive:a,{a}", f"/drive:share,{old}"]
    assert not any(x.startswith("/drive") for x in build_args({**FIELDS, "host": "h"}, ""))
