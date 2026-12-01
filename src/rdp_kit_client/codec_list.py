"""The Display tab's codec list: a row per video codec, in the order offered.

The same model as freerdp-web's Video list (web/options.js), so both clients
offer the same choices with the same words. A row is ticked or not, has a
Colour (4:4:4 or 4:2:0) where the codec has both, and HEVC a Bit depth
(Automatic, 10-bit, 8-bit); AV1 and AV2 show 8-bit until the client decodes
their 10-bit form.

The client offers the ticked codecs in the list's order, and the server picks
the first it can send: the kit's servers honour the client's order (FreeRDP
server/shadow/shadow_caps_order.c); a Windows server picks its own best. The
PO, 2026-12-01 (decision B): a row's state is "offered" or "off", nothing
more, so "HEVC, then AV1" keeps AV1 as the fallback of a server without HEVC.
Planar, ClearCodec and uncompressed bitmaps are part of every capability set:
always there, never in the list.

The setting stays the /gfx value it always was ("(default)", "off", or what
follows /gfx:), so what earlier versions saved opens as rows: parse() reads
it the way FreeRDP's command line does.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

# id -> (rank: how the server chooses, best first; has a Colour; Bit depth: True, "later" or None)
VIDEO = {
    "av2": (6, True, "later"),
    "av1": (5, True, "later"),
    "hevc": (4, True, True),
    "h264": (3, True, None),
    "progressive": (2, False, None),
    "rfx": (1, False, None),
}
NAMES = {"av2": "AV2", "av1": "AV1", "hevc": "HEVC", "h264": "H.264",
         "progressive": "RemoteFX progressive", "rfx": "RemoteFX"}
BITS = ("auto", "10", "8")
DEFAULT_SETTING = "(default)"  # the client's own choice: nothing passed
OFF_SETTING = "off"            # no graphics pipeline: -gfx


@dataclass(frozen=True)
class Row:
    id: str
    on: bool = True
    i444: bool = True
    bits: str = "auto"  # HEVC only: "auto" names none, else :10 or :8


def default_rows() -> list[Row]:
    """The client's own order when no codec is named (FreeRDP client/common/gfx_default_order.c:
    HEVC 4:2:0, AV1, AV2, then H.264, RemoteFX, progressive): what "Default order" puts back."""
    return [Row("hevc", i444=False), Row("av1"), Row("av2"), Row("h264"), Row("rfx"),
            Row("progressive")]


def normalize(rows) -> list[Row]:
    """Every codec once, in the order given, then the missing ones (off)."""
    out, seen = [], set()
    for r in rows:
        if r.id in VIDEO and r.id not in seen:
            seen.add(r.id)
            out.append(replace(r, bits=r.bits if r.id == "hevc" and r.bits in BITS else "auto"))
    out += [Row(i, on=False) for i in VIDEO if i not in seen]
    return out


def gfx_value(rows) -> str:
    """What follows /gfx: for a list: the ticked codecs in its order. AV1 and AV2 unticked are
    named :off, since FreeRDP leaves them on when a /gfx:... does not name them; HEVC, H.264,
    RemoteFX and its progressive form unticked are left out (FreeRDP turns off the ones not
    named). HEVC's bit depth needs a client of release-20261201.1 or later."""
    parts = []
    for r in rows:
        chroma = "i444" if r.i444 else "i420"
        if r.id in ("av1", "av2"):
            parts.append(f"{r.id.upper()}:{chroma}" if r.on else None)
        elif not r.on:
            continue
        elif r.id == "hevc":
            parts.append(f"HEVC:{chroma}" + ("" if r.bits == "auto" else f":{r.bits}"))
        elif r.id == "h264":
            parts += ["AVC444", "AVC420"] if r.i444 else ["AVC420"]
        else:
            parts.append("progressive" if r.id == "progressive" else "RFX")
    off = [f"{r.id.upper()}:off" for r in rows if r.id in ("av1", "av2") and not r.on]
    return ",".join([p for p in parts if p] + off)


def _mode(token: str) -> tuple[bool | None, bool, str] | None:
    """<codec>[:i420|:i444|:on|:off][:8|:10] -> (on: None when only named, i444, bits)."""
    parts = token.split(":")[1:]
    if not parts:
        return None, True, "auto"
    head = parts[0].lower()
    if head in ("off", "false", "0"):
        return False, True, "auto"
    if head in ("on", "true", "1"):
        return True, True, "auto"
    if head not in ("i420", "i444"):
        return None
    bits = parts[1] if len(parts) > 1 else "auto"
    if bits not in ("8", "10", "auto"):
        return None
    return True, head == "i444", bits


def parse(value: str) -> list[Row] | None:
    """The rows a saved /gfx value stands for, as FreeRDP reads it: the codecs named in their
    order; AV2 and AV1 on unless turned off (after the named ones); H.264, RemoteFX and HEVC off
    unless named. None for "(default)" and "off", and for a value this list can't show."""
    if value in (DEFAULT_SETTING, OFF_SETTING, ""):
        return None
    rows: dict[str, Row] = {}
    for token in (t.strip() for t in value.split(",")):
        name = token.split(":")[0].lower()
        mode = _mode(token)
        if mode is None:
            return None
        on, i444, bits = mode
        if name in ("av1", "av2"):
            rows.setdefault(name, Row(name, on is not False, i444))
        elif name == "hevc":
            if on is False:
                continue
            rows.setdefault("hevc", Row("hevc", True, i444, bits if bits in BITS else "auto"))
        elif name in ("avc444", "avc444v2"):
            rows["h264"] = Row("h264", True, True)
        elif name == "avc420":
            rows.setdefault("h264", Row("h264", True, False))
        elif name in ("progressive", "rfx"):
            rows.setdefault(name, Row(name))
        else:
            return None
    for cid in ("av2", "av1"):  # FreeRDP leaves them on when a /gfx:... does not name them
        if cid not in rows:
            rows[cid] = Row(cid)
    return normalize(rows.values())


STRICT_ARG = "+gfx-codec-strict"  # disconnect when the server sends none of the ticked codecs
STRICT_HELP = "/gfx-codec-strict"  # how /help lists it: a client with it takes HEVC's bit depth too


def rows_of(value: str) -> tuple[list[Row], str]:
    """The rows the Display tab shows for a saved value, and what it is: "auto" for the client's
    own choice ("Default order"), "off" for no graphics pipeline (a value earlier versions could
    save), "other" for a /gfx value this list can't show, "list" for a list."""
    if value in (DEFAULT_SETTING, ""):
        return default_rows(), "auto"
    if value == OFF_SETTING:
        return default_rows(), "off"
    rows = parse(value)
    return (rows, "list") if rows is not None else (default_rows(), "other")


def without_bits(value: str) -> str:
    """value with HEVC's bit depth left out (HEVC:i444:10 -> HEVC:i444): for a client older than
    release-20261201.1, which stops on the token."""
    out = []
    for token in value.split(","):
        parts = token.split(":")
        if parts[0].lower() == "hevc" and len(parts) == 3 and parts[2] in ("8", "10"):
            token = ":".join(parts[:2])
        out.append(token)
    return ",".join(out)
