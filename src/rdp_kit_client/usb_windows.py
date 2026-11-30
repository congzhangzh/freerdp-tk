"""Windows: the present device tree and the disk Windows runs from, through SetupAPI and
cfgmgr32 (ctypes, Windows' own DLLs, no administrator rights). usb.windows_devices decides
what is offered; this module only reads.

Every value read here is language-neutral (instance ids, compatible ids, class GUIDs, service
names), except the device names, which are shown as Windows gives them.
"""

import ctypes
import os
import shutil
import subprocess
import sys
import uuid
from ctypes import wintypes

assert sys.platform == "win32"

DIGCF_PRESENT, DIGCF_ALLCLASSES, DIGCF_DEVICEINTERFACE = 0x2, 0x4, 0x10
SPDRP_DEVICEDESC, SPDRP_COMPATIBLEIDS, SPDRP_SERVICE, SPDRP_CLASSGUID, SPDRP_FRIENDLYNAME = (
    0, 2, 4, 8, 12)
REG_SZ, REG_MULTI_SZ = 1, 7
ERROR_INSUFFICIENT_BUFFER, ERROR_NO_MORE_ITEMS = 122, 259
CR_SUCCESS, MAX_DEVICE_ID_LEN = 0, 200
FILE_SHARE_READ_WRITE, OPEN_EXISTING = 3, 3
IOCTL_STORAGE_GET_DEVICE_NUMBER = 0x002D1080
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x00560000
GUID_DEVINTERFACE_DISK = "{53f56307-b6bf-11d0-94f2-00a0c91efb8b}"
# the product string the device itself reports (Linux's "product"), when Windows has it
DEVPKEY_BUS_REPORTED_DEVICE_DESC = ("{540b947e-8b40-45bc-a8a2-6a0b894cbda2}", 4)
DEVPROP_TYPE_STRING = 0x12
INVALID_HANDLE = ctypes.c_void_p(-1).value


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def guid(text: str) -> GUID:
    return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


class SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", GUID), ("DevInst", wintypes.DWORD),
                ("Reserved", ctypes.c_size_t)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", GUID),
                ("Flags", wintypes.DWORD), ("Reserved", ctypes.c_size_t)]


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.ULONG)]


class STORAGE_DEVICE_NUMBER(ctypes.Structure):
    _fields_ = [("DeviceType", wintypes.DWORD), ("DeviceNumber", wintypes.DWORD),
                ("PartitionNumber", wintypes.DWORD)]


class DISK_EXTENT(ctypes.Structure):
    _fields_ = [("DiskNumber", wintypes.DWORD), ("StartingOffset", ctypes.c_longlong),
                ("ExtentLength", ctypes.c_longlong)]


class VOLUME_DISK_EXTENTS(ctypes.Structure):
    _fields_ = [("NumberOfDiskExtents", wintypes.DWORD), ("Extents", DISK_EXTENT * 32)]


setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
cfgmgr32 = ctypes.WinDLL("cfgmgr32")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
P = ctypes.POINTER
HDEVINFO = ctypes.c_void_p

setupapi.SetupDiGetClassDevsW.argtypes = [P(GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
setupapi.SetupDiGetClassDevsW.restype = HDEVINFO
setupapi.SetupDiEnumDeviceInfo.argtypes = [HDEVINFO, wintypes.DWORD, P(SP_DEVINFO_DATA)]
setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [HDEVINFO, P(SP_DEVINFO_DATA), wintypes.LPWSTR,
                                                 wintypes.DWORD, P(wintypes.DWORD)]
setupapi.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
setupapi.SetupDiGetDeviceRegistryPropertyW.argtypes = [
    HDEVINFO, P(SP_DEVINFO_DATA), wintypes.DWORD, P(wintypes.DWORD), ctypes.c_void_p,
    wintypes.DWORD, P(wintypes.DWORD)]
setupapi.SetupDiGetDeviceRegistryPropertyW.restype = wintypes.BOOL
setupapi.SetupDiGetDevicePropertyW.argtypes = [
    HDEVINFO, P(SP_DEVINFO_DATA), P(DEVPROPKEY), P(wintypes.ULONG), ctypes.c_void_p,
    wintypes.DWORD, P(wintypes.DWORD), wintypes.DWORD]
setupapi.SetupDiGetDevicePropertyW.restype = wintypes.BOOL
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [HDEVINFO, P(SP_DEVINFO_DATA), P(GUID),
                                                 wintypes.DWORD, P(SP_DEVICE_INTERFACE_DATA)]
setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    HDEVINFO, P(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, wintypes.DWORD, P(wintypes.DWORD),
    P(SP_DEVINFO_DATA)]
setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [HDEVINFO]
setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL
cfgmgr32.CM_Get_Parent.argtypes = [P(wintypes.DWORD), wintypes.DWORD, wintypes.ULONG]
cfgmgr32.CM_Get_Parent.restype = wintypes.DWORD
cfgmgr32.CM_Get_Device_IDW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.ULONG,
                                       wintypes.ULONG]
cfgmgr32.CM_Get_Device_IDW.restype = wintypes.DWORD
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     P(wintypes.DWORD), ctypes.c_void_p]
kernel32.DeviceIoControl.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def _fail(what: str) -> OSError:
    return OSError(ctypes.get_last_error(), f"{what}: {ctypes.FormatError(ctypes.get_last_error())}")


def _info(h, data: SP_DEVINFO_DATA) -> str:
    buf = ctypes.create_unicode_buffer(MAX_DEVICE_ID_LEN + 1)
    if not setupapi.SetupDiGetDeviceInstanceIdW(h, ctypes.byref(data), buf, len(buf), None):
        return ""
    return buf.value


def _property(h, data: SP_DEVINFO_DATA, prop: int) -> list[str]:
    """A string or multi-string registry property, [] when the device has none."""
    kind, need = wintypes.DWORD(), wintypes.DWORD()
    setupapi.SetupDiGetDeviceRegistryPropertyW(h, ctypes.byref(data), prop, ctypes.byref(kind),
                                               None, 0, ctypes.byref(need))
    if ctypes.get_last_error() != ERROR_INSUFFICIENT_BUFFER or not need.value:
        return []
    buf = ctypes.create_string_buffer(need.value)
    if not setupapi.SetupDiGetDeviceRegistryPropertyW(h, ctypes.byref(data), prop,
                                                      ctypes.byref(kind), buf, need.value, None):
        return []
    if kind.value not in (REG_SZ, REG_MULTI_SZ):
        return []
    return [s for s in buf.raw.decode("utf-16-le", errors="replace").split("\x00") if s]


def _bus_name(h, data: SP_DEVINFO_DATA) -> str:
    key = DEVPROPKEY(guid(DEVPKEY_BUS_REPORTED_DEVICE_DESC[0]), DEVPKEY_BUS_REPORTED_DEVICE_DESC[1])
    kind, need = wintypes.ULONG(), wintypes.DWORD()
    setupapi.SetupDiGetDevicePropertyW(h, ctypes.byref(data), ctypes.byref(key),
                                       ctypes.byref(kind), None, 0, ctypes.byref(need), 0)
    if not need.value:
        return ""
    buf = ctypes.create_string_buffer(need.value)
    if not setupapi.SetupDiGetDevicePropertyW(h, ctypes.byref(data), ctypes.byref(key),
                                              ctypes.byref(kind), buf, need.value, None, 0):
        return ""
    if kind.value != DEVPROP_TYPE_STRING:
        return ""
    return buf.raw.decode("utf-16-le", errors="replace").split("\x00")[0].strip()


def _parent(devinst: int) -> str:
    parent = wintypes.DWORD()
    if cfgmgr32.CM_Get_Parent(ctypes.byref(parent), devinst, 0) != CR_SUCCESS:
        return ""
    buf = ctypes.create_unicode_buffer(MAX_DEVICE_ID_LEN + 1)
    if cfgmgr32.CM_Get_Device_IDW(parent.value, buf, len(buf), 0) != CR_SUCCESS:
        return ""
    return buf.value


def device_nodes() -> list[dict]:
    """Every present device: {"id", "parent", "compatible", "class_guid", "service", "name"}."""
    h = setupapi.SetupDiGetClassDevsW(None, None, None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
    if h in (None, INVALID_HANDLE):
        raise _fail("SetupDiGetClassDevs")
    nodes = []
    try:
        index = 0
        while True:
            data = SP_DEVINFO_DATA()
            data.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not setupapi.SetupDiEnumDeviceInfo(h, index, ctypes.byref(data)):
                if ctypes.get_last_error() == ERROR_NO_MORE_ITEMS:
                    break
                raise _fail("SetupDiEnumDeviceInfo")
            index += 1
            instance = _info(h, data)
            if not instance:
                continue
            name = (_bus_name(h, data) if instance.upper().startswith("USB\\") else "") or \
                next(iter(_property(h, data, SPDRP_FRIENDLYNAME)), "") or \
                next(iter(_property(h, data, SPDRP_DEVICEDESC)), "")
            nodes.append({
                "id": instance,
                "parent": _parent(data.DevInst),
                "compatible": _property(h, data, SPDRP_COMPATIBLEIDS),
                "class_guid": next(iter(_property(h, data, SPDRP_CLASSGUID)), "").lower(),
                "service": next(iter(_property(h, data, SPDRP_SERVICE)), ""),
                "name": name,
            })
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(h)
    return nodes


def _ioctl(path: str, code: int, out) -> bool:
    handle = kernel32.CreateFileW(path, 0, FILE_SHARE_READ_WRITE, None, OPEN_EXISTING, 0, None)
    if handle in (None, INVALID_HANDLE):
        return False
    try:
        got = wintypes.DWORD()
        return bool(kernel32.DeviceIoControl(handle, code, None, 0, ctypes.byref(out),
                                             ctypes.sizeof(out), ctypes.byref(got), None))
    finally:
        kernel32.CloseHandle(handle)


def boot_disks() -> set[str] | None:
    """The instance ids of the disks that hold the Windows volume (%SystemDrive%, normally C:),
    or None when that can't be told (then usb.windows_devices offers no storage at all)."""
    drive = os.environ.get("SystemDrive", "C:").rstrip("\\")
    extents = VOLUME_DISK_EXTENTS()
    if not _ioctl(f"\\\\.\\{drive}", IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, extents):
        return None
    numbers = {extents.Extents[i].DiskNumber
               for i in range(min(extents.NumberOfDiskExtents, len(extents.Extents)))}
    disk = guid(GUID_DEVINTERFACE_DISK)
    h = setupapi.SetupDiGetClassDevsW(ctypes.byref(disk), None, None,
                                      DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if h in (None, INVALID_HANDLE):
        return None
    found: set[str] = set()
    seen = set()
    try:
        index = 0
        while True:
            iface = SP_DEVICE_INTERFACE_DATA()
            iface.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(disk), index,
                                                        ctypes.byref(iface)):
                break
            index += 1
            need = wintypes.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(iface), None, 0,
                                                      ctypes.byref(need), None)
            if not need.value:
                return None
            detail = ctypes.create_string_buffer(need.value)
            # SP_DEVICE_INTERFACE_DETAIL_DATA_W's cbSize: the fixed part, padded (8 on 64-bit)
            ctypes.c_uint32.from_buffer(detail).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            data = SP_DEVINFO_DATA()
            data.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(iface), detail,
                                                             need.value, None, ctypes.byref(data)):
                return None
            path = ctypes.wstring_at(ctypes.addressof(detail) + 4)
            number = STORAGE_DEVICE_NUMBER()
            if not _ioctl(path, IOCTL_STORAGE_GET_DEVICE_NUMBER, number):
                return None  # a disk we can't place could be the Windows one
            seen.add(number.DeviceNumber)
            if number.DeviceNumber in numbers:
                found.add(_info(h, data))
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(h)
    # every disk of the Windows volume must have been seen, or it is not known which it is
    return found if numbers <= seen and "" not in found else None


# --- usbipd-win (W1b: a device lent without Zadig): the user installs it, never the kit
USBIPD_TIMEOUT = 10
# how many enabled firewall rules are named "usbipd" (its installer's): a number in any language
USBIPD_RULE_QUERY = ("(Get-NetFirewallRule -DisplayName usbipd -ErrorAction SilentlyContinue"
                     " | Where-Object Enabled -eq True | Measure-Object).Count")


def usbipd_exe() -> str | None:
    """usbipd-win's command line program, when it is installed (its installer puts it on PATH
    and in Program Files\\usbipd-win)."""
    found = shutil.which("usbipd")
    if found:
        return found
    path = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "usbipd-win",
                        "usbipd.exe")
    return path if os.path.isfile(path) else None


def usbipd_listing() -> str | None:
    """What `usbipd list` says (no administrator rights needed); None when usbipd-win is not
    installed or did not answer. Only its ASCII columns are used (busid, VID:PID, state), so
    the console code page of the device names does not matter."""
    exe = usbipd_exe()
    if not exe:
        return None
    try:
        done = subprocess.run([exe, "list"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=USBIPD_TIMEOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 and "Connected:" in done.stdout else None


def usbipd_firewall_open() -> bool | None:
    """Whether usbipd-win's firewall rule ("usbipd", its installer's: TCP 3240 for the local
    subnets) is on, which lets other computers take a shared device; None when it can't be
    told. PowerShell's Get-NetFirewallRule answers True/False in any Windows language."""
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", USBIPD_RULE_QUERY],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=USBIPD_TIMEOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    text = done.stdout.strip()
    return (text != "0") if done.returncode == 0 and text.isdigit() else None
