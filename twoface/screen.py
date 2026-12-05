"""Grabs what's on stream: from OBS (via its built-in WebSocket) or straight from a monitor."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import time
from dataclasses import dataclass

log = logging.getLogger("twoface.screen")


@dataclass
class Shot:
    jpeg: bytes
    scene: str  # OBS scene name, or "" when unknown
    taken_at: float
    live: bool | None = None  # OBS is streaming or recording; None when unknown (not OBS)


def shrink(jpeg: bytes, size: int) -> bytes:
    """The same picture, at most `size` pixels wide or tall. Smaller pictures cost fewer tokens."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(jpeg)) as im:
            if max(im.size) <= size:
                return jpeg
            im = im.convert("RGB")
            im.thumbnail((size, size))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=70)
            return buf.getvalue()
    except Exception:
        return jpeg


def _fingerprint(jpeg: bytes) -> list[int] | None:
    """A tiny grayscale thumbnail, used to tell whether the screen changed."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(jpeg)) as im:
            return list(im.convert("L").resize((24, 14)).getdata())
    except Exception:
        return None


def looks_same(a: list[int] | None, b: list[int] | None) -> bool:
    """True when two fingerprints are near-identical (a static screen, give or take a blinking cursor)."""
    if not a or not b or len(a) != len(b):
        return False
    diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    return diff < 3.0


class Grabber:
    """Base class. `status` is a short human-readable line for the control panel."""

    status = "off"

    async def grab(self, size: int | None = None) -> Shot | None:
        """A screenshot at most `size` pixels on the long edge (default: screen.max_size)."""
        return None


class ObsGrabber(Grabber):
    def __init__(self, host: str, port: int, password: str, source: str, max_size: int):
        self.host, self.port, self.password = host, port, password
        self.source = source
        self.max_size = max_size
        self._client = None
        self._next_try = 0.0
        self.status = "connecting to OBS..."

    def _connect(self):
        import obsws_python as obs

        return obs.ReqClient(host=self.host, port=self.port, password=self.password, timeout=3)

    def _grab_sync(self, size: int) -> Shot | None:
        if self._client is None:
            if time.time() < self._next_try:
                return None
            try:
                self._client = self._connect()
                self.status = f"connected to OBS at {self.host}:{self.port}"
                log.info("Connected to OBS WebSocket")
            except Exception as e:  # OBS not running, wrong password, websocket disabled...
                self._client = None
                self._next_try = time.time() + 10
                self.status = (
                    "can't reach OBS. Is OBS open with Tools > WebSocket Server Settings > "
                    f"Enable turned on, and the port/password in config.toml right? ({e.__class__.__name__})"
                )
                return None
        try:
            scene = self._client.get_current_program_scene().current_program_scene_name
            target = self.source or scene
            # OBS draws the screenshot on the graphics card and copies it back: asking for the size we need,
            # not more, keeps that copy small (a 512 px picture is a quarter of a 1024 px one).
            resp = self._client.get_source_screenshot(target, "jpg", size, size, 70)
            data = resp.image_data
            if "," in data:
                data = data.split(",", 1)[1]
            live = None
            try:
                live = bool(self._client.get_stream_status().output_active
                            or self._client.get_record_status().output_active)
            except Exception:
                pass
            self.status = f"watching OBS: {target}" + (" (not live)" if live is False else "")
            return Shot(jpeg=base64.b64decode(data), scene=scene, taken_at=time.time(), live=live)
        except Exception as e:
            log.warning("OBS screenshot failed: %s", e)
            self.status = f"OBS screenshot failed: {e}"
            try:
                self._client.disconnect()
            except Exception:
                pass
            self._client = None
            self._next_try = time.time() + 5
            return None

    async def grab(self, size: int | None = None) -> Shot | None:
        return await asyncio.to_thread(self._grab_sync, size or self.max_size)


class MonitorGrabber(Grabber):
    def __init__(self, monitor: int, max_size: int):
        self.monitor = monitor
        self.max_size = max_size
        self.status = f"watching monitor {monitor}"

    def _grab_sync(self, size: int) -> Shot | None:
        try:
            import mss
            from PIL import Image

            with mss.mss() as sct:
                mons = sct.monitors
                idx = self.monitor if 0 < self.monitor < len(mons) else 1
                raw = sct.grab(mons[idx])
            im = Image.frombytes("RGB", raw.size, raw.rgb)
            im.thumbnail((size, size))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=70)
            self.status = f"watching monitor {idx}"
            return Shot(jpeg=buf.getvalue(), scene="", taken_at=time.time())
        except Exception as e:
            log.warning("Monitor screenshot failed: %s", e)
            self.status = f"screenshot failed: {e}"
            return None

    async def grab(self, size: int | None = None) -> Shot | None:
        return await asyncio.to_thread(self._grab_sync, size or self.max_size)


def make_grabber(cfg) -> Grabber:
    mode = str(cfg.screen.mode).lower()
    if mode == "obs":
        return ObsGrabber(cfg.obs.host, int(cfg.obs.port), cfg.obs.password, cfg.screen.source, int(cfg.screen.max_size))
    if mode == "monitor":
        return MonitorGrabber(int(cfg.screen.monitor), int(cfg.screen.max_size))
    g = Grabber()
    g.status = "off (chat can't see the screen)"
    return g
