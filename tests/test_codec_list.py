"""The Display tab's codec list (codec_list.py): the web's model, and the old saved values."""

import pytest

from rdp_kit_client import codec_list as cl
from rdp_kit_client.codec_list import Row


def ids(rows, on=True):
    return [r.id for r in rows if r.on == on]


def test_default_order_is_the_clients_own():
    """FreeRDP's order when no codec is named: HEVC 4:2:0, AV1, AV2, H.264, RemoteFX, progressive."""
    rows = cl.default_rows()
    assert ids(rows) == ["hevc", "av1", "av2", "h264", "rfx", "progressive"]
    assert cl.gfx_value(rows) == "HEVC:i420,AV1:i444,AV2:i444,AVC444,AVC420,RFX,progressive"


def test_the_ticked_codecs_go_in_the_lists_order():
    """The PO, 2026-12-01 (decision B): HEVC, then AV1 keeps AV1 as the fallback."""
    rows = cl.normalize([Row("hevc"), Row("av1"), Row("h264", i444=False)])
    assert cl.gfx_value(rows) == "HEVC:i444,AV1:i444,AVC420,AV2:off"


@pytest.mark.parametrize("bits, token", [("auto", "HEVC:i420"), ("10", "HEVC:i420:10"),
                                         ("8", "HEVC:i420:8")])
def test_hevc_bit_depth_tokens(bits, token):
    """The tokens freerdp-web sends too (web-g4, 2026-12-01)."""
    rows = cl.normalize([Row("hevc", i444=False, bits=bits)])
    assert cl.gfx_value(rows) == f"{token},AV2:off,AV1:off"


def test_only_hevc_keeps_a_bit_depth():
    rows = cl.normalize([Row("av1", bits="10"), Row("hevc", bits="9")])
    assert {r.id: r.bits for r in rows}["av1"] == "auto"
    assert {r.id: r.bits for r in rows}["hevc"] == "auto"


def test_normalize_keeps_each_codec_once_and_adds_the_missing_ones_off():
    rows = cl.normalize([Row("rfx"), Row("rfx", on=False), Row("nope")])
    assert [r.id for r in rows] == ["rfx", "av2", "av1", "hevc", "h264", "progressive"]
    assert ids(rows) == ["rfx"]


# Every value the old "Graphics codec" dropdown saved (GFX_CHOICES before v2): the rows it opens
# as (ticked, in order, colour) and what the list sends for it now
OLD = {
    "AVC444": (["h264", "av2", "av1"], {"h264": True}, "AVC444,AVC420,AV2:i444,AV1:i444"),
    "AVC420": (["h264", "av2", "av1"], {"h264": False}, "AVC420,AV2:i444,AV1:i444"),
    "RFX": (["rfx", "av2", "av1"], {}, "RFX,AV2:i444,AV1:i444"),
    "progressive": (["progressive", "av2", "av1"], {}, "progressive,AV2:i444,AV1:i444"),
    "HEVC:i420,AV1": (["hevc", "av1", "av2"], {"hevc": False, "av1": True}, "HEVC:i420,AV1:i444,AV2:i444"),
    "HEVC:i444,AV1": (["hevc", "av1", "av2"], {"hevc": True, "av1": True}, "HEVC:i444,AV1:i444,AV2:i444"),
    "AV1:i444": (["av1", "av2"], {"av1": True}, "AV1:i444,AV2:i444"),
    "AV1:i420": (["av1", "av2"], {"av1": False}, "AV1:i420,AV2:i444"),
    "AV2:i444": (["av2", "av1"], {"av2": True}, "AV2:i444,AV1:i444"),
    "AV2:i420": (["av2", "av1"], {"av2": False}, "AV2:i420,AV1:i444"),
}


@pytest.mark.parametrize("value", sorted(OLD))
def test_an_old_saved_value_opens_as_its_rows(value):
    ticked, colour, sent = OLD[value]
    rows = cl.parse(value)
    assert rows is not None
    assert ids(rows) == ticked
    for cid, i444 in colour.items():
        assert next(r for r in rows if r.id == cid).i444 is i444
    assert cl.gfx_value(rows) == sent


def test_every_old_dropdown_entry_is_covered():
    from rdp_kit_client import app
    assert set(app.GFX_CHOICES) - {cl.DEFAULT_SETTING, cl.OFF_SETTING} <= set(OLD)


@pytest.mark.parametrize("value", ["(default)", "off", "", "AV1:i555", "H263", "HEVC:i444:12"])
def test_values_that_are_no_list(value):
    assert cl.parse(value) is None


def test_av_codecs_turned_off_stay_off():
    rows = cl.parse("AV2:off,AV1:off,HEVC:i444:10,AVC420")
    assert ids(rows) == ["hevc", "h264"]
    assert next(r for r in rows if r.id == "hevc").bits == "10"


def test_a_list_round_trips():
    rows = cl.normalize([Row("hevc", bits="10"), Row("h264"), Row("progressive"),
                         Row("av1", on=False), Row("av2", on=False), Row("rfx", on=False)])
    again = cl.parse(cl.gfx_value(rows))
    assert cl.gfx_value(again) == cl.gfx_value(rows)
    assert ids(again) == ids(rows)


@pytest.mark.parametrize("value, kind", [("(default)", "auto"), ("", "auto"), ("off", "off"),
                                         ("AV1:i555", "other"), ("HEVC:i420,AV1", "list")])
def test_rows_of_says_what_a_value_is(value, kind):
    rows, what = cl.rows_of(value)
    assert what == kind
    assert len(rows) == len(cl.VIDEO)



def test_the_strict_probe_finds_freerdps_own_help_line():
    """FreeRDP prints its switch with a + (sdl-freerdp 20261202.7 /help, copied as is): the probe
    must find it there. 20261202.3 looked for "/gfx-codec-strict", which no FreeRDP prints, and
    refused every codec list as "too old" (kit round 46853186758, demo / record)."""
    real = ("    +gfx-codec-strict                 Enable Ends the session rather than \n"
            "                                      accept another video codec than the one \n"
            "                                      /gfx names (codec, chroma, bit depth).\n")
    assert cl.STRICT_HELP in real
    older = "    /gfx:[[progressive[:on|off]|RFX[:on|off]|AVC420[:on|off]|AVC444[:on|off]]\n"
    assert cl.STRICT_HELP not in older
