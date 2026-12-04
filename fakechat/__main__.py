"""Start Fake Chat:  python -m fakechat   (add --demo to try it without Claude)."""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.exit("Fake Chat needs Python 3.11 or newer. Get it from https://www.python.org/downloads/")

import argparse
import asyncio
import logging

from aiohttp import web

from . import config as config_mod
from .brain import ClaudeBrain, DemoBrain
from .director import Director
from .screen import make_grabber
from .server import Hub, make_app
from .viewers import build_roster


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="fakechat", description="An AI chat audience for your OBS stream.")
    p.add_argument("--config", help="path to a config file (default: config.toml next to this app)")
    p.add_argument("--demo", action="store_true", help="canned messages instead of Claude (free, for testing)")
    p.add_argument("--list-mics", action="store_true", help="list microphones and exit")
    p.add_argument("--port", type=int, help="override server.port")
    p.add_argument("--verbose", action="store_true", help="more logging")
    return p.parse_args(argv)


async def amain(args) -> None:
    cfg, cfg_path = config_mod.load(args.config)
    if args.port:
        cfg.server.port = args.port

    roster = build_roster(int(cfg.viewers.count), int(cfg.viewers.seed), cfg.viewers.regulars)
    connection = str(cfg.claude.connection).lower()
    if args.demo:
        brain = DemoBrain(cfg, roster)
    elif connection == "api":
        brain = ClaudeBrain(cfg, roster)
    else:
        from .subscription import SubscriptionBrain

        brain = SubscriptionBrain(cfg, roster)
    grabber = make_grabber(cfg)
    hub = Hub()
    director = Director(cfg, roster, brain, grabber, hub)
    director_ref = {"director": director}
    voice_ref: dict = {}

    loop = asyncio.get_running_loop()
    engine = str(cfg.voice.engine).lower()
    if engine == "whisper":
        from .voice import WhisperListener

        listener = WhisperListener(cfg, loop, director.on_speech)
        listener.start()
        voice_ref["listener"] = listener

    app = make_app(cfg, hub, director_ref, voice_ref)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    host, port = str(cfg.server.host), int(cfg.server.port)
    try:
        await web.TCPSite(runner, host, port).start()
    except OSError as e:
        print(f"\nCouldn't start on port {port} ({e.strerror}). Is Fake Chat already running? "
              f"Otherwise pick another port with --port.")
        return

    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    print(f"""
  Fake Chat is running  (settings: {cfg_path})
  Chat brain : {"demo (canned messages)" if args.demo else f"{cfg.claude.model} via " + ("API key" if connection == "api" else "your Claude subscription (Claude Code)")}
  Viewers    : {len(roster)}
  Screen     : {cfg.screen.mode}
  Voice      : {engine}

  1. In OBS add a Browser Source with this URL (width 420, height 800):
       http://{shown}:{port}/overlay
  2. Open the control panel in your browser:
       http://{shown}:{port}/panel

  Press Ctrl+C to stop.
""")

    async def status_pump():
        # Mic level and status for the control panel.
        while True:
            await asyncio.sleep(0.25)
            lst = voice_ref.get("listener")
            if lst is not None and hub.panels:
                await hub.to_panels({"type": "mic", "level": round(lst.level, 3),
                                     "speaking": lst.speaking, "status": lst.status})

    async def slow_status():
        while True:
            await asyncio.sleep(3)
            if hub.panels:
                await director.push_status()

    tasks = [asyncio.create_task(director.run()), asyncio.create_task(status_pump()),
             asyncio.create_task(slow_status())]
    try:
        await asyncio.gather(*tasks)
    finally:
        if "listener" in voice_ref:
            voice_ref["listener"].stop()
        if hasattr(brain, "close"):
            brain.close()  # a Claude Code waiting for the next batch
        await runner.cleanup()


def main(argv=None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # obsws_python prints a full traceback on every failed connect; the control panel explains it instead.
    logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
    if args.list_mics:
        try:
            from .voice import list_mics

            print(list_mics())
        except (ImportError, OSError) as e:
            print(f"Couldn't list microphones: {e}")
        return
    try:
        asyncio.run(amain(args))
    except KeyboardInterrupt:
        print("\nBye! Fake Chat stopped.")


if __name__ == "__main__":
    main()
