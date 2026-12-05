# RDP Kit Client release notes

Newest first, one section per release tag `yyyymmdd.index`, the same version as on PyPI.
Before a tag, rename "Unreleased" to that version: a release without its section stops
before anything is published. The window shows these notes under *About*.
Releases before 2026-11-07 had `0.x` tags; their sections keep those versions, with the date.

## Unreleased

- Under the hood: the bundled client is FreeRDP 20261205.2 (rdp-release-kit 20261205.3).

## 20261205.2

- Under the hood: the bundled client is FreeRDP 20261205.1 (rdp-release-kit 20261205.2).

## 20261205.1

- Under the hood: the bundled client is FreeRDP 20261204.4 (rdp-release-kit 20261205.1).

## 20261204.2

- Under the hood: the bundled client is FreeRDP 20261204.1 (rdp-release-kit 20261204.3).

## 20261204.1

- At a quiet Log level (WARN, ERROR, FATAL, OFF) the window also keeps FreeRDP's transport line, so Running says
  QUIC or TCP there too (`com.freerdp.core.transport:INFO` beside the statistics channel's; your own entry for a tag
  wins). Before, a quiet level showed no transport at all (the product owner's check).
- When QUIC got no answer, the line under Running no longer promises QUIC next time: if it was the first connection
  since the server started, the next one can use it; otherwise the server doesn't offer QUIC there (Windows' own
  Remote Desktop, a firewall, or a server installed without `--enable-quic`), and its doctor shows it.
- Under the hood: the bundled client is FreeRDP 20261203.13 (rdp-release-kit 20261204.2).

## 20261203.4

- Under the hood: the bundled client is FreeRDP 20261203.10 (rdp-release-kit 20261203.10).

## 20261203.3

- **New: "Use QUIC when the server offers it"** (Advanced tab, off by default, saved per connection). Ticked,
  the client tries RDP over QUIC first (`/quic`, UDP 3387), which can be faster on Wi-Fi or over long distances,
  and connects over TCP by itself when QUIC gets no answer. Only our own Linux server offers it (installed with
  `rdp-kit-server install --enable-quic`), not Windows' own Remote Desktop, and only on a direct connection, not
  through SSH: with an SSH tunnel or a proxy in Before/after, the box is shown disabled and says so, as it is for a
  client built without QUIC. Running says how each session connected, "QUIC" or "TCP (no QUIC answer)", and the
  line under it says where and why: a first connection starts the server's QUIC, so the next one can use it. QUIC
  sends with BBR, which keeps the picture smooth on a lossy link but takes most of a slow link shared with others'
  downloads; `/quic-cc:cubic` in Extra arguments leaves them room.
- The server's memory also works at a quiet Log level (WARN, ERROR, FATAL, OFF): the window asks FreeRDP for just the
  two lines it reads (`/log-filters:com.freerdp.channels.astats.client:INFO`, merged with your own `/log-filters`;
  your own entry for that tag wins).
- Under the hood: the bundled client is FreeRDP 20261203.9 (rdp-release-kit 20261203.9).

## 20261203.2

- Under the hood: the bundled client is FreeRDP 20261202.21 (rdp-release-kit 20261203.2).

## 20261203.1

- The Display tab remembers what each server said last time: its codecs ("this server could, last time",
  "4:2:0 only", "had it off", "couldn't", with the date) and its screens, with a tick per screen and "Each in a
  window of its own" (`/server-screens:1,3,windows`). The memory is only a hint: every codec stays choosable, and a
  ticked screen the server no longer had is dropped with a line in the log. It needs the server to tell (the kit's
  FreeRDP shadow server from 20261203.1) and a log level of INFO or lower (the default).
- Under the hood: the bundled client is FreeRDP 20261202.20 (rdp-release-kit 20261203.1).

## 20261202.8

- Fixed: on Windows, the USB devices list was missing from the window since 20261130.1 (the
  release notes said it was there). It shows now, with the line to plug a device in before you connect.
- USB devices (preview) on Windows through usbipd-win, so a device keeps its own driver (no Zadig): tick a
  device and RDP Kit Client offers each step it needs, asked first: install usbipd-win, limit it to this
  computer (offered once), share the device. Windows asks for administrator rights; a step that can't be
  done from here shows the exact command to run. The bundled client has USB/IP from this release on
  (rdp-release-kit 20261202.6). Not yet tried on real devices.
- USB devices (preview) on a Mac: a device macOS uses itself, such as a USB stick, is listed now (never the
  startup disk, and no disk at all when the startup disk can't be told). Connecting with one ticked asks
  first, then runs that connection as administrator: macOS asks for your password, and the whole client
  runs as root for that session. Not yet tried on a real Mac.
- USB devices (preview): the list follows devices plugged in or out by itself (Refresh is still there).
- **Cameras, one by one:** the Devices tab lists each camera with its own tick, plus "All cameras" (also ones plugged in later). Nothing is ticked at first, the choice is saved per connection, and the list updates by itself while it is open. Only the ticked cameras are offered to the remote computer. A connection saved with the old "Camera" tick still shares all cameras. Tested with FreeRDP's own server; not yet with a Windows remote computer.
- **Fixed (Windows):** a session with HEVC (the default first choice) showed no picture on a PC whose graphics card decodes HEVC; it now decodes on the GPU.
- Under the hood: the bundled client is FreeRDP 20261202.15 (rdp-release-kit 20261202.6).

## 20261202.5

- Under the hood: the bundled client is FreeRDP 20261202.7 (rdp-release-kit 20261202.2).

## 20261202.4

- **Fixed:** in 20261202.3, any codec list you changed was refused with a wrong "too old to keep the codec list" message, and the client did not connect; it now connects with your list. (The client looked for the switch under the wrong name; *Default order* was not affected.)
- **Known issue:** a changed list whose first codec the server can send is H.264 4:2:0 (for example H.264 without the 4:4:4 tick) ends the session against our server, with a message saying why; fixed in the next release (FreeRDP 20261202.7).

## 20261202.3

- **No fallback:** a list you changed is used exactly as it is, or the session ends with a message saying why; *Default order* lets the server choose. The *If the server sends none of these* choice is gone, and a connection saved with "use what it sends" now keeps to its list.
- A client whose bundled FreeRDP is older than 20261201.1 can't check this, so it refuses a changed list with a clear message instead of connecting unchecked.

## 20261202.2

- **Fixed:** on the Mac, asking for HEVC 4:4:4 now really gets 4:4:4 (sharp coloured text), decoded by the Mac's VideoToolbox.
- Under the hood: the bundled client is FreeRDP 20261202.1 (rdp-release-kit 20261202.1).

## 20261202.1

- **Fixed:** a settings tab taller than the window (*Display*, with the codec list) now scrolls, so every
  row can be reached on a small screen, and the window no longer opens taller than the screen.

## 20261201.4

- **New: the codec list** (*Display → Graphics codec*), in place of the dropdown, as in FreeRDP
  Web: a row per codec (HEVC, AV1, AV2, H.264, RemoteFX) with a tick, its *Colour* (4:4:4 or
  4:2:0), for HEVC a *Bit depth* (Automatic, 10-bit, 8-bit), and arrows to move it. The client
  offers the ticked codecs in this order; our servers take the first one they can send (other
  servers may choose for themselves), so a codec below another is its fallback. *Default order*
  goes back to the client's own choice. Under the list, *If the server sends none of these*: use
  what it sends (the default), or disconnect. A choice saved by an earlier version opens as its
  rows (one saved as Off opens as Off and says so).
- Linux: if you pick 中文 or 日本語 and this window can't draw them (a Python whose Tk has no
  Xft, as the one uv installs), the client says how to start it with your system's Python
  instead, and which package that needs.
- Under the hood: the bundled client is FreeRDP 20261201.3 (rdp-release-kit 20261201.4).

## 20261201.3

- Under the hood: the bundled client is FreeRDP 20261201.1 (rdp-release-kit 20261201.3).

## 20261201.2

- **New: HEVC 4:4:4.** *Display → Graphics codec* has a new choice, *HEVC:i444,AV1*: HEVC that keeps every pixel's own colour, so coloured text stays sharp, in 10-bit where this computer can decode it. You get AV1 instead when the server can't send HEVC 4:4:4 (the kit's servers can from 20261201.2 on), and on a Mac, which can't decode it yet.
- Under the hood: the bundled client is FreeRDP 20261130.12 (rdp-release-kit 20261201.2).

## 20261201.1

- Under the hood: the bundled client is FreeRDP 20261130.11 (rdp-release-kit 20261201.1).

## 20261130.12

- The UDP box now works with our own Linux server too (installed with `--udp`); if UDP drops,
  the client reconnects over TCP by itself.
- Under the hood: the bundled client is FreeRDP 20261130.10 (rdp-release-kit 20261130.11).

## 20261130.11

- Under the hood: the bundled client is FreeRDP 20261130.9 (rdp-release-kit 20261130.10).

## 20261130.10

- Under the hood: the bundled client is FreeRDP 20261130.8 (rdp-release-kit 20261130.9).

## 20261130.9

- Under the hood: the bundled client is FreeRDP 20261130.7 (rdp-release-kit 20261130.8).

## 20261130.8

- Under the hood: the bundled client is FreeRDP 20261130.6 (rdp-release-kit 20261130.7).

## 20261130.7

- **New: Shared folders** (Devices tab), in place of the one "Share folder" field. Add as many
  folders as you like with *Add a folder…*; each has a tick, and the ticked ones appear on the
  remote computer while you're connected (the client gets `/drive:<name>,<path>`, `<name>` being
  the folder's own name): on our Linux server they show at `~/RemoteDrives/<name>`, other servers
  show them their own way. Untick one to keep it in the list without sharing it; the list is
  saved per connection, and a folder from the old field comes over ticked. The list warns when a
  ticked folder is a whole disk or your home folder, and leaves out a folder that is gone (a
  disk unplugged) or whose path has a double quote.

## 20261130.6

- Under the hood: the bundled client is FreeRDP 20261130.4 (rdp-release-kit 20261130.5).

## 20261130.5

- Under the hood: the bundled client is FreeRDP 20261130.3 (rdp-release-kit 20261130.4).

## 20261130.4

- Under the hood: the bundled client is FreeRDP 20261130.2 (rdp-release-kit 20261130.3).

## 20261130.3

- Under the hood: the bundled client is FreeRDP 20261130.1 (rdp-release-kit 20261130.2).

## 20261130.2

- USB devices (preview) on Windows can now be shared: the bundled Windows client is built with USB.
  A device still needs the WinUSB driver once, with Zadig (see "USB devices" in the kit's README), and must be
  plugged in before you connect.
- Under the hood: the bundled client is FreeRDP 20261129.5 (rdp-release-kit 20261130.1).

## 20261130.1

- Fixed: with one monitor picked, logging in to our servers failed (the connection closed right after the
  password). One picked monitor now connects as a normal window or full screen.
- USB devices (preview) on Windows: the list shows this computer's USB devices (never keyboards, mice, hubs or
  the disk Windows runs from). A device needs the WinUSB driver once, with Zadig (see "USB devices" in the
  README); plug it in before you connect. Sharing it needs a client built with USB, which comes with the next
  kit release; until then the list says this client can't share devices.
- Under the hood: the bundled client is FreeRDP 20261129.5 (rdp-release-kit 20261129.10).

## 20261129.6

- When the window can't tell whether the client has USB or the camera channel (it gave no
  answer to `/buildconfig`), the command preview no longer shows `/usb` or `/dvc:rdpecam`, as
  Connect never sends them then.

## 20261129.5

- Under the hood: the bundled client is FreeRDP 20261129.4 (rdp-release-kit 20261129.7).

## 20261129.4

- **New, a preview: USB devices** (Devices tab; Linux and macOS). Tick a plugged-in device to
  lend it to the remote computer while you're connected (the client gets `/usb:id:<vid>:<pid>`);
  nothing is ticked by default, the ticks are saved per connection, and keyboards, mice, hubs
  and the startup disk are never listed. With a client built without USB (an older one, or a
  FreeRDP of your own built without it) the list is greyed out; on Windows the section isn't
  shown, since its client has no USB yet. Not yet tried on real devices; on a Mac only devices
  macOS doesn't use itself can be shared from here.
- The bundled Linux and macOS clients now have UDP, so the box can be ticked there (Windows: not yet).
- Under the hood: the bundled client is FreeRDP 20261129.3 (rdp-release-kit 20261129.6).

## 20261129.3

- **New: "Use UDP when the server offers it"** (Advanced tab, off by default, saved per
  connection). Ticked, the client may switch to RDP's UDP transport, which can be smoother on
  Wi-Fi or over long distances. Only Windows' own Remote Desktop offers it, and only on a
  direct connection; through SSH, and with our own servers, the connection stays on TCP.
  Unticked, the connection always stays on TCP (`/multitransport:tcp-only`), also with a
  FreeRDP client of your own that has UDP. With a client built without UDP (the Windows
  client today), the box is shown disabled.
- Under the hood: the bundled client is FreeRDP 20261129.2 (rdp-release-kit 20261129.4).

## 20261129.2

- **freerdp-tk stops here.** The old name stays at 20261129.1 and gets no newer versions: use
  `uvx rdp-kit-client` (or `uv tool install rdp-kit-client`) instead. Your connections,
  settings and passwords come along, from any freerdp-tk version.
- **A refused login says what to check.** When the server refuses the login (a wrong user
  name or password, an account that may not use Remote Desktop, or, on a Mac, an account
  other than the one whose screen is shared), the window says what to check and puts the
  cursor in that connection's user name; no password box opens. When the server says only
  the password was wrong, it still asks for another one.
- Under the hood: the bundled client is FreeRDP 20261129.1 (rdp-release-kit 20261129.2).

## 20261129.1

- **freerdp-tk is now RDP Kit Client.** Install and run it as `rdp-kit-client`
  (`uvx rdp-kit-client`). The old name still works: `freerdp-tk` now installs
  rdp-kit-client of the same version, keeps the `freerdp-tk` command, and says the new name
  once. On the first start, the saved connections and settings are copied from freerdp-tk's
  folder, and a saved password is copied from freerdp-tk's keyring entry the first time it is
  used; the old ones stay where they were (the README says where). `FREERDP_TK_LANG` and
  `FREERDP_TK_TREES` still work, beside the new `RDP_KIT_CLIENT_LANG` and `RDP_KIT_CLIENT_TREES`.

## 20261128.5

- Under the hood: the bundled client is FreeRDP 20261128.7 (rdp-release-kit 20261128.6).

## 20261128.4

- **H.265, then AV1.** *Display → Graphics codec* has a new *HEVC:i420,AV1*: the client
  offers only H.265 and AV1, H.265 first, so a server that sends H.265 (the kit's Mac host)
  uses it, and any other uses AV1. A client older than FreeRDP 20261128.6 offers both but
  lets the server choose between them.
- **(default) prefers H.265 too.** With *(default)*, a client from FreeRDP 20261128.6 on
  offers H.265 first, then AV1, then AV2, so the kit's Mac host, which now sends H.265,
  shows in H.265 without a click; other servers keep AV1.
- Under the hood: the bundled client is FreeRDP 20261128.6 (rdp-release-kit 20261128.4),
  the first here that takes a */gfx:* list as an order of preference. (FreeRDP 20261128.4 was
  bundled on main but never tagged: this release replaces it.)

## 20261128.3

- Under the hood: the bundled client is FreeRDP 20261128.3 (rdp-release-kit 20261128.2).

## 20261128.2

- **Camera.** *Devices* has a new *Camera*, off by default. Ticked, the remote desktop can
  use this computer's cameras: the client offers each of them and the remote app picks one.
  A client older than FreeRDP 20261128.2 cannot share a camera: freerdp-tk then connects
  without it, and *Running* says so.
- Under the hood: the bundled client is FreeRDP 20261128.2 (rdp-release-kit 20261128.1),
  the first with the camera channel. On macOS it now comes as an app, FreeRDP.app, inside
  the wheel. (20261128.1 was tagged but never published: its macOS wheel lacked that app
  and could not start its client. A trial build now starts every wheel's client before a
  tag.)

## 20261127.1

- **H.265 (HEVC) when you ask for it.** The bundled client on Windows, Linux and macOS can
  now show the remote desktop in H.265. AV1 stays the default; to use H.265 with a server
  that offers it, put `/gfx-codec-order:HEVC,AVC420` in *Advanced → Extra arguments*. On
  Windows the client uses Microsoft's H.265 decoder where it is installed, else its own.
- Under the hood: the bundled client is FreeRDP 20261127.3 (rdp-release-kit 20261127.3). Its
  Linux and Windows builds carry FFmpeg's video decoders (LGPL), about 1 MB more per wheel.
  (20261126.3 was dated here but never released; its client, FreeRDP 20261126.1, is part of
  this one.)

## 20261126.2

- Under the hood: the bundled client is FreeRDP 20261125.6 (rdp-release-kit 20261126.2).

## 20261126.1

- Under the hood: the bundled client is FreeRDP 20261125.5 (rdp-release-kit 20261126.1).

## 20261125.2

- Under the hood: the bundled client is FreeRDP 20261125.3 (rdp-release-kit 20261125.7).

## 20261125.1

- **Live stats show what the server measured too.** With *Show live stats* the overlay gets
  the server's rows (*Server frames*, *Server times*, *Server acks*) from a server that sends
  them, such as the kit's shadow server. A client older than FreeRDP 20261121.5 still shows
  the overlay, without those rows, and *Running* says so.
- **Connect no longer freezes the window.** Before a session starts, freerdp-tk asks the
  client what it is and what it knows, which takes seconds on a busy computer; it now asks on
  the side, and the window keeps working. The *GPU* list asks the client in the background
  too, from when *Display* is shown.
- **Windows: the window follows its monitor's scale.** Moved to a monitor at another scale,
  or left there when the scale changes in *Settings*, freerdp-tk sizes its text and window
  for it; before, it kept the size of the monitor it opened on. Tested only with Windows'
  answers simulated, not yet on a real Windows display.
- **The kit's shadow server listens on 3388 now**, on Windows, Linux and macOS, so that
  3389 stays free for the system's own RDP servers. To connect to it, set *Port* to 3388 (an
  empty *Port* still means 3389, for Windows' Remote Desktop, xrdp and GNOME Remote Desktop).
  The server guide in the project (`docs/server.md`) follows the kit: on Linux the session
  manager (as root) first, the user unit second.
- Under the hood: the bundled client is FreeRDP 20261123.11 (rdp-release-kit 20261124.5).
- Under the hood: the repository tells secret scanners (gitleaks) that a checksum in
  `client.lock` is not a token.

## 20261124.2

- Under the hood: the bundled client is FreeRDP 20261123.9 (rdp-release-kit 20261124.2).

## 20261124.1

- Under the hood: the bundled client is FreeRDP 20261123.8 (rdp-release-kit 20261124.1).

## 20261123.4

- Under the hood: the bundled client is FreeRDP 20261123.7 (rdp-release-kit 20261123.6).

## 20261123.3

- Under the hood: the monitor list also reads the pixel density that newer clients add after
  the scale (a Retina Mac shows "100 %, 2x"), and lists a monitor whatever a client adds
  after its position; before, a field it did not know hid the monitor.

## 20261123.2

- **HiDPI, monitor by monitor.** *Display* has a new *HiDPI*: *Follow the OS (per monitor)*
  (the default, and the client's own since FreeRDP 20261123.4: each monitor gets the session
  in points at its own scale, which the system scales up), *Pixels* (every pixel, as clients
  did before) or *Scale* N % (50 to 400, drawn to fit the window). *List…* under *Monitors*
  now gives any monitor a setting of its own, and shows each one's scale (FreeRDP 20261123.5
  and newer list it; with an older client, only on Windows). *Running* shows the mode each
  monitor of a session runs in, with FreeRDP 20261123.6 and newer. A client older than
  FreeRDP 20261123.4 connects as before, without them; the log says so.
- **Sharp on Windows at 150 %.** freerdp-tk tells Windows that it draws for each monitor's
  own DPI, so its window is no longer drawn at 100 % and stretched blurry on a scaled
  display.
- Under the hood: the bundled client is FreeRDP 20261123.6 (rdp-release-kit 20261123.5).

## 20261123.1

- **macOS on Intel is no longer built; 20261122.3 is the last release with it.** On an
  Intel Mac, freerdp-tk comes without a client from now on: install one with `brew install
  freerdp` (auto finds it on your `PATH`), or stay on `uvx freerdp-tk==20261122.3`.
- Under the hood: everything freerdp-tk reads from the client and its helpers, and the
  password it hands the client, is UTF-8 now, not the system's code page (cp936 on a
  Chinese Windows), and the tests fail on any text that is not.
- **Linux decodes AV1 on the GPU too**, through VA-API, where the graphics driver has an AV1
  decoder, and with dav1d otherwise (not yet proven on a real GPU). As on Windows, *GPU* on
  *Display* lists those cards, by driver and render node (`/dev/dri/renderD128`); on a Mac
  the list now names VideoToolbox.
- **Running shows the decoder while the session runs.** The client held back its line
  on the decoder until it closed (its log was buffered), so the list never showed it;
  FreeRDP 20261123.3 and newer send it at once.
- Under the hood: the bundled client is FreeRDP 20261123.3 (rdp-release-kit 20261123.3).

## 20261122.3

- **Hardware or software video decoding.** *Display* has a new *Video decoding*: *Hardware
  first* (the default: the GPU decodes AV1, the software decoder dav1d stands in when it
  cannot) or *Software first*. Under it, *GPU* picks which graphics card decodes, from the
  ones the client finds (on Windows, every card with a D3D11VA AV1 decoder); *Automatic* takes
  the first that can. The *Running* list shows what actually decodes each session, hardware
  or software, and the card's name under the list (on Windows and macOS: the Linux client
  decodes in software and says nothing). It needs the bundled client, FreeRDP 20261122.2 or
  newer, for anything but the default; an older one still connects with the default.
- Under the hood: the bundled client is FreeRDP 20261122.4 (rdp-release-kit 20261122.6).

## 20261122.2

- Under the hood: the bundled client is FreeRDP 20261122.2 (rdp-release-kit 20261122.5).

## 20261122.1

- Under the hood: the bundled client is FreeRDP 20261122.1 (rdp-release-kit 20261122.4).

## 20261121.6

- Under the hood: the bundled client is FreeRDP 20261121.5 (rdp-release-kit 20261121.6).

## 20261121.5

- Under the hood: the bundled client is FreeRDP 20261121.3 (rdp-release-kit 20261121.5).

## 20261121.4

- Under the hood: the bundled client is FreeRDP 20261121.1 (rdp-release-kit 20261121.4).

## 20261121.3

- Under the hood: the bundled client is FreeRDP 20261120.4 (rdp-release-kit 20261121.3).

## 20261121.2

- Under the hood: the bundled client is FreeRDP 20261120.3 (rdp-release-kit 20261121.2).

## 20261121.1

- Under the hood: the bundled client is FreeRDP 20261120.2 (rdp-release-kit 20261121.1).

## 20261120.2

- Under the hood: the bundled client is FreeRDP 20261120.1 (rdp-release-kit 20261120.4).

## 20261120.1

- Under the hood: the bundled client is FreeRDP 20261119.1 (rdp-release-kit 20261120.1).

## 20261118.4

- Under the hood: the bundled client is FreeRDP 20261118.3 (rdp-release-kit 20261118.4).

## 20261118.3

- Under the hood: the bundled client is FreeRDP 20261118.2 (rdp-release-kit 20261118.3).

## 20261118.2

- Under the hood: the bundled client is FreeRDP 20261117.7 (rdp-release-kit 20261118.2).

## 20261118.1

- Under the hood: the bundled client is FreeRDP 20261117.6 (rdp-release-kit 20261118.1).

## 20261117.3

- Under the hood: the bundled client is FreeRDP 20261117.4 (rdp-release-kit 20261117.4).

## 20261117.2

- **About tells exactly what you run.** Each version comes with its commit, a link to that
  very change: freerdp-tk's, the bundled FreeRDP's and its upstream base, and the kit release
  the client came from. The client in use shows as bundled or installed; an installed one says
  its own version. *Details* lists what the bundled client was built from, and *Copy* puts all
  of it on the clipboard for a bug report, with your home folder as `~`.

## 20261115.6

- Under the hood: the bundled client is FreeRDP 20261115.4 (rdp-release-kit 20261115.10).

## 20261115.5

- Under the hood: the bundled client is FreeRDP 20261115.3 (rdp-release-kit 20261115.9).

## 20261115.4

- Nothing changes in the window. freerdp-tk now updates itself only when its bundled FreeRDP
  changes; 20261115.3 was such an update with nothing new in it.
- Under the hood: the bundled client stays FreeRDP 20261115.1 (rdp-release-kit 20261115.8).

## 20261115.3

- Under the hood: the bundled client is FreeRDP 20261115.1 (rdp-release-kit 20261115.8).

## 20261115.2

- **Live stats with a tick.** *Display* has a new *Show live stats*: the session starts with
  the overlay of codec, frames per second, bandwidth and round trip already on, saved with each
  connection. The tab names the keys that show or hide it in a session, as your client's
  settings have them: Right Alt + Right Shift + I as freerdp-tk sets them up (Right Option +
  Right Shift + I on a Mac). It needs a client that knows the overlay, as the bundled one does;
  with an older one, Connect says so instead of failing.
- **The graphics codec you pick is the one you get.** Picking *AV1* used to get you AV2 from a
  server that prefers it, because the bundled client still offered both; the same happened with
  *AVC420*, *AVC444*, *RFX* or *progressive*. Now the client offers only the codec you pick;
  with *(default)* the server still chooses. *Show live stats* shows which one runs.
- Under the hood: the bundled client is FreeRDP 20261115.1 (rdp-release-kit 20261115.7).

## 20261115.1

- **See what your session is doing.** Press Right Alt + Right Shift + I in a session (Right
  Option + Right Shift + I on a Mac), or type `+sdl-info` under *Extra arguments* to have it from
  the start, and the remote desktop shows, over the picture, which client you run on the left
  and the live numbers on the right: codec, frames per second, decode time, size, bandwidth,
  round trip, sound. The same keys hide it. Off by default; showing it never changes the
  session size.
- **The touchpad scrolls smoothly.** Small, slow touchpad scrolls used to be lost; now they add up.
- **AV1 and AV2 are offered again,** and an AV1 session on a very wide screen (over about
  2300 pixels) shows its picture instead of staying black.
- Under the hood: the bundled FreeRDP client is release 20261114.3 (was 20261111.4).

## 20261112.2

- **A connection saved with the bundled client keeps up with upgrades.** `uvx` unpacks each
  release into a folder of its own, and the old folders stay: a connection that saved the
  bundled client as its path kept running that release's client after an upgrade (an old
  client cannot read the AV2 of newer servers, and the session closed at once). Now the
  bundled client, picked from the Client list, is saved as auto, and a saved path to another
  freerdp-tk's client is read as auto, with a line in the log. A client you chose elsewhere
  stays as you chose it.

## 20261112.1

- **A newer bundled client: FreeRDP release-20261111.4** (rdp-release-kit 20261112.1), was
  20261106.3. It sends AV2 the way FreeRDP merged it, so AV2 works with servers built from
  FreeRDP's master and with the kit's xrdp; the old client's AV2 did not match them.
- In the client too: a graphics surface that reaches past the window's edge is cut off
  instead of shrunk; a key or mouse event the connection cannot send no longer counts as a
  failure; files on the clipboard are offered only where they can be opened.

## 20261108.1

- **Several monitors as separate screens or one big screen.** With *Use all monitors* (or a
  monitor list) a new choice says what the remote desktop gets: each monitor as its own screen
  (`/multimon`, as before), or one wide screen over all of them (`/span`).
- **Auto takes the client that came with freerdp-tk first**, the one this release was tested
  with, not an older one from the distribution (no AV1). A client you installed stays in the
  Client list, and auto still falls back to it when the bundled one is missing, is not
  FreeRDP 3 or does not start.
- **The window is called freerdp-tk and shows its version**, not "FreeRDP", which is the
  session window's name. New: *About*, with these notes.

## 20261107.3

- **A busy computer no longer gets its client refused.** A client that does not tell its
  version in time is tried, with a line in the log; only a known FreeRDP 2 is refused.
- **A desktop without a monitor says so** instead of the client ending with code 255 and no
  word (a GNOME session whose remote session is gone has no monitor).
- **AV2** in the graphics codec list, beside AV1 (needs a client built with it, such as the
  bundled one).
- A release now waits for the tests of its commit and publishes only when they passed.

## 20261107.2

- The window in **Chinese, Japanese and French**, chosen from the system or by hand.

## 20261107.1

- **Unsaved changes show**, and freerdp-tk asks before they are lost.
- Releases are now dated tags, `yyyymmdd.index`.

## 0.5.0 · 2026-11-06

- **A before command can be waited for properly.** "Then wait until" now works for a command
  that starts a proxy or tunnel and returns, not only for one kept running beside the session,
  so the client no longer starts before the tunnel is up. You can wait for a port to answer,
  for a line in the command's output (a regular expression), or for a fixed pause.
- **A limit for the whole before step.** "Give up after" stops the wait, and a command that
  was to run to its end, when it takes too long. Left empty, saved connections behave as
  before: 30 seconds for a wait, no limit on the command.
- **A typing mistake leaves no tunnel behind.** The fields are checked before the command
  starts.

## 0.4.1 · 2026-11-06

- **A capital D typed with Right Shift no longer ends your session.** The client's own
  hotkeys start with Right Shift alone (Right Shift + D disconnects). On first run freerdp-tk
  now writes the client's settings file asking for Right Alt + Right Shift instead. A settings
  file you already have is left as it is.
- Under the hood: the file is the client's own (under `~/.config`, on macOS too), so it does
  not follow freerdp-tk's folder. The bundled client is still release 20261106.3.

## 0.4.0 · 2026-11-06

- **`uvx freerdp-tk` needs nothing else.** The wheels for Linux, macOS and Windows carry the
  FreeRDP client, so there is no client to install first. A client you installed yourself
  still wins. Where no wheel fits (musl, an older glibc) the plain package finds a client on
  PATH, as before.
- **A client that cannot start says why** (for example, no libpulse) instead of being called
  "not a FreeRDP 3 client".
- **Auto passes over a FreeRDP 2 client** instead of letting it hide the bundled one.
- **The README says how to move the client's hotkeys off Right Shift.**
- Under the hood: the bundled client is rdp-release-kit's portable build, release 20261106.3,
  pinned by SHA-256. It is package
  data, not a wheel script, so `uv tool install` does not refuse to overwrite an
  `sdl-freerdp` already in `~/.local/bin`.

## 0.3.2 · 2026-10-30

- **The same client is no longer listed twice.** On systems where `/bin` is a link to
  `/usr/bin`, the client list showed one program under two paths; each program now appears
  once.

## 0.3.1 · 2026-10-30

- **Auto follows your PATH order.** With the distribution's own client installed, the
  client from a release folder that comes first on PATH was passed over; now the folder
  order decides, and the names only order clients inside one folder.
- **`uvx freerdp-tk` works on a Linux desktop whose Python has no Tk.** It starts again with
  uv's own Python, once, instead of ending with "No module named 'tkinter'"; elsewhere it
  says what to install.
- **"List..." and the password dots show up right** on a Tk without Xft (uv's Pythons): the
  window uses `...`, `*` and `->` there instead of glyphs that came out as other characters.

## 0.3.0 · 2026-10-26

- **Passwords are remembered in the system keyring** (Windows Credential Manager, macOS
  Keychain, Secret Service, KWallet). A "Remember it in the system keyring" box is ticked by
  default. Connect uses the password in memory, then the keyring, and only then asks. *Forget*
  removes it; deleting a connection or changing its account removes it too, unless another
  connection uses the same account. Selecting a connection never opens the keyring, so
  browsing the list brings up no unlock prompt. Without a usable keyring the box is greyed
  out and the log says why.
- **A wrong password is asked for again.** When the server rejects it, freerdp-tk drops the
  password, asks for another one, saves it if the box is ticked, and connects again.
  Cancelling keeps the saved one. A locked-out, expired or disabled account is not asked
  again, because another password would not help.
- **The window no longer freezes on a slow keyring.** An unlock prompt or a Secret Service
  that cannot start no longer blocks the window; Connect reads the password in the
  background.
- **Choose the monitors to use.** A *Monitors* field on the Display tab, with *List...* to
  tick the monitors the client reports; without full screen, `/multimon` is added too.
  The IDs are SDL display IDs and can change when monitors are plugged in or out.
- **Only the FreeRDP 3 SDL client is used.** Auto finds only it (same on Linux, Windows and
  macOS), and a client that is not FreeRDP 3 is refused instead of being given the password
  on its command line. Connections saved with "(auto: prefer SDL)" stay on auto.
- Under the hood: `keyring>=25` is a dependency; tests also run against the real keyring
  (Linux, Windows) and the macOS Keychain in CI.

## 0.2.0 · 2026-10-25

- **Run a command before and after a session.** The before command either runs to the end
  first (the client does not start if it fails) or keeps running beside the session, can hold
  the client back until a port answers, and is stopped with everything it started when the
  session ends, even if freerdp-tk crashes. (On macOS a double-forked daemon that left the
  group can escape; Linux and Windows stop all of it.)
- **A client proxy field and the placeholders `%h %p %u %L %%`** let the commands and the
  client meet on a port (`%L` is a free local port).
- **"Fill in: SSH tunnel"** sets this up for the common case: `ssh -D` to a jump host and
  the client through it as a SOCKS5 proxy, so the RDP server needs no open port and keeps
  its real name for the certificate check.
- **Extra arguments with quotes work on Windows.** `/t:"a b"` used to reach the client as
  `/t:"a` and `b"`; paths like `C:\share` stay whole.
- **A failing before command reports its real exit code** on Windows, not -1.
- Under the hood: tests run in a virtual X server and on Windows x64 and macOS arm64; release
  tags have no `v` prefix from here on.

## v0.1.1 · 2026-10-01

- A screenshot in the README, also shown on PyPI. (No change to the program.)

## v0.1.0 · 2026-10-01

- **The first release.** A small window for starting FreeRDP sessions on Linux, Windows and
  macOS: saved connections, a client picker that prefers SDL, a form for the common options
  with a live command preview, and a log for each session.
- **The password stays off the command line.** Arguments go to FreeRDP 3 clients through
  `/args-from:stdin`, so the password never shows in the process list.
- Under the hood: packaged with hatchling, version from the git tag, published to PyPI by
  GitHub Actions with trusted publishing.
