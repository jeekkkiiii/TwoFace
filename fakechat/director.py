"""Decides when chat talks: gathers context, asks the brain, and drips messages out like real typing."""

from __future__ import annotations

import asyncio
import itertools
import logging
import random
import time
from collections import deque

from .brain import SPEEDS, Batch, Context, DemoBrain
from .screen import Grabber, Shot, _fingerprint, looks_same
from .viewers import Viewer

log = logging.getLogger("fakechat.director")


class Director:
    def __init__(self, cfg, roster: list[Viewer], brain, grabber: Grabber, hub):
        self.cfg = cfg
        self.roster = {v.name: v for v in roster}
        self.roster_list = roster
        self.brain = brain
        self._filler = DemoBrain(cfg, roster)  # stands in while your plan's usage limit resets
        self.grabber = grabber
        self.hub = hub
        self.started = time.time()
        self.paused = False
        self.speed = str(cfg.chat.speed).lower() if str(cfg.chat.speed).lower() in SPEEDS else "normal"

        self.chat_log: deque[tuple[str, str]] = deque(maxlen=30)  # what's been shown
        self.history: deque[dict] = deque(maxlen=50)  # same, as overlay events, for reconnecting overlays
        self.transcript: deque[tuple[float, str]] = deque(maxlen=50)
        self.notes: deque[tuple[float, str]] = deque(maxlen=12)
        self.last_shot: Shot | None = None
        self._last_sent_print = None

        self._speech: list[str] = []
        self._wake = asyncio.Event()
        self._pending: list[tuple[float, int, dict]] = []  # (due time, batch id, message)
        self._batch_ids = itertools.count(1)
        self._msg_ids = itertools.count(1)
        self._deliver_wake = asyncio.Event()

    # ---- inputs -------------------------------------------------------------------------

    async def on_speech(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        self.transcript.append((time.time(), text))
        await self.hub.to_panels({"type": "transcript", "text": text, "t": time.time()})
        self._speech.append(text)
        if self.cfg.chat.react_to_voice:
            self._wake.set()

    def trigger_now(self) -> None:
        self._wake.set()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if paused:
            self._pending.clear()

    async def clear_chat(self) -> None:
        self._pending.clear()
        self.chat_log.clear()
        self.history.clear()
        await self.hub.broadcast({"type": "clear"})

    # ---- main loops ---------------------------------------------------------------------

    async def run(self) -> None:
        asyncio.create_task(self._deliver_loop())
        last_call = 0.0
        interval = max(5.0, float(self.cfg.chat.ambient_interval))
        min_gap = max(1.0, float(self.cfg.chat.min_gap))
        # Say hello shortly after launch.
        await asyncio.sleep(2)
        self._wake.set()
        while True:
            wait = max(0.0, interval - (time.time() - last_call))
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            if self.paused:
                self._speech.clear()
                await asyncio.sleep(0.5)
                continue
            gap = min_gap - (time.time() - last_call)
            if gap > 0:
                await asyncio.sleep(gap)
            last_call = time.time()
            try:
                await self._one_batch()
            except Exception:
                log.exception("Batch failed")
            await self.push_status()

    async def _one_batch(self) -> None:
        speech, self._speech = self._speech, []
        trigger = "voice" if speech else "ambient"

        shot = await self.grabber.grab()
        image, unchanged = None, False
        if shot is not None:
            self.last_shot = shot
            fp = _fingerprint(shot.jpeg)
            unchanged = bool(self.cfg.screen.skip_unchanged) and looks_same(fp, self._last_sent_print) and not speech
            if not unchanged:
                image = shot.jpeg
                self._last_sent_print = fp

        ambient, voiced = SPEEDS[self.speed]
        ctx = Context(
            trigger=trigger,
            stream_seconds=time.time() - self.started,
            scene=shot.scene if shot else "",
            image=image,
            screen_unchanged=unchanged,
            speech=speech,
            recent_chat=list(self.chat_log)[-20:],
            notes=[(t - self.started, n) for t, n in self.notes],
            count=voiced if speech else ambient,
        )
        batch = await self.brain.generate(ctx)

        if batch is None and getattr(self.brain, "auth_failed", False):
            # No working Claude login: keep the overlay alive with demo chat and say why in the panel.
            reason = self.brain.status
            self.brain = DemoBrain(self.cfg, self.roster_list, reason="Claude not signed in")
            self.brain.status = f"demo mode. {reason}"
            batch = await self.brain.generate(ctx)
        if (batch is None and getattr(self.brain, "cooling_down", False)
                and str(self.cfg.chat.when_stopped).lower() != "silent"):
            # Claude is stopped to protect your plan: free canned lines keep chat alive.
            batch = await self._filler.generate(ctx)
        if not batch:
            return
        if batch.notes:
            self.notes.append((time.time(), batch.notes))
        self._schedule(batch, trigger)

    def _schedule(self, batch: Batch, trigger: str) -> None:
        if not batch.messages:
            return
        bid = next(self._batch_ids)
        # Newer context wins: anything not yet shown from older batches is stale now.
        self._pending.clear()
        now = time.time()
        n = len(batch.messages)
        if trigger == "voice":
            t = now + random.uniform(0.3, 1.2)
            times = []
            for _ in range(n):
                times.append(t)
                t += random.uniform(0.25, 1.8)
        else:
            span = max(4.0, float(self.cfg.chat.ambient_interval) * 0.9)
            step = span / (n + 1)
            times = [now + step * (i + 1) + random.uniform(-0.4, 0.4) * step for i in range(n)]
        for due, (user, text) in zip(sorted(times), batch.messages):
            self._pending.append((due, bid, {"user": user, "text": text}))
        self._deliver_wake.set()

    async def _deliver_loop(self) -> None:
        while True:
            if not self._pending:
                self._deliver_wake.clear()
                await self._deliver_wake.wait()
                continue
            due, bid, msg = self._pending[0]
            delay = due - time.time()
            if delay > 0:
                self._deliver_wake.clear()
                try:
                    await asyncio.wait_for(self._deliver_wake.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
                continue  # the queue may have changed while we waited
            self._pending.pop(0)
            await self.show(msg["user"], msg["text"])

    async def show(self, user: str, text: str) -> None:
        v = self.roster.get(user)
        if v is None:
            return
        event = {"type": "chat", "id": next(self._msg_ids), "t": time.time(), "text": text, **v.public()}
        self.chat_log.append((user, text))
        self.history.append(event)
        await self.hub.broadcast(event)

    # ---- status for the control panel ------------------------------------------------

    def status(self) -> dict:
        u = self.brain.usage
        return {
            "type": "status",
            "brain": self.brain.status,
            "mode": self.brain.name,
            "billing": getattr(self.brain, "billing", "api"),
            "stopped": bool(getattr(self.brain, "cooling_down", False)),
            "plan_usage": getattr(self.brain, "plan_usage", ""),
            "plan_warning": getattr(self.brain, "plan_warning", ""),
            "screen": self.grabber.status,
            "paused": self.paused,
            "speed": self.speed,
            "uptime": time.time() - self.started,
            "calls": u.calls,
            "errors": u.errors,
            "cost": round(u.cost, 4),
            "tokens_in": u.input_tokens + u.cache_read + u.cache_write,
            "tokens_out": u.output_tokens,
            "latency": round(u.last_latency, 2),
            "notes": [n for _, n in list(self.notes)[-5:]],
            "has_shot": self.last_shot is not None,
        }

    async def push_status(self) -> None:
        await self.hub.to_panels(self.status())
