"""The desktop shortcut the portable Windows build offers in Settings > General (the installer
makes it as it installs)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from editor_gui import desktop_shortcut, feedback, web
from editor_gui.main import KnxGuiApp

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="shortcuts are written on Windows only"
)


@pytest.mark.parametrize(
    ("installation", "offered"),
    [
        (feedback.WINDOWS_PORTABLE_X64, True),
        (feedback.WINDOWS_PORTABLE_X64_SOFTWARE_GL, True),
        (feedback.WINDOWS_PORTABLE_ARM64, True),
        (feedback.WINDOWS_INSTALLER_X64, False),
        (feedback.FROM_SOURCE, False),
        (feedback.LINUX_APPIMAGE, False),
        (feedback.HOME_ASSISTANT, False),
    ],
)
def test_only_the_portable_windows_build_offers_it(
    monkeypatch: pytest.MonkeyPatch, installation: str, offered: bool
) -> None:
    monkeypatch.setattr(feedback, "installation", lambda: installation)
    monkeypatch.setattr(web, "active_hub", None)
    assert desktop_shortcut.available() is offered


def test_the_browser_ui_does_not_offer_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feedback, "installation", lambda: feedback.WINDOWS_PORTABLE_X64)
    monkeypatch.setattr(web, "active_hub", object())
    assert not desktop_shortcut.available()


def test_the_shortcut_has_the_installers_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(desktop_shortcut, "desktop_dir", lambda: tmp_path)
    assert desktop_shortcut.shortcut_path() == tmp_path / "XKNX Editor.lnk"


@windows_only
def test_the_desktop_is_the_one_the_shell_knows() -> None:
    assert desktop_shortcut.desktop_dir().is_dir()


@windows_only
def test_put_on_the_desktop_and_taken_away(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    program = tmp_path / "XKNX Editor" / "XKNX-Editor.exe"
    program.parent.mkdir()
    program.write_bytes(b"")
    monkeypatch.setattr(desktop_shortcut, "desktop_dir", lambda: desktop)
    assert not desktop_shortcut.exists()

    desktop_shortcut.set_present(True, program)

    assert desktop_shortcut.exists()
    data = (desktop / "XKNX Editor.lnk").read_bytes()
    # A shell link: its header size and the ShellLink CLSID.
    assert data[:4] == b"\x4c\x00\x00\x00"
    assert data[4:20] == bytes.fromhex("0114020000000000c000000000000046")
    # The working directory and the icon are kept as UTF-16 strings.
    assert str(program.parent).encode("utf-16-le") in data
    assert str(program).encode("utf-16-le") in data

    desktop_shortcut.set_present(False)

    assert not desktop_shortcut.exists()


def test_taking_away_a_shortcut_that_is_not_there(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(desktop_shortcut, "desktop_dir", lambda: tmp_path)
    desktop_shortcut.set_present(False)
    assert not desktop_shortcut.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows writes shortcuts")
def test_other_systems_write_no_shortcut(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        desktop_shortcut.write_shortcut(tmp_path / "x.lnk", tmp_path / "program")


def _app(toasts: list[str]) -> SimpleNamespace:
    return SimpleNamespace(
        _log=SimpleNamespace(error=lambda *_args, **_kwargs: None),
        _flash_toast=toasts.append,
    )


def test_a_failure_is_said_in_a_toast(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_present: bool) -> None:
        raise OSError("access denied")

    monkeypatch.setattr(desktop_shortcut, "available", lambda: True)
    monkeypatch.setattr(desktop_shortcut, "set_present", fail)
    toasts: list[str] = []

    KnxGuiApp._set_desktop_shortcut(_app(toasts), True)  # type: ignore[arg-type]

    assert len(toasts) == 1
    assert "access denied" in toasts[0]


def test_the_setting_changes_the_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    changes: list[bool] = []
    monkeypatch.setattr(desktop_shortcut, "available", lambda: True)
    monkeypatch.setattr(desktop_shortcut, "set_present", changes.append)
    toasts: list[str] = []

    KnxGuiApp._set_desktop_shortcut(_app(toasts), True)  # type: ignore[arg-type]
    KnxGuiApp._set_desktop_shortcut(_app(toasts), False)  # type: ignore[arg-type]

    assert changes == [True, False]
    assert toasts == []


def test_mcp_cannot_set_it_where_it_is_not_offered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(desktop_shortcut, "available", lambda: False)
    with pytest.raises(ValueError, match="portable"):
        KnxGuiApp._set_desktop_shortcut(_app([]), True)  # type: ignore[arg-type]
