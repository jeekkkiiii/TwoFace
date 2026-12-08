"""Decides when chat talks: gathers context, asks the brain, and drips messages out like real typing."""

from __future__ import annotations

import asyncio
import itertools
import logging
import random
import re
import time
from collections import deque


def _words(text: str) -> set[str]:
    return set(re.findall(r"[\w']+", text.lower()))


from .brain import SPEEDS, Batch, Context, DemoBrain, batch_size
from . import categories
from .moods import OLD_TONES, emotes_only, parse_moods
from .screen import Grabber, Shot, _fingerprint, looks_same, shrink
from .viewers import Viewer

log = logging.getLogger("twoface.director")

# Talking to chat: you name them ("chat, ..."), ask them what they think, or greet or thank them.
# Anything else (thinking out loud, talking to the game or to friends) chat only watches and reacts to.
# In English and the most common streaming languages; "chat" itself works in most of them.
TO_CHAT = re.compile(
    r"\b(chat|chatters|viewers|you guys|y'?all|you all|everyone|everybody|anyone|anybody|"
    r"what do (you|y'?all|you guys) (think|reckon|say)|what would you|would you guys|have you guys|do you guys|"
    r"which one should|vote|let me know|lemme know|tell me in|hello|welcome|thanks for|thank you for"
    # Spanish, Portuguese
    r"|chicos|gente|qu[eé] (opinan|piensan|creen|dicen|pensáis|opináis)|hola|bienvenid[oa]s?|gracias por"
    r"|galera|pessoal|o que (voc[eê]s )?acham|ol[aá]|bem[- ]vind[oa]s?|obrigad[oa] pel[oa]"
    # French, Italian
    r"|les gars|tout le monde|vous en pensez|qu'?est-ce que vous|bonjour|salut|bienvenue|merci pour"
    r"|ragazzi|che ne pensate|cosa ne pensate|ciao|benvenut[oi]|grazie per"
    # German, Dutch
    r"|leute|was meint ihr|was denkt ihr|was sagt ihr|hallo|willkommen|danke f[uü]r"
    r"|jongens|wat vinden jullie|wat denken jullie|welkom|bedankt voor"
    # Polish, Turkish
    r"|czat|co my[sś]licie|cze[sś][cć]|witajcie|dzi[eę]ki za"
    r"|arkada[sş]lar|millet|ne d[uü][sş][uü]n[uü]yorsunuz|merhaba|ho[sş] geldin"
    # Russian, Ukrainian
    r"|чат|чатик|ребята|народ|как думаете|что думаете|привет|добро пожаловать|спасибо за|друзі|як думаєте)\b"
    # Japanese, Korean, Chinese: written without spaces, so no word boundaries
    r"|チャット|コメント欄|みんな|皆さん|どう思う|こんにちは|ようこそ"
    r"|채팅|여러분|다들|어떻게 생각|안녕하세요|환영"
    r"|聊天室|弹幕|彈幕|大家|你们|你們|觉得呢|覺得呢|怎么看|怎麼看|欢迎|歡迎", re.I)
# Within a conversation with chat, a question, a "you", or a short reply ("no? okay", "fair") keeps it going.
FOLLOW_UP = re.compile(
    r"[?？¿]|\b(you|your|y'?all|ustedes|vosotros|voc[eê]s|vous|ihr|euch|voi|jullie|wy|вы|вас|вам|siz)\b"
    r"|あなた|みんな|여러분|你们|你們", re.I)
SHORT_REPLY = 4  # words: a line this short said during a conversation with chat is a reply to chat
SHORT_CHARS = 25  # and no longer than this (Japanese and Chinese are written without spaces)
# Pointing at the screen: send a fresh picture even if one went out a moment ago.
SCREEN_WORDS = re.compile(
    r"\b(look|looking|see|watch|check|screen|show|showing|this one|that one|over here|over there|right here)\b"
    r"|what'?s (that|this)|what is (that|this)", re.I)
KEEP_LEFTOVERS = 3  # unshown messages from an older batch that still get shown after a newer one
CHAT_LINES = 10  # recent chat messages Claude sees with each batch
TALK_LINES = 6  # and at most this many of your own recent lines, mixed in where you said them
TALK_WINDOW = 180  # seconds: your older lines are left out
BURST = 2  # a "just watching" batch shows its first few reactions straight away, then spreads out the rest


class Director:
    def __init__(self, cfg, roster: list[Viewer], brain, grabber: Grabber, hub, emotes=None):
        self.cfg = cfg
        self.roster = {v.name: v for v in roster}
        self.roster_list = roster
        self.brain = brain
        self._filler = DemoBrain(cfg, roster)  # stands in while your plan's usage limit resets
        self.grabber = grabber
        self.emotes = emotes  # EmoteStore: emote pictures, or None
        self.hub = hub
        self.started = time.time()
        self.paused = False
        self.speed = str(cfg.chat.speed).lower() if str(cfg.chat.speed).lower() in SPEEDS else "normal"
        self.moods = parse_moods(cfg.chat.mood) or OLD_TONES.get(str(cfg.chat.tone).lower(), [])
        self.glaze = bool(getattr(cfg.chat, "glaze", False))
        self.emote_only = bool(getattr(cfg.chat, "emote_only", False))
        # What's being streamed: what you picked last time, else streamer.category from config.toml.
        self.category = categories.load_saved(getattr(cfg.streamer, "category", ""))

        self.chat_log: deque[tuple[float, str, str]] = deque(maxlen=30)  # (time, user, text) of what's been shown
        self.history: deque[dict] = deque(maxlen=50)  # same, as overlay events, for reconnecting overlays
        self.transcript: deque[tuple[float, str, str, bool]] = deque(maxlen=50)  # (time, text, "you", to chat)
        self.notes: deque[tuple[float, str]] = deque(maxlen=10)
        self.last_shot: Shot | None = None
        self._last_sent_print = None  # fingerprint, scene and time of the last picture Claude saw
        self._last_sent_scene = ""
        self._last_sent_at = 0.0

        self._speech: list[str] = []
        self._to_chat = False  # the waiting speech was said to chat, so answer soon
        self._chat_until = 0.0  # until then, what you say is a follow-up in a conversation with chat
        self._last_due = 0.0  # when the latest message of the current batch is due on screen
        self._force = True  # "Chat now" button, and the hello at launch
        self._idle = 0  # ambient batches in a row with a still screen and no talking
        self._last_call = 0.0
        self._hold_until = 0.0  # a forced batch waits until then (moods still being clicked)
        self._drop_leftovers = False  # the mood changed: don't show the older batch's leftovers
        self._wake = asyncio.Event()
        self._pending: list[tuple[float, int, dict]] = []  # (due time, batch id, message), in time order
        self._cur: dict | None = None  # the batch being written right now
        self._batch_ids = itertools.count(1)
        self._msg_ids = itertools.count(1)
        self._deliver_wake = asyncio.Event()

    # ---- inputs -------------------------------------------------------------------------

    def _said_to_chat(self, text: str, now: float) -> bool:
        """True when this line is said to chat: a question or remark to them, or a follow-up to one
        ("chat, what do you think?" ... "no? okay"). Otherwise chat is only watching."""
        follow = max(0.0, float(getattr(self.cfg.chat, "follow_up", 20)))
        if TO_CHAT.search(text):
            self._chat_until = now + follow
            return True
        if now < self._chat_until:
            if FOLLOW_UP.search(text) or (len(_words(text)) <= SHORT_REPLY and len(text) <= SHORT_CHARS):
                self._chat_until = now + follow  # the conversation goes on
            return True
        return False

    async def on_speech(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        now = time.time()
        to_chat = self._said_to_chat(text, now)
        self.transcript.append((now, text, "you", to_chat))
        await self.hub.to_panels({"type": "transcript", "text": text, "t": now, "source": "you", "to_chat": to_chat})
        self._speech.append(text)
        del self._speech[:-10]  # while paused, keep only the latest lines
        if to_chat:
            self._to_chat = True
        if self.cfg.chat.react_to_voice:
            self._wake.set()

    def trigger_now(self) -> None:
        self._force = True
        self._wake.set()

    def set_moods(self, moods: list[str]) -> None:
        """Change chat's mood live. A new batch in the new mood follows shortly, once you stop clicking."""
        if moods == self.moods:
            return
        self.moods = moods
        self._restyle()

    def set_glaze(self, on: bool) -> None:
        """Glazing on: chat showers the streamer with praise. Off: no flattery."""
        if on == self.glaze:
            return
        self.glaze = on
        self._restyle()

    def set_emote_only(self, on: bool) -> None:
        """Emote only on: every message is only emoji, like Twitch's emote-only chat."""
        if on == self.emote_only:
            return
        self.emote_only = on
        self._restyle()

    def set_category(self, name: str) -> None:
        """What's being streamed changed: chat talks like that game's community from the next batch on."""
        name = categories.clean(name)
        if name == self.category:
            return
        self.category = name
        categories.save(name)
        if name:
            log.info("Chat now knows you're streaming %s.", name)
        else:
            log.info("Nothing picked for what you're streaming: chat goes by the screen.")
        self._restyle()

    def _restyle(self) -> None:
        # Older messages in the old style aren't shown; a new batch follows once you stop clicking.
        self._drop_leftovers = True
        self._hold_until = time.time() + 2.5
        self.trigger_now()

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

    def _interval(self) -> float:
        """Seconds between "just watching" batches: longer while the screen sits still and nobody talks."""
        base = max(5.0, float(self.cfg.chat.ambient_interval))
        return base * min(3.0, 1.0 + 0.5 * self._idle)

    def _due_in(self) -> float:
        """Seconds until the next batch should start."""
        min_gap = max(1.0, float(self.cfg.chat.min_gap))
        since = time.time() - self._last_call
        if self._force:
            return max(min_gap - since, self._hold_until - time.time())
        elif self._speech and self.cfg.chat.react_to_voice:
            due = min_gap if self._to_chat else max(min_gap, float(self.cfg.chat.talk_gap))
        else:
            due = self._interval()
        return due - since

    async def run(self) -> None:
        asyncio.create_task(self._deliver_loop())
        await asyncio.sleep(2)  # say hello shortly after launch (self._force starts True)
        while True:
            if self.paused:
                self._speech.clear()
                self._to_chat = self._force = False
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=0.5)
                except asyncio.TimeoutError:
                    pass
                continue
            wait = self._due_in()
            if wait > 0:
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=wait)
                except asyncio.TimeoutError:
                    pass
                continue  # check again: you may have spoken or pressed "Chat now" meanwhile
            self._last_call = time.time()
            try:
                await self._one_batch()
            except Exception:
                log.exception("Batch failed")
            await self.push_status()

    def _new_emotes(self) -> list[str]:
        """Emotes added since the brain's prompt was written (uploaded mid-stream): chat hears about them each batch."""
        if not self.emotes:
            return []
        known = set(getattr(self.brain, "emotes", ()))
        return [n for n in self.emotes.prompt_names() if n not in known]

    def _pick_image(self, shot: Shot | None, speech: list[str]) -> tuple[bytes | None, str]:
        """Returns (picture to send or None, why it was skipped)."""
        if shot is None:
            return None, ""
        fp = _fingerprint(shot.jpeg)
        now = time.time()
        scr = self.cfg.screen
        fresh = self._last_sent_print is None or shot.scene != self._last_sent_scene
        if not fresh and bool(scr.skip_unchanged) and looks_same(fp, self._last_sent_print):
            return None, "unchanged"
        resend_after = float(scr.resend_after)
        if (not fresh and speech and resend_after > 0 and now - self._last_sent_at < resend_after
                and not SCREEN_WORDS.search(" ".join(speech))):
            return None, "recent"
        self._last_sent_print, self._last_sent_scene, self._last_sent_at = fp, shot.scene, now
        return shot.jpeg, ""

    async def _one_batch(self) -> None:
        speech, self._speech = self._speech, []
        # What you said before this batch, so Claude sees the conversation, not only chat's side of it.
        said_before = list(self.transcript)[:len(self.transcript) - len(speech)]
        to_chat = bool(speech) and self._to_chat
        self._to_chat = self._force = False
        # "voice": you talked to chat, they answer. "talk": you talked, but not to chat, so they just
        # watch and react like viewers of a video. "ambient": you're quiet.
        trigger = ("voice" if to_chat else "talk") if speech else "ambient"

        # Just watching: a smaller picture is plenty, so ask for only that much (less work for OBS).
        size = int(self.cfg.screen.max_size) if speech else int(self.cfg.screen.ambient_max_size)
        shot = await self.grabber.grab(size)
        if shot is not None:
            self.last_shot = shot
        if shot is not None and shot.live is False and bool(self.cfg.chat.only_when_live):
            # OBS isn't streaming or recording: nobody would see chat, so don't spend anything on it.
            self.brain.status = "waiting: OBS isn't streaming or recording (chat.only_when_live)"
            return
        image, skipped = self._pick_image(shot, speech)
        if image is not None and not speech:
            # Just watching: a smaller picture is plenty to react to what's on screen.
            image = shrink(image, int(self.cfg.screen.ambient_max_size))
        # A still screen with nobody talking: slow down, like real chat on a BRB screen.
        self._idle = self._idle + 1 if (skipped == "unchanged" and not speech) else 0
        talk_gap = max(float(self.cfg.chat.min_gap), float(self.cfg.chat.talk_gap))
        if to_chat:
            spread, count = 0.0, batch_size(self.speed, True, 0)  # answers come right away
        elif speech:
            # Just watching while you talk: a few reactions spread over the gap, like a batch while you're quiet.
            spread, count = talk_gap * 0.9, batch_size(self.speed, False, talk_gap)
        else:
            # Sized for the normal gap, so a slowed-down idle chat is also a quieter one.
            spread, count = self._interval() * 0.9, batch_size(self.speed, False, float(self.cfg.chat.ambient_interval))

        ctx = Context(
            trigger=trigger,
            stream_seconds=time.time() - self.started,
            scene=shot.scene if shot else "",
            image=image,
            image_skipped=skipped,
            speech=speech,
            recent_chat=self._recent(said_before),
            notes=[(t - self.started, n) for t, n in self.notes],
            count=count,
            spread=spread,
            to_chat=to_chat,
            moods=list(self.moods),
            glaze=self.glaze,
            emote_only=self.emote_only,
            emotes=self._new_emotes(),
            has_emotes=bool(self.emotes and self.emotes.names()),
            category=self.category,
        )
        self._begin(trigger, spread, ctx.count)
        if getattr(self.brain, "streams", False):
            # Each message goes up as soon as Claude has written it, not when the whole batch is done.
            batch = await self.brain.generate(ctx, on_message=self._add)
        else:
            batch = await self.brain.generate(ctx)
        if batch is None:
            self._cancel()  # it failed partway: don't show the rest of what it started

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
        if batch:
            if batch.notes and (not self.notes or batch.notes != self.notes[-1][1]):
                self.notes.append((time.time(), batch.notes))
            for user, text in batch.messages[batch.streamed:]:  # whatever wasn't handed over while writing
                self._add(user, text)
        self._end()
        if to_chat and batch:
            # You'll read chat's answers and reply to them ("no? okay"): that's still talking to chat.
            follow = max(0.0, float(getattr(self.cfg.chat, "follow_up", 20)))
            if follow:
                self._chat_until = max(self._chat_until, self._last_due + follow)

    # ---- timing: messages are placed as they arrive ----------------------------------------------

    def _schedule(self, batch: Batch, trigger: str, spread: float = 0.0) -> None:
        """Schedules a whole batch at once."""
        n = len(batch.messages)
        self._begin(trigger, spread, (n, n))
        for user, text in batch.messages:
            self._add(user, text)
        self._end()

    def _recent(self, said_before: list[tuple[float, str, str, bool]]) -> list[tuple[float, str, str]]:
        """The last few chat messages, with your own recent lines in between where you said them,
        as (stream seconds, who, text). Your lines have "" as who: you changing the subject shows up here."""
        chat = list(self.chat_log)[-CHAT_LINES:]
        since = time.time() - TALK_WINDOW
        if chat:
            since = max(since, chat[0][0] - 5)
        talk = [(t, "", text) for t, text, _, _ in said_before if t >= since][-TALK_LINES:]
        return [(t - self.started, who, text) for t, who, text in sorted(chat + talk, key=lambda x: x[0])]

    def _begin(self, trigger: str, spread: float, count: tuple[int, int]) -> None:
        self._last_due = time.time()
        self._cur = {"bid": next(self._batch_ids), "voice": trigger == "voice", "count": count, "n": 0,
                     "span": max(4.0, spread or float(self.cfg.chat.ambient_interval) * 0.9),
                     "start": 0.0, "last": 0.0, "leftovers": []}

    def _add(self, user: str, text: str) -> None:
        """One message of the current batch, placed in time as soon as it's written."""
        c = self._cur
        if c is None or self.paused or user not in self.roster:
            return
        if self.emote_only:
            # A word slipped in ("😂 lol"): only the emoji and emotes go up.
            text = emotes_only(text, self.emotes.names() if self.emotes else frozenset())
            if not text:
                return
        now = time.time()
        if c["n"] == 0:
            # Newer context goes first. A few unshown messages from the older batch still follow it,
            # so what was already written isn't thrown away; the rest is dropped as stale.
            # An answer to you doesn't keep any: older messages after it would drag chat back to what you've moved on from.
            stale = self._drop_leftovers or c["voice"]
            c["leftovers"] = [] if stale else [m for _, _, m in self._pending[:KEEP_LEFTOVERS]]
            self._drop_leftovers = False
            self._pending.clear()
            c["start"] = now
        i = c["n"]
        if c["voice"] or i < BURST:
            # Like people typing: the first right away, the next ones a moment apart.
            due = now + random.uniform(0.15, 0.6) if i == 0 else max(now + 0.2, c["last"] + random.uniform(0.2, 1.2))
        else:
            # The rest of a "just watching" batch is spread over the gap until the next one.
            lo, hi = c["count"]
            rest = max(1.0, (lo + hi) / 2 - BURST)
            step = c["span"] / (rest + 1)
            due = max(now + 0.3, c["last"] + 0.3, c["start"] + step * (i - BURST + 1) + random.uniform(-0.3, 0.3) * step)
        c["last"] = self._last_due = due
        c["n"] += 1
        self._pending.append((due, c["bid"], {"user": user, "text": text}))
        self._deliver_wake.set()

    def _cancel(self) -> None:
        """Drops the current batch's messages that haven't been shown yet."""
        if self._cur:
            bid = self._cur["bid"]
            self._pending = [p for p in self._pending if p[1] != bid]

    def _end(self) -> None:
        c, self._cur = self._cur, None
        if not c or not c["leftovers"]:
            return
        t = max(c["last"], time.time())
        for msg in c["leftovers"]:
            t += random.uniform(1.5, 4.0)
            self._pending.append((t, c["bid"], msg))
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
        self.chat_log.append((time.time(), user, text))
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
            "moods": self.moods,
            "glaze": self.glaze,
            "emote_only": self.emote_only,
            "category": self.category,
            "uptime": time.time() - self.started,
            "calls": u.calls,
            "errors": u.errors,
            "cost": round(u.cost, 4),
            "tokens_in": u.input_tokens + u.cache_read + u.cache_write,
            "tokens_out": u.output_tokens,
            "latency": round(u.last_latency, 2),
            "first_latency": round(getattr(u, "first_latency", 0.0) or u.last_latency, 2),
            "notes": [n for _, n in list(self.notes)[-5:]],
            "has_shot": self.last_shot is not None,
            "shot_t": self.last_shot.taken_at if self.last_shot is not None else 0,
        }

    async def push_status(self) -> None:
        await self.hub.to_panels(self.status())
