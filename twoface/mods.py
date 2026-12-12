"""The streamer's mods: who they are, when you're talking to them, and the polls and reminders they run."""

from __future__ import annotations

import itertools
import random
import re
from dataclasses import dataclass

from .viewers import COLORS, Viewer

MAX_MODS = 5
JOBS = ("settings", "polls", "questions", "memory", "all")
JOB_LABELS = {"settings": "settings", "polls": "polls & reminders", "questions": "answers questions",
              "memory": "remembers things", "all": "does everything"}
ANSWERS = ("short", "detailed")
CHATTY = {"rarely": 0.3, "sometimes": 0.7, "often": 1.5}
NAME = re.compile(r"^[A-Za-z0-9_]{2,20}$")
LIMITS = {"personality": 200, "catchphrase": 60, "emote": 30, "backstory": 200}
DETAILED_CHARS = 300  # a "detailed" mod's answer may be this long

DEFAULT_TEAM: list[dict] = [
    {"name": "Biscuit", "color": "#4DABF7", "personality": "dry and deadpan, secretly protective of the streamer",
     "job": "settings", "answer": "short", "chatty": "sometimes", "catchphrase": "hydrate or diedrate",
     "emote": "Okayge", "backstory": "modded since day one, owns three cats"},
    {"name": "Nova", "color": "#DA77F2", "personality": "chaotic, hyper, types in bursts, loves a good poll",
     "job": "polls", "answer": "short", "chatty": "often", "catchphrase": "chat behave",
     "emote": "Pog", "backstory": "joined from a raid and never left"},
    {"name": "Rex", "color": "#69DB7C", "personality": "calm know-it-all who actually knows it all, a bit smug",
     "job": "questions", "answer": "detailed", "chatty": "rarely", "catchphrase": "actually...",
     "emote": "Nerdge", "backstory": "has played every game the streamer has, usually first"},
]


def clean_mod(raw, index: int = 0) -> dict:
    """One mod from Settings or config.toml, with every field present. Raises ValueError with a message for the
    streamer when something's wrong."""
    if not isinstance(raw, dict):
        raise ValueError("Each mod needs a name.")
    name = raw.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not NAME.match(name):
        raise ValueError("Each mod needs a one word name of 2 to 20 letters, digits or _.")
    if name.lower() in RESERVED:
        raise ValueError(f"\"{name}\" can't be a mod's name: TwoFace already listens for that word.")
    out = {"name": name}
    color = raw.get("color") or COLORS[index % len(COLORS)]
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        raise ValueError(f"{name}'s colour needs to look like #4DABF7.")
    out["color"] = color
    for key, allowed, default in (("job", JOBS, "settings"), ("answer", ANSWERS, "short"),
                                  ("chatty", tuple(CHATTY), "sometimes")):
        value = raw.get(key) or default
        if value not in allowed:
            raise ValueError(f"{name}'s {key}: pick one of {', '.join(allowed)}.")
        out[key] = value
    for key, limit in LIMITS.items():
        value = raw.get(key, "")
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise ValueError(f"{name}'s {key}: at most {limit} characters of text.")
        if any(ord(c) < 32 for c in value):
            raise ValueError(f"{name}'s {key} has characters that can't be saved.")
        out[key] = value.strip()
    return out


def clean_team(value) -> list[dict]:
    if not isinstance(value, list):
        raise ValueError("The mods need to be a list.")
    if len(value) > MAX_MODS:
        raise ValueError(f"At most {MAX_MODS} mods.")
    team, names = [], set()
    for i, raw in enumerate(value):
        mod = clean_mod(raw, i)
        if mod["name"].lower() in names:
            raise ValueError(f"{mod['name']} is in the list twice.")
        names.add(mod["name"].lower())
        team.append(mod)
    return team


def team_of(cfg) -> list[dict]:
    """The mods in use; anything that doesn't pass the checks (a hand-edited config.toml) is skipped."""
    out, names = [], set()
    for i, raw in enumerate(getattr(getattr(cfg, "mods", None), "team", []) or []):
        try:
            mod = clean_mod(raw, i)
        except ValueError:
            continue
        if mod["name"].lower() not in names and len(out) < MAX_MODS:
            names.add(mod["name"].lower())
            out.append(mod)
    return out


def describe(mod: dict) -> str:
    """How a mod types, for chat's instructions."""
    bits = [f"moderator: {mod.get('personality') or 'chats like a regular'}"]
    if mod.get("catchphrase"):
        bits.append(f"catchphrase '{mod['catchphrase']}' now and then")
    if mod.get("emote"):
        bits.append(f"favourite emote {mod['emote']}")
    if mod.get("backstory"):
        bits.append(mod["backstory"])
    return "; ".join(bits)


def mod_viewer(mod: dict) -> Viewer:
    return Viewer(name=mod["name"], color=mod.get("color") or COLORS[0], personality=describe(mod),
                  badges=["mod"], chatty=mod.get("chatty", "sometimes"))


# ---- when you're talking to the mods ---------------------------------------------------------------------

LEAD = re.compile(r"^\s*(?:(hey|yo|ok|okay|oi)\b[\s,]*)?", re.I)
TEAM_WORDS = ("moderators", "moderator", "mods", "mod")
POLITE = re.compile(r"^(can|could|please|would|will)\b", re.I)


@dataclass
class Address:
    mod: str | None  # the mod you named, or None for "mods, ..."
    rest: str  # what you said to them
    strict: bool  # clearly said to them: "mods, ...", "hey mods", "mods can you ..."


def addressed(text: str, team: list[dict]) -> Address | None:
    """Your line, if it starts with "mods" or a mod's name; else None. Not strict ("mods are broken in this
    game") means it may well be ordinary talk: Claude decides, and the fixed phrases only take it if they know it."""
    if not team or not text:
        return None
    m = LEAD.match(text)
    greeted = bool(m.group(1))
    body = text[m.end():]
    words = {w: None for w in TEAM_WORDS}
    words.update({mod["name"].lower(): mod["name"] for mod in team})
    hit = re.match(r"([A-Za-z0-9_]+)(.*)$", body, re.S)
    if not hit or hit.group(1).lower() not in words:
        return None
    rest = hit.group(2)
    punct = bool(re.match(r"\s*[,:!;.-]", rest))
    rest = re.sub(r"^\s*[,:!;.\-]+\s*", "", rest).strip()
    rest = re.sub(r"[.!]+$", "", rest).strip()
    strict = greeted or punct or bool(POLITE.match(rest))
    return Address(words[hit.group(1).lower()], rest, strict)


# ---- the fixed phrases: when Claude can't read the command ---------------------------------------------------

SWITCHES = {  # words that name a setting you can turn on and off
    "chat.emote_only": r"emote[- ]?only|emotes? only",
    "chat.glaze": r"glaz(?:e|ing)",
    "chat.react_to_voice": r"react(?:ing)? to (?:my )?voice|react when i talk",
    "chat.only_when_live": r"only when live",
    "screen.skip_unchanged": r"skip unchanged",
}
ON = re.compile(r"\b(on|enable|enabled|start)\b", re.I)
OFF = re.compile(r"\b(off|disable|disabled|stop|no|not|don'?t|no more)\b", re.I)
# Without "mods," (a comma, "hey mods", "mods can you") a line is only a command when it starts like one:
# "mods emote only on" is, "mods are glazing so hard lol" isn't.
COMMAND_START = re.compile(
    r"^(turn|switch|set|make|enable|disable|start|stop|end|close|finish|pause|resume|unpause|clear|chat now|poll|"
    r"remind|cancel|delete|forget|no|don'?t|go)\b|^(emote[- ]?only|glaz\w*|\w+ mood)( (on|off))?$", re.I)
RESERVED = {"chat", "chatters", "mods", "mod", "moderator", "moderators", "note", "memory", "everyone",
            "everybody", "streamer", "hey", "yo", "ok", "okay"}
SPEEDS = {"quiet": r"quiet|calm|slow(?:er)?|chill out", "busy": r"busy|busier|fast(?:er)?|hype it up",
          "normal": r"normal speed|regular speed"}
DURATION = re.compile(r"\b(?:for|in)\s+(\d+|a|an|one|two|three|five|ten)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b",
                      re.I)
UNITS = {"second": 1, "seconds": 1, "sec": 1, "secs": 1, "minute": 60, "minutes": 60, "min": 60, "mins": 60,
         "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600}
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "five": 5, "ten": 10}


def _seconds(amount: str, unit: str) -> int:
    """Raises ValueError for anything but seconds, minutes and hours: "2 months" isn't "2 minutes"."""
    n = NUMBERS.get(amount.lower()) or int(amount)
    per = UNITS.get(unit.lower())
    if per is None:
        raise ValueError(f"unknown unit {unit!r}")
    return n * per


def _poll(rest: str) -> dict | None:
    m = re.match(r"^(?:start |make |run |do )?(?:a |the )?poll\b[\s:,-]*(.*)$", rest, re.I)
    if not m:
        return None
    body = m.group(1)
    seconds = 60
    d = DURATION.search(body)
    if d:
        seconds = _seconds(d.group(1), d.group(2))
        body = body[:d.start()] + body[d.end():]
    parts = [p.strip(" ?.!,") for p in re.split(r",|\bor\b|/|\bvs\.?\b", body, flags=re.I)]
    options = [p for p in parts if p][:4]
    if len(options) < 2:
        return None
    return {"do": "poll", "options": options, "seconds": seconds, "question": ""}


def _switched_on(text: str, found: re.Match) -> bool:
    """On or off, from the words right next to the setting's name, so "emote only on, no links" is on:
    first the word just after it ("emote only off"), then the words before it in the same part of the
    line ("turn off emote only", "no more glazing", "stop glazing")."""
    after = re.match(r"\s*[:-]?\s*(\w+(?:'\w+)?)", text[found.end():])  # not past a comma: ", no links"
    if after and ON.fullmatch(after.group(1)):
        return True
    if after and OFF.fullmatch(after.group(1)):
        return False
    before = re.split(r"[,.;!?]|\band\b|\bbut\b", text[:found.start()])[-1]
    return not OFF.search(before)


def fallback(rest: str) -> list[dict] | None:
    """The actions a line asks for, from fixed phrases, or None when it isn't one of them."""
    from .moods import MOODS

    text = rest.strip().lower()
    if not text:
        return None
    if re.search(r"\b(end|stop|close|finish)\b.*\bpoll\b", text):
        return [{"do": "end_poll"}]
    poll = _poll(rest.strip())
    if poll:
        return [poll]
    m = re.match(r"^remind me (?:in (\S+) (\w+) to (.+)|to (.+?) in (\S+) (\w+))$", text)
    if m:
        amount, unit, what = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(6), m.group(4))
        try:
            seconds = _seconds(amount, unit)
        except ValueError:  # "in 2 months", "in a while": out of range, so the mod says what's possible
            seconds = 0
        return [{"do": "remind", "seconds": seconds, "text": rest.strip()[-len(what):].strip(" .")
                 if m.group(1) else what.strip(" .")}]
    m = re.search(r"\b(?:cancel|delete|forget|remove)\b(?: the| my)?\s*(.*?)\s*reminders?\b", text)
    if m:
        return [{"do": "cancel_reminder", "text": m.group(1).strip()}]
    for action, pattern in (("pause", r"^(pause|stop) chat|^pause\b"), ("resume", r"^(resume|unpause|start) chat|^resume\b"),
                            ("clear", r"^clear (the )?chat"), ("chat_now", r"^chat now")):
        if re.search(pattern, text):
            return [{"do": action}]
    for key, pattern in SWITCHES.items():
        if re.search(pattern, text):
            # "emote only off" turns it off; "emote only" or "emote only on" turns it on.
            return [{"do": "set", "key": key, "value": _switched_on(text, re.search(pattern, text))}]
    if re.search(r"\b(no|normal|reset)\s+moods?\b|\bmoods? off\b", text):
        return [{"do": "set", "key": "chat.mood", "value": []}]
    moods = [name for name in MOODS if re.search(rf"\b{name}\b", text)]
    if moods and "mood" in text:
        return [{"do": "set", "key": "chat.mood", "value": moods}]
    for speed, pattern in SPEEDS.items():
        if re.search(rf"\b(?:{pattern})\b", text) and re.search(r"\bchat\b|\bspeed\b|^make|^go\b|\bdown\b|\bup\b", text):
            return [{"do": "set", "key": "chat.speed", "value": speed}]
    return None


# ---- polls and reminders ------------------------------------------------------------------------------------

POLL_MIN, POLL_MAX, POLL_DEFAULT = 10, 600, 60
REMIND_MIN, REMIND_MAX, MAX_REMINDERS = 60, 6 * 3600, 10


class Poll:
    """Like a Twitch poll: viewers vote with buttons, so most votes are silent. A chat message naming an
    option (or its number) is that viewer's vote and pulls the silent ones its way."""

    def __init__(self, options: list[str], seconds: float, question: str, by: str, now: float):
        self.options = [str(o).strip()[:40] for o in options if str(o).strip()][:4]
        self.seconds = min(POLL_MAX, max(POLL_MIN, float(seconds or POLL_DEFAULT)))
        self.question = str(question or "").strip()[:100]
        self.by = by
        self.started = now
        self.ends = now + self.seconds
        self.votes: dict[str, int] = {}
        self.typed: dict[str, int] = {}
        self._silent: list[tuple[float, str]] = []

    def vote(self, viewer: str, index: int) -> bool:
        if viewer in self.votes or not 0 <= index < len(self.options):
            return False
        self.votes[viewer] = index
        return True

    def hear(self, viewer: str, text: str) -> bool:
        """A chat message: a vote if it names one option (or its number) and no other."""
        t = text.lower()
        picks = set()
        for i, opt in enumerate(self.options):
            if re.search(rf"(?<!\w){re.escape(opt.lower())}(?!\w)", t) or re.fullmatch(rf"\s*{i + 1}\s*", t):
                picks.add(i)
        if len(picks) != 1:
            return False
        index = picks.pop()
        if self.vote(viewer, index):
            self.typed[viewer] = index
            return True
        return False

    def plan_silent(self, viewers: list[str], rng: random.Random) -> None:
        span = self.seconds
        self._silent = sorted((self.started + rng.uniform(1, span * 0.95), v) for v in viewers)

    def due_votes(self, now: float, rng: random.Random) -> list[tuple[str, int]]:
        out = []
        while self._silent and self._silent[0][0] <= now:
            _, viewer = self._silent.pop(0)
            if viewer in self.votes:
                continue
            weights = [1 + list(self.typed.values()).count(i) for i in range(len(self.options))]
            index = rng.choices(range(len(self.options)), weights=weights)[0]
            self.vote(viewer, index)
            out.append((viewer, index))
        return out

    def tally(self) -> list[int]:
        counts = [0] * len(self.options)
        for i in self.votes.values():
            counts[i] += 1
        return counts

    def winner(self) -> str | None:
        counts = self.tally()
        top = max(counts)
        if top == 0 or counts.count(top) > 1:
            return None
        return self.options[counts.index(top)]

    def public(self, now: float) -> dict:
        return {"question": self.question, "options": self.options, "votes": self.tally(),
                "left": max(0, int(self.ends - now + 0.5)), "seconds": int(self.seconds), "by": self.by}

    def describe(self) -> str:
        opts = ", ".join(f"{i + 1}) {o}" for i, o in enumerate(self.options))
        return (f"A poll is running{': ' + self.question if self.question else ''} ({opts}). "
                "Some viewers talk about it or say what they voted.")


class Reminders:
    def __init__(self):
        self.items: list[dict] = []
        self._ids = itertools.count(1)

    def problem(self, seconds: float, text: str, adding: int = 1) -> str:
        """Why a reminder can't be set, or "" when it can. Changes nothing."""
        if not re.sub(r"\s+", " ", str(text or "")).strip():
            return "remind you about what?"
        if not REMIND_MIN <= seconds <= REMIND_MAX:
            return "reminders go from 1 minute to 6 hours"
        if len(self.items) + adding > MAX_REMINDERS:
            return f"already holding {MAX_REMINDERS} reminders"
        return ""

    def add(self, seconds: float, text: str, by: str, now: float) -> dict | str:
        """The reminder, or why it can't be set."""
        err = self.problem(seconds, text)
        if err:
            return err
        text = re.sub(r"\s+", " ", str(text or "")).strip()[:120]
        item = {"id": next(self._ids), "text": text, "by": by, "due": now + seconds}
        self.items.append(item)
        self.items.sort(key=lambda r: r["due"])
        return item

    def matching(self, text: str) -> list[dict]:
        """The reminders that mention `text` (all of them when it's empty)."""
        words = set(re.findall(r"\w+", text.lower())) - {"the", "a", "my", "all", "reminder", "reminders"}
        return [r for r in self.items if not words or words & set(re.findall(r"\w+", r["text"].lower()))]

    def cancel(self, text: str) -> bool:
        """Cancels the reminders that mention `text` (all of them when it's empty)."""
        hit = self.matching(text)
        self.items = [r for r in self.items if r not in hit]
        return bool(hit)

    def cancel_id(self, item_id) -> bool:
        before = len(self.items)
        self.items = [r for r in self.items if r["id"] != item_id]
        return len(self.items) != before

    def due(self, now: float) -> list[dict]:
        out = [r for r in self.items if r["due"] <= now]
        self.items = [r for r in self.items if r["due"] > now]
        return out

    def public(self, now: float) -> list[dict]:
        return [{"id": r["id"], "text": r["text"], "by": r["by"], "left": max(0, int(r["due"] - now))}
                for r in self.items]
