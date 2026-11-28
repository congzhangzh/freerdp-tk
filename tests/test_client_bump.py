"""The plain-Python steps of the client bump workflow (no network, a throwaway git repo)."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "client_bump.py"
spec = importlib.util.spec_from_file_location("client_bump", SCRIPT)
client_bump = importlib.util.module_from_spec(spec)
sys.modules["client_bump"] = client_bump
spec.loader.exec_module(client_bump)

HEAD = "# rdp-kit-client release notes\n\nIntro.\n\n"
OLD = "## 20261115.1\n\n- Something old.\n"


def bump(release="20261115.4", freerdp="20261114.3"):
    return client_bump.BUMP_LINE.format(release=release, freerdp=freerdp)


def test_a_bump_makes_the_unreleased_section_above_the_newest_release():
    text = client_bump.with_bump(HEAD + OLD, "20261115.4", "20261114.3")
    assert text == HEAD + "## Unreleased\n\n" + bump() + "\n\n" + OLD


def test_a_bump_joins_the_unreleased_section_and_replaces_an_older_bump():
    notes = HEAD + "## Unreleased\n\n- Show live stats.\n" + bump("20261115.2", "20261114.1") \
        + "\n\n" + OLD
    text = client_bump.with_bump(notes, "20261115.4", "20261114.3")
    assert text == HEAD + "## Unreleased\n\n- Show live stats.\n" + bump() + "\n\n" + OLD
    assert client_bump.with_bump(text, "20261115.4", "20261114.3") == text  # same pin, same notes


def test_a_bump_alone_in_the_section_is_replaced():
    notes = HEAD + "## Unreleased\n\n" + bump("20261115.2", "20261114.1") + "\n\n" + OLD
    assert client_bump.with_bump(notes, "20261115.4", "20261114.3") == \
        HEAD + "## Unreleased\n\n" + bump() + "\n\n" + OLD


def test_dating_the_notes():
    notes = client_bump.with_bump(HEAD + OLD, "20261115.4", "20261114.3")
    assert client_bump.dated(notes, "20261115.2").startswith(HEAD + "## 20261115.2\n\n- Under")
    with pytest.raises(SystemExit):
        client_bump.dated(HEAD + OLD, "20261115.2")


@pytest.mark.parametrize("tags, today, tag", [
    (["20261115.1", "0.5.0"], "20261115", "20261115.2"),
    (["20261115.1", "20261115.10", "20261115.9"], "20261115", "20261115.11"),
    (["20261112.2"], "20261115", "20261115.1"),
    (["20261116.1"], "20261115", "20261116.2"),  # tagged ahead of this clock: stay newer
])
def test_next_tag(tags, today, tag):
    assert client_bump.next_tag(tags, today) == tag


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repo with notes, client.lock and a dated tag; client_bump works in it."""
    if not shutil.which("git"):
        pytest.skip("needs git")
    root = tmp_path / "repo"
    (root / "src" / "rdp_kit_client").mkdir(parents=True)
    notes = root / "src" / "rdp_kit_client" / "RELEASE_NOTES.md"
    notes.write_text(HEAD + OLD, encoding="utf-8")
    (root / "client.lock").write_text("# release 20261115.3\n", encoding="utf-8")
    (root / "README.md").write_text("readme\n", encoding="utf-8")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=root, check=True, capture_output=True)

    def commit(message):
        git("add", "-A")
        git("commit", "-q", "-m", message)

    git("init", "-q")
    commit("start")
    git("tag", "20261115.1")
    monkeypatch.setattr(client_bump, "ROOT", root)
    monkeypatch.setattr(client_bump, "NOTES", notes)

    def do_bump(release, freerdp):
        (root / "client.lock").write_text(f"# release {release}\n", encoding="utf-8")
        notes.write_text(client_bump.with_bump(notes.read_text(encoding="utf-8"), release, freerdp),
                         encoding="utf-8")
        commit(f"Bundle the client of rdp-release-kit {release}")

    return root, commit, do_bump


def test_only_bumps_since_the_tag_are_client_only(repo):
    root, commit, do_bump = repo
    assert client_bump.client_only()[0] is False  # nothing to release
    do_bump("20261115.4", "20261114.3")
    do_bump("20261115.5", "20261114.4")
    ok, why = client_bump.client_only()
    assert ok and why == "2 bump commit(s) since 20261115.1"


def test_a_ui_commit_since_the_tag_is_not_client_only(repo):
    root, commit, do_bump = repo
    (root / "README.md").write_text("new words\n", encoding="utf-8")
    commit("Explain something")
    do_bump("20261115.4", "20261114.3")
    ok, why = client_bump.client_only()
    assert not ok and "Explain something is not a client bump" in why


def test_a_notes_line_by_hand_is_not_client_only(repo):
    root, commit, do_bump = repo
    notes = root / "src" / "rdp_kit_client" / "RELEASE_NOTES.md"
    old = notes.read_text(encoding="utf-8")
    notes.write_text(client_bump.with_bump(old, "20261115.4", "20261114.3")
                     .replace("## Unreleased\n\n", "## Unreleased\n\n- Show live stats.\n"),
                     encoding="utf-8")
    commit("Release note by hand")
    assert client_bump.client_only()[0] is False


def test_a_kit_release_with_the_same_client_is_no_bump(tmp_path):
    """The names carry the FreeRDP version and decide; the hashes do not: the kit
    rebuilds its archives every round, and they differ for the same client (a page-only
    kit round published 20261115.3, the same FreeRDP as 20261115.2)."""
    def lock(path, release, version, digest):
        path.write_text(f"# pins\n\n# release {release}\n" + "".join(
            f"{digest}{n}  sdl3-freerdp-{version}-{p}\n"
            for n, p in enumerate(["linux-x86_64.tar.xz", "windows-x86_64.zip"])), encoding="utf-8")
        return path
    old = lock(tmp_path / "old", "20261115.7", "20261115.1", "aa")
    rebuilt = lock(tmp_path / "rebuilt", "20261115.8", "20261115.1", "bb")
    newer = lock(tmp_path / "newer", "20261115.9", "20261115.2", "cc")
    assert client_bump.same_client(old, rebuilt)  # same version, different hashes
    assert not client_bump.same_client(old, newer)


def kit_named_lock(path, release, freerdp, digest):
    """A lock of a kit that names its files by its own release (the owner, 2026-11-28)."""
    path.write_text(f"# pins\n\n# release {release}\n# freerdp {freerdp}\n" + "".join(
        f"{digest}{n}  sdl3-freerdp-{release}-{p}\n"
        for n, p in enumerate(["linux-x86_64.tar.xz", "windows-x86_64.zip"])), encoding="utf-8")
    return path


def test_kit_named_files_compare_by_the_freerdp_line(tmp_path):
    """Kit-named files differ every round: only the FreeRDP version decides, or every
    kit round, pages only too, would publish a freerdp-tk release by itself."""
    old = kit_named_lock(tmp_path / "old", "20261129.1", "20261128.5", "aa")
    pages = kit_named_lock(tmp_path / "pages", "20261129.2", "20261128.5", "bb")
    newer = kit_named_lock(tmp_path / "newer", "20261129.3", "20261129.1", "cc")
    assert client_bump.same_client(old, pages)
    assert not client_bump.same_client(old, newer)


def test_the_switch_round_compares_old_names_with_the_new_line(tmp_path):
    """The first kit-named pin meets a lock whose names still carry FreeRDP's version."""
    old = tmp_path / "old"
    old.write_text("# pins\n\n# release 20261128.3\n"
                   "aa  sdl3-freerdp-20261128.4-linux-x86_64.tar.xz\n", encoding="utf-8")
    assert client_bump.same_client(old, kit_named_lock(tmp_path / "a", "20261128.6", "20261128.4", "bb"))
    assert not client_bump.same_client(old, kit_named_lock(tmp_path / "b", "20261128.6",
                                                           "20261128.5", "bb"))
