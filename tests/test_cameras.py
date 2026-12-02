"""The camera list (cameras.py): what the client lists, what a connection saves, what it sends."""

import pytest

from rdp_kit_client import cameras

# as FreeRDP prints it (feature-camera-list 7a8e5bcc1, this computer: one log line first)
REAL = ("[10:39:44:311] [4046740:003dbf94] [INFO][com.freerdp.channels.rdpecam-enum.client] - "
        "[ecam_load_hal_plugin]: Loaded v4l HAL for ecam\n"
        "Cameras for /dvc:rdpecam,device:<id> (subsystem v4l):\n")


def test_the_list_is_read_below_its_header():
    text = REAL + ("  usb-0000:00:14.0-1\tIntegrated Camera\n"
                   "  mf-1A2B3C4D\tLogitech C920 (USB)\n"
                   "[WARN][x] - not a camera\n"
                   "  avf-0F0E0D0C\t\n"
                   "  usb-0000:00:14.0-1\tIntegrated Camera\n")  # twice: once
    assert cameras.parse_list(text) == [
        {"id": "usb-0000:00:14.0-1", "name": "Integrated Camera"},
        {"id": "mf-1A2B3C4D", "name": "Logitech C920 (USB)"},
        {"id": "avf-0F0E0D0C", "name": ""},
    ]


def test_no_camera_is_an_empty_list_and_no_header_is_none():
    """A client with the list and no camera says so; an older one prints no list at all."""
    assert cameras.parse_list(REAL) == []
    assert cameras.parse_list("") is None
    assert cameras.parse_list("[ERROR][x] - Unexpected keyword\n  usb-1\tCam\n") is None


def test_an_id_that_cannot_go_into_the_argument_is_left_out():
    """/dvc: splits its value at commas, and an id is one word: such an id is not offered."""
    text = REAL + "  usb-1,2\tComma\n  usb 3\tSpace\n  usb-4\tGood\n"
    assert cameras.parse_list(text) == [{"id": "usb-4", "name": "Good"}]


@pytest.mark.parametrize("help_text, pick", [
    (None, None),
    ("    /args-from:<file>|stdin|fd:<number>|env:<name>\n", False),
    ("Camera Redirection, only the cameras named (ids from /list:camera):\n", True),
])
def test_a_client_can_pick_when_its_help_names_the_list(help_text, pick):
    assert cameras.can_pick(help_text) is pick


@pytest.mark.parametrize("v, choice", [
    ({}, []),
    ({"camera": False, "cameras": ""}, []),
    ({"camera": True}, cameras.ALL),  # a connection saved before the list: every camera
    ({"camera": True, "cameras": ""}, cameras.ALL),
    ({"camera": True, "cameras": "*"}, cameras.ALL),
    ({"camera": True, "cameras": "usb-1"}, ["usb-1"]),
    ({"camera": True, "cameras": "usb-1, mf-2,usb-1,"}, ["usb-1", "mf-2"]),
    ({"camera": False, "cameras": "usb-1"}, ["usb-1"]),  # the list wins
])
def test_a_connection_s_choice(v, choice):
    assert cameras.choice_of(v) == choice


def test_saved_text_reads_back():
    for choice in (cameras.ALL, [], ["usb-1"], ["usb-1", "mf-2"]):
        assert cameras.choice_of({"cameras": cameras.saved_text(choice)}) == choice


@pytest.mark.parametrize("choice, pick, arg", [
    ([], True, None),
    (cameras.ALL, True, "/dvc:rdpecam"),
    (cameras.ALL, False, "/dvc:rdpecam"),  # every camera: any client with the channel
    (["usb-1"], True, "/dvc:rdpecam,device:usb-1"),
    (["usb-1", "mf-2"], True, "/dvc:rdpecam,device:usb-1,device:mf-2"),
    (["usb-1"], False, None),  # never every camera instead of the chosen one
])
def test_the_argument(choice, pick, arg):
    assert cameras.camera_arg(choice, pick) == arg


def test_list_cameras_runs_the_client(tmp_path):
    """The list comes from the client's own /list:camera; one that fails or is missing: None."""
    import sys
    script = tmp_path / "client.py"
    script.write_text("import sys\n"
                      "assert sys.argv[1:] == ['/list:camera']\n"
                      "print('Cameras for /dvc:rdpecam,device:<id> (subsystem v4l):')\n"
                      "print('  usb-1\\tCam')\n", encoding="utf-8")
    if sys.platform == "win32":
        pytest.skip("runs a script as a program")
    client = tmp_path / "client"
    client.write_text(f"#!{sys.executable}\n" + script.read_text(encoding="utf-8"),
                      encoding="utf-8")
    client.chmod(0o755)
    assert cameras.list_cameras(str(client)) == [{"id": "usb-1", "name": "Cam"}]
    assert cameras.list_cameras(str(tmp_path / "none")) is None
    failing = tmp_path / "failing"
    failing.write_text(f"#!{sys.executable}\nimport sys\nsys.exit(3)\n", encoding="utf-8")
    failing.chmod(0o755)
    assert cameras.list_cameras(str(failing)) is None
