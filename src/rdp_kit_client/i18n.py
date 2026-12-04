"""The languages of the window: English, Chinese, Japanese and French.

tr() takes the English text, the key, and gives it back in the window's
language; named {fields} are filled in from its keyword arguments. A text
without a translation stays English. Only what the window shows is
translated: the log stays English, so it can be searched and pasted into a
bug report, and the client writes English there anyway.

The language is picked once, before the window is built:
$RDP_KIT_CLIENT_LANG (or the old $FREERDP_TK_LANG), else the choice under the language button (settings.json
in the config folder), else the system's language. A Tk that draws with X
core fonts has no fonts for Chinese or Japanese, so there the system's
language only counts when it is English or French; choosing one by hand
still works.
"""

import os
import subprocess
import sys
from pathlib import Path

from rdp_kit_client import names

LANGUAGES = {  # code -> its name in the menu, readable in any font
    "en": "English",
    "zh": "中文 (Chinese)",
    "ja": "日本語 (Japanese)",
    "fr": "Français (French)",
}
NEEDS_CJK = {"zh", "ja"}
AUTO = "auto"  # the setting that follows the system

language = "en"


def tr(text: str, /, **fields) -> str:
    """text in the window's language, with its {fields} filled in."""
    shown = TEXTS.get(language, {}).get(text, text)
    return shown.format(**fields) if fields else shown


def tr_in(code: str, text: str, /, **fields) -> str:
    """tr() in another language, as for the note that says the choice comes later."""
    shown = TEXTS.get(code, {}).get(text, text)
    return shown.format(**fields) if fields else shown


def code_of(name: str) -> str:
    """A language code from a locale name: zh_CN.UTF-8, zh-Hans-CN, fr_FR, ja: zh, fr, ja."""
    code = name.strip().split(":")[0].split(".")[0].replace("-", "_").split("_")[0].lower()
    return code if code in LANGUAGES else ""


def system_language() -> str:
    """The language the system speaks, as a code from LANGUAGES; "" when not one of them.

    The environment first, in gettext's order, then what Windows or macOS
    say for a window started without one (from the Start menu or Finder).
    """
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return code_of(value)
    if sys.platform == "win32":
        try:
            import ctypes
            import locale
            ui = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return code_of(locale.windows_locale.get(ui, ""))
        except (AttributeError, OSError):
            return ""
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
        first = out.strip("() \n").split(",")[0]  # ("zh-Hans-CN", "en-CN")
        return code_of(first.strip().strip('"'))
    return ""


def choose(setting: str, core_fonts: bool) -> tuple[str, str]:
    """The language to show, and a line for the log when the system's one was passed over."""
    forced = code_of(names.env("LANG"))
    if forced:
        return forced, ""
    if setting in LANGUAGES:
        return setting, ""
    system = system_language() or "en"
    if system in NEEDS_CJK and core_fonts:
        return "en", (f"language: English, not the system's {LANGUAGES[system]}: this Tk draws "
                      "with X core fonts, which usually lack its characters (choose it under "
                      "the language button to try)")
    return system, ""


def use(code: str) -> None:
    global language
    language = code if code in LANGUAGES else "en"


# what the old name's command says, once per user (names.take_notice) and in freerdp-tk --version
NOTICE = "freerdp-tk is now rdp-kit-client. This command still works; next time, run rdp-kit-client."

# the PO's words for a login the server refused (B1, b1-refused-login-strings.v1.md)
REFUSED_LOGIN = ("The server refused the login. Check the user name and password, and that "
                 "this account may use Remote Desktop on that computer. On a Mac, use the "
                 "short name of the account whose screen is shared.")

# On Linux, a Tk without Xft (uv's python-build-standalone) draws with X core fonts, which have no
# Chinese or Japanese: picked there, the window can't show them. The line says how to start the
# client with the system's Python, whose Tk has Xft (the PO, drafts/client-cjk-tk-hint.v1.md):
# shown in English in the window, printed in the chosen language and in English in the terminal.
CJK_TK_HINT = ("This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client "
               "with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client "
               "(it needs the package python3-tk: sudo apt install python3-tk; on Fedora, "
               "python3-tkinter).")
CJK_TK_HINT_FOR = ("This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the "
                   "client with your system's Python instead: uvx --python /usr/bin/python3 "
                   "rdp-kit-client (it needs the package {package}: {command}).")
# /etc/os-release ID or ID_LIKE -> the system Python's Tk package, and how to install it
TK_PACKAGES = {
    "debian": ("python3-tk", "sudo apt install python3-tk"),
    "ubuntu": ("python3-tk", "sudo apt install python3-tk"),
    "fedora": ("python3-tkinter", "sudo dnf install python3-tkinter"),
    "rhel": ("python3-tkinter", "sudo dnf install python3-tkinter"),
    "arch": ("tk", "sudo pacman -S tk"),
}


def tk_package(os_release: str = "/etc/os-release") -> tuple[str, str] | None:
    """The Tk package of this distribution's Python and its install command, from os-release's ID,
    then ID_LIKE; None when the file or the distribution is not known."""
    try:
        text = Path(os_release).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fields = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        fields[key.strip()] = value.strip().strip('"').strip("'")
    for name in (fields.get("ID", ""), *fields.get("ID_LIKE", "").split()):
        if name in TK_PACKAGES:
            return TK_PACKAGES[name]
    return None


def cjk_tk_hint(code: str, package: tuple[str, str] | None) -> str:
    """The hint in language code, naming the package when the distribution is known."""
    if package is None:
        return tr_in(code, CJK_TK_HINT)
    return tr_in(code, CJK_TK_HINT_FOR, package=package[0], command=package[1])


TEXTS = {
    "zh": {
        "freerdp-tk is now rdp-kit-client. This command still works; next time, run rdp-kit-client.":
            "freerdp-tk 现在叫 rdp-kit-client。这个命令仍然可用；下次请运行 rdp-kit-client。",
        # dialogs
        "Full screen on these monitors:": "在这些显示器上全屏：",
        "monitor": "显示器",
        "no server rows":
            "无服务器行",
        "{session}: live stats without the server's rows; they need FreeRDP 20261121.5 or newer":
            "{session}：实时统计没有服务器的数据行；需要 FreeRDP 20261121.5 或更新版本",
        "Asking the client for its video decoders{dots}":
            "正在询问客户端有哪些视频解码器{dots}",
        "{session}: HiDPI {monitors}":
            "{session}：HiDPI {monitors}",
        "Follow the OS (per monitor)":
            "跟随系统（按显示器）",
        "Points":
            "点",
        "Pixels":
            "像素",
        "Scale":
            "缩放",
        "Same as default":
            "与默认相同",
        "HiDPI":
            "高分屏 (HiDPI)",
        "Monitors with their own: {list}":
            "有自己设置的显示器：{list}",
        "Each monitor goes by its own density; List{dots} above gives one a setting of its own":
            "每台显示器按自己的像素密度；上面的“列出{dots}”可给某台单独设置",
        "OS scale":
            "系统缩放",
        "HiDPI of its own":
            "单独的 HiDPI",
        "unknown":
            "未知",
        "Monitor {id}: the scale is a whole number from 50 to 400.":
            "显示器 {id}：缩放须为 50 到 400 的整数。",
        "{name}: the HiDPI scale is a whole number from 50 to 400.":
            "{name}：HiDPI 缩放须为 50 到 400 的整数。",
        "{id}: {name}, {size} at {at}": "{id}：{name}，{size}，位置 {at}",
        "{text} (primary)": "{text}（主显示器）",
        "Cancel": "取消",
        "OK": "确定",
        "Save it in the system keyring": "保存到系统密钥环",
        "Changed: {fields}": "已更改：{fields}",
        "Discard": "不保存",
        "Save": "保存",
        # the window
        "Saved connections": "已保存的连接",
        "Empty connection": "空白连接",
        "Copy of this connection": "复制此连接",
        "New": "新建",
        "Delete": "删除",
        "Connection": "连接",
        "Display": "显示",
        "Devices": "设备",
        "Before / after": "连接前后",
        "Advanced": "高级",
        "Reset": "还原",
        "Command": "命令",
        "Connect": "连接",
        "Disconnect": "断开",
        "Copy command": "复制命令",
        "Clear log": "清空日志",
        "Running": "运行中",
        "Log": "日志",
        "Same as the system": "跟随系统",
        "RDP Kit Client shows this language the next time it starts.":
            "RDP Kit Client 下次启动时会显示这种语言。",
        # Connection
        "Name": "名称",
        "Client": "客户端",
        "Host": "主机",
        "Port": "端口",
        "User": "用户",
        "Domain": "域",
        "Forget": "忘记",
        "Password": "密码",
        "Remember it in the system keyring": "在系统密钥环中记住密码",
        "No system keyring: passwords stay in memory (the log says why)":
            "没有系统密钥环：密码只保存在内存中（原因见日志）",
        "Gateway": "网关",
        "Certificate": "证书",
        # Display
        "Full screen": "全屏",
        "Window size": "窗口大小",
        "Resize the remote desktop with the window": "远程桌面随窗口调整大小",
        "Use all monitors": "使用所有显示器",
        "Several monitors as": "多个显示器显示为",
        "separate screens": "各自独立的屏幕",
        "one big screen": "一整块大屏幕",
        "List{dots}": "列出{dots}",
        "Monitors": "显示器",
        "Full screen on just these (IDs from List{dots}); empty: as above":
            "只在这些显示器上全屏（编号来自“列出{dots}”）；留空：按上面的设置",
        "Graphics codec": "图形编解码器",
        "Show live stats": "显示实时统计",
        "Video decoding":
            "视频解码",
        "Hardware first":
            "硬件优先",
        "Software first":
            "软件优先",
        "GPU":
            "显卡",
        "Automatic":
            "自动",
        "The client cannot list its video decoders (it needs FreeRDP 20261122.2 or newer).":
            "客户端无法列出它的视频解码器（需要 FreeRDP 20261122.2 或更新版本）。",
        "The client lists no GPU to pick here; Hardware first still takes any it can use.":
            "客户端在这里列不出可选的显卡；“硬件优先”仍会使用它能用的任何显卡。",
        "{name}: {client} cannot choose its video decoder. Set Display {arrow} Video decoding to Hardware first and its GPU to Automatic, or pick the bundled client.":
            "{name}：{client} 无法选择视频解码器。请把“显示 {arrow} 视频解码”设为“硬件优先”、显卡设为“自动”，或选用自带的客户端。",
        "{name}: {client} cannot choose its video decoder. Set Display {arrow} Video decoding to Hardware first and its GPU to Automatic, or pick a newer client.":
            "{name}：{client} 无法选择视频解码器。请把“显示 {arrow} 视频解码”设为“硬件优先”、显卡设为“自动”，或选用更新的客户端。",
        "hardware":
            "硬件",
        "software":
            "软件",
        "{session}: hardware decoding on {gpu}":
            "{session}：在 {gpu} 上硬件解码",
        "{session}: software decoding ({decoder})":
            "{session}：软件解码（{decoder}）",
        "Remote desktops, low cost and high performance.": "远程桌面，低成本，高性能。",
        "Based on": "基于",
        "+ {count} of our commits": "+ 我们的 {count} 个提交",
        "(X core fonts, no Xft)": "（X 核心字体，无 Xft）",
        "(asking the client{dots})": "（正在询问客户端{dots}）",
        "(asking{dots})": "（正在询问{dots}）",
        "(with Xft)": "（带 Xft）",
        "Built": "构建",
        "Built from": "构建来源",
        "Built from: not known for this client": "构建来源：此客户端未知",
        "Client in use": "使用中的客户端",
        "Commit": "提交",
        "Copy": "复制",
        "Details": "详情",
        "From": "来自",
        "Kind": "类型",
        "License": "许可证",
        "Program": "程序",
        "Project": "项目",
        "Runs on": "运行环境",
        "Says": "自述",
        "bundled with RDP Kit Client": "随 RDP Kit Client 附带",
        "development build": "开发版本",
        "installed on this computer": "安装在本机",
        "not known": "未知",
        "nothing (it gave no version)": "无（它没有给出版本）",
        "released {date}": "发布于 {date}",
        "{date} for {platform}": "{date}，用于 {platform}",
        "Shift": "Shift",
        "Left Shift": "左 Shift",
        "Right Shift": "右 Shift",
        "Ctrl": "Ctrl",
        "Left Ctrl": "左 Ctrl",
        "Right Ctrl": "右 Ctrl",
        "Control": "Control",
        "Left Control": "左 Control",
        "Right Control": "右 Control",
        "Alt": "Alt",
        "Left Alt": "左 Alt",
        "Right Alt": "右 Alt",
        "Option": "Option",
        "Left Option": "左 Option",
        "Right Option": "右 Option",
        "Windows": "Windows",
        "Left Windows": "左 Windows",
        "Right Windows": "右 Windows",
        "Command": "Command",
        "Left Command": "左 Command",
        "Right Command": "右 Command",
        "{name}: {client} has no live stats. Untick Display {arrow} Show live stats, or pick the bundled client.":
            "{name}：{client} 没有实时统计。请取消勾选“显示 {arrow} 显示实时统计”，或选择自带的客户端。",
        "{name}: {client} has no live stats. Untick Display {arrow} Show live stats, or pick a newer client.":
            "{name}：{client} 没有实时统计。请取消勾选“显示 {arrow} 显示实时统计”，或选择更新的客户端。",
        "Show or hide them in a session: {keys}": "在会话中显示或隐藏：{keys}",
        # Devices
        "Clipboard": "剪贴板",
        "Play remote sound here": "在本机播放远程声音",
        "Microphone": "麦克风",
        "Cameras": "摄像头",
        "Tick a camera to let the remote computer use it while you're connected. Nothing is shared until you tick one.": "勾选一个摄像头，连接期间远程电脑就可以使用它。不勾选就不会共享任何摄像头。",
        "All cameras (also ones plugged in later)": "所有摄像头（包括之后插入的）",
        "{name} ({id})": "{name}（{id}）",
        "Unknown camera": "未知摄像头",
        "{id} (not plugged in now)": "{id}（现在没有接上）",
        "This client was built without the camera channel, so it can't share a camera.": "这个客户端构建时没有包含摄像头通道，所以不能共享摄像头。",
        "Looking for cameras…": "正在查找摄像头…",
        "The FreeRDP program this connection uses is too old to share only the cameras you tick: update it, or tick \"All cameras\".": "这个连接使用的 FreeRDP 程序太旧，不能只共享你勾选的摄像头：请更新它，或者勾选“所有摄像头”。",
        "No camera found. Plug one in; it shows up here by itself.": "没有找到摄像头。插上一个，它会自动出现在这里。",
        "{session}: no camera (its FreeRDP program is too old to share only the cameras you ticked; update it, or tick \"All cameras\")": "{session}：没有摄像头（它的 FreeRDP 程序太旧，不能只共享你勾选的摄像头；请更新它，或者勾选“所有摄像头”）",
        "no camera": "没有摄像头",
        "{session}: no camera (this client cannot share one; it needs FreeRDP {version} or newer)":
            "{session}：没有摄像头（这个客户端无法共享摄像头；需要 FreeRDP {version} 或更新版本）",
        "USB devices (preview)": "USB 设备（预览）",
        "Tick a device to lend it to the remote computer while you're connected; it disappears from this computer until you disconnect. Not yet tried on real devices.": "勾选一个设备，连接期间把它借给远程电脑使用；断开之前它会从这台电脑上消失。尚未在真实设备上试过。",
        "Refresh": "刷新",
        "{name} [{kind}] ({id})": "{name} [{kind}] ({id})",
        "Unknown device": "未知设备",
        "No USB device to share. Plug one in, then click Refresh.": "没有可共享的 USB 设备。请插入设备，然后点击“刷新”。",
        "Keyboards, mice, hubs and the startup disk are not listed.": "键盘、鼠标、集线器和启动盘不会列出。",
        "This client was built without USB, so it can't share devices.": "这个客户端构建时没有包含 USB，所以不能共享设备。",
        "This computer doesn't let the client use this device yet: see \"USB devices\" in the README (one command, once).": "这台电脑还不允许客户端使用这个设备：见 README 的“USB 设备”（一条命令，只需一次）。",
        "{device} is held by a macOS driver. To use it in the remote session, RDP Kit Client must run this connection as administrator (root): the whole client, its network code included, then runs with full rights on this Mac. Run as administrator? macOS will ask for your password.": "{device} 正被 macOS 的驱动占用。要在远程会话里使用它，RDP Kit Client 必须以管理员（root）身份运行这次连接：整个客户端，包括它的网络代码，都会以这台 Mac 的最高权限运行。要以管理员身份运行吗？macOS 会要求输入密码。",
        "Run as administrator": "以管理员身份运行",
        "On a Mac, a device macOS uses itself (a USB stick, for example) can be shared only when the connection runs as administrator. RDP Kit Client asks you first.": "在 Mac 上，macOS 自己正在用的设备（比如 U 盘）只有在连接以管理员身份运行时才能共享。RDP Kit Client 会先问你。",
        "RDP Kit Client needs your Mac password to run this connection as administrator, so it can share {device}.": "RDP Kit Client 需要你的 Mac 密码，以管理员身份运行这个连接，才能共享 {device}。",
        "You have WSL: limiting usbipd-win to this computer stops `usbipd attach --wsl` from working. If you share devices with WSL, leave it as is.": "你装了 WSL：把 usbipd-win 限制为只有这台电脑后，`usbipd attach --wsl` 就不能用了。如果你要把设备共享给 WSL，请保持不变。",
        "This device still uses its Windows driver. To share it, give it WinUSB once with Zadig: see \"USB devices\" in the README.": "这个设备还在使用它的 Windows 驱动。要共享它，请先用 Zadig 给它装一次 WinUSB：见 README 的“USB 设备”。",
        "On Windows, plug a device in before you connect.": "在 Windows 上，请在连接之前插入设备。",
        "To share this device without Zadig, run once as administrator: usbipd bind --busid {busid}": "要不用 Zadig 共享这个设备，请以管理员身份运行一次：usbipd bind --busid {busid}",
        "(through usbipd-win)": "（通过 usbipd-win）",
        "To share USB devices without changing their drivers, RDP Kit Client uses usbipd-win, a free Windows service. It isn't installed yet. Install it now? Windows will ask for administrator rights.": "为了在不更换驱动的情况下共享 USB 设备，RDP Kit Client 使用 usbipd-win（一个免费的 Windows 服务）。它还没有安装。现在安装吗？Windows 会要求管理员权限。",
        "Install": "安装",
        "Not now": "暂不",
        "Share {device} with the remote computer? It keeps its own Windows driver. While the remote computer uses it, programs on this PC can't. Windows will ask for administrator rights once.": "要把 {device} 共享给远程电脑吗？它保留自己的 Windows 驱动。远程电脑使用它时，这台电脑上的程序无法使用。Windows 会要求一次管理员权限。",
        "Share": "共享",
        "usbipd-win lets other computers on your local network reach the devices you share (network port 3240). RDP Kit Client only needs this computer. Limit it to this computer? Windows will ask for administrator rights.": "usbipd-win 允许你局域网里的其他电脑访问你共享的设备（网络端口 3240）。RDP Kit Client 只需要这台电脑。要限制为只有这台电脑吗？Windows 会要求管理员权限。",
        "Limit to this computer": "只限这台电脑",
        "Leave as is": "保持不变",
        "Couldn't {step} automatically. Run this in a terminal opened as administrator, then try again: {command}": "无法自动{step}。请在以管理员身份打开的终端里运行下面的命令，然后再试一次：{command}",
        "Couldn't {step} automatically. Run this in a terminal, then try again: {command}": "无法自动{step}。请在终端里运行下面的命令，然后再试一次：{command}",
        "install usbipd-win": "安装 usbipd-win",
        "share {device}": "共享 {device}",
        "limit usbipd-win to this computer": "把 usbipd-win 限制为这台电脑",
        "{device} is back on this PC.": "{device} 已回到这台电脑。",
        "In use by another usbipd-win client (for example WSL).": "正被另一个 usbipd-win 客户端使用（例如 WSL）。",
        "storage": "存储",
        "printer": "打印机",
        "security key": "安全密钥",
        "serial adapter": "串口适配器",
        "camera": "摄像头",
        "audio": "音频",
        "phone": "手机",
        "other": "其他",
        "Share home folder": "共享主目录",
        "Shared folders": "共享文件夹",
        "Add a folder…": "添加文件夹…",
        "Remove": "移除",
        "The folders you add here appear on the remote computer while you're connected (on our Linux server, in ~/RemoteDrives). Anything there can read and change them.": "你在这里添加的文件夹会在连接期间出现在远程电脑上（在我们的 Linux 服务器上，位于 ~/RemoteDrives）。那边的任何程序都能读取和修改它们。",
        "No folder is shared. Add one to use your files on the remote computer.": "没有共享文件夹。添加一个，就能在远程电脑上使用你的文件。",
        "This shares everything in it with the remote computer. A smaller folder is safer.": "这会把里面的所有内容都共享给远程电脑。选一个小一点的文件夹更安全。",
        "This folder isn't there any more; it won't be shared.": "这个文件夹已经不在了，不会被共享。",
        "This folder can't be shared: its name or path contains a double quote (\"). Rename it, or pick another folder.": "这个文件夹无法共享：它的名字或路径里有双引号（\"）。请改名，或选择其他文件夹。",
        # Advanced
        "Log level": "日志级别",
        "Use UDP when the server offers it": "服务器支持时使用 UDP",
        "Can be smoother on Wi-Fi or long distances. It needs a direct connection, not SSH: the same network, or your own mesh. Windows' own Remote Desktop offers it, and so does our Linux server installed with --udp. If UDP drops, the client reconnects over TCP; your desktop stays as it was.":
            "在 Wi-Fi 或远距离连接时可能更流畅。它需要直接连接，不能经过 SSH：同一个网络，或者你自己的网状网络。Windows 自带的远程桌面提供它，用 --udp 安装的我们的 Linux 服务器也提供。如果 UDP 断了，客户端会改用 TCP 重新连接，你的桌面保持原样。",
        "This client was built without UDP, so it always uses TCP.":
            "这个客户端构建时没有包含 UDP，所以始终使用 TCP。",
        "Use QUIC when the server offers it": "服务器支持时使用 QUIC",
        "Can be faster on Wi-Fi or long distances. It needs a direct connection, not SSH: the same network, or your own mesh. Only our Linux server installed with --enable-quic offers it, not Windows' own Remote Desktop. When QUIC gets no answer (also the first time, while the server starts your session), the client connects over TCP by itself.":
            "在 Wi-Fi 或远距离连接时可能更快。它需要直接连接，不能经过 SSH：同一个网络，或者你自己的网状网络。只有用 --enable-quic 安装的我们的 Linux 服务器提供它，Windows 自带的远程桌面不提供。如果 QUIC 没有回应（第一次连接、服务器还在启动你的会话时也是如此），客户端会自动改用 TCP 连接。",
        "This client was built without QUIC, so it connects over TCP.":
            "这个客户端构建时没有包含 QUIC，所以使用 TCP 连接。",
        "QUIC needs a direct connection; this one goes through SSH.":
            "QUIC 需要直接连接；这个连接经过 SSH。",
        "QUIC needs a direct connection; this one goes through a proxy.":
            "QUIC 需要直接连接；这个连接经过代理。",
        "TCP (no QUIC answer)":
            "TCP（QUIC 无回应）",
        "{session}: connected over QUIC ({detail})":
            "{session}：已通过 QUIC 连接（{detail}）",
        "{session}: over TCP: QUIC got no answer at {where} in {seconds} s. If this was the first connection since the server started, the next one can use QUIC; otherwise the server doesn't offer QUIC here (its doctor shows it).":
            "{session}：使用 TCP：QUIC 在 {where} 上 {seconds} 秒内没有回应。如果这是服务器启动后的第一次连接，下一次就能用 QUIC；否则这里的服务器不提供 QUIC（它的 doctor 会显示）。",
        "Extra arguments": "额外参数",
        "e.g.  {example}": "例如  {example}",
        # Before / after
        "Before connecting": "连接前运行",
        "Keep it running during the session (don't wait for it to end)":
            "在会话期间保持运行（不等它结束）",
        "Stop it, and all it started, when the session ends": "会话结束时停止它，以及它启动的一切",
        "Then wait until": "然后等待",
        "seconds (empty: {timeout} for the wait, no limit on the command)":
            "秒（留空：等待最多 {timeout} 秒，命令本身不限时）",
        "Give up after": "超时放弃",
        "Client proxy": "客户端代理",
        "After disconnecting": "断开后运行",
        "%h host   %p port   %u user   %L a free local port   %% a %":
            "%h 主机   %p 端口   %u 用户   %L 一个空闲的本地端口   %% 一个 %",
        "Fill in: SSH tunnel{dots}": "填入：SSH 隧道{dots}",
        "SSH jump host: user@host[:port], or a Host from ~/.ssh/config":
            "SSH 跳板机：user@host[:port]，或 ~/.ssh/config 里的 Host",
        # the command preview
        "<no client found>": "<未找到客户端>",
        "error in extra arguments: {error}": "额外参数有误：{error}",
        # messages
        "{name}: no FreeRDP SDL client found. Install FreeRDP 3 with its SDL client, or "
        "choose one under Connection {arrow} Client.":
            "{name}：未找到 FreeRDP SDL 客户端。请安装带 SDL 客户端的 FreeRDP 3，"
            "或在“连接 {arrow} 客户端”中选择一个。",
        "{name}: {client} did not start:\n{error}": "{name}：{client} 没有启动：\n{error}",
        "{name}: {client} is not a FreeRDP 3 client. RDP Kit Client passes the password on "
        "standard input (/args-from:stdin), which needs FreeRDP 3.":
            "{name}：{client} 不是 FreeRDP 3 客户端。RDP Kit Client 通过标准输入"
            "（/args-from:stdin）传递密码，这需要 FreeRDP 3。",
        "Enter a host to connect to.": "请输入要连接的主机。",
        "About": "关于",
        "Close": "关闭",
        "Release notes": "版本说明",
        "{name}: this desktop has no monitor right now (its screen is 0x0), so the client "
        "has nowhere to show the remote desktop. Connect again once a monitor or a remote "
        "session is attached.":
            "{name}：这台桌面现在没有显示器（屏幕为 0x0），客户端无处显示远程桌面。"
            "接上显示器或远程会话后再连接。",
        "Password for {user} on {name}": "{name} 上 {user} 的密码",
        "{name}: extra arguments: {error}": "{name}：额外参数：{error}",
        "{name}: values must not contain line breaks.": "{name}：值里不能有换行。",
        "The server did not accept the password for {user} on {name}.\nTry another one:":
            "服务器没有接受 {name} 上 {user} 的密码。\n请换一个试试：",
        REFUSED_LOGIN:
            "服务器拒绝了登录。请检查用户名和密码，并确认这个账户在那台电脑上可以使用远程桌面。如果是 Mac，请使用被共享屏幕的那个账户的短名称。",
        "{count} session(s) still running. Close them and quit?":
            "还有 {count} 个会话在运行。关闭它们并退出吗？",
        "Connect {count}": "连接 {count} 个",
        "1 unsaved change": "1 处更改未保存",
        "{count} unsaved changes": "{count} 处更改未保存",
        "Not saved yet": "尚未保存",
        "Save the changes to {name}?": "保存对 {name} 的更改吗？",
        "Save this new connection?": "保存这个新连接吗？",
        "Enter a name or a host first.": "请先输入名称或主机。",
        "Delete {names}?": "删除 {names} 吗？",
        "The password was not saved.\n\n{error}": "密码没有保存。\n\n{error}",
        "Enter the host and the user whose password to forget.": "请输入要忘记密码的主机和用户。",
        "FreeRDP client": "FreeRDP 客户端",
        "No FreeRDP SDL client found to list the monitors.":
            "没有找到能列出显示器的 FreeRDP SDL 客户端。",
        "The client found no monitors (the log has its output).":
            "客户端没有找到显示器（它的输出见日志）。",
        "Folder to share": "要共享的文件夹",
        # choices in the lists; what is saved stays English
        "(auto: SDL client)": "（自动：SDL 客户端）",
        "a port answers": "端口有响应",
        "the output shows": "输出中出现",
        "seconds have passed": "过了若干秒",
        # the Display tab's codec list (codec_list.py), words shared with freerdp-web
        "Planar, ClearCodec and uncompressed: always there, for what the others leave":
            "Planar、ClearCodec 和未压缩：始终可用，用于其他格式不处理的内容",
        "Default order":
            "默认顺序",
                "Change any row and the client insists on your list; Default order lets the server choose.":
            "改动任意一行，客户端就会坚持用你的列表；“默认顺序”则让服务器来选。",
        "{name}: {client} is too old to keep the codec list you chose (FreeRDP 20261201.1 and newer can), so it did not connect: a list you choose is never swapped for another codec. Update the client, or choose Default order to let the server choose.":
            "{name}：{client} 太旧，无法坚持你选的编解码器列表（FreeRDP 20261201.1 及更新版本可以），所以没有连接：你选的列表绝不会被换成别的编解码器。请更新客户端，或选“默认顺序”让服务器选择。",
        "The client offers the ticked codecs in this order; the server picks the first it can send. 4:4:4 keeps coloured text sharp; 10-bit gives smoother gradients.":
            "客户端按这个顺序提供勾选的编解码器，服务器选第一个它能发的。4:4:4 让彩色文字清晰；10 位让渐变更平滑。",
        "Automatic: the client's default order. Change any row to make the list your own.":
            "自动：客户端的默认顺序。改动任意一行，列表就按你的来。",
        "Off: the older picture mode, without these codecs (an earlier setting). Change any row to use the list.":
            "关闭：较旧的画面方式，不用这些编解码器（以前的设置）。改动任意一行即可使用列表。",
        "Saved as /gfx:{value}, which this list can't show. Change any row to replace it.":
            "保存为 /gfx:{value}，此列表无法显示。改动任意一行即可替换它。",
        "10-bit":
            "10 位",
        "8-bit":
            "8 位",
        "10-bit comes later":
            "10 位以后提供",
        "Earlier":
            "提前",
        "Later":
            "推后",
        "offered":
            "提供",
        # the hint for a Tk without Xft (CJK_TK_HINT), the PO's words
        "This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client (it needs the package python3-tk: sudo apt install python3-tk; on Fedora, python3-tkinter).":
            "这个窗口的 Tk 画不出中文和日文（它没有 Xft）。请改用系统自带的 Python 启动客户端：uvx --python /usr/bin/python3 rdp-kit-client（需要软件包 python3-tk：sudo apt install python3-tk；Fedora 上是 python3-tkinter）。",
        "This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client (it needs the package {package}: {command}).":
            "这个窗口的 Tk 画不出中文和日文（它没有 Xft）。请改用系统自带的 Python 启动客户端：uvx --python /usr/bin/python3 rdp-kit-client（需要软件包 {package}：{command}）。",
        "(default)": "（默认）",
        "off": "关闭",
        "Server's screens":
            '服务器的屏幕',
        'Each in a window of its own':
            '每个屏幕一个窗口',
        '{number}: {width}x{height} at {x},{y}':
            '{number}：{width}x{height}，位于 {x},{y}',
        '(primary)':
            '（主屏幕）',
        '{number}: not in its list last time':
            '{number}：上次不在它的列表里',
        'What {server} said last time ({date}). None ticked: all of them. A screen it no longer has is left out when you connect.':
            '{server} 上次（{date}）说的。一个都不勾：全部屏幕。它已没有的屏幕，连接时会略去。',
        'Connect once: a FreeRDP server tells its screens, and they show here. None ticked: all of them.':
            '先连接一次：FreeRDP 服务器会告知它的屏幕，屏幕就显示在这里。一个都不勾：全部屏幕。',
        'Beside each codec: what {server} said it can encode, last time ({date}). A hint: every row stays yours to choose, the server may have changed.':
            '每个编解码器旁边：{server} 上次（{date}）说它能编码什么。只是提示：每一行仍由你选，服务器可能已经变了。',
        'this server could, last time':
            '上次这台服务器可以',
        'this server: {colour} only, last time':
            '上次这台服务器：只有 {colour}',
        'this server had it off, last time':
            '上次这台服务器关掉了它',
        "this server couldn't, last time":
            '上次这台服务器不行',
    },
    "ja": {
        "freerdp-tk is now rdp-kit-client. This command still works; next time, run rdp-kit-client.":
            "freerdp-tk は rdp-kit-client になりました。このコマンドは引き続き使えます。次回からは rdp-kit-client を実行してください。",
        "Full screen on these monitors:": "次のモニターでフルスクリーン:",
        "monitor": "モニター",
        "no server rows":
            "サーバー行なし",
        "{session}: live stats without the server's rows; they need FreeRDP 20261121.5 or newer":
            "{session}: ライブ統計にサーバーの行がありません。FreeRDP 20261121.5 以降が必要です",
        "Asking the client for its video decoders{dots}":
            "クライアントに動画デコーダーを問い合わせています{dots}",
        "{session}: HiDPI {monitors}":
            "{session}: HiDPI {monitors}",
        "Follow the OS (per monitor)":
            "OS に従う（モニターごと）",
        "Points":
            "ポイント",
        "Pixels":
            "ピクセル",
        "Scale":
            "拡大縮小",
        "Same as default":
            "既定と同じ",
        "HiDPI":
            "HiDPI",
        "Monitors with their own: {list}":
            "個別設定のあるモニター: {list}",
        "Each monitor goes by its own density; List{dots} above gives one a setting of its own":
            "各モニターはそれぞれの密度に従います。上の「一覧{dots}」で個別に設定できます",
        "OS scale":
            "OS の拡大率",
        "HiDPI of its own":
            "個別の HiDPI",
        "unknown":
            "不明",
        "Monitor {id}: the scale is a whole number from 50 to 400.":
            "モニター {id}: 拡大率は 50 から 400 の整数です。",
        "{name}: the HiDPI scale is a whole number from 50 to 400.":
            "{name}: HiDPI の拡大率は 50 から 400 の整数です。",
        "{id}: {name}, {size} at {at}": "{id}: {name}、{size}、位置 {at}",
        "{text} (primary)": "{text}（メイン）",
        "Cancel": "キャンセル",
        "OK": "OK",
        "Save it in the system keyring": "システムのキーリングに保存する",
        "Changed: {fields}": "変更: {fields}",
        "Discard": "破棄",
        "Save": "保存",
        "Saved connections": "保存済みの接続",
        "Empty connection": "空の接続",
        "Copy of this connection": "この接続のコピー",
        "New": "新規",
        "Delete": "削除",
        "Connection": "接続",
        "Display": "画面",
        "Devices": "デバイス",
        "Before / after": "前後の処理",
        "Advanced": "詳細",
        "Reset": "元に戻す",
        "Command": "コマンド",
        "Connect": "接続",
        "Disconnect": "切断",
        "Copy command": "コマンドをコピー",
        "Clear log": "ログを消去",
        "Running": "実行中",
        "Log": "ログ",
        "Same as the system": "システムと同じ",
        "RDP Kit Client shows this language the next time it starts.":
            "次回の起動から、RDP Kit Client はこの言語で表示されます。",
        "Name": "名前",
        "Client": "クライアント",
        "Host": "ホスト",
        "Port": "ポート",
        "User": "ユーザー",
        "Domain": "ドメイン",
        "Forget": "忘れる",
        "Password": "パスワード",
        "Remember it in the system keyring": "システムのキーリングに記憶する",
        "No system keyring: passwords stay in memory (the log says why)":
            "システムのキーリングがありません: パスワードはメモリにだけ保持されます（理由はログに）",
        "Gateway": "ゲートウェイ",
        "Certificate": "証明書",
        "Full screen": "フルスクリーン",
        "Window size": "ウィンドウサイズ",
        "Resize the remote desktop with the window": "ウィンドウに合わせてリモートデスクトップのサイズを変える",
        "Use all monitors": "すべてのモニターを使う",
        "Several monitors as": "複数モニターの扱い",
        "separate screens": "別々の画面",
        "one big screen": "一つの大きな画面",
        "List{dots}": "一覧{dots}",
        "Monitors": "モニター",
        "Full screen on just these (IDs from List{dots}); empty: as above":
            "これらのモニターだけでフルスクリーン（ID は「一覧{dots}」から）。空欄: 上の設定どおり",
        "Graphics codec": "グラフィックコーデック",
        "Show live stats": "ライブ統計を表示",
        "Video decoding":
            "ビデオデコード",
        "Hardware first":
            "ハードウェア優先",
        "Software first":
            "ソフトウェア優先",
        "GPU":
            "GPU",
        "Automatic":
            "自動",
        "The client cannot list its video decoders (it needs FreeRDP 20261122.2 or newer).":
            "クライアントはビデオデコーダーを一覧できません（FreeRDP 20261122.2 以降が必要です）。",
        "The client lists no GPU to pick here; Hardware first still takes any it can use.":
            "クライアントはここで選べる GPU を一覧しません。「ハードウェア優先」は使える GPU があれば使います。",
        "{name}: {client} cannot choose its video decoder. Set Display {arrow} Video decoding to Hardware first and its GPU to Automatic, or pick the bundled client.":
            "{name}: {client} はビデオデコーダーを選べません。「画面 {arrow} ビデオデコード」を「ハードウェア優先」に、GPU を「自動」にするか、同梱のクライアントを選んでください。",
        "{name}: {client} cannot choose its video decoder. Set Display {arrow} Video decoding to Hardware first and its GPU to Automatic, or pick a newer client.":
            "{name}: {client} はビデオデコーダーを選べません。「画面 {arrow} ビデオデコード」を「ハードウェア優先」に、GPU を「自動」にするか、新しいクライアントを選んでください。",
        "hardware":
            "ハードウェア",
        "software":
            "ソフトウェア",
        "{session}: hardware decoding on {gpu}":
            "{session}: {gpu} でハードウェアデコード",
        "{session}: software decoding ({decoder})":
            "{session}: ソフトウェアデコード（{decoder}）",
        "Remote desktops, low cost and high performance.": "リモートデスクトップを、低コスト・高性能で。",
        "Based on": "ベース",
        "+ {count} of our commits": "+ 私たちの {count} コミット",
        "(X core fonts, no Xft)": "（X コアフォント、Xft なし）",
        "(asking the client{dots})": "（クライアントに問い合わせ中{dots}）",
        "(asking{dots})": "（問い合わせ中{dots}）",
        "(with Xft)": "（Xft あり）",
        "Built": "ビルド",
        "Built from": "ビルド元",
        "Built from: not known for this client": "ビルド元: このクライアントでは不明",
        "Client in use": "使用中のクライアント",
        "Commit": "コミット",
        "Copy": "コピー",
        "Details": "詳細",
        "From": "提供元",
        "Kind": "種類",
        "License": "ライセンス",
        "Program": "プログラム",
        "Project": "プロジェクト",
        "Runs on": "実行環境",
        "Says": "応答",
        "bundled with RDP Kit Client": "RDP Kit Client に同梱",
        "development build": "開発版",
        "installed on this computer": "このコンピューターにインストール済み",
        "not known": "不明",
        "nothing (it gave no version)": "なし（バージョンを返しませんでした）",
        "released {date}": "{date} リリース",
        "{date} for {platform}": "{date}、{platform} 向け",
        "Shift": "Shift",
        "Left Shift": "左 Shift",
        "Right Shift": "右 Shift",
        "Ctrl": "Ctrl",
        "Left Ctrl": "左 Ctrl",
        "Right Ctrl": "右 Ctrl",
        "Control": "Control",
        "Left Control": "左 Control",
        "Right Control": "右 Control",
        "Alt": "Alt",
        "Left Alt": "左 Alt",
        "Right Alt": "右 Alt",
        "Option": "Option",
        "Left Option": "左 Option",
        "Right Option": "右 Option",
        "Windows": "Windows",
        "Left Windows": "左 Windows",
        "Right Windows": "右 Windows",
        "Command": "Command",
        "Left Command": "左 Command",
        "Right Command": "右 Command",
        "{name}: {client} has no live stats. Untick Display {arrow} Show live stats, or pick the bundled client.":
            "{name}: {client} にはライブ統計がありません。「画面 {arrow} ライブ統計を表示」のチェックを外すか、同梱のクライアントを選んでください。",
        "{name}: {client} has no live stats. Untick Display {arrow} Show live stats, or pick a newer client.":
            "{name}: {client} にはライブ統計がありません。「画面 {arrow} ライブ統計を表示」のチェックを外すか、新しいクライアントを選んでください。",
        "Show or hide them in a session: {keys}": "セッション中の表示・非表示: {keys}",
        "Clipboard": "クリップボード",
        "Play remote sound here": "リモートの音をここで鳴らす",
        "Microphone": "マイク",
        "Cameras": "カメラ",
        "Tick a camera to let the remote computer use it while you're connected. Nothing is shared until you tick one.": "カメラにチェックを入れると、接続中はリモートのコンピューターがそのカメラを使えます。チェックを入れるまで何も共有されません。",
        "All cameras (also ones plugged in later)": "すべてのカメラ（あとから接続するものも含む）",
        "{name} ({id})": "{name}（{id}）",
        "Unknown camera": "不明なカメラ",
        "{id} (not plugged in now)": "{id}（今は接続されていません）",
        "This client was built without the camera channel, so it can't share a camera.": "このクライアントはカメラチャネルなしでビルドされているため、カメラを共有できません。",
        "Looking for cameras…": "カメラを探しています…",
        "The FreeRDP program this connection uses is too old to share only the cameras you tick: update it, or tick \"All cameras\".": "この接続が使う FreeRDP プログラムは古いため、チェックしたカメラだけを共有することができません。更新するか、「すべてのカメラ」にチェックを入れてください。",
        "No camera found. Plug one in; it shows up here by itself.": "カメラが見つかりません。接続すると、ここに自動で表示されます。",
        "{session}: no camera (its FreeRDP program is too old to share only the cameras you ticked; update it, or tick \"All cameras\")": "{session}：カメラなし（FreeRDP プログラムが古いため、チェックしたカメラだけを共有できません。更新するか、「すべてのカメラ」にチェックを入れてください）",
        "no camera": "カメラなし",
        "{session}: no camera (this client cannot share one; it needs FreeRDP {version} or newer)":
            "{session}: カメラなし（このクライアントはカメラを共有できません。FreeRDP {version} 以降が必要です）",
        "USB devices (preview)": "USBデバイス(プレビュー)",
        "Tick a device to lend it to the remote computer while you're connected; it disappears from this computer until you disconnect. Not yet tried on real devices.": "デバイスにチェックを入れると、接続中はリモートのコンピューターに貸し出されます。切断するまで、このコンピューターからは見えなくなります。実際のデバイスではまだ試していません。",
        "Refresh": "更新",
        "{name} [{kind}] ({id})": "{name} [{kind}] ({id})",
        "Unknown device": "不明なデバイス",
        "No USB device to share. Plug one in, then click Refresh.": "共有できるUSBデバイスがありません。デバイスを挿してから「更新」を押してください。",
        "Keyboards, mice, hubs and the startup disk are not listed.": "キーボード、マウス、ハブ、起動ディスクは表示されません。",
        "This client was built without USB, so it can't share devices.": "このクライアントはUSBなしでビルドされているため、デバイスを共有できません。",
        "This computer doesn't let the client use this device yet: see \"USB devices\" in the README (one command, once).": "このコンピューターでは、クライアントはまだこのデバイスを使えません。READMEの「USBデバイス」を参照してください(コマンド一つ、一度だけ)。",
        "{device} is held by a macOS driver. To use it in the remote session, RDP Kit Client must run this connection as administrator (root): the whole client, its network code included, then runs with full rights on this Mac. Run as administrator? macOS will ask for your password.": "{device} は macOS のドライバーが使用中です。リモートのセッションで使うには、RDP Kit Client がこの接続を管理者（root）として実行する必要があります。その間、ネットワーク処理を含むクライアント全体が、この Mac の最高権限で動きます。管理者として実行しますか？macOS がパスワードを求めます。",
        "Run as administrator": "管理者として実行",
        "On a Mac, a device macOS uses itself (a USB stick, for example) can be shared only when the connection runs as administrator. RDP Kit Client asks you first.": "Mac では、macOS 自身が使っている機器（USB メモリーなど）は、接続を管理者として実行したときだけ共有できます。RDP Kit Client が先に確認します。",
        "RDP Kit Client needs your Mac password to run this connection as administrator, so it can share {device}.": "{device} を共有するため、RDP Kit Client はこの接続を管理者として実行します。Mac のパスワードを入力してください。",
        "You have WSL: limiting usbipd-win to this computer stops `usbipd attach --wsl` from working. If you share devices with WSL, leave it as is.": "WSL が入っています。usbipd-win をこのコンピューターだけに制限すると、`usbipd attach --wsl` が使えなくなります。WSL に機器を共有しているなら、そのままにしてください。",
        "This device still uses its Windows driver. To share it, give it WinUSB once with Zadig: see \"USB devices\" in the README.": "このデバイスはまだWindowsのドライバーを使っています。共有するには、ZadigでWinUSBを一度入れてください。READMEの「USBデバイス」を参照してください。",
        "On Windows, plug a device in before you connect.": "Windowsでは、接続する前にデバイスを挿してください。",
        "To share this device without Zadig, run once as administrator: usbipd bind --busid {busid}": "Zadigなしでこのデバイスを共有するには、管理者として一度実行してください：usbipd bind --busid {busid}",
        "(through usbipd-win)": "(usbipd-win経由)",
        "To share USB devices without changing their drivers, RDP Kit Client uses usbipd-win, a free Windows service. It isn't installed yet. Install it now? Windows will ask for administrator rights.": "ドライバーを変えずに USB 機器を共有するため、RDP Kit Client は usbipd-win（無料の Windows サービス）を使います。まだインストールされていません。今インストールしますか？Windows が管理者権限を求めます。",
        "Install": "インストール",
        "Not now": "後で",
        "Share {device} with the remote computer? It keeps its own Windows driver. While the remote computer uses it, programs on this PC can't. Windows will ask for administrator rights once.": "{device} をリモートのコンピューターと共有しますか？Windows のドライバーはそのままです。リモートで使っている間、このパソコンのプログラムは使えません。Windows が一度だけ管理者権限を求めます。",
        "Share": "共有",
        "usbipd-win lets other computers on your local network reach the devices you share (network port 3240). RDP Kit Client only needs this computer. Limit it to this computer? Windows will ask for administrator rights.": "usbipd-win は、同じローカルネットワークの他のコンピューターから、共有した機器に接続できるようにします（ネットワークポート 3240）。RDP Kit Client に必要なのはこのコンピューターだけです。このコンピューターだけに制限しますか？Windows が管理者権限を求めます。",
        "Limit to this computer": "このコンピューターだけ",
        "Leave as is": "そのまま",
        "Couldn't {step} automatically. Run this in a terminal opened as administrator, then try again: {command}": "{step}を自動でできませんでした。管理者として開いたターミナルで次を実行してから、もう一度試してください：{command}",
        "Couldn't {step} automatically. Run this in a terminal, then try again: {command}": "{step}を自動でできませんでした。ターミナルで次を実行してから、もう一度試してください：{command}",
        "install usbipd-win": "usbipd-win のインストール",
        "share {device}": "{device} の共有",
        "limit usbipd-win to this computer": "usbipd-win をこのコンピューターだけに制限すること",
        "{device} is back on this PC.": "{device} はこのパソコンに戻りました。",
        "In use by another usbipd-win client (for example WSL).": "ほかのusbipd-winクライアント(WSLなど)が使用中です。",
        "storage": "ストレージ",
        "printer": "プリンター",
        "security key": "セキュリティキー",
        "serial adapter": "シリアルアダプター",
        "camera": "カメラ",
        "audio": "オーディオ",
        "phone": "スマートフォン",
        "other": "その他",
        "Share home folder": "ホームフォルダーを共有",
        "Shared folders": "共有フォルダー",
        "Add a folder…": "フォルダーを追加…",
        "Remove": "削除",
        "The folders you add here appear on the remote computer while you're connected (on our Linux server, in ~/RemoteDrives). Anything there can read and change them.": "ここに追加したフォルダーは、接続中にリモートのコンピューターに表示されます(私たちのLinuxサーバーでは ~/RemoteDrives)。そちらのプログラムはどれも、その中身を読み書きできます。",
        "No folder is shared. Add one to use your files on the remote computer.": "共有しているフォルダーはありません。追加すると、リモートのコンピューターで自分のファイルを使えます。",
        "This shares everything in it with the remote computer. A smaller folder is safer.": "この中のすべてがリモートのコンピューターと共有されます。もっと小さなフォルダーのほうが安全です。",
        "This folder isn't there any more; it won't be shared.": "このフォルダーはもうありません。共有されません。",
        "This folder can't be shared: its name or path contains a double quote (\"). Rename it, or pick another folder.": "このフォルダーは共有できません。名前かパスに二重引用符(\")が含まれています。名前を変えるか、別のフォルダーを選んでください。",
        "Log level": "ログレベル",
        "Use UDP when the server offers it": "サーバーが対応していればUDPを使う",
        "Can be smoother on Wi-Fi or long distances. It needs a direct connection, not SSH: the same network, or your own mesh. Windows' own Remote Desktop offers it, and so does our Linux server installed with --udp. If UDP drops, the client reconnects over TCP; your desktop stays as it was.":
            "Wi-Fiや遠距離の接続で、より滑らかになることがあります。SSH経由ではなく、直接の接続が必要です(同じネットワーク、または自分のメッシュ)。対応しているのは、Windows自身のリモートデスクトップと、--udp付きでインストールした私たちのLinuxサーバーです。UDPが切れると、クライアントはTCPで再接続し、デスクトップはそのまま残ります。",
        "This client was built without UDP, so it always uses TCP.":
            "このクライアントはUDPなしでビルドされているため、常にTCPを使います。",
        "Use QUIC when the server offers it": "サーバーが対応していればQUICを使う",
        "Can be faster on Wi-Fi or long distances. It needs a direct connection, not SSH: the same network, or your own mesh. Only our Linux server installed with --enable-quic offers it, not Windows' own Remote Desktop. When QUIC gets no answer (also the first time, while the server starts your session), the client connects over TCP by itself.":
            "Wi-Fiや遠距離の接続で、より速くなることがあります。SSH経由ではなく、直接の接続が必要です(同じネットワーク、または自分のメッシュ)。対応しているのは、--enable-quic付きでインストールした私たちのLinuxサーバーだけで、Windows自身のリモートデスクトップは対応していません。QUICで応答がないとき(サーバーがセッションを起動している最初の接続も同じです)、クライアントは自動的にTCPで接続します。",
        "This client was built without QUIC, so it connects over TCP.":
            "このクライアントはQUICなしでビルドされているため、TCPで接続します。",
        "QUIC needs a direct connection; this one goes through SSH.":
            "QUICには直接の接続が必要です。この接続はSSHを経由します。",
        "QUIC needs a direct connection; this one goes through a proxy.":
            "QUICには直接の接続が必要です。この接続はプロキシを経由します。",
        "TCP (no QUIC answer)":
            "TCP(QUICの応答なし)",
        "{session}: connected over QUIC ({detail})":
            "{session}: QUICで接続しました({detail})",
        "{session}: over TCP: QUIC got no answer at {where} in {seconds} s. If this was the first connection since the server started, the next one can use QUIC; otherwise the server doesn't offer QUIC here (its doctor shows it).":
            "{session}: TCPで接続: {where} のQUICは {seconds} 秒以内に応答しませんでした。サーバーの起動後最初の接続なら、次の接続からQUICを使えます。そうでなければ、ここのサーバーはQUICを提供していません(doctorで確認できます)。",
        "Extra arguments": "追加の引数",
        "e.g.  {example}": "例:  {example}",
        "Before connecting": "接続前に実行",
        "Keep it running during the session (don't wait for it to end)":
            "セッション中も動かしておく（終わるのを待たない）",
        "Stop it, and all it started, when the session ends":
            "セッションが終わったら、それと、それが起動したものをすべて止める",
        "Then wait until": "その後、次まで待つ",
        "seconds (empty: {timeout} for the wait, no limit on the command)":
            "秒（空欄: 待機は {timeout} 秒、コマンド自体は無制限）",
        "Give up after": "打ち切るまで",
        "Client proxy": "クライアントのプロキシ",
        "After disconnecting": "切断後に実行",
        "%h host   %p port   %u user   %L a free local port   %% a %":
            "%h ホスト   %p ポート   %u ユーザー   %L 空いているローカルポート   %% % そのもの",
        "Fill in: SSH tunnel{dots}": "入力: SSH トンネル{dots}",
        "SSH jump host: user@host[:port], or a Host from ~/.ssh/config":
            "SSH 踏み台ホスト: user@host[:port]、または ~/.ssh/config の Host",
        "<no client found>": "<クライアントが見つかりません>",
        "error in extra arguments: {error}": "追加の引数にエラー: {error}",
        "{name}: no FreeRDP SDL client found. Install FreeRDP 3 with its SDL client, or "
        "choose one under Connection {arrow} Client.":
            "{name}: FreeRDP SDL クライアントが見つかりません。SDL クライアント付きの FreeRDP 3 "
            "をインストールするか、「接続 {arrow} クライアント」で選んでください。",
        "{name}: {client} did not start:\n{error}": "{name}: {client} を起動できませんでした:\n{error}",
        "{name}: {client} is not a FreeRDP 3 client. RDP Kit Client passes the password on "
        "standard input (/args-from:stdin), which needs FreeRDP 3.":
            "{name}: {client} は FreeRDP 3 のクライアントではありません。RDP Kit Client はパスワードを"
            "標準入力（/args-from:stdin）で渡すので、FreeRDP 3 が必要です。",
        "Enter a host to connect to.": "接続先のホストを入力してください。",
        "About": "このアプリについて",
        "Close": "閉じる",
        "Release notes": "リリースノート",
        "{name}: this desktop has no monitor right now (its screen is 0x0), so the client "
        "has nowhere to show the remote desktop. Connect again once a monitor or a remote "
        "session is attached.":
            "{name}: このデスクトップには今モニターがありません（画面が 0x0）。"
            "リモートデスクトップを表示する場所がないため、モニターかリモートセッションを"
            "つないでから接続してください。",
        "Password for {user} on {name}": "{name} の {user} のパスワード",
        "{name}: extra arguments: {error}": "{name}: 追加の引数: {error}",
        "{name}: values must not contain line breaks.": "{name}: 値に改行を含めることはできません。",
        "The server did not accept the password for {user} on {name}.\nTry another one:":
            "サーバーは {name} の {user} のパスワードを受け付けませんでした。\n別のパスワードを試してください:",
        REFUSED_LOGIN:
            "サーバーがログインを拒否しました。ユーザー名とパスワード、そしてこのアカウントがそのコンピューターでリモート デスクトップを使えるかを確認してください。Mac の場合は、画面を共有しているアカウントの短い名前を使ってください。",
        "{count} session(s) still running. Close them and quit?":
            "{count} 個のセッションが実行中です。閉じて終了しますか？",
        "Connect {count}": "{count} 件に接続",
        "1 unsaved change": "未保存の変更が 1 件",
        "{count} unsaved changes": "未保存の変更が {count} 件",
        "Not saved yet": "まだ保存されていません",
        "Save the changes to {name}?": "{name} への変更を保存しますか？",
        "Save this new connection?": "この新しい接続を保存しますか？",
        "Enter a name or a host first.": "先に名前かホストを入力してください。",
        "Delete {names}?": "{names} を削除しますか？",
        "The password was not saved.\n\n{error}": "パスワードは保存されませんでした。\n\n{error}",
        "Enter the host and the user whose password to forget.":
            "パスワードを忘れさせるホストとユーザーを入力してください。",
        "FreeRDP client": "FreeRDP クライアント",
        "No FreeRDP SDL client found to list the monitors.":
            "モニターを一覧表示できる FreeRDP SDL クライアントが見つかりません。",
        "The client found no monitors (the log has its output).":
            "クライアントはモニターを見つけられませんでした（出力はログにあります）。",
        "Folder to share": "共有するフォルダー",
        "(auto: SDL client)": "（自動: SDL クライアント）",
        "a port answers": "ポートが応答する",
        "the output shows": "出力に現れる",
        "seconds have passed": "指定の秒数が経つ",
        # the Display tab's codec list (codec_list.py), words shared with freerdp-web
        "Planar, ClearCodec and uncompressed: always there, for what the others leave":
            "Planar、ClearCodec、非圧縮：常に有効で、ほかのコーデックが扱わない部分に使われます",
        "Default order":
            "既定の順序",
        "Change any row and the client insists on your list; Default order lets the server choose.":
            "どれかの行を変えると、クライアントはあなたのリストどおりにします。「既定の順序」ならサーバーが選びます。",
        "{name}: {client} is too old to keep the codec list you chose (FreeRDP 20261201.1 and newer can), so it did not connect: a list you choose is never swapped for another codec. Update the client, or choose Default order to let the server choose.":
            "{name}：{client} は古すぎて、選んだコーデックのリストを守れません（FreeRDP 20261201.1 以降なら守れます）。そのため接続しませんでした。選んだリストが別のコーデックに置き換えられることはありません。クライアントを更新するか、「既定の順序」でサーバーに選ばせてください。",
        "The client offers the ticked codecs in this order; the server picks the first it can send. 4:4:4 keeps coloured text sharp; 10-bit gives smoother gradients.":
            "クライアントは、チェックしたコーデックをこの順番で示し、サーバーは送れる最初のものを選びます。4:4:4 は色付きの文字をくっきりさせ、10 ビットはグラデーションをなめらかにします。",
        "Automatic: the client's default order. Change any row to make the list your own.":
            "自動：クライアントの既定の順序です。どれかの行を変えると、自分のリストになります。",
        "Off: the older picture mode, without these codecs (an earlier setting). Change any row to use the list.":
            "オフ：これらのコーデックを使わない、古い画面の方式です（以前の設定）。どれかの行を変えるとリストを使います。",
        "Saved as /gfx:{value}, which this list can't show. Change any row to replace it.":
            "/gfx:{value} として保存されていて、このリストでは表示できません。どれかの行を変えると置き換わります。",
        "10-bit":
            "10 ビット",
        "8-bit":
            "8 ビット",
        "10-bit comes later":
            "10 ビットは今後対応",
        "Earlier":
            "前へ",
        "Later":
            "後ろへ",
        "offered":
            "提供",
        # the hint for a Tk without Xft (CJK_TK_HINT), the PO's words
        "This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client (it needs the package python3-tk: sudo apt install python3-tk; on Fedora, python3-tkinter).":
            "このウィンドウの Tk は中国語や日本語を描けません（Xft がありません）。代わりにシステムの Python でクライアントを起動してください：uvx --python /usr/bin/python3 rdp-kit-client（パッケージ python3-tk が必要です：sudo apt install python3-tk。Fedora では python3-tkinter）。",
        "This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client (it needs the package {package}: {command}).":
            "このウィンドウの Tk は中国語や日本語を描けません（Xft がありません）。代わりにシステムの Python でクライアントを起動してください：uvx --python /usr/bin/python3 rdp-kit-client（パッケージ {package} が必要です：{command}）。",
        "(default)": "（既定）",
        "off": "オフ",
        "Server's screens":
            'サーバーの画面',
        'Each in a window of its own':
            '画面ごとに別のウィンドウ',
        '{number}: {width}x{height} at {x},{y}':
            '{number}: {width}x{height}（{x},{y}）',
        '(primary)':
            '（プライマリ）',
        '{number}: not in its list last time':
            '{number}: 前回は一覧になし',
        'What {server} said last time ({date}). None ticked: all of them. A screen it no longer has is left out when you connect.':
            '{server} が前回（{date}）伝えた内容です。何もチェックしなければ全画面。もうない画面は接続時に外されます。',
        'Connect once: a FreeRDP server tells its screens, and they show here. None ticked: all of them.':
            '一度接続してください。FreeRDP サーバーが画面を伝え、ここに表示されます。何もチェックしなければ全画面。',
        'Beside each codec: what {server} said it can encode, last time ({date}). A hint: every row stays yours to choose, the server may have changed.':
            '各コーデックの横に、{server} が前回（{date}）エンコードできると伝えた内容。ヒントです。どの行も自由に選べます。サーバーが変わったかもしれません。',
        'this server could, last time':
            '前回このサーバーは対応',
        'this server: {colour} only, last time':
            '前回このサーバー: {colour} のみ',
        'this server had it off, last time':
            '前回このサーバーではオフ',
        "this server couldn't, last time":
            '前回このサーバーは非対応',
    },
    "fr": {
        "freerdp-tk is now rdp-kit-client. This command still works; next time, run rdp-kit-client.":
            "freerdp-tk s'appelle désormais rdp-kit-client. Cette commande fonctionne encore ; la prochaine fois, lancez rdp-kit-client.",
        "Full screen on these monitors:": "Plein écran sur ces écrans :",
        "monitor": "écran",
        "no server rows":
            "sans lignes du serveur",
        "{session}: live stats without the server's rows; they need FreeRDP 20261121.5 or newer":
            "{session} : statistiques en direct sans les lignes du serveur ; il faut FreeRDP 20261121.5 ou plus récent",
        "Asking the client for its video decoders{dots}":
            "Le client est interrogé sur ses décodeurs vidéo{dots}",
        "{session}: HiDPI {monitors}":
            "{session} : HiDPI {monitors}",
        "Follow the OS (per monitor)":
            "Suivre le système (par écran)",
        "Points":
            "Points",
        "Pixels":
            "Pixels",
        "Scale":
            "Échelle",
        "Same as default":
            "Comme par défaut",
        "HiDPI":
            "HiDPI",
        "Monitors with their own: {list}":
            "Écrans avec leur propre réglage : {list}",
        "Each monitor goes by its own density; List{dots} above gives one a setting of its own":
            "Chaque écran suit sa propre densité ; Lister{dots} ci-dessus lui donne un réglage à lui",
        "OS scale":
            "Échelle du système",
        "HiDPI of its own":
            "HiDPI propre",
        "unknown":
            "inconnue",
        "Monitor {id}: the scale is a whole number from 50 to 400.":
            "Écran {id} : l'échelle est un nombre entier de 50 à 400.",
        "{name}: the HiDPI scale is a whole number from 50 to 400.":
            "{name} : l'échelle HiDPI est un nombre entier de 50 à 400.",
        "{id}: {name}, {size} at {at}": "{id} : {name}, {size} à {at}",
        "{text} (primary)": "{text} (principal)",
        "Cancel": "Annuler",
        "OK": "OK",
        "Save it in the system keyring": "L'enregistrer dans le trousseau du système",
        "Changed: {fields}": "Modifié : {fields}",
        "Discard": "Abandonner",
        "Save": "Enregistrer",
        "Saved connections": "Connexions enregistrées",
        "Empty connection": "Connexion vide",
        "Copy of this connection": "Copie de cette connexion",
        "New": "Nouveau",
        "Delete": "Supprimer",
        "Connection": "Connexion",
        "Display": "Affichage",
        "Devices": "Périphériques",
        "Before / after": "Avant / après",
        "Advanced": "Avancé",
        "Reset": "Rétablir",
        "Command": "Commande",
        "Connect": "Connecter",
        "Disconnect": "Déconnecter",
        "Copy command": "Copier la commande",
        "Clear log": "Vider le journal",
        "Running": "En cours",
        "Log": "Journal",
        "Same as the system": "Comme le système",
        "RDP Kit Client shows this language the next time it starts.":
            "RDP Kit Client affichera cette langue à son prochain démarrage.",
        "Name": "Nom",
        "Client": "Client",
        "Host": "Hôte",
        "Port": "Port",
        "User": "Utilisateur",
        "Domain": "Domaine",
        "Forget": "Oublier",
        "Password": "Mot de passe",
        "Remember it in the system keyring": "Le retenir dans le trousseau du système",
        "No system keyring: passwords stay in memory (the log says why)":
            "Pas de trousseau système : les mots de passe restent en mémoire (le journal dit pourquoi)",
        "Gateway": "Passerelle",
        "Certificate": "Certificat",
        "Full screen": "Plein écran",
        "Window size": "Taille de la fenêtre",
        "Resize the remote desktop with the window": "Redimensionner le bureau distant avec la fenêtre",
        "Use all monitors": "Utiliser tous les écrans",
        "Several monitors as": "Plusieurs écrans",
        "separate screens": "écrans séparés",
        "one big screen": "un seul grand écran",
        "List{dots}": "Lister{dots}",
        "Monitors": "Écrans",
        "Full screen on just these (IDs from List{dots}); empty: as above":
            "Plein écran sur ceux-ci seulement (numéros donnés par Lister{dots}) ; vide : comme ci-dessus",
        "Graphics codec": "Codec graphique",
        "Show live stats": "Afficher les statistiques en direct",
        "Video decoding":
            "Décodage vidéo",
        "Hardware first":
            "Matériel d'abord",
        "Software first":
            "Logiciel d'abord",
        "GPU":
            "GPU",
        "Automatic":
            "Automatique",
        "The client cannot list its video decoders (it needs FreeRDP 20261122.2 or newer).":
            "Le client ne peut pas lister ses décodeurs vidéo (il faut FreeRDP 20261122.2 ou plus récent).",
        "The client lists no GPU to pick here; Hardware first still takes any it can use.":
            "Le client ne liste ici aucun GPU à choisir ; Matériel d'abord prend quand même celui qu'il peut utiliser.",
        "{name}: {client} cannot choose its video decoder. Set Display {arrow} Video decoding to Hardware first and its GPU to Automatic, or pick the bundled client.":
            "{name} : {client} ne peut pas choisir son décodeur vidéo. Réglez Affichage {arrow} Décodage vidéo sur Matériel d'abord et son GPU sur Automatique, ou choisissez le client fourni.",
        "{name}: {client} cannot choose its video decoder. Set Display {arrow} Video decoding to Hardware first and its GPU to Automatic, or pick a newer client.":
            "{name} : {client} ne peut pas choisir son décodeur vidéo. Réglez Affichage {arrow} Décodage vidéo sur Matériel d'abord et son GPU sur Automatique, ou choisissez un client plus récent.",
        "hardware":
            "matériel",
        "software":
            "logiciel",
        "{session}: hardware decoding on {gpu}":
            "{session} : décodage matériel sur {gpu}",
        "{session}: software decoding ({decoder})":
            "{session} : décodage logiciel ({decoder})",
        "Remote desktops, low cost and high performance.": "Des bureaux à distance, à faible coût et hautes performances.",
        "Based on": "Basé sur",
        "+ {count} of our commits": "+ {count} de nos commits",
        "(X core fonts, no Xft)": "(polices X de base, sans Xft)",
        "(asking the client{dots})": "(on demande au client{dots})",
        "(asking{dots})": "(on demande{dots})",
        "(with Xft)": "(avec Xft)",
        "Built": "Construit",
        "Built from": "Construit à partir de",
        "Built from: not known for this client": "Construit à partir de : inconnu pour ce client",
        "Client in use": "Client utilisé",
        "Commit": "Commit",
        "Copy": "Copier",
        "Details": "Détails",
        "From": "Provenance",
        "Kind": "Type",
        "License": "Licence",
        "Program": "Programme",
        "Project": "Projet",
        "Runs on": "Fonctionne sur",
        "Says": "Se présente comme",
        "bundled with RDP Kit Client": "fourni avec RDP Kit Client",
        "development build": "version de développement",
        "installed on this computer": "installé sur cet ordinateur",
        "not known": "inconnu",
        "nothing (it gave no version)": "rien (il n'a donné aucune version)",
        "released {date}": "publiée le {date}",
        "{date} for {platform}": "{date} pour {platform}",
        "Shift": "Maj",
        "Left Shift": "Maj gauche",
        "Right Shift": "Maj droite",
        "Ctrl": "Ctrl",
        "Left Ctrl": "Ctrl gauche",
        "Right Ctrl": "Ctrl droite",
        "Control": "Contrôle",
        "Left Control": "Contrôle gauche",
        "Right Control": "Contrôle droite",
        "Alt": "Alt",
        "Left Alt": "Alt gauche",
        "Right Alt": "Alt Gr",
        "Option": "Option",
        "Left Option": "Option gauche",
        "Right Option": "Option droite",
        "Windows": "Windows",
        "Left Windows": "Windows gauche",
        "Right Windows": "Windows droite",
        "Command": "Commande",
        "Left Command": "Commande gauche",
        "Right Command": "Commande droite",
        "{name}: {client} has no live stats. Untick Display {arrow} Show live stats, or pick the bundled client.":
            "{name} : {client} n'a pas de statistiques en direct. Décochez Affichage {arrow} Afficher les statistiques en direct, ou choisissez le client fourni.",
        "{name}: {client} has no live stats. Untick Display {arrow} Show live stats, or pick a newer client.":
            "{name} : {client} n'a pas de statistiques en direct. Décochez Affichage {arrow} Afficher les statistiques en direct, ou choisissez un client plus récent.",
        "Show or hide them in a session: {keys}": "Les afficher ou les masquer pendant une session : {keys}",
        "Clipboard": "Presse-papiers",
        "Play remote sound here": "Jouer ici le son distant",
        "Microphone": "Microphone",
        "Cameras": "Caméras",
        "Tick a camera to let the remote computer use it while you're connected. Nothing is shared until you tick one.": "Cochez une caméra pour que l'ordinateur distant puisse l'utiliser pendant la connexion. Rien n'est partagé tant que vous n'en cochez aucune.",
        "All cameras (also ones plugged in later)": "Toutes les caméras (y compris celles branchées plus tard)",
        "{name} ({id})": "{name} ({id})",
        "Unknown camera": "Caméra inconnue",
        "{id} (not plugged in now)": "{id} (pas branchée en ce moment)",
        "This client was built without the camera channel, so it can't share a camera.": "Ce client a été compilé sans le canal caméra : il ne peut pas partager de caméra.",
        "Looking for cameras…": "Recherche des caméras…",
        "The FreeRDP program this connection uses is too old to share only the cameras you tick: update it, or tick \"All cameras\".": "Le programme FreeRDP de cette connexion est trop ancien pour ne partager que les caméras cochées : mettez-le à jour, ou cochez « Toutes les caméras ».",
        "No camera found. Plug one in; it shows up here by itself.": "Aucune caméra trouvée. Branchez-en une ; elle apparaîtra ici d'elle-même.",
        "{session}: no camera (its FreeRDP program is too old to share only the cameras you ticked; update it, or tick \"All cameras\")": "{session} : pas de caméra (son programme FreeRDP est trop ancien pour ne partager que les caméras cochées ; mettez-le à jour, ou cochez « Toutes les caméras »)",
        "no camera": "pas de caméra",
        "{session}: no camera (this client cannot share one; it needs FreeRDP {version} or newer)":
            "{session} : pas de caméra (ce client ne peut pas en partager ; il faut FreeRDP {version} ou plus récent)",
        "USB devices (preview)": "Périphériques USB (aperçu)",
        "Tick a device to lend it to the remote computer while you're connected; it disappears from this computer until you disconnect. Not yet tried on real devices.": "Cochez un périphérique pour le prêter à l'ordinateur distant pendant la connexion ; il disparaît de cet ordinateur jusqu'à la déconnexion. Pas encore essayé sur de vrais périphériques.",
        "Refresh": "Actualiser",
        "{name} [{kind}] ({id})": "{name} [{kind}] ({id})",
        "Unknown device": "Périphérique inconnu",
        "No USB device to share. Plug one in, then click Refresh.": "Aucun périphérique USB à partager. Branchez-en un, puis cliquez sur Actualiser.",
        "Keyboards, mice, hubs and the startup disk are not listed.": "Les claviers, les souris, les hubs et le disque de démarrage ne sont pas listés.",
        "This client was built without USB, so it can't share devices.": "Ce client a été compilé sans USB : il ne peut pas partager de périphériques.",
        "This computer doesn't let the client use this device yet: see \"USB devices\" in the README (one command, once).": "Cet ordinateur ne laisse pas encore le client utiliser ce périphérique : voir « Périphériques USB » dans le README (une commande, une fois).",
        "{device} is held by a macOS driver. To use it in the remote session, RDP Kit Client must run this connection as administrator (root): the whole client, its network code included, then runs with full rights on this Mac. Run as administrator? macOS will ask for your password.": "{device} est retenu par un pilote de macOS. Pour l'utiliser dans la session distante, RDP Kit Client doit lancer cette connexion en administrateur (root) : tout le client, y compris son code réseau, tourne alors avec tous les droits sur ce Mac. Lancer en administrateur ? macOS demandera votre mot de passe.",
        "Run as administrator": "Lancer en administrateur",
        "On a Mac, a device macOS uses itself (a USB stick, for example) can be shared only when the connection runs as administrator. RDP Kit Client asks you first.": "Sur un Mac, un périphérique que macOS utilise lui-même (une clé USB, par exemple) ne peut être partagé que si la connexion tourne en administrateur. RDP Kit Client vous le demande d'abord.",
        "RDP Kit Client needs your Mac password to run this connection as administrator, so it can share {device}.": "RDP Kit Client a besoin du mot de passe de votre Mac pour lancer cette connexion en administrateur et partager {device}.",
        "You have WSL: limiting usbipd-win to this computer stops `usbipd attach --wsl` from working. If you share devices with WSL, leave it as is.": "Vous avez WSL : limiter usbipd-win à cet ordinateur empêche `usbipd attach --wsl` de fonctionner. Si vous partagez des périphériques avec WSL, laissez tel quel.",
        "This device still uses its Windows driver. To share it, give it WinUSB once with Zadig: see \"USB devices\" in the README.": "Ce périphérique utilise encore son pilote Windows. Pour le partager, donnez-lui WinUSB une fois avec Zadig : voir « Périphériques USB » dans le README.",
        "On Windows, plug a device in before you connect.": "Sous Windows, branchez le périphérique avant de vous connecter.",
        "To share this device without Zadig, run once as administrator: usbipd bind --busid {busid}": "Pour partager ce périphérique sans Zadig, lancez une fois en administrateur : usbipd bind --busid {busid}",
        "(through usbipd-win)": "(via usbipd-win)",
        "To share USB devices without changing their drivers, RDP Kit Client uses usbipd-win, a free Windows service. It isn't installed yet. Install it now? Windows will ask for administrator rights.": "Pour partager des périphériques USB sans changer leurs pilotes, RDP Kit Client utilise usbipd-win, un service Windows gratuit. Il n'est pas encore installé. L'installer maintenant ? Windows demandera les droits d'administrateur.",
        "Install": "Installer",
        "Not now": "Plus tard",
        "Share {device} with the remote computer? It keeps its own Windows driver. While the remote computer uses it, programs on this PC can't. Windows will ask for administrator rights once.": "Partager {device} avec l'ordinateur distant ? Il garde son propre pilote Windows. Tant que l'ordinateur distant l'utilise, les programmes de ce PC ne le peuvent pas. Windows demandera une fois les droits d'administrateur.",
        "Share": "Partager",
        "usbipd-win lets other computers on your local network reach the devices you share (network port 3240). RDP Kit Client only needs this computer. Limit it to this computer? Windows will ask for administrator rights.": "usbipd-win permet aux autres ordinateurs de votre réseau local d'atteindre les périphériques que vous partagez (port réseau 3240). RDP Kit Client n'a besoin que de cet ordinateur. Le limiter à cet ordinateur ? Windows demandera les droits d'administrateur.",
        "Limit to this computer": "Limiter à cet ordinateur",
        "Leave as is": "Laisser tel quel",
        "Couldn't {step} automatically. Run this in a terminal opened as administrator, then try again: {command}": "Impossible de {step} automatiquement. Lancez ceci dans un terminal ouvert en administrateur, puis réessayez : {command}",
        "Couldn't {step} automatically. Run this in a terminal, then try again: {command}": "Impossible de {step} automatiquement. Lancez ceci dans un terminal, puis réessayez : {command}",
        "install usbipd-win": "installer usbipd-win",
        "share {device}": "partager {device}",
        "limit usbipd-win to this computer": "limiter usbipd-win à cet ordinateur",
        "{device} is back on this PC.": "{device} est de retour sur ce PC.",
        "In use by another usbipd-win client (for example WSL).": "Utilisé par un autre client usbipd-win (WSL, par exemple).",
        "storage": "stockage",
        "printer": "imprimante",
        "security key": "clé de sécurité",
        "serial adapter": "adaptateur série",
        "camera": "caméra",
        "audio": "audio",
        "phone": "téléphone",
        "other": "autre",
        "Share home folder": "Partager le dossier personnel",
        "Shared folders": "Dossiers partagés",
        "Add a folder…": "Ajouter un dossier…",
        "Remove": "Retirer",
        "The folders you add here appear on the remote computer while you're connected (on our Linux server, in ~/RemoteDrives). Anything there can read and change them.": "Les dossiers ajoutés ici apparaissent sur l'ordinateur distant pendant la connexion (sur notre serveur Linux, dans ~/RemoteDrives). Tout ce qui s'y trouve peut les lire et les modifier.",
        "No folder is shared. Add one to use your files on the remote computer.": "Aucun dossier partagé. Ajoutez-en un pour utiliser vos fichiers sur l'ordinateur distant.",
        "This shares everything in it with the remote computer. A smaller folder is safer.": "Tout ce qu'il contient est partagé avec l'ordinateur distant. Un dossier plus petit est plus sûr.",
        "This folder isn't there any more; it won't be shared.": "Ce dossier n'existe plus ; il ne sera pas partagé.",
        "This folder can't be shared: its name or path contains a double quote (\"). Rename it, or pick another folder.": "Ce dossier ne peut pas être partagé : son nom ou son chemin contient un guillemet droit (\"). Renommez-le ou choisissez un autre dossier.",
        "Log level": "Niveau de journal",
        "Use UDP when the server offers it": "Utiliser l'UDP si le serveur le propose",
        "Can be smoother on Wi-Fi or long distances. It needs a direct connection, not SSH: the same network, or your own mesh. Windows' own Remote Desktop offers it, and so does our Linux server installed with --udp. If UDP drops, the client reconnects over TCP; your desktop stays as it was.":
            "Peut être plus fluide en Wi-Fi ou sur de longues distances. Il faut une connexion directe, pas SSH : le même réseau, ou votre propre maillage. Le Bureau à distance de Windows le propose, ainsi que notre serveur Linux installé avec --udp. Si l'UDP tombe, le client se reconnecte en TCP ; votre bureau reste tel quel.",
        "This client was built without UDP, so it always uses TCP.":
            "Ce client a été compilé sans UDP : il utilise toujours le TCP.",
        "Use QUIC when the server offers it": "Utiliser QUIC si le serveur le propose",
        "Can be faster on Wi-Fi or long distances. It needs a direct connection, not SSH: the same network, or your own mesh. Only our Linux server installed with --enable-quic offers it, not Windows' own Remote Desktop. When QUIC gets no answer (also the first time, while the server starts your session), the client connects over TCP by itself.":
            "Peut être plus rapide en Wi-Fi ou sur de longues distances. Il faut une connexion directe, pas SSH : le même réseau, ou votre propre maillage. Seul notre serveur Linux installé avec --enable-quic le propose, pas le Bureau à distance de Windows. Si QUIC ne répond pas (y compris la première fois, pendant que le serveur démarre votre session), le client se connecte en TCP de lui-même.",
        "This client was built without QUIC, so it connects over TCP.":
            "Ce client a été compilé sans QUIC : il se connecte en TCP.",
        "QUIC needs a direct connection; this one goes through SSH.":
            "QUIC demande une connexion directe ; celle-ci passe par SSH.",
        "QUIC needs a direct connection; this one goes through a proxy.":
            "QUIC demande une connexion directe ; celle-ci passe par un proxy.",
        "TCP (no QUIC answer)":
            "TCP (pas de réponse QUIC)",
        "{session}: connected over QUIC ({detail})":
            "{session} : connecté en QUIC ({detail})",
        "{session}: over TCP: QUIC got no answer at {where} in {seconds} s. If this was the first connection since the server started, the next one can use QUIC; otherwise the server doesn't offer QUIC here (its doctor shows it).":
            "{session} : en TCP : QUIC n’a pas eu de réponse sur {where} en {seconds} s. Si c’était la première connexion depuis le démarrage du serveur, la suivante peut utiliser QUIC ; sinon, le serveur n’offre pas QUIC ici (son doctor le montre).",
        "Extra arguments": "Arguments supplémentaires",
        "e.g.  {example}": "p. ex.  {example}",
        "Before connecting": "Avant la connexion",
        "Keep it running during the session (don't wait for it to end)":
            "Le laisser tourner pendant la session (ne pas attendre sa fin)",
        "Stop it, and all it started, when the session ends":
            "L'arrêter, avec tout ce qu'il a lancé, à la fin de la session",
        "Then wait until": "Puis attendre que",
        "seconds (empty: {timeout} for the wait, no limit on the command)":
            "secondes (vide : {timeout} pour l'attente, pas de limite pour la commande)",
        "Give up after": "Abandonner après",
        "Client proxy": "Proxy du client",
        "After disconnecting": "Après la déconnexion",
        "%h host   %p port   %u user   %L a free local port   %% a %":
            "%h hôte   %p port   %u utilisateur   %L un port local libre   %% un %",
        "Fill in: SSH tunnel{dots}": "Remplir : tunnel SSH{dots}",
        "SSH jump host: user@host[:port], or a Host from ~/.ssh/config":
            "Hôte de rebond SSH : user@host[:port], ou un Host de ~/.ssh/config",
        "<no client found>": "<aucun client trouvé>",
        "error in extra arguments: {error}": "erreur dans les arguments supplémentaires : {error}",
        "{name}: no FreeRDP SDL client found. Install FreeRDP 3 with its SDL client, or "
        "choose one under Connection {arrow} Client.":
            "{name} : aucun client FreeRDP SDL trouvé. Installez FreeRDP 3 avec son client SDL, "
            "ou choisissez-en un sous Connexion {arrow} Client.",
        "{name}: {client} did not start:\n{error}": "{name} : {client} n'a pas démarré :\n{error}",
        "{name}: {client} is not a FreeRDP 3 client. RDP Kit Client passes the password on "
        "standard input (/args-from:stdin), which needs FreeRDP 3.":
            "{name} : {client} n'est pas un client FreeRDP 3. RDP Kit Client passe le mot de passe "
            "sur l'entrée standard (/args-from:stdin), ce qui demande FreeRDP 3.",
        "Enter a host to connect to.": "Saisissez l'hôte auquel se connecter.",
        "About": "À propos",
        "Close": "Fermer",
        "Release notes": "Notes de version",
        "{name}: this desktop has no monitor right now (its screen is 0x0), so the client "
        "has nowhere to show the remote desktop. Connect again once a monitor or a remote "
        "session is attached.":
            "{name} : ce bureau n'a pas d'écran pour le moment (son écran fait 0x0), "
            "le client n'a donc nulle part où afficher le bureau distant. Reconnectez-vous "
            "une fois un écran branché ou une session distante ouverte.",
        "Password for {user} on {name}": "Mot de passe de {user} sur {name}",
        "{name}: extra arguments: {error}": "{name} : arguments supplémentaires : {error}",
        "{name}: values must not contain line breaks.":
            "{name} : les valeurs ne doivent pas contenir de saut de ligne.",
        "The server did not accept the password for {user} on {name}.\nTry another one:":
            "Le serveur n'a pas accepté le mot de passe de {user} sur {name}.\nEssayez-en un autre :",
        REFUSED_LOGIN:
            "Le serveur a refusé la connexion. Vérifiez le nom d’utilisateur et le mot de passe, et que ce compte peut utiliser le Bureau à distance sur cet ordinateur. Sur un Mac, utilisez le nom court du compte dont l’écran est partagé.",
        "{count} session(s) still running. Close them and quit?":
            "{count} session(s) encore en cours. Les fermer et quitter ?",
        "Connect {count}": "Connecter {count}",
        "1 unsaved change": "1 modification non enregistrée",
        "{count} unsaved changes": "{count} modifications non enregistrées",
        "Not saved yet": "Pas encore enregistrée",
        "Save the changes to {name}?": "Enregistrer les modifications de {name} ?",
        "Save this new connection?": "Enregistrer cette nouvelle connexion ?",
        "Enter a name or a host first.": "Saisissez d'abord un nom ou un hôte.",
        "Delete {names}?": "Supprimer {names} ?",
        "The password was not saved.\n\n{error}": "Le mot de passe n'a pas été enregistré.\n\n{error}",
        "Enter the host and the user whose password to forget.":
            "Saisissez l'hôte et l'utilisateur dont il faut oublier le mot de passe.",
        "FreeRDP client": "Client FreeRDP",
        "No FreeRDP SDL client found to list the monitors.":
            "Aucun client FreeRDP SDL trouvé pour lister les écrans.",
        "The client found no monitors (the log has its output).":
            "Le client n'a trouvé aucun écran (le journal montre sa sortie).",
        "Folder to share": "Dossier à partager",
        "(auto: SDL client)": "(auto : client SDL)",
        "a port answers": "un port réponde",
        "the output shows": "la sortie affiche",
        "seconds have passed": "des secondes passent",
        # the Display tab's codec list (codec_list.py), words shared with freerdp-web
        "Planar, ClearCodec and uncompressed: always there, for what the others leave":
            "Planar, ClearCodec et non compressé : toujours présents, pour ce que les autres laissent",
        "Default order":
            "Ordre par défaut",
        "Change any row and the client insists on your list; Default order lets the server choose.":
            "Changez une ligne et le client s'en tient à votre liste ; l'ordre par défaut laisse le serveur choisir.",
        "{name}: {client} is too old to keep the codec list you chose (FreeRDP 20261201.1 and newer can), so it did not connect: a list you choose is never swapped for another codec. Update the client, or choose Default order to let the server choose.":
            "{name} : {client} est trop ancien pour s'en tenir à la liste de codecs choisie (FreeRDP 20261201.1 et plus récent le peut), il ne s'est donc pas connecté : une liste que vous choisissez n'est jamais remplacée par un autre codec. Mettez le client à jour, ou choisissez « Ordre par défaut » pour laisser le serveur choisir.",
        "The client offers the ticked codecs in this order; the server picks the first it can send. 4:4:4 keeps coloured text sharp; 10-bit gives smoother gradients.":
            "Le client propose les codecs cochés dans cet ordre ; le serveur prend le premier qu'il peut envoyer. Le 4:4:4 garde le texte en couleur net ; le 10 bits donne des dégradés plus doux.",
        "Automatic: the client's default order. Change any row to make the list your own.":
            "Automatique : l'ordre par défaut du client. Changez une ligne pour en faire votre propre liste.",
        "Off: the older picture mode, without these codecs (an earlier setting). Change any row to use the list.":
            "Désactivé : l'ancien mode d'image, sans ces codecs (un ancien réglage). Changez une ligne pour utiliser la liste.",
        "Saved as /gfx:{value}, which this list can't show. Change any row to replace it.":
            "Enregistré comme /gfx:{value}, que cette liste ne sait pas montrer. Changez une ligne pour le remplacer.",
        "10-bit":
            "10 bits",
        "8-bit":
            "8 bits",
        "10-bit comes later":
            "10 bits viendra plus tard",
        "Earlier":
            "Monter",
        "Later":
            "Descendre",
        "offered":
            "proposé",
        # the hint for a Tk without Xft (CJK_TK_HINT), the PO's words
        "This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client (it needs the package python3-tk: sudo apt install python3-tk; on Fedora, python3-tkinter).":
            "Le Tk de cette fenêtre ne sait pas dessiner le chinois ni le japonais (il n'a pas Xft). Lancez plutôt le client avec le Python du système : uvx --python /usr/bin/python3 rdp-kit-client (il faut le paquet python3-tk : sudo apt install python3-tk ; sous Fedora, python3-tkinter).",
        "This window's Tk can't draw Chinese or Japanese (it has no Xft). Start the client with your system's Python instead: uvx --python /usr/bin/python3 rdp-kit-client (it needs the package {package}: {command}).":
            "Le Tk de cette fenêtre ne sait pas dessiner le chinois ni le japonais (il n'a pas Xft). Lancez plutôt le client avec le Python du système : uvx --python /usr/bin/python3 rdp-kit-client (il faut le paquet {package} : {command}).",
        "(default)": "(par défaut)",
        "off": "désactivé",
        "Server's screens":
            'Écrans du serveur',
        'Each in a window of its own':
            'Chacun dans sa propre fenêtre',
        '{number}: {width}x{height} at {x},{y}':
            '{number} : {width}x{height} en {x},{y}',
        '(primary)':
            '(principal)',
        '{number}: not in its list last time':
            '{number} : absent de sa liste la dernière fois',
        'What {server} said last time ({date}). None ticked: all of them. A screen it no longer has is left out when you connect.':
            "Ce que {server} a dit la dernière fois ({date}). Aucun coché : tous. Un écran qu'il n'a plus est laissé de côté à la connexion.",
        'Connect once: a FreeRDP server tells its screens, and they show here. None ticked: all of them.':
            "Connectez-vous une fois : un serveur FreeRDP indique ses écrans, et ils s'affichent ici. Aucun coché : tous.",
        'Beside each codec: what {server} said it can encode, last time ({date}). A hint: every row stays yours to choose, the server may have changed.':
            'À côté de chaque codec : ce que {server} a dit savoir encoder, la dernière fois ({date}). Une indication : chaque ligne reste à votre choix, le serveur a pu changer.',
        'this server could, last time':
            'ce serveur savait, la dernière fois',
        'this server: {colour} only, last time':
            'ce serveur : {colour} seulement, la dernière fois',
        'this server had it off, last time':
            "ce serveur l'avait désactivé, la dernière fois",
        "this server couldn't, last time":
            'ce serveur ne savait pas, la dernière fois',
    },
}
