"""Local web server: the OBS overlay, the control panel, and the WebSocket that feeds them."""

from __future__ import annotations

import asyncio
import json
import hmac
import logging
import secrets
import socket
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import WSMsgType, web

from . import categories, settings, updater
from . import config as config_mod
from . import emotes as emotes_mod
from .moods import MOODS, parse_moods

log = logging.getLogger("twoface.server")
STATIC = Path(__file__).resolve().parent / "static"
LOCAL_NAMES = ("localhost", "127.0.0.1", "::1")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
NOT_HERE = "Settings can only be changed on the PC running TwoFace."
TOKEN_FILE = Path(__file__).resolve().parent.parent / "access_token.txt"


def exposed(cfg) -> bool:
    """True when TwoFace listens on every network interface, not just this PC."""
    return str(cfg.server.host) in ("0.0.0.0", "::", "")


def is_local(request: web.Request) -> bool:
    """True when the page was opened on the PC running TwoFace: only then can Settings be changed."""
    hostname = request.host.rsplit(":", 1)[0].strip("[]").lower()
    return (request.remote or "") in LOOPBACK and hostname in LOCAL_NAMES


def port_free(host: str, port: int) -> bool:
    """True if TwoFace could listen on this port (nothing else is using it)."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
            s.bind((host if host not in ("", "0.0.0.0", "::") else "", port))
        return True
    except OSError:
        return False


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
        # The Polls dock inside OBS: only the mods' polls, no chat.
        self.polls: set[web.WebSocketResponse] = set()
        self.log: deque[dict] = deque(maxlen=100)  # TwoFace's recent messages, for the panel
        # Control panels open as TwoFace's own window (desktop app): connection -> window id.
        self.app_windows: dict[web.WebSocketResponse, str] = {}
        self.closing: set[str] = set()   # windows that said they're closing (not just reloading)
        self.last_window = ""            # the last window to disconnect
        self.window_closed_at: float | None = None  # when the last window was closed
        # Settings saved in this session that only take effect after a restart: key -> the saved value.
        self.saved_for_restart: dict[str, object] = {}
        self.saver = None  # settings.QuickSaver, set by make_app
        self.restart = asyncio.Event()  # Save & restart: TwoFace stops and starts again with the new settings
        self.restart_new_port: int | None = None

    @property
    def pending_restart(self) -> set[str]:
        return set(self.saved_for_restart)

    def window_gone(self, win: str) -> None:
        """TwoFace stops shortly after its last window is closed. Both the window's goodbye and its
        connection closing are needed, in either order: a reload says goodbye but reconnects at once,
        and a window put to sleep disconnects without saying goodbye."""
        if not self.app_windows and win == self.last_window and win in self.closing and self.window_closed_at is None:
            self.window_closed_at = time.time()

    async def close_all(self) -> None:
        """Closes every overlay, panel and dock connection. TwoFace's web server waits for open connections
        when it stops, so without this a restart from Settings would hang for many seconds."""
        for group in (self.overlays, self.panels, self.docks, self.polls):
            for ws in list(group):
                try:
                    await asyncio.wait_for(ws.close(code=1012, message=b"restarting"), 2)
                except Exception:
                    pass
                group.discard(ws)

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
        if event.get("type") == "poll":
            await self._send(self.polls, event)

    async def to_panels(self, event: dict) -> None:
        await self._send(self.panels, event)
        if event.get("type") == "status":
            await self._send(self.docks, event)


def make_app(cfg, hub: Hub, director_ref: dict, voice_ref: dict, emotes=None,
             cfg_path: Path | None = None) -> web.Application:
    token = access_token(cfg)
    saver = settings.QuickSaver(cfg_path)
    hub.saver = saver  # flushed when TwoFace stops, so a quick-button change is never lost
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

    # Big enough for an uploaded emote (2 MB) plus the form around it.
    app = web.Application(middlewares=[guard], client_max_size=3 * 1024 * 1024)

    def page(name: str) -> web.FileResponse:
        # no-cache: the window, OBS and the browser always check for a newer page, so after an update
        # nobody is left looking at the old control panel.
        return web.FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})

    async def overlay(_):
        return page("overlay.html")

    async def panel(_):
        return page("panel.html")

    async def dock(_):
        return page("dock.html")

    async def polls(_):
        return page("polls.html")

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
        local = is_local(request)
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        d = director_ref["director"]
        group = {"panel": hub.panels, "dock": hub.docks, "polls": hub.polls}.get(role, hub.overlays)
        group.add(ws)
        win = request.query.get("win", "")[:64] if role == "panel" and request.query.get("app") == "1" else ""
        if win:
            hub.app_windows[ws] = win
            hub.window_closed_at = None
        try:
            # The emote pictures first, so the replayed chat below already shows them.
            if emotes is not None and role != "polls":
                await ws.send_str(json.dumps(emotes_event()))
            # Replay recent chat so a refreshed browser source doesn't come back empty.
            if role != "polls":
                for event in list(d.history)[-30:]:
                    await ws.send_str(json.dumps({**event, "replay": True}))
            poll = d.desk.poll_event()
            if not poll.get("hidden"):  # a poll is running, or the last one's result is still up
                await ws.send_str(json.dumps(poll))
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
                    "categories": categories.public(),
                    "log": list(hub.log),
                    "token": token,  # this panel already proved it has it: for the OBS link it shows
                    "version": updater.installed(),
                    "settings": {
                        "groups": [{"key": key, "title": title} for key, title in settings.GROUPS],
                        "schema": settings.public_schema(),
                        "values": settings_values(),
                        "pending_restart": sorted(hub.pending_restart),
                        "can_edit": local and cfg_path is not None,
                        "mics": await asyncio.to_thread(_mics),
                    },
                }))
                await ws.send_str(json.dumps(d.status()))
                await ws.send_str(json.dumps(d.memory_event()))
                await ws.send_str(json.dumps(d.desk.public()))
            elif role == "dock":
                # What the control panel's pickers offer, for docks that show them (the Macro Deck plugin).
                await ws.send_str(json.dumps({
                    "type": "options",
                    "categories": categories.public(),
                    "moods": list(MOODS),
                }))
                await ws.send_str(json.dumps(d.status()))
            async for msg in ws:
                if msg.type != WSMsgType.TEXT or role not in ("panel", "dock", "polls"):
                    continue
                try:
                    cmd = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(cmd, dict):
                    continue
                await handle_command(cmd, ws, local)
        except ConnectionResetError:
            pass  # the browser went away while TwoFace was still writing to it: an ordinary disconnect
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

    def settings_values() -> dict:
        """What the Settings page shows: what's in use, or what was saved for after the restart."""
        values = settings.values(cfg, director_ref["director"].category)
        for key, value in hub.saved_for_restart.items():
            values[key] = {"set": bool(value)} if settings.BY_KEY[key].kind == "secret" else value
        return values

    async def settings_changed() -> None:
        await hub.to_panels({"type": "settings", "values": settings_values(),
                             "pending_restart": sorted(hub.pending_restart)})
        await director_ref["director"].desk.push()  # the Mods box: your mods may have changed

    async def reply(ws, event: dict) -> None:
        try:
            await ws.send_str(json.dumps(event))
        except Exception:
            pass

    async def save_settings(values, ws, local: bool) -> bool:
        """The Settings page's Save: check everything, write config.toml, use what can be used now."""
        result = {"type": "settings_result", "ok": False, "errors": {}, "message": "", "applied": [], "restart": []}
        if not local or cfg_path is None:
            await reply(ws, {**result, "message": NOT_HERE})
            return False
        clean, errors = settings.validate(values, local)
        if "server.host" in clean and clean["server.host"] != str(cfg.server.host) and not port_free(clean["server.host"], 0):
            errors["server.host"] = "TwoFace can't listen on that address: it isn't one of this PC's."
        if errors:
            await reply(ws, {**result, "errors": errors, "message": "Some settings need fixing, so nothing was saved."})
            return False
        saver.flush()  # a quick-button change still waiting goes first, so it can't overwrite this save
        try:
            # What you're streaming is kept in twoface_state.json (as the picker does), not in config.toml.
            config_mod.save(cfg_path, {k: v for k, v in clean.items() if k != "streamer.category"})
        except config_mod.SaveError as e:
            await reply(ws, {**result, "message": str(e)})
            return False
        now, later = settings.apply(cfg, director_ref["director"], clean)
        for key in later:
            if clean[key] == settings.current(cfg, key):
                hub.saved_for_restart.pop(key, None)  # set back to what's running: nothing to wait for
            else:
                hub.saved_for_restart[key] = clean[key]
        if now or later:
            log.info("Settings saved%s.", f" ({len(later)} after a restart)" if later else "")
        await reply(ws, {**result, "ok": True, "applied": now, "restart": later})
        await settings_changed()
        await director_ref["director"].push_status()  # the quick buttons show the new speed, mood...
        return True

    async def save_and_restart(values, ws, local: bool) -> None:
        """Save & restart: save first; restart only if that worked and the new port (if any) is free."""
        result = {"type": "settings_result", "ok": False, "errors": {}, "message": "", "applied": [], "restart": []}
        if not local or cfg_path is None:
            await reply(ws, {**result, "message": NOT_HERE})
            return
        clean, errors = settings.validate(values, local) if isinstance(values, dict) else ({}, {"": "?"})
        if not errors:
            def after(key):
                return clean.get(key, hub.saved_for_restart.get(key, settings.current(cfg, key)))
            port, host = after("server.port"), str(after("server.host"))
            moved = port != int(cfg.server.port) or host != str(cfg.server.host)
            if moved and not port_free(host, port):
                await reply(ws, {**result, "message": f"Port {port} is in use by another program: pick another one."})
                return
        if values and not await save_settings(values, ws, local):
            return
        new_port = hub.saved_for_restart.get("server.port")
        hub.restart_new_port = int(new_port) if new_port is not None else None
        log.info("Restarting TwoFace with your new settings...")
        await hub.to_panels({"type": "restarting", "new_port": hub.restart_new_port})
        hub.restart.set()

    def quick(clean: dict, save: bool = True) -> None:
        """A quick button on the control panel: use it now and remember it for next time."""
        settings.apply(cfg, director_ref["director"], clean)
        if save:
            saver.queue(clean)

    async def handle_command(cmd: dict, ws=None, local: bool = False) -> None:
        d = director_ref["director"]
        kind = cmd.get("type")
        if kind == "settings_save":
            await save_settings(cmd.get("values"), ws, local)
            return
        if kind == "settings_restart":
            await save_and_restart(cmd.get("values") or {}, ws, local)
            return
        if kind in ("speech", "say"):
            await d.on_speech(str(cmd.get("text", ""))[:500], local)
        elif kind == "memory_add" and isinstance(cmd.get("text"), str):
            await d.add_memory(cmd["text"], "typed")
        elif kind == "memory_edit" and isinstance(cmd.get("id"), int) and isinstance(cmd.get("text"), str):
            await d.edit_memory(cmd["id"], cmd["text"])
        elif kind == "memory_delete" and isinstance(cmd.get("id"), int):
            await d.delete_memory(cmd["id"])
        elif kind == "reminder_cancel" and isinstance(cmd.get("id"), int):
            await d.desk.cancel_reminder(cmd["id"])
        elif kind == "poll_start" and isinstance(cmd.get("options"), list):
            options = [o[:40] for o in cmd["options"] if isinstance(o, str) and o.strip()][:4]
            # The mods keep the length between 10 seconds and 10 minutes (60 seconds when it isn't a number).
            err = await d.desk.command([{"do": "poll", "options": options, "seconds": cmd.get("seconds"),
                                         "question": str(cmd.get("question") or "")[:100]}])
            if ws is not None:
                await reply(ws, {"type": "poll_result", "ok": not err, "message": err, "started": not err})
        elif kind == "poll_end":
            err = await d.desk.command([{"do": "end_poll"}])
            if ws is not None:
                await reply(ws, {"type": "poll_result", "ok": not err, "message": err})
        elif kind == "poll_hide":
            await d.desk.hide_result()
        elif kind == "pause":
            d.set_paused(True)
        elif kind == "resume":
            d.set_paused(False)
        elif kind == "trigger":
            d.trigger_now()
        elif kind == "clear":
            await d.clear_chat()
        elif kind == "speed" and cmd.get("value") in ("quiet", "normal", "busy"):
            quick({"chat.speed": cmd["value"]})
        elif kind == "mood" and isinstance(cmd.get("value"), (list, str)):
            quick({"chat.mood": parse_moods(cmd["value"])})
        elif kind == "glaze" and isinstance(cmd.get("value"), bool):
            quick({"chat.glaze": cmd["value"]})
        elif kind == "emote_only" and isinstance(cmd.get("value"), bool):
            quick({"chat.emote_only": cmd["value"]})
        elif kind == "discord_listen" and isinstance(cmd.get("value"), bool):
            quick({"discord.listen": cmd["value"]})
        elif kind == "discord_people":
            # Who's in voice, for picking yourself in Settings. From this PC only: it's your friends' names.
            call = getattr(d, "call", None)
            people = await call.people() if local and call is not None else None
            if people is not None:
                await reply(ws, {"type": "discord_people", "people": people})
            return
        elif kind == "category" and isinstance(cmd.get("value"), str):
            quick({"streamer.category": categories.clean(cmd["value"])}, save=False)  # kept in twoface_state.json
        elif kind == "emotes_download" and emotes is not None and not emotes.busy:
            task = asyncio.ensure_future(emotes.download())
            background.add(task)
            task.add_done_callback(background.discard)
        elif kind == "emote_delete" and emotes is not None and isinstance(cmd.get("name"), str):
            await emotes.remove(cmd["name"])
        if kind in ("speed", "mood", "glaze", "emote_only", "category", "discord_listen"):
            await settings_changed()
        await d.push_status()

    async def apply_from_mods(clean: dict) -> None:
        """A mod changed settings by voice: used now and remembered, like the quick buttons."""
        clean = dict(clean)
        category = clean.pop("streamer.category", None)
        if clean:
            quick(clean)
        if category is not None:
            quick({"streamer.category": categories.clean(category)}, save=False)  # kept in twoface_state.json
        await settings_changed()

    director_ref["director"].desk.apply_settings = apply_from_mods

    background: set[asyncio.Task] = set()  # emote downloads, kept alive until they finish

    def _mics() -> list[str]:
        from .voice import mic_names

        return mic_names()

    def emotes_event() -> dict:
        return {"type": "emotes", "emotes": emotes.public(), "busy": emotes.busy, "progress": emotes.progress}

    async def emotes_changed() -> None:
        await hub.broadcast(emotes_event())

    if emotes is not None:
        emotes.on_change = emotes_changed

    async def emote_file(request: web.Request):
        path = emotes.file_path(request.match_info["folder"], request.match_info["file"]) if emotes else None
        if path is None:
            raise web.HTTPNotFound()
        # A file never changes once written (a new picture gets a new file name), so OBS can keep it.
        return web.FileResponse(path, headers={"Cache-Control": "public, max-age=604800, immutable",
                                               "X-Content-Type-Options": "nosniff"})

    async def emote_upload(request: web.Request):
        if emotes is None:
            raise web.HTTPNotFound()
        try:
            form = await request.post()
        except Exception:
            return web.json_response({"error": "That upload didn't come through: 2 MB at most."}, status=400)
        name, file = form.get("name"), form.get("file")
        if not isinstance(name, str) or not hasattr(file, "file"):
            return web.json_response({"error": "Pick a picture and give the emote a name."}, status=400)
        data = file.file.read(emotes_mod.MAX_UPLOAD + 1)
        error = await emotes.add_custom(name, data)
        return web.json_response({"error": error} if error else {"ok": True}, status=400 if error else 200)

    app.router.add_get("/", root)
    app.router.add_get("/emotes/{folder}/{file}", emote_file)
    app.router.add_post("/api/emotes", emote_upload)
    app.router.add_get("/overlay", overlay)
    app.router.add_get("/panel", panel)
    app.router.add_get("/dock", dock)
    app.router.add_get("/polls", polls)
    app.router.add_get("/api/last-shot.jpg", last_shot)
    app.router.add_get("/ws", ws_handler)
    app.router.add_post("/api/closing", closing)
    async def settings_file(request):
        # The Settings page's code: never kept from an older version either.
        return page(request.match_info["name"])

    app.router.add_get("/static/{name:settings\\.(?:js|css)}", settings_file)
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
