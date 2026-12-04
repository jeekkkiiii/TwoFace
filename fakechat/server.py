"""Local web server: the OBS overlay, the control panel, and the WebSocket that feeds them."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import WSMsgType, web

from .moods import MOODS, parse_moods

log = logging.getLogger("fakechat.server")
STATIC = Path(__file__).resolve().parent / "static"


class Hub:
    """Keeps track of connected overlays and control panels."""

    def __init__(self):
        self.overlays: set[web.WebSocketResponse] = set()
        self.panels: set[web.WebSocketResponse] = set()

    async def _send(self, targets, event: dict) -> None:
        data = json.dumps(event)
        for ws in list(targets):
            try:
                await ws.send_str(data)
            except Exception:
                targets.discard(ws)

    async def broadcast(self, event: dict) -> None:
        await self._send(self.overlays, event)
        await self._send(self.panels, event)

    async def to_panels(self, event: dict) -> None:
        await self._send(self.panels, event)


def make_app(cfg, hub: Hub, director_ref: dict, voice_ref: dict) -> web.Application:
    app = web.Application()

    async def overlay(_):
        return web.FileResponse(STATIC / "overlay.html")

    async def panel(_):
        return web.FileResponse(STATIC / "panel.html")

    async def root(_):
        raise web.HTTPFound("/panel")

    async def last_shot(_):
        d = director_ref["director"]
        if d.last_shot is None:
            raise web.HTTPNotFound()
        return web.Response(body=d.last_shot.jpeg, content_type="image/jpeg",
                            headers={"Cache-Control": "no-store"})

    async def ws_handler(request: web.Request):
        # Only our own pages may connect. Otherwise any website open in your browser could
        # reach ws://localhost and make chat say things on stream.
        origin = request.headers.get("Origin")
        hostname = request.host.rsplit(":", 1)[0].strip("[]").lower()
        local_only = str(cfg.server.host) not in ("0.0.0.0", "::")
        if (origin and urlparse(origin).netloc != request.host) or (
            local_only and hostname not in ("localhost", "127.0.0.1", "::1", str(cfg.server.host).lower())
        ):
            raise web.HTTPForbidden(text="Fake Chat only accepts connections from its own pages.")
        role = request.query.get("role", "overlay")
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        d = director_ref["director"]
        group = hub.panels if role == "panel" else hub.overlays
        group.add(ws)
        # Replay recent chat so a refreshed browser source doesn't come back empty.
        for event in list(d.history)[-30:]:
            await ws.send_str(json.dumps({**event, "replay": True}))
        if role == "panel":
            await ws.send_str(json.dumps({
                "type": "hello",
                "voice_engine": str(cfg.voice.engine).lower(),
                "language": str(cfg.streamer.language),
                "transcript": [{"t": t, "text": x} for t, x in d.transcript],
                "port": int(cfg.server.port),
                "moods": {name: about for name, (about, _, _) in MOODS.items()},
            }))
            await ws.send_str(json.dumps(d.status()))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT or role != "panel":
                    continue
                try:
                    cmd = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue
                await handle_command(cmd)
        finally:
            group.discard(ws)
        return ws

    async def handle_command(cmd: dict) -> None:
        d = director_ref["director"]
        kind = cmd.get("type")
        if kind in ("speech", "say"):
            await d.on_speech(str(cmd.get("text", ""))[:500])
        elif kind == "pause":
            d.set_paused(True)
        elif kind == "resume":
            d.set_paused(False)
        elif kind == "trigger":
            d.trigger_now()
        elif kind == "clear":
            await d.clear_chat()
        elif kind == "speed" and cmd.get("value") in ("quiet", "normal", "busy"):
            d.speed = cmd["value"]
        elif kind == "mood" and isinstance(cmd.get("value"), (list, str)):
            d.set_moods(parse_moods(cmd["value"]))
        await d.push_status()

    app.router.add_get("/", root)
    app.router.add_get("/overlay", overlay)
    app.router.add_get("/panel", panel)
    app.router.add_get("/api/last-shot.jpg", last_shot)
    app.router.add_get("/ws", ws_handler)
    app.router.add_static("/static", STATIC)
    return app
