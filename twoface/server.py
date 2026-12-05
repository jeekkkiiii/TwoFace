"""Local web server: the OBS overlay, the control panel, and the WebSocket that feeds them."""

from __future__ import annotations

import asyncio
import json
import hmac
import logging
import secrets
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import WSMsgType, web

from .moods import MOODS, parse_moods

log = logging.getLogger("twoface.server")
STATIC = Path(__file__).resolve().parent / "static"
LOCAL_NAMES = ("localhost", "127.0.0.1", "::1")
TOKEN_FILE = Path(__file__).resolve().parent.parent / "access_token.txt"


def exposed(cfg) -> bool:
    """True when TwoFace listens on every network interface, not just this PC."""
    return str(cfg.server.host) in ("0.0.0.0", "::", "")


def access_token(cfg) -> str:
    """The secret needed to open TwoFace from another device. Empty when it's only reachable from this PC
    (unless server.token is set). Kept in access_token.txt so OBS URLs keep working after a restart."""
    token = str(getattr(cfg.server, "token", "") or "").strip()
    if token or not exposed(cfg):
        return token
    try:
        token = TOKEN_FILE.read_text("utf-8").strip()
    except OSError:
        token = ""
    if len(token) < 16:
        token = secrets.token_urlsafe(24)
        TOKEN_FILE.write_text(token + "\n", "utf-8")
        try:
            TOKEN_FILE.chmod(0o600)
        except OSError:
            pass
    return token


class Hub:
    """Keeps track of connected overlays, control panels and OBS docks."""

    def __init__(self):
        self.overlays: set[web.WebSocketResponse] = set()
        self.panels: set[web.WebSocketResponse] = set()
        # The chat dock inside OBS: chat and status, but not the mic levels four times a second.
        self.docks: set[web.WebSocketResponse] = set()
        self.log: deque[dict] = deque(maxlen=100)  # TwoFace's recent messages, for the panel
        # Control panels open as TwoFace's own window (desktop app): connection -> window id.
        self.app_windows: dict[web.WebSocketResponse, str] = {}
        self.closing: set[str] = set()   # windows that said they're closing (not just reloading)
        self.last_window = ""            # the last window to disconnect
        self.window_closed_at: float | None = None  # when the last window was closed

    def window_gone(self, win: str) -> None:
        """TwoFace stops shortly after its last window is closed. Both the window's goodbye and its
        connection closing are needed, in either order: a reload says goodbye but reconnects at once,
        and a window put to sleep disconnects without saying goodbye."""
        if not self.app_windows and win == self.last_window and win in self.closing and self.window_closed_at is None:
            self.window_closed_at = time.time()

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
        await self._send(self.docks, event)

    async def to_panels(self, event: dict) -> None:
        await self._send(self.panels, event)
        if event.get("type") == "status":
            await self._send(self.docks, event)


def make_app(cfg, hub: Hub, director_ref: dict, voice_ref: dict) -> web.Application:
    token = access_token(cfg)
    local_only = not exposed(cfg)
    allowed_hosts = set(LOCAL_NAMES) | {str(cfg.server.host).lower()}

    @web.middleware
    async def guard(request: web.Request, handler):
        # Host check on every route: stops DNS rebinding, where a website points its own domain at
        # 127.0.0.1 and then reads your screenshots or drives chat as if it were "same origin".
        hostname = request.host.rsplit(":", 1)[0].strip("[]").lower()
        if local_only and hostname not in allowed_hosts:
            raise web.HTTPForbidden(text="TwoFace only accepts connections from this PC.")
        # Anything that changes something must come from TwoFace's own pages, not another website.
        origin = request.headers.get("Origin")
        changes = request.method != "GET" or request.path == "/ws"
        if changes and origin and urlparse(origin).netloc != request.host:
            raise web.HTTPForbidden(text="TwoFace only accepts connections from its own pages.")
        # Reachable from the network: everything but the logo needs the access token.
        set_cookie = False
        if token and not request.path.startswith("/static/"):
            given = request.query.get("token") or request.cookies.get("twoface_token") or ""
            if not hmac.compare_digest(given.encode(), token.encode()):
                raise web.HTTPUnauthorized(text="TwoFace needs its access token: add ?token=... to the URL "
                                                "(it's printed when TwoFace starts, and saved in access_token.txt).")
            set_cookie = request.query.get("token") is not None
        resp = await handler(request)
        if set_cookie and not resp.prepared:
            resp.set_cookie("twoface_token", token, httponly=True, samesite="Strict", max_age=365 * 86400)
        return resp

    app = web.Application(middlewares=[guard])

    async def overlay(_):
        return web.FileResponse(STATIC / "overlay.html")

    async def panel(_):
        return web.FileResponse(STATIC / "panel.html")

    async def dock(_):
        return web.FileResponse(STATIC / "dock.html")

    async def root(request):
        raise web.HTTPFound("/panel" + (f"?token={token}" if token and request.query.get("token") else ""))

    async def last_shot(_):
        d = director_ref["director"]
        if d.last_shot is None:
            raise web.HTTPNotFound()
        return web.Response(body=d.last_shot.jpeg, content_type="image/jpeg",
                            headers={"Cache-Control": "no-store"})

    async def ws_handler(request: web.Request):
        # The guard middleware has already checked Host, Origin and the access token.
        role = request.query.get("role", "overlay")
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        d = director_ref["director"]
        group = {"panel": hub.panels, "dock": hub.docks}.get(role, hub.overlays)
        group.add(ws)
        win = request.query.get("win", "")[:64] if role == "panel" and request.query.get("app") == "1" else ""
        if win:
            hub.app_windows[ws] = win
            hub.window_closed_at = None
        # Replay recent chat so a refreshed browser source doesn't come back empty.
        for event in list(d.history)[-30:]:
            await ws.send_str(json.dumps({**event, "replay": True}))
        if role == "panel":
            await ws.send_str(json.dumps({
                "type": "hello",
                "voice_engine": str(cfg.voice.engine).lower(),
                # The language the browser mic listens for: voice.language, or chat's language when that's "auto".
                "language": (str(cfg.voice.language) if str(cfg.voice.language).lower() not in ("", "auto")
                             else str(cfg.streamer.language)),
                "transcript": [{"t": t, "text": x, "source": src, "to_chat": c} for t, x, src, c in d.transcript],
                "port": int(cfg.server.port),
                "moods": {name: about for name, (about, _, _) in MOODS.items()},
                "log": list(hub.log),
                "token": token,  # this panel already proved it has it: for the OBS link it shows
            }))
            await ws.send_str(json.dumps(d.status()))
            if voice_ref.get("pc") is not None:
                await ws.send_str(json.dumps(voice_ref["pc"].panel_event()))
        elif role == "dock":
            await ws.send_str(json.dumps(d.status()))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT or role not in ("panel", "dock"):
                    continue
                try:
                    cmd = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(cmd, dict):
                    continue
                await handle_command(cmd)
        finally:
            group.discard(ws)
            if win:
                hub.app_windows.pop(ws, None)
                if not hub.app_windows:
                    hub.last_window = win
                hub.window_gone(win)
        return ws

    async def closing(request: web.Request):
        # Sent by the app window as it closes (navigator.sendBeacon still gets through then).
        win = request.query.get("win", "")[:64]
        if win:
            hub.closing.add(win)
            hub.window_gone(win)
        return web.Response(status=204)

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
        elif kind == "glaze" and isinstance(cmd.get("value"), bool):
            d.set_glaze(cmd["value"])
        elif kind == "emote_only" and isinstance(cmd.get("value"), bool):
            d.set_emote_only(cmd["value"])
        elif kind == "pc_sound" and isinstance(cmd.get("value"), bool) and voice_ref.get("pc") is not None:
            pc = voice_ref["pc"]
            pc.set_enabled(cmd["value"])
            if not cmd["value"]:
                d.forget_pc_sound()
            await hub.to_panels(pc.panel_event())
        await d.push_status()

    app.router.add_get("/", root)
    app.router.add_get("/overlay", overlay)
    app.router.add_get("/panel", panel)
    app.router.add_get("/dock", dock)
    app.router.add_get("/api/last-shot.jpg", last_shot)
    app.router.add_get("/ws", ws_handler)
    app.router.add_post("/api/closing", closing)
    app.router.add_static("/static", STATIC)
    return app


class PanelLog(logging.Handler):
    """TwoFace's messages (what the terminal window shows) go to the control panel too."""

    def __init__(self, hub: Hub, loop: asyncio.AbstractEventLoop):
        super().__init__(logging.INFO)
        self.hub, self.loop = hub, loop

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = {"type": "log", "t": record.created, "level": record.levelname.lower(), "text": record.getMessage()}
        except Exception:
            return
        self.hub.log.append(entry)
        try:
            self.loop.call_soon_threadsafe(self._push, entry)  # messages also come from the mic's thread
        except RuntimeError:  # shutting down
            pass

    def _push(self, entry: dict) -> None:
        if self.hub.panels:
            asyncio.ensure_future(self.hub.to_panels(entry))
