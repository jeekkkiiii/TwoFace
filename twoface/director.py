"""Decides when chat talks: gathers context, asks the brain, and drips messages out like real typing."""

from __future__ import annotations

import asyncio
import bisect
import itertools
import logging
import random
import re
import time
from collections import deque


def _words(text: str) -> set[str]:
    return set(re.findall(r"[\w']+", text.lower()))


from .brain import FRIEND_MARK, SPEEDS, Batch, Context, DemoBrain, batch_size
from . import categories
from .chatstyle import (DEFAULT_EMOTES, GROUP_OF, fix_emotes, is_repeat, overused, sounds_scripted, tidy,
                        wave_echo, wave_token)
from .moods import OLD_TONES, emotes_only, parse_moods
from .screen import Grabber, Shot, _fingerprint, looks_same, shrink
from .memory import Memory
from .viewers import Crowd, Viewer, kind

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
MEMORY_EVERY = 180  # seconds: a new memory from the stream this often (when something happened)
REPEAT_WINDOW = 40  # a message saying the same as one of the last this many is dropped
TYPING = 0.035  # seconds per character: a long message takes longer to type than "W"
MAX_TYPING = 3.5
FRIEND_WAIT = 3  # seconds: a friend talking to chat is answered this much later than you would be
BURST = 2  # a "just watching" batch shows its first few reactions straight away, then spreads out the rest


class Director:
    def __init__(self, cfg, roster: list[Viewer], brain, grabber: Grabber, hub, emotes=None):
        self.cfg = cfg
        self.roster = {v.name: v for v in roster}
        self.roster_list = roster
        self.crowd = Crowd(roster)  # who's watching, and who's typing in each batch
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
        # (time, text, who, to chat): who is "you" or a friend's name in your Discord call
        self.transcript: deque[tuple[float, str, str, bool]] = deque(maxlen=50)
        self.notes: deque[tuple[float, str]] = deque(maxlen=10)
        self.memory = Memory()  # the memory box
        from .moddesk import ModDesk

        self.desk = ModDesk(self)  # your mods: commands, polls, reminders
        self._last_memory_at = self.started
        self.last_shot: Shot | None = None
        self._last_sent_print = None  # fingerprint, scene and time of the last picture Claude saw
        self._last_sent_scene = ""
        self._last_sent_at = 0.0

        self._speech: list[str] = []
        self._friends: list[tuple[str, str, bool]] = []  # (name, text, to chat): friends' lines for the next batch
        self._friend_to_chat = False  # a friend talked to chat: answer them (after you)
        self._pending_since = 0.0  # when the oldest line not yet in a batch was said (0: none)
        self.call = None  # the Discord call (discord_call.DiscordCall), set at launch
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

    async def on_speech(self, text: str, local: bool = True) -> None:
        """A line you said (or typed in the panel). `local`: from the PC running TwoFace, not another device."""
        from .mods import addressed, team_of

        text = text.strip()
        if not text:
            return
        addr = addressed(text, team_of(self.cfg))
        if addr is not None:
            # Said to the mods (probably): they handle it in the background, and chat hears it as you talking.
            now = time.time()
            self.transcript.append((now, text, "you", False))
            await self.hub.to_panels({"type": "transcript", "text": text, "t": now, "source": "you",
                                      "to_chat": False, "to_mods": True})

            async def done(used: bool) -> None:
                self._heard(text, False if used else self._said_to_chat(text, time.time()))

            self.desk.start(addr, text, local, done)
            return
        now = time.time()
        to_chat = self._said_to_chat(text, now)
        self.transcript.append((now, text, "you", to_chat))
        await self.hub.to_panels({"type": "transcript", "text": text, "t": now, "source": "you", "to_chat": to_chat})
        self._heard(text, to_chat)

    async def on_friend_speech(self, name: str, text: str) -> None:
        """A line a friend said in your Discord call. Chat hears it; only a line said to chat is answered, and
        after yours. Friends never command the mods and never open your follow-up window."""
        text = text.strip()
        if not text:
            return
        now = time.time()
        to_chat = bool(TO_CHAT.search(text))
        self.transcript.append((now, text, name, to_chat))
        await self.hub.to_panels({"type": "transcript", "text": text, "t": now, "source": name, "to_chat": to_chat})
        self._friends.append((name, text, to_chat))
        del self._friends[:-10]
        self._pending_since = self._pending_since or now
        if to_chat:
            self._friend_to_chat = True
        if self.cfg.chat.react_to_voice:
            self._wake.set()

    def _heard(self, text: str, to_chat: bool) -> None:
        """Chat reacts to this line in an upcoming batch."""
        self._pending_since = self._pending_since or time.time()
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

    def set_mods(self, team: list[dict]) -> None:
        """Your mods changed in Settings: they're in chat (and out of it) from the next batch, no restart."""
        from .mods import mod_viewer, team_of

        self.cfg.mods.team = team
        new = [mod_viewer(m) for m in team_of(self.cfg)]
        new_names = {v.name for v in new}
        # The list is shared with the crowd and the brains: change it in place.
        keep = [v for v in self.roster_list if "mod" not in v.badges or v.chatty == ""]
        keep = [v for v in keep if v.name not in new_names]  # a mod now has a regular's name: the mod wins
        self.roster_list[:] = keep + new
        self.roster = {v.name: v for v in self.roster_list}
        self.crowd.here = {n for n in self.crowd.here if n in self.roster} | new_names
        for brain in (self.brain, self._filler):
            if hasattr(brain, "names"):
                brain.names = set(self.roster)
        self.refresh_prompt()

    def refresh_prompt(self) -> None:
        """Your name, stream description, language or webcam changed in Settings: chat's instructions are rewritten."""
        for brain in (self.brain, self._filler):
            refresh = getattr(brain, "refresh_prompt", None)
            if refresh is not None:
                refresh(self.cfg)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if paused:
            self._pending.clear()

    # ---- the memory box -------------------------------------------------------------------

    def memory_event(self) -> dict:
        return {"type": "memory", "items": self.memory.public(self.started), "limit": self.memory.limit}

    async def add_memory(self, text: str, source: str) -> dict | None:
        item = self.memory.add(text, source)
        if item is not None:
            await self.hub.to_panels(self.memory_event())
        return item

    async def edit_memory(self, item_id, text: str) -> None:
        if self.memory.edit(item_id, text):
            await self.hub.to_panels(self.memory_event())

    async def delete_memory(self, item_id) -> None:
        if self.memory.delete(item_id):
            await self.hub.to_panels(self.memory_event())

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
            if self._friend_to_chat and not self._to_chat:
                due = min(due, min_gap + FRIEND_WAIT)
        elif self._friend_to_chat and self.cfg.chat.react_to_voice:
            due = min_gap + FRIEND_WAIT
        else:
            due = self._interval()
        return due - since

    async def _mods_loop(self) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                await self.desk.tick(time.time())
            except Exception:
                log.exception("Mods' polls and reminders")

    async def run(self) -> None:
        asyncio.create_task(self._deliver_loop())
        asyncio.create_task(self._mods_loop())
        await asyncio.sleep(2)  # say hello shortly after launch (self._force starts True)
        while True:
            if self.paused:
                self._speech.clear()
                self._friends.clear()
                self._pending_since = 0.0
                self._to_chat = self._force = self._friend_to_chat = False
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
        friends, self._friends = self._friends, []
        # What was said before this batch, so Claude sees the conversation, not only chat's side of it.
        since = self._pending_since or float("inf")
        said_before = [e for e in self.transcript if e[0] < since]
        self._pending_since = 0.0
        to_chat = bool(speech) and self._to_chat
        friend_to_chat = self._friend_to_chat and any(c for _, _, c in friends)
        self._to_chat = self._force = self._friend_to_chat = False
        # "voice": you talked to chat, they answer. "friend": a friend in your Discord call talked to chat (you
        # didn't), they answer them. "talk": someone talked, but not to chat, so they just watch and react like
        # viewers of a video. "ambient": nobody talked.
        if to_chat:
            trigger = "voice"
        elif friend_to_chat:
            trigger = "friend"
        else:
            trigger = "talk" if speech or friends else "ambient"
        answer = trigger in ("voice", "friend")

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
        self._idle = self._idle + 1 if (skipped == "unchanged" and not speech and not friends) else 0
        talk_gap = max(float(self.cfg.chat.min_gap), float(self.cfg.chat.talk_gap))
        if answer:
            spread, count = 0.0, batch_size(self.speed, True, 0)  # answers come right away
        elif speech or friends:
            # Just watching while you talk: a few reactions spread over the gap, like a batch while you're quiet.
            spread, count = talk_gap * 0.9, batch_size(self.speed, False, talk_gap)
        else:
            # Sized for the normal gap, so a slowed-down idle chat is also a quieter one.
            spread, count = self._interval() * 0.9, batch_size(self.speed, False, float(self.cfg.chat.ambient_interval))

        self.crowd.drift()
        cast = self.crowd.pick(count, self.moods)
        names = self._emote_names()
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
            cast=[(v.name, kind(v)) for v in cast],
            arrived=list(self.crowd.arrived),
            overused=overused(self._recent_texts(), names),
            memories=self.memory.texts(),
            want_memory=time.time() - self._last_memory_at >= MEMORY_EVERY,
            poll=self.desk.poll_text(),
            friends=friends,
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
        if ctx.want_memory and batch is not None:
            # Nothing worth remembering: nothing is pushed out, and the next memory is due a full round later.
            self._last_memory_at = time.time()
            if batch.memory:
                await self.add_memory(batch.memory, "stream")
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
        # Friends in your Discord call show as FRIEND_MARK + their name, so the prompt can tell them apart.
        talk = [(t, "" if who == "you" else FRIEND_MARK + who, text)
                for t, text, who, _ in said_before if t >= since][-TALK_LINES:]
        return [(t - self.started, who, text) for t, who, text in sorted(chat + talk, key=lambda x: x[0])]

    def _emote_names(self) -> set[str]:
        """Emotes chat may type: the pictures this chat has, plus the well-known ones (they work as text too)."""
        pictures = self.emotes.names() if self.emotes else set()
        return set(pictures) | set(GROUP_OF) | set(DEFAULT_EMOTES)

    def _recent_texts(self) -> list[str]:
        return [text for _, _, text in list(self.chat_log)[-REPEAT_WINDOW:]]

    def _polish(self, text: str, c: dict) -> str:
        """A message as chat would really type it, or "" to drop it: emote names spelled right, no
        capitals or full stops, nothing that sounds like an AI, and not a repeat of what chat just said."""
        names = self._emote_names()
        text = fix_emotes(text, names, loose=self.emote_only)
        if self.emote_only:
            # A word slipped in ("😂 lol"): only the emoji and emotes go up.
            return emotes_only(text, self.emotes.names() if self.emotes else frozenset())
        if sounds_scripted(text, self.glaze, self.moods):
            log.debug("Dropped a scripted-sounding message: %s", text)
            return ""
        text = tidy(text, names | set(self.roster), self.moods)
        recent = self._recent_texts() + [m["text"] for _, _, m in self._pending] + c["texts"]
        if not text or is_repeat(text, recent):
            return ""
        return text

    def _queue(self, due: float, bid: int, msg: dict) -> None:
        bisect.insort(self._pending, (due, bid, msg), key=lambda p: p[0])
        self._deliver_wake.set()

    def _begin(self, trigger: str, spread: float, count: tuple[int, int]) -> None:
        self._last_due = time.time()
        self._cur = {"bid": next(self._batch_ids), "voice": trigger in ("voice", "friend"), "count": count, "n": 0,
                     "span": max(4.0, spread or float(self.cfg.chat.ambient_interval) * 0.9),
                     "start": 0.0, "last": 0.0, "cursor": 0.0, "leftovers": [], "texts": [],
                     "waves": {}, "echoed": set(), "by": {}}

    def _add(self, user: str, text: str) -> None:
        """One message of the current batch, placed in time as soon as it's written."""
        c = self._cur
        if c is None or self.paused or user not in self.roster:
            return
        text = self._polish(text, c)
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
        typing = min(MAX_TYPING, TYPING * len(text))  # "W" pops up first, a full sentence a few seconds later
        if c["voice"] or i < BURST:
            # Like people typing: the first starts right away, the next ones a moment apart.
            start = now + random.uniform(0.15, 0.6) if i == 0 else max(now + 0.2, c["cursor"] + random.uniform(0.2, 1.0))
            c["cursor"] = start
            due = start + (typing * 0.5 if i == 0 else typing)
        else:
            # The rest of a "just watching" batch is spread over the gap until the next one.
            lo, hi = c["count"]
            rest = max(1.0, (lo + hi) / 2 - BURST)
            step = c["span"] / (rest + 1)
            due = max(now + 0.3, c["last"] + 0.3, c["start"] + step * (i - BURST + 1) + random.uniform(-0.3, 0.3) * step)
        c["last"] = self._last_due = max(c["last"], due)
        c["n"] += 1
        c["texts"].append(text)
        c["by"][user] = c["by"].get(user, 0) + 1
        self._queue(due, c["bid"], {"user": user, "text": text})
        if not self.emote_only:
            self._wave(user, text, due, c)

    def _wave(self, user: str, text: str, due: float, c: dict) -> None:
        """Spam waves: when chat writes the same emote or bit twice in a batch ("ICANT", "W"), a few more viewers
        pile in, so Claude only writes the start of it. A lone one is now and then copied once."""
        names = self._emote_names()
        tok = wave_token(text, names)
        if not tok or tok in c["echoed"]:
            return
        if tok in overused(self._recent_texts(), names):  # chat has had plenty of it: no copies
            return
        seen = c["waves"].setdefault(tok, set())
        seen.add(user)
        if len(seen) >= 2:
            echoes = random.randint(1, 3)
            c["echoed"].add(tok)
        elif random.random() < 0.2:
            echoes = 1
        else:
            return
        have = self.emotes.names() if self.emotes and self.emotes.names() else set(GROUP_OF)
        busy = {u for u, k in c["by"].items() if k >= 2}  # already talked plenty this batch
        joiners = self.crowd.wavers(exclude=seen | busy)
        random.shuffle(joiners)
        t = due
        for v in joiners[:echoes]:
            t += random.uniform(0.3, 1.4)
            seen.add(v.name)
            c["by"][v.name] = c["by"].get(v.name, 0) + 1
            self._queue(t, c["bid"], {"user": v.name, "text": wave_echo(tok, have)})
            self._last_due = max(self._last_due, t)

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
            self._queue(t, c["bid"], msg)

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
        try:
            self.desk.hear(user, text)
        except Exception:  # a poll problem must not keep the message off screen or stop delivery
            log.exception("Counting a poll vote")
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
            "discord": self.call.status if self.call is not None else "",
            "discord_listen": bool(getattr(getattr(self.cfg, "discord", None), "listen", False)),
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
