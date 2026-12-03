"""A desktop shortcut to the portable Windows build, as the installer's "desktopicon" task makes.

The installer offers the shortcut as it installs; the portable ZIP has no installer, so the
Settings window offers it instead (Settings > General). The shortcut has the installer's name, so
an installation done later replaces it instead of adding a second one. Windows only: the shell's
own COM objects (``IShellLinkW``, ``IPersistFile``) write it through ``ctypes``, with no further
dependency, and the desktop is the one the shell knows (also when it is moved, e.g. to OneDrive).
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import Any

from editor_gui import feedback, web

# The installer's AppName (packaging/windows/xknx-editor.iss), the name of its shortcut.
SHORTCUT_NAME = "XKNX Editor.lnk"

_PORTABLE = frozenset(
    {
        feedback.WINDOWS_PORTABLE_X64,
        feedback.WINDOWS_PORTABLE_X64_SOFTWARE_GL,
        feedback.WINDOWS_PORTABLE_ARM64,
    }
)


def available() -> bool:
    """Whether the editor offers the shortcut: the portable Windows build, in its own window."""
    return web.active_hub is None and feedback.installation() in _PORTABLE


def desktop_dir() -> Path:
    """The user's desktop folder, as the shell knows it (FOLDERID_Desktop)."""
    if sys.platform != "win32":
        return Path.home() / "Desktop"
    folder = _Guid("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")
    buffer = ctypes.c_wchar_p()
    shell32: Any = ctypes.windll.shell32  # type: ignore[attr-defined]
    ole32: Any = ctypes.windll.ole32  # type: ignore[attr-defined]
    result = shell32.SHGetKnownFolderPath(
        ctypes.byref(folder), 0, None, ctypes.byref(buffer)
    )
    try:
        if result != 0 or buffer.value is None:
            raise OSError(f"SHGetKnownFolderPath failed (0x{result & 0xFFFFFFFF:08X})")
        return Path(buffer.value)
    finally:
        ole32.CoTaskMemFree(buffer)


def shortcut_path() -> Path:
    return desktop_dir() / SHORTCUT_NAME


def exists() -> bool:
    """Whether the desktop has the shortcut (by its name, as the installer's uninstaller finds it)."""
    try:
        return shortcut_path().is_file()
    except OSError:
        return False


def set_present(present: bool, target: Path | None = None) -> None:
    """Put the shortcut on the desktop (to ``target``, the running program by default) or take it
    away. Raises OSError when it cannot."""
    path = shortcut_path()
    if not present:
        path.unlink(missing_ok=True)
        return
    exe = target if target is not None else Path(sys.executable)
    write_shortcut(path, exe)


def write_shortcut(path: Path, target: Path, arguments: str = "") -> None:
    """Write a Windows shortcut at ``path`` to ``target``: its folder the working directory, its
    icon the program's own. Raises OSError when the shell cannot."""
    if sys.platform != "win32":
        raise OSError("Shortcuts are written on Windows only")
    ole32: Any = ctypes.windll.ole32  # type: ignore[attr-defined]
    # COINIT_APARTMENTTHREADED; S_FALSE (1) when this thread has COM already, and a thread in the
    # other model (RPC_E_CHANGED_MODE) can still create the in-process shell objects.
    initialized = ole32.CoInitializeEx(None, 0x2) in (0, 1)
    try:
        link = _create(ole32, "{00021401-0000-0000-C000-000000000046}", _IID_SHELL_LINK)
        try:
            _call(link, _SET_PATH, str(target))
            _call(link, _SET_WORKING_DIRECTORY, str(target.parent))
            _call(link, _SET_ARGUMENTS, arguments)
            _call_icon(link, str(target), 0)
            persist = _query(link, _IID_PERSIST_FILE)
            try:
                _call_save(persist, str(path))
            finally:
                _release(persist)
        finally:
            _release(link)
    finally:
        if initialized:
            ole32.CoUninitialize()


class _Guid(ctypes.Structure):
    _fields_ = (
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    )

    def __init__(self, text: str) -> None:
        super().__init__()
        ole32: Any = ctypes.windll.ole32  # type: ignore[attr-defined]
        result = ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(self))
        if result != 0:
            raise OSError(f"Invalid GUID {text}")


_IID_SHELL_LINK = "{000214F9-0000-0000-C000-000000000046}"
_IID_PERSIST_FILE = "{0000010B-0000-0000-C000-000000000046}"

# Vtable slots: IUnknown takes 0-2. IShellLinkW: SetDescription 7, SetWorkingDirectory 9,
# SetArguments 11, SetIconLocation 17, SetPath 20. IPersistFile (after IPersist's GetClassID 3):
# IsDirty 4, Load 5, Save 6.
_QUERY_INTERFACE = 0
_RELEASE = 2
_SET_WORKING_DIRECTORY = 9
_SET_ARGUMENTS = 11
_SET_ICON_LOCATION = 17
_SET_PATH = 20
_SAVE = 6


def _method(obj: ctypes.c_void_p, slot: int, *argtypes: Any) -> Any:
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)  # type: ignore[attr-defined]
    return prototype(vtable[slot])


def _check(result: int, what: str) -> None:
    if result < 0:
        raise OSError(f"{what} failed (0x{result & 0xFFFFFFFF:08X})")


def _create(ole32: Any, clsid: str, iid: str) -> ctypes.c_void_p:
    obj = ctypes.c_void_p()
    # CLSCTX_INPROC_SERVER
    result = ole32.CoCreateInstance(
        ctypes.byref(_Guid(clsid)),
        None,
        0x1,
        ctypes.byref(_Guid(iid)),
        ctypes.byref(obj),
    )
    _check(result, "CoCreateInstance")
    return obj


def _query(obj: ctypes.c_void_p, iid: str) -> ctypes.c_void_p:
    other = ctypes.c_void_p()
    query = _method(obj, _QUERY_INTERFACE, ctypes.c_void_p, ctypes.c_void_p)
    _check(query(obj, ctypes.byref(_Guid(iid)), ctypes.byref(other)), "QueryInterface")
    return other


def _release(obj: ctypes.c_void_p) -> None:
    _method(obj, _RELEASE)(obj)


def _call(obj: ctypes.c_void_p, slot: int, text: str) -> None:
    _check(_method(obj, slot, ctypes.c_wchar_p)(obj, text), f"IShellLinkW slot {slot}")


def _call_icon(obj: ctypes.c_void_p, path: str, index: int) -> None:
    method = _method(obj, _SET_ICON_LOCATION, ctypes.c_wchar_p, ctypes.c_int)
    _check(method(obj, path, index), "SetIconLocation")


def _call_save(obj: ctypes.c_void_p, path: str) -> None:
    method = _method(obj, _SAVE, ctypes.c_wchar_p, ctypes.c_int)
    _check(method(obj, path, 1), "IPersistFile.Save")
