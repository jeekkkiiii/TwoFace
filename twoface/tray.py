"""Desktop app on Windows: minimising the TwoFace window puts it in the system tray (by the clock).

The window is an Edge or Chrome app window, so TwoFace can't change its minimise button. Instead it watches
for the window being minimised and then hides it from the taskbar. The window stays open while it's hidden,
so chat keeps going. Clicking the tray icon brings it back; the icon's menu can also quit TwoFace.
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Callable

from .config import ROOT

log = logging.getLogger("twoface")
TITLE = "TwoFace"  # what the control panel calls itself in its own window (panel.html, ?app=1)
CLASS = "Chrome_WidgetWin_1"  # Edge's and Chrome's windows
ICON = ROOT / "twoface" / "static" / "icon.png"
POLL = 0.25  # seconds between looks at the window

SW_HIDE, SW_RESTORE = 0, 9
WM_CLOSE = 0x0010


class _Win32:
    """The few Windows calls the tray needs."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        self.EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes = (self.EnumProc, wintypes.LPARAM)
        for name in ("IsWindow", "IsWindowVisible", "IsIconic", "SetForegroundWindow"):
            getattr(u, name).argtypes = (wintypes.HWND,)
            getattr(u, name).restype = wintypes.BOOL
        u.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        u.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        u.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        u.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        self.u = u

    def _text(self, fn, hwnd) -> str:
        buf = self.ctypes.create_unicode_buffer(256)
        fn(hwnd, buf, 256)
        return buf.value

    def twoface_windows(self) -> list[int]:
        """TwoFace's open, visible app windows. A normal browser window's title ends in the browser's name,
        so a TwoFace tab in your browser is never one of them."""
        found: list[int] = []

        def check(hwnd, _):
            if (self.u.IsWindowVisible(hwnd) and self._text(self.u.GetWindowTextW, hwnd) == TITLE
                    and self._text(self.u.GetClassNameW, hwnd) == CLASS):
                found.append(hwnd)
            return True

        self.u.EnumWindows(self.EnumProc(check), 0)
        return found

    def exists(self, hwnd) -> bool:
        return bool(self.u.IsWindow(hwnd))

    def minimised(self, hwnd) -> bool:
        return bool(self.u.IsIconic(hwnd))

    def hide(self, hwnd) -> None:
        self.u.ShowWindow(hwnd, SW_HIDE)

    def show(self, hwnd) -> None:
        self.u.ShowWindow(hwnd, SW_RESTORE)
        self.u.SetForegroundWindow(hwnd)

    def close(self, hwnd) -> None:
        self.u.PostMessageW(hwnd, WM_CLOSE, 0, 0)


class Tray:
    """The tray icon, and the watcher that sends a minimised TwoFace window there."""

    def __init__(self, open_window: Callable[[], None], quit_twoface: Callable[[], None], win32=None):
        self.open_window = open_window  # no TwoFace window left to bring back: open a new one
        self.quit_twoface = quit_twoface
        self.win = win32
        self.hidden: set[int] = set()  # windows in the tray
        self.icon = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    # -- the watcher --------------------------------------------------------------------------------------
    def check(self) -> None:
        """One look: a minimised TwoFace window goes to the tray. Windows closed meanwhile are forgotten."""
        with self._lock:
            self.hidden = {h for h in self.hidden if self.win.exists(h)}
            for hwnd in self.win.twoface_windows():
                if self.win.minimised(hwnd):
                    self.win.hide(hwnd)
                    self.hidden.add(hwnd)

    def show(self) -> None:
        """Brings TwoFace's window back from the tray (or opens one, if there's none)."""
        with self._lock:
            hidden = [h for h in self.hidden if self.win.exists(h)]
            self.hidden.clear()
            for hwnd in hidden:
                self.win.show(hwnd)
            visible = self.win.twoface_windows()
            for hwnd in visible:
                if hwnd not in hidden:
                    self.win.show(hwnd)  # minimised or behind other windows: bring it to the front
        if not hidden and not visible:
            self.open_window()

    def quit(self) -> None:
        """Quit from the tray menu: TwoFace stops and its windows close."""
        with self._lock:
            for hwnd in set(self.hidden) | set(self.win.twoface_windows()):
                self.win.close(hwnd)
            self.hidden.clear()
        self.quit_twoface()

    def _watch(self) -> None:
        while not self._stop.wait(POLL):
            try:
                self.check()
            except Exception:  # noqa: BLE001  never worth stopping TwoFace over
                log.debug("Tray watcher", exc_info=True)

    # -- start and stop -----------------------------------------------------------------------------------
    def start(self) -> bool:
        """Puts TwoFace in the tray. False if it can't here (not Windows, or pystray isn't installed)."""
        if sys.platform != "win32":
            return False
        try:
            import pystray
            from PIL import Image

            self.win = self.win or _Win32()
            menu = pystray.Menu(pystray.MenuItem("Show TwoFace", lambda: self.show(), default=True),
                                pystray.MenuItem("Quit TwoFace", lambda: self.quit()))
            self.icon = pystray.Icon("TwoFace", Image.open(ICON), "TwoFace", menu)
        except Exception as e:  # noqa: BLE001
            log.warning("No tray icon (%s): minimising TwoFace keeps it on the taskbar.", e)
            return False
        threading.Thread(target=self.icon.run, name="tray-icon", daemon=True).start()
        threading.Thread(target=self._watch, name="tray-watch", daemon=True).start()
        return True

    def stop(self) -> None:
        """TwoFace is stopping: the tray icon goes, and a window still in the tray comes back rather than
        staying open where you can't see it."""
        self._stop.set()
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                log.debug("Tray icon didn't stop cleanly", exc_info=True)
        with self._lock:
            for hwnd in self.hidden:
                if self.win.exists(hwnd):
                    self.win.show(hwnd)
            self.hidden.clear()
