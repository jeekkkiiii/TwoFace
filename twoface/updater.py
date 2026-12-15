"""Keeps TwoFace up to date: at launch, gets the newest version from GitHub and installs it.

What it never touches: your settings (config.toml), your emotes, the access token, the log and the
Python setup in .venv. Only TwoFace's own files are replaced, and files a newer version no longer has
are removed. A folder that is a git checkout is left alone: update that one with `git pull`.

Uses only Python's standard library, so it works even when an update needs new packages.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath

from .config import ROOT

log = logging.getLogger("twoface.update")

STATE = ROOT / ".twoface-version"  # the version installed: commit, its message, and its files
# Never replaced or removed by an update: yours, or made on this PC.
KEEP_FILES = {"config.toml", "access_token.txt", "twoface.log", ".twoface-version", "twoface_state.json"}
KEEP_DIRS = {".venv", "emotes", ".git", "__pycache__"}
JUST_UPDATED = "TWOFACE_UPDATED"  # set for the restarted TwoFace: say what changed, don't check again
RESTARTED = "TWOFACE_RESTARTED"  # "settings": restarted from the Settings page (keep the window, skip the update check)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _get(url: str, timeout: float, accept: str = "") -> bytes:
    headers = {"User-Agent": "TwoFace-updater"}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return r.read()


def installed() -> str:
    """The version running, for the control panel: a short commit id, or "" when it's not known
    (a ZIP that hasn't updated itself yet). A git checkout says which commit it's on."""
    return (str(_state().get("sha", "")) or _git_commit())[:7]


def _git_commit() -> str:
    """The commit a git checkout is on, read from .git directly (git itself may not be installed), or ""."""
    git = ROOT / ".git"
    try:
        head = (git / "HEAD").read_text("utf-8").strip()
        if not head.startswith("ref:"):
            return head  # a detached checkout: HEAD is the commit
        ref = head[4:].strip()
        if (git / ref).is_file():
            return (git / ref).read_text("utf-8").strip()
        for line in (git / "packed-refs").read_text("utf-8").splitlines():  # after `git gc`
            sha, _, name = line.partition(" ")
            if name.strip() == ref:
                return sha
    except OSError:
        pass
    return ""


def _state() -> dict:
    try:
        data = json.loads(STATE.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _kept(rel: PurePosixPath) -> bool:
    return (len(rel.parts) == 1 and rel.name in KEEP_FILES) or any(p in KEEP_DIRS for p in rel.parts)


def latest(repo: str, branch: str) -> tuple[str, str]:
    """(commit id, first line of its message) of the newest version on GitHub."""
    data = json.loads(_get(f"https://api.github.com/repos/{repo}/commits/{branch}", 6,
                           "application/vnd.github+json"))
    return str(data["sha"]), str(data["commit"]["message"]).splitlines()[0][:200]


def update(cfg, force: bool = False) -> bool:
    """Checks GitHub and installs a newer version. True when one was installed (TwoFace must restart).
    Never raises: offline, GitHub down or anything else unexpected just means no update this time."""
    if os.environ.get(JUST_UPDATED):
        return False
    if (ROOT / ".git").exists():
        log.info("Not updating by itself: this TwoFace folder was set up with git. Update it with `git pull`.")
        _sync_requirements()  # after a `git pull`: the packages it needs, which only start.bat would install
        return False
    _swap_pending_batch()
    auto = bool(cfg.updates.auto)
    repo, branch = str(cfg.updates.repo).strip(), str(cfg.updates.branch).strip() or "main"
    if not repo:
        return False
    try:
        sha, message = latest(repo, branch)
    except Exception as e:
        log.info("Couldn't check for updates (%s). Starting the version you have.", e)
        return False
    if _state().get("sha") == sha:
        return False
    if not auto and not force:
        log.info("A TwoFace update is available: %s. Start TwoFace with --update to install it, "
                 "or set updates.auto = true in config.toml.", message)
        return False
    log.info("Updating TwoFace to the newest version: %s", message)
    try:
        _install(repo, sha, message)
    except Exception as e:
        log.warning("Couldn't update TwoFace (%s). Starting the version you have.", e)
        return False
    return True


def _install(repo: str, sha: str, message: str) -> None:
    data = _get(f"https://github.com/{repo}/archive/{sha}.zip", 60)
    files: dict[PurePosixPath, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            parts = PurePosixPath(info.filename).parts
            rel = PurePosixPath(*parts[1:]) if len(parts) > 1 else None  # inside the "twoface-<id>/" folder
            if rel is None or rel.is_absolute() or ".." in rel.parts or "\\" in info.filename or _kept(rel):
                continue
            files[rel] = z.read(info)
    if PurePosixPath("twoface/__main__.py") not in files:
        raise RuntimeError("the download doesn't look like TwoFace")

    # New packages first: if they can't be installed, nothing is replaced and the old version still works.
    reqs = files.get(PurePosixPath("requirements.txt"))
    if reqs is not None:
        _install_requirements(reqs)

    old = {PurePosixPath(f) for f in _state().get("files") or []}
    for rel, content in files.items():
        path = ROOT.joinpath(*rel.parts)
        if rel == BATCH and _batch_running():
            # Windows reads a running .bat file bit by bit: changing it now would make it run garbage.
            # The new one waits next to it and is swapped in at the next launch.
            if not (path.is_file() and _same(path, content)):
                PENDING_BATCH.write_bytes(content)
            continue
        if path.is_file() and _same(path, content):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".update-tmp")
        tmp.write_bytes(content)
        os.replace(tmp, path)
    for rel in old - set(files):  # gone from the new version
        if not _kept(rel) and ".." not in rel.parts and not rel.is_absolute():
            ROOT.joinpath(*rel.parts).unlink(missing_ok=True)

    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps({"sha": sha, "message": message, "files": sorted(map(str, files))}, indent=1), "utf-8")
    os.replace(tmp, STATE)
    log.info("TwoFace is up to date (%s).", sha[:7])


BATCH = PurePosixPath("start.bat")
PENDING_BATCH = ROOT / "start.bat.new"


def _batch_running() -> bool:
    """start.bat may still be running: TwoFace runs in its window (start.bat --console, --demo...).
    Started from the desktop icon, or by start.bat without options, start.bat has already finished."""
    return sys.platform == "win32" and sys.stdout is not None and sys.stdout.isatty()


def _swap_pending_batch() -> None:
    if PENDING_BATCH.is_file() and not _batch_running():
        try:
            os.replace(PENDING_BATCH, ROOT / "start.bat")
        except OSError:
            pass


def _same(path: Path, content: bytes) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(content).digest()
    except OSError:
        return False


def _sync_requirements() -> None:
    """A git copy started from the desktop icon skips start.bat, so after a `git pull` the packages the new
    requirements.txt needs are installed here. Never raises: TwoFace starts either way."""
    try:
        _install_requirements((ROOT / "requirements.txt").read_bytes(), quiet=True)
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't install the packages TwoFace needs (%s). Run start.bat once to install them.", e)


def _install_requirements(reqs: bytes, quiet: bool = False) -> None:
    """Installs what the new version needs, like start.bat does: only when requirements.txt changed."""
    marker = Path(sys.prefix) / "requirements.txt"  # start.bat / start.sh keep a copy inside .venv
    if not marker.exists():
        if not quiet:
            log.info("Can't install packages here (TwoFace wasn't set up by start.bat or start.sh); skipping that.")
        return
    if marker.read_bytes() == reqs:
        return
    log.info("TwoFace needs new packages: installing them. This can take a few minutes...")
    _notice("TwoFace is updating and installing new parts. This can take a few minutes.\n\n"
            "TwoFace opens by itself when it's done.")
    exe = Path(sys.executable)
    python = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe  # pythonw can't show pip
    with tempfile.TemporaryDirectory() as d:
        req = Path(d) / "requirements.txt"
        req.write_bytes(reqs)
        r = subprocess.run([str(python), "-m", "pip", "install", "-r", str(req)], capture_output=True, text=True,
                           creationflags=NO_WINDOW)
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).strip().splitlines() or ["no details"]
        raise RuntimeError("installing packages failed: " + next((x for x in reversed(lines) if x.startswith("ERROR")),
                                                                  lines[-1])[:300])
    marker.write_bytes(reqs)  # so start.bat / start.sh don't install them again


def _notice(text: str) -> None:
    """A pop-up that doesn't wait, for when there's no terminal window to show progress in."""
    if sys.platform == "win32" and sys.stdout is not None and not sys.stdout.isatty():
        import ctypes

        threading.Thread(target=ctypes.windll.user32.MessageBoxW, args=(None, text, "TwoFace", 0x40),
                         daemon=True).start()


def restart_args(argv: list[str], drop_port: bool) -> list[str]:
    """The command-line options for the restarted TwoFace. drop_port: the port was changed in Settings, so an
    old --port mustn't override it."""
    if not drop_port:
        return list(argv)
    out, skip = [], False
    for arg in argv:
        if skip:
            skip = False
        elif arg == "--port":
            skip = True
        elif not arg.startswith("--port="):
            out.append(arg)
    return out


def restart_env(reason: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in (JUST_UPDATED, RESTARTED)}
    if reason == "settings":
        env[RESTARTED] = "settings"
    else:
        env[JUST_UPDATED] = _state().get("sha", "1")[:7] or "1"
    return env


def restart(reason: str = "update", drop_port: bool = False) -> None:
    """Starts TwoFace again in place of this one, with the same options: after an update, or from Settings."""
    env = restart_env(reason)
    args = [sys.executable, "-m", "twoface", *restart_args(sys.argv[1:], drop_port)]
    if sys.platform == "win32":
        # Windows can't swap the running program. Started from the desktop icon (no terminal), the new one just
        # takes over: waiting would leave every old TwoFace behind, still holding its memory.
        if PureWindowsPath(sys.executable).name.lower() == "pythonw.exe":
            subprocess.Popen(args, cwd=ROOT, env=env)
            sys.exit(0)
        # In a terminal: run the new one and wait, so the terminal window stays with it.
        sys.exit(subprocess.call(args, cwd=ROOT, env=env))
    os.chdir(ROOT)
    os.execve(sys.executable, args, env)


def announce() -> None:
    """After a restart for an update: says what's new, in the terminal and the control panel."""
    if os.environ.get(JUST_UPDATED):
        message = _state().get("message", "")
        log.info("TwoFace was updated to the newest version" + (f": {message}" if message else "."))
