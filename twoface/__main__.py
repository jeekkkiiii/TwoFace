"""Start TwoFace:  python -m twoface   (add --demo to try it without Claude, --app for its own window)."""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.exit("TwoFace needs Python 3.11 or newer. Get it from https://www.python.org/downloads/")

import argparse
import asyncio
import logging
import os
import time
from dataclasses import dataclass

from aiohttp import web

from . import config as config_mod
from . import desktop, updater
from .brain import ClaudeBrain, DemoBrain
from .director import Director
from .screen import make_grabber
from .sysstats import SystemStats
from .emotes import EmoteStore
from .server import Hub, PanelLog, access_token, make_app
from .viewers import build_roster

log = logging.getLogger("twoface")
WINDOW_GRACE = 4  # seconds after the window closes, in case it was only reloading
REOPEN_AFTER = 15  # after a restart from Settings: open a window if the old one hasn't come back by then


def app_url(cfg) -> str:
    """The control panel's address for TwoFace's own window. v= changes every time, so the window always
    loads the page fresh: a copy it saved from an older version can never be shown after an update."""
    return (desktop.panel_url(cfg) + f"?app=1&v={int(time.time())}"
            + (f"&token={access_token(cfg)}" if access_token(cfg) else ""))


class CantStart(Exception):
    pass


@dataclass
class Restart:
    """amain's answer after Save & restart: TwoFace starts again with the new settings."""
    new_port: int | None  # the port changed in Settings (an old --port mustn't override it), or None


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="twoface", description="An AI chat audience for your OBS stream.")
    p.add_argument("--config", help="path to a config file (default: config.toml next to this app)")
    p.add_argument("--demo", action="store_true", help="canned messages instead of Claude (free, for testing)")
    p.add_argument("--app", action="store_true",
                   help="open the control panel in its own window; closing it stops TwoFace")
    p.add_argument("--console", action="store_true", help="run in this terminal window (start.bat does the rest)")
    p.add_argument("--make-shortcut", action="store_true", help="put a TwoFace icon on the Windows desktop and exit")
    p.add_argument("--list-mics", action="store_true", help="list microphones and exit")
    p.add_argument("--port", type=int, help="override server.port")
    p.add_argument("--verbose", action="store_true", help="more logging")
    p.add_argument("--update", action="store_true", help="install the newest version now, even if updates.auto is off")
    p.add_argument("--no-update", action="store_true", help="don't check for a newer version this time")
    return p.parse_args(argv)


def lower_priority() -> None:
    """Runs TwoFace (and the Claude Code it starts) below normal priority, so when the PC is busy your game
    and OBS get the CPU first. Chat may answer a moment later then; your stream won't stutter for it."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            BELOW_NORMAL_PRIORITY_CLASS = 0x4000
            # The types must be declared: by default ctypes passes this process's handle as a 32-bit number,
            # which 64-bit Windows rejects. use_last_error so a failure says why (not just "0").
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            kernel32.SetPriorityClass.restype = wintypes.BOOL
            if not kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            import os

            os.nice(5)
        log.info("Running at lower priority, so your game and OBS go first (performance.game_first).")
    except Exception as e:
        log.warning("Couldn't lower TwoFace's priority (%s).", e)


async def amain(args, cfg, cfg_path, windowed: bool = False) -> Restart | None:
    """Runs TwoFace until it's stopped. Returns a Restart after Save & restart, else None."""
    from .mods import team_of

    roster = build_roster(int(cfg.viewers.count), int(cfg.viewers.seed), cfg.viewers.regulars, team_of(cfg))
    emotes = EmoteStore()
    connection = str(cfg.claude.connection).lower()
    if args.demo:
        brain = DemoBrain(cfg, roster)
    elif connection == "api":
        brain = ClaudeBrain(cfg, roster, emotes.prompt_names())
    else:
        from .subscription import SubscriptionBrain

        brain = SubscriptionBrain(cfg, roster, emotes.prompt_names())
    grabber = make_grabber(cfg)
    hub = Hub()
    loop = asyncio.get_running_loop()
    panel_log = PanelLog(hub, loop)
    logging.getLogger().addHandler(panel_log)
    updater.announce()  # just updated: say what's new in the control panel too
    restarted = getattr(args, "restarted", False)
    if restarted:
        log.info("Restarted with your new settings.")
    director = Director(cfg, roster, brain, grabber, hub, emotes)
    director_ref = {"director": director}
    voice_ref: dict = {}

    app = make_app(cfg, hub, director_ref, voice_ref, emotes, cfg_path=cfg_path)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    host, port = str(cfg.server.host), int(cfg.server.port)
    try:
        await web.TCPSite(runner, host, port).start()
    except OSError as e:
        await runner.cleanup()
        logging.getLogger().removeHandler(panel_log)
        if args.app:
            # Clicked twice? The first TwoFace may still be starting: show its window instead.
            for _ in range(20):
                if desktop.already_running(cfg):
                    desktop.open_window(app_url(cfg))
                    return
                await asyncio.sleep(0.5)
        raise CantStart(f"Couldn't start on port {port} ({e.strerror}). Is TwoFace already running? "
                        f"Otherwise pick another port: set server.port in config.toml, or start with --port.")

    engine = str(cfg.voice.engine).lower()
    if engine in ("whisper", "qwen3", "phonon", "cohere", "fluid"):
        from .voice import WhisperListener

        listener = WhisperListener(cfg, loop, director.on_speech)
        listener.start()
        voice_ref["listener"] = listener

    # Friends in your Discord call share your speech-to-text engine (your lines first). With the browser mic or
    # voice off there's none loaded, so Whisper is loaded for them the first time a friend talks.
    def get_transcriber():
        if "listener" in voice_ref:
            return voice_ref["listener"].transcriber
        if "friends_stt" not in voice_ref:
            from .voice import Transcriber

            voice_ref["friends_stt"] = Transcriber(cfg, loop, "whisper")
        return voice_ref["friends_stt"]

    from .discord_call import DiscordCall

    def remember_me(user_id: str) -> None:  # the first /silahkan in Discord: that's you, saved for next time
        if hub.saver is not None:
            hub.saver.queue({"discord.me": user_id})

    call = DiscordCall(cfg, director, get_transcriber, remember_me)
    director.call = call
    call.settings_changed()

    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    token = access_token(cfg)
    q = f"?token={token}" if token else ""
    print(f"""
  TwoFace is running  (settings: {cfg_path})
  Chat brain : {"demo (canned messages)" if args.demo else f"{cfg.claude.model} via " + ("API key" if connection == "api" else "your Claude subscription (Claude Code)")}
  Viewers    : {len(roster)}
  Screen     : {cfg.screen.mode}
  Voice      : {engine}

  1. In OBS add a Browser Source with this URL (width 420, height 800):
       http://{shown}:{port}/overlay{q}
  2. Open the control panel in your browser:
       http://{shown}:{port}/panel{q}
  3. Optional: chat and quick controls inside OBS. Docks > Custom Browser Docks, URL:
       http://{shown}:{port}/dock{q}
""" + ("  Closing the TwoFace window stops it. Minimising it puts it in the system tray.\n" if args.app else "  Press Ctrl+C to stop.\n"))
    if args.app and not restarted:
        desktop.open_window(app_url(cfg))

    async def reopen_window():
        # Restarted from Settings: the open window reconnects by itself. If it doesn't (it was closed, or
        # the port changed and it couldn't follow), open a new one.
        await asyncio.sleep(REOPEN_AFTER)
        if not hub.app_windows:
            desktop.open_window(app_url(cfg))
        await asyncio.Event().wait()  # runs until TwoFace stops

    async def status_pump():
        # Mic level and status for the control panel.
        while True:
            await asyncio.sleep(0.25)
            if not hub.panels:
                continue
            lst = voice_ref.get("listener")
            if lst is not None:
                await hub.to_panels({"type": "mic", "level": round(lst.level, 3),
                                     "speaking": lst.speaking, "status": lst.status})

    perf = {}  # the CPU and GPU reader, made when a control panel first opens

    async def perf_pump():
        # How busy the PC's CPU and GPU are, for the bars under Voice in the control panel.
        while True:
            await asyncio.sleep(1)
            if not hub.panels:
                continue
            try:
                if "stats" not in perf:
                    perf["stats"] = await asyncio.to_thread(SystemStats)
                    continue  # the first reading needs a second one to compare with
                await hub.to_panels(await asyncio.to_thread(perf["stats"].sample))
            except Exception as e:  # never worth stopping TwoFace over
                log.debug("CPU/GPU usage: %s", e)

    async def slow_status():
        while True:
            await asyncio.sleep(3)
            if hub.panels or hub.docks:
                await director.push_status()

    async def window_closed():
        # Desktop app: TwoFace stops when its window is closed (a reload just reconnects).
        while True:
            await asyncio.sleep(0.5)
            closed_at = hub.window_closed_at
            if closed_at and not hub.app_windows and time.time() - closed_at >= WINDOW_GRACE:
                log.info("The TwoFace window was closed, so TwoFace is stopping.")
                return

    # Desktop app on Windows: minimising the window sends it to the system tray; the tray icon brings it back.
    quit_requested = asyncio.Event()
    tray = None
    if args.app:
        from .tray import Tray

        tray = Tray(lambda: desktop.open_window(app_url(cfg)), lambda: loop.call_soon_threadsafe(quit_requested.set))
        if not tray.start():
            tray = None

    restart_wait = asyncio.create_task(hub.restart.wait())
    tasks = [asyncio.create_task(director.run()), asyncio.create_task(status_pump()),
             asyncio.create_task(slow_status()), asyncio.create_task(perf_pump()), restart_wait]
    if args.app and restarted:
        tasks.append(asyncio.create_task(reopen_window()))
    if bool(cfg.emotes.auto_download) and not emotes.downloaded:
        # First launch: fetch the Twitch, BTTV and 7TV emote pictures once (a few MB). After that they're on this PC.
        log.info("Downloading Twitch, BTTV and 7TV emotes for the first time...")
        tasks.append(asyncio.create_task(emotes.download()))
    if tray is not None:
        tasks.append(asyncio.create_task(quit_requested.wait()))  # Quit TwoFace, in the tray icon's menu
    closing = asyncio.create_task(window_closed()) if args.app else None
    try:
        done, _ = await asyncio.wait(tasks + ([closing] if closing else []), return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if t is not closing and t is not restart_wait and t.exception():
                raise t.exception()
        if restart_wait in done:
            await asyncio.sleep(0.3)  # let the "Restarting..." message reach the control panel
            return Restart(new_port=hub.restart_new_port)
    finally:
        if quit_requested.is_set():
            log.info("Quit from the tray icon, so TwoFace is stopping.")
        for t in tasks + ([closing] if closing else []):
            t.cancel()
        if tray is not None:
            tray.stop()
        if "listener" in voice_ref:
            voice_ref["listener"].stop()
        if "friends_stt" in voice_ref:
            voice_ref["friends_stt"].stop()
        try:
            await asyncio.wait_for(call.stop(), 5)  # leave the Discord call, log the bot out
        except Exception:  # noqa: BLE001
            log.debug("Discord didn't stop cleanly", exc_info=True)
        if hub.saver is not None:
            hub.saver.flush()  # a quick-button change still waiting to be saved
        if hasattr(brain, "close"):
            brain.close()  # a Claude Code waiting for the next batch
        logging.getLogger().removeHandler(panel_log)
        await hub.close_all()  # the web server waits for open connections when it stops
        await runner.cleanup()
    return None


def main(argv=None) -> None:
    args = parse_args(argv)
    # Restarted from the Settings page? Taken out of the environment so a later update restart doesn't see it.
    args.restarted = os.environ.pop(updater.RESTARTED, "") == "settings"
    if args.make_shortcut:
        print(desktop.make_shortcut())
        return
    # Started from the desktop icon there's no terminal window: messages go to twoface.log and the panel,
    # and problems are shown in a pop-up.
    windowed = args.app and sys.stdout is None
    try:
        cfg, cfg_path = config_mod.load(args.config)
    except Exception as e:
        desktop.tell(f"There's a mistake in config.toml, so TwoFace can't start:\n\n{e}", windowed or args.app)
        return
    if args.port:
        cfg.server.port = args.port
    if args.app and desktop.already_running(cfg):
        desktop.open_window(app_url(cfg))  # already running: just show its window
        return
    if windowed:
        desktop.write_to_log_file()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic", "faster_whisper", "sherpa_onnx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # obsws_python prints a full traceback on every failed connect; the control panel explains it instead.
    logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
    if (not args.list_mics and not args.no_update and not args.restarted
            and updater.update(cfg, force=args.update)):
        updater.restart()  # the new version starts in this one's place
        return
    if bool(cfg.performance.game_first) and not args.list_mics:
        lower_priority()
    if args.list_mics:
        try:
            from .voice import list_mics

            print(list_mics())
        except (ImportError, OSError) as e:
            print(f"Couldn't list microphones: {e}")
        return
    try:
        result = asyncio.run(amain(args, cfg, cfg_path, windowed))
        if isinstance(result, Restart):
            updater.restart("settings", drop_port=result.new_port is not None)  # Save & restart
    except KeyboardInterrupt:
        print("\nBye! TwoFace stopped.")
    except CantStart as e:
        desktop.tell(str(e), windowed)
    except Exception as e:
        if not windowed:
            raise
        log.exception("TwoFace stopped because of an error")
        desktop.tell(f"TwoFace stopped because of an error:\n\n{e}\n\nDetails are in {desktop.LOG_FILE}", True)


if __name__ == "__main__":
    main()
