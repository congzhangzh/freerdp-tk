"""alias/: freerdp-tk, the old name's package. It installs rdp-kit-client of its own
version and keeps the freerdp-tk command (release.yml builds, smokes and publishes it)."""

import json
import sys
from pathlib import Path

import pytest

tomllib = pytest.importorskip("tomllib")  # Python 3.11 on

ALIAS = Path(__file__).parent.parent / "alias"


@pytest.fixture
def alias(monkeypatch):
    monkeypatch.syspath_prepend(str(ALIAS / "src"))
    for name in [m for m in sys.modules if m == "freerdp_tk" or m.startswith("freerdp_tk.")]:
        monkeypatch.delitem(sys.modules, name)
    from freerdp_tk import alias
    return alias


def test_the_command_starts_rdp_kit_client_as_its_old_name(alias, home, monkeypatch):
    from rdp_kit_client import names, start
    started = []
    monkeypatch.setattr(start, "main", lambda: started.append(dict(__import__("os").environ)))
    monkeypatch.setattr(sys, "argv", ["freerdp-tk"])
    monkeypatch.delenv(names.STARTED_AS, raising=False)
    alias.main()
    assert started and started[0][names.STARTED_AS] == "freerdp-tk"


def test_version_always_says_the_new_name_in_the_saved_language(alias, home, monkeypatch, capsys):
    from rdp_kit_client import __version__, i18n, names
    monkeypatch.delenv("RDP_KIT_CLIENT_LANG")  # conftest.english sets it
    names.config_dir().mkdir(parents=True)
    (names.config_dir() / "settings.json").write_text(json.dumps({"language": "fr"}),
                                                      encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["freerdp-tk", "--version"])
    for _ in range(2):  # every time, not once
        alias.main()
        out = capsys.readouterr().out
        assert f"freerdp-tk {__version__}" in out
        assert i18n.tr_in("fr", i18n.NOTICE) in out


def test_the_old_module_names_run_rdp_kit_client_s_files(alias):
    import freerdp_tk
    import freerdp_tk.credentials
    from rdp_kit_client import credentials
    assert Path(freerdp_tk.credentials.__file__) == Path(credentials.__file__)


def test_the_alias_pins_rdp_kit_client_of_its_own_version():
    meta = tomllib.loads((ALIAS / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["name"] == "freerdp-tk"
    assert meta["project"]["gui-scripts"] == {"freerdp-tk": "freerdp_tk.alias:main"}
    assert meta["tool"]["hatch"]["version"]["raw-options"] == {"root": ".."}  # the same tag
    hook = (ALIAS / "hatch_build.py").read_text(encoding="utf-8")
    assert 'f"rdp-kit-client=={metadata[\'version\']}"' in hook
