"""TwoFace as a desktop app: the control panel in its own window, a desktop icon, no terminal window."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from .config import ROOT

ICON = ROOT / "twoface" / "static" / "icon.ico"
LOG_FILE = ROOT / "twoface.log"  # what the terminal window would show, when there isn't one
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def panel_url(cfg) -> str:
    host = str(cfg.server.host)
    if host in ("0.0.0.0", "::", "localhost", "127.0.0.1", ""):
        host = "127.0.0.1"
    return f"http://{host}:{int(cfg.server.port)}/panel"


def already_running(cfg) -> bool:
    """True if a TwoFace already answers on this port (say, the icon was clicked twice)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # straight to this PC, never a proxy
    try:
        from .server import access_token

        token = access_token(cfg)
        with opener.open(panel_url(cfg) + (f"?token={token}" if token else ""), timeout=1.5) as r:
            return b"TwoFace" in r.read(4000)
    except Exception:
        return False


def find_browser() -> str | None:
    """A browser that can show a page as its own app window: Edge (on every Windows PC) or Chrome."""
    if os.environ.get("TWOFACE_BROWSER"):
        return os.environ["TWOFACE_BROWSER"]
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for root in roots:
                if root and (Path(root) / rel).exists():
                    return str(Path(root) / rel)
        return None
    if sys.platform == "darwin":
        for app in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"):
            exe = Path(f"/Applications/{app}.app/Contents/MacOS/{app}")
            if exe.exists():
                return str(exe)
        return None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        if found := shutil.which(name):
            return found
    return None


def open_window(url: str) -> None:
    """Shows the control panel in its own window, without tabs or an address bar."""
    exe = find_browser()
    if exe:
        try:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1280,900"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            return
        except OSError:
            pass
    webbrowser.open(url)  # no Edge or Chrome: a normal browser tab does the same job


def tell(message: str, windowed: bool) -> None:
    """Shows a message: in the terminal, or in a pop-up when there's no terminal."""
    print(message)
    if windowed and sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "TwoFace", 0x30)  # with a warning sign


def write_to_log_file() -> None:
    """Started from the desktop icon there's no terminal: what it would show goes to twoface.log.
    The previous run's log is kept as twoface.log.1, so a restart (Settings or an update) doesn't wipe it."""
    mode = "w"
    for _ in range(10):  # Windows: the TwoFace this one replaces may still have it open for a moment
        try:
            if LOG_FILE.exists():
                os.replace(LOG_FILE, LOG_FILE.with_name(LOG_FILE.name + ".1"))
            break
        except OSError:
            time.sleep(0.3)
    else:
        mode = "a"  # still can't: add to it rather than wipe it
    f = open(LOG_FILE, mode, encoding="utf-8", errors="replace", buffering=1)
    sys.stdout = sys.stderr = f


def _ps(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"  # a PowerShell string, taken as is


def shortcut_script(pythonw: Path) -> str:
    return "; ".join([
        "$desk = [Environment]::GetFolderPath('Desktop')",
        "$path = Join-Path $desk 'TwoFace.lnk'",
        # The icon from before the app was called TwoFace.
        "$old = Join-Path $desk 'Fake Chat.lnk'",
        "if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old }",
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($path)",
        f"$s.TargetPath = {_ps(pythonw)}",
        "$s.Arguments = '-m twoface --app'",
        f"$s.WorkingDirectory = {_ps(ROOT)}",
        f"$s.IconLocation = {_ps(f'{ICON},0')}",
        "$s.Description = 'TwoFace for OBS'",
        "$s.Save()",
        "Write-Output $path",
    ])


def make_shortcut() -> str:
    """Puts a TwoFace icon on the Windows desktop (or updates it). Returns what happened."""
    if sys.platform != "win32":
        return "The desktop icon is made on Windows only. Start TwoFace with ./start.sh --app instead."
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", shortcut_script(pythonw)],
                           capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"Couldn't put the TwoFace icon on your desktop ({e}). start.bat still works."
    if r.returncode != 0 or not r.stdout.strip():
        return f"Couldn't put the TwoFace icon on your desktop ({r.stderr.strip()[:300]}). start.bat still works."
    return f"TwoFace is on your desktop: {r.stdout.strip()}"
