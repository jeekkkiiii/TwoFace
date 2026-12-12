"""Every setting in config.toml, described once: the control panel's Settings page is drawn from this list,
and every value it sends back is checked against it before anything is saved or used."""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .moods import MOODS

log = logging.getLogger("twoface.settings")

# The cards on the Settings page, in order: (group, title).
GROUPS: list[tuple[str, str]] = [
    ("streamer", "You & your stream"),
    ("chat", "Chat"),
    ("viewers", "Viewers"),
    ("mods", "Mods"),
    ("claude", "Claude"),
    ("screen", "Screen"),
    ("obs", "OBS"),
    ("voice", "Voice"),
    ("discord", "Discord"),
    ("emotes", "Emotes"),
    ("performance", "Performance"),
    ("updates", "Updates"),
    ("advanced", "Advanced"),
]

MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
LANGUAGES = ("auto", "English", "Spanish", "French", "German", "Portuguese", "Japanese", "Korean", "Chinese")
BADGES = ("mod", "vip", "sub")
MAX_REGULARS = 50
MAX_WORDS = 100


@dataclass(frozen=True)
class Setting:
    key: str           # "chat.speed": the table and key in config.toml
    label: str
    help: str
    kind: str          # bool, int, float, str, text, choice, choice_or_text, words, moods, regulars, secret, category, mic,
                       # discord_me
    group: str
    live: bool         # True: takes effect as soon as it's saved. False: after a restart
    choices: tuple = ()
    min: float | None = None
    max: float | None = None
    maxlen: int = 200
    local_only: bool = False  # can only be changed from the PC running TwoFace (on top of everything else)
    blank: bool = False       # an empty text is allowed


def _s(key, label, help, kind, group, live, **kw) -> Setting:
    return Setting(key, label, help, kind, group, live, **kw)


SETTINGS: list[Setting] = [
    # You & your stream. All live: chat's instructions are rewritten when these change.
    _s("streamer.name", "Your name", "What chat calls you. Leave it empty and chat just says \"streamer\".",
       "str", "streamer", True, maxlen=60, blank=True),
    _s("streamer.description", "About your stream", "One or two sentences. Chat uses this to sound like they know you.",
       "text", "streamer", True, maxlen=500, blank=True),
    _s("streamer.language", "Chat's language",
       "The language chat types in. \"auto\" follows whatever language you're speaking.",
       "choice_or_text", "streamer", True, choices=LANGUAGES, maxlen=40),
    _s("streamer.category", "What you're streaming",
       "Chat talks like that game's community. Same as the picker on the control panel.",
       "category", "streamer", True, maxlen=60, blank=True),
    _s("streamer.camera", "Webcam corner", "Where your webcam is, so chat knows the person in that corner is you.",
       "choice", "streamer", True, choices=("", "top-left", "top-right", "bottom-left", "bottom-right")),

    # Chat
    _s("chat.speed", "How busy chat is", "Quiet, normal or busy. Same as the buttons on the control panel.",
       "choice", "chat", True, choices=("quiet", "normal", "busy")),
    _s("chat.mood", "Chat's mood", "None picked = normal chat. Pick several for a mix.", "moods", "chat", True),
    _s("chat.glaze", "Glazing", "Chat showers you with praise and compliments.", "bool", "chat", True),
    _s("chat.emote_only", "Emote only", "Viewers only type emotes and emoji, like Twitch's emote-only chat.",
       "bool", "chat", True),
    _s("chat.ambient_interval", "Seconds between batches",
       "How often chat reacts to the screen while you're not talking. Lower reacts sooner but uses more of your plan.",
       "int", "chat", True, min=5, max=600),
    _s("chat.react_to_voice", "React when you talk", "Chat reacts to what you say.", "bool", "chat", True),
    _s("chat.min_gap", "Quickest answer (seconds)",
       "When you talk to chat, they answer this many seconds after their last batch, at the soonest.",
       "int", "chat", True, min=1, max=120),
    _s("chat.follow_up", "Follow-ups (seconds)",
       "After you talk to chat, your next lines count as follow-ups for this long. 0 = no follow-ups.",
       "int", "chat", True, min=0, max=120),
    _s("chat.talk_gap", "Reacting to other talk (seconds)",
       "When you're not talking to chat, they react to what you say at most this often.",
       "int", "chat", True, min=0, max=300),
    _s("chat.max_message_chars", "Longest message", "In characters.", "int", "chat", True, min=20, max=500),
    _s("chat.when_stopped", "When your plan's limit is reached",
       "\"canned\" shows free pre-written lines so chat doesn't go dead. \"silent\" goes quiet until Claude is back.",
       "choice", "chat", True, choices=("canned", "silent")),
    _s("chat.only_when_live", "Only when live", "OBS only: stay quiet, and spend nothing, unless OBS is streaming or recording.",
       "bool", "chat", True),

    # Viewers
    _s("viewers.count", "How many viewers", "How many different fake viewers exist.", "int", "viewers", False,
       min=1, max=200),
    _s("viewers.seed", "Same viewers every stream",
       "The same number gives the same regulars every stream. 0 = new random viewers every launch.",
       "int", "viewers", False, min=0, max=999999),
    _s("viewers.regulars", "Your regulars", "Viewers of your own, added on top of the generated ones.",
       "regulars", "viewers", False),

    # Mods
    _s("mods.team", "Your mods",
       "Talk to them out loud: \"mods, emote only on\", or by name: \"Biscuit, remind me in 20 minutes to drink "
       "water\". Each has a one word name, a job and their own personality.", "mods", "mods", True),

    # Claude
    _s("claude.connection", "How TwoFace reaches Claude",
       "\"subscription\": your own Claude plan through Claude Code. \"api\": a Claude Console API account, billed per use.",
       "choice", "claude", False, choices=("subscription", "api")),
    _s("claude.model", "Model", "Which Claude model writes the chat. Opus reacts best; Haiku is much lighter.",
       "choice_or_text", "claude", False, choices=MODELS, maxlen=80),
    _s("claude.effort", "Thinking effort", "How hard the model thinks before answering. Low is fastest, and chat doesn't need more.",
       "choice", "claude", True, choices=("low", "medium", "high")),
    _s("claude.ambient_model", "Cheaper model for just watching",
       "API only. Used when chat is just watching; replies to you keep the model above. Empty = the same model.",
       "choice_or_text", "claude", False, choices=("",) + MODELS, maxlen=80, blank=True),
    _s("claude.api_key", "API key", "API only. Leave empty to use `ant auth login` or ANTHROPIC_API_KEY.",
       "secret", "claude", False, maxlen=300),
    _s("claude.stop_at_percent", "Stop at (% of your plan)",
       "Subscription only: TwoFace stops asking Claude when your plan's limit reaches this, and starts again after it resets.",
       "int", "claude", False, min=10, max=100),

    # Screen
    _s("screen.mode", "Where chat watches from",
       "\"obs\": what OBS is sending. \"monitor\": a screenshot of your monitor. \"off\": chat can't see the screen.",
       "choice", "screen", False, choices=("obs", "monitor", "off")),
    _s("screen.source", "OBS source or scene",
       "Empty = whatever scene is live. Tip: pick your game capture so chat doesn't read its own messages.",
       "str", "screen", False, blank=True),
    _s("screen.monitor", "Monitor number", "For \"monitor\" mode. 1 = your main monitor.", "int", "screen", False,
       min=1, max=16),
    _s("screen.max_size", "Picture size", "Long edge in pixels. Bigger pictures use more of your plan.",
       "int", "screen", True, min=256, max=4096),
    _s("screen.ambient_max_size", "Picture size when just watching", "A smaller picture saves usage.",
       "int", "screen", True, min=128, max=4096),
    _s("screen.skip_unchanged", "Skip unchanged screens", "Don't resend the picture when the screen hasn't changed.",
       "bool", "screen", True),
    _s("screen.resend_after", "New picture while talking (seconds)",
       "While you talk, send a new picture at most this often. 0 = a picture with every batch.",
       "int", "screen", True, min=0, max=600),

    # OBS
    _s("obs.host", "OBS address", "Usually localhost.", "str", "obs", False),
    _s("obs.port", "OBS port", "From OBS > Tools > WebSocket Server Settings > Show Connect Info.", "int", "obs", False,
       min=1, max=65535),
    _s("obs.password", "OBS password", "From OBS > Tools > WebSocket Server Settings > Show Connect Info.",
       "secret", "obs", False),

    # Voice
    _s("voice.engine", "How chat hears you",
       "\"whisper\": speech-to-text on your PC. \"cohere\", \"fluid\": newer models, also on your PC, with fewer "
       "mistakes (compare them with bench.bat). \"qwen3\": a tryout alternative. \"phonon\": a quick tryout for English "
       "and European languages, needs a one-time install (see README). \"browser\": Chrome or Edge's mic. \"off\": no listening.",
       "choice", "voice", False, choices=("whisper", "cohere", "fluid", "qwen3", "phonon", "browser", "off")),
    _s("voice.mic", "Microphone", "System default, or pick one.", "mic", "voice", False, blank=True),
    _s("voice.language", "What language you speak",
       "\"auto\" works out every sentence's language by itself. Pick one if you only speak that: a little more accurate.",
       "choice_or_text", "voice", False, choices=LANGUAGES, maxlen=40),
    _s("voice.words", "Words chat should hear right",
       "Your games, friends, channel, catchphrases. Your name and \"chat\" are always included.", "words", "voice", False),
    _s("voice.whisper_model", "Whisper model", "\"auto\" picks the most accurate one that's still quick on your PC.",
       "choice", "voice", False,
       choices=("auto", "tiny", "base", "small", "medium", "large-v3-turbo", "tiny.en", "base.en", "small.en")),
    _s("voice.device", "Where Whisper runs", "\"auto\", \"cuda\" (an NVIDIA graphics card) or \"cpu\".",
       "choice", "voice", False, choices=("auto", "cuda", "cpu")),
    _s("voice.sensitivity", "Mic sensitivity",
       "Raise it if chat misses your words, lower it if it picks up keyboard or background noise.",
       "float", "voice", False, min=0.1, max=5.0),
    _s("voice.pause_seconds", "Pause before a sentence ends", "In seconds.", "float", "voice", False, min=0.2, max=3.0),

    # Emotes, performance, updates
    _s("emotes.auto_download", "Download emotes on first launch",
       "Fetch Twitch, BTTV and 7TV emote pictures the first time TwoFace starts.", "bool", "emotes", False),
    _s("performance.game_first", "Your game and OBS go first",
       "Keeps Whisper off the graphics card and runs TwoFace at lower priority, so your stream never stutters.",
       "bool", "performance", False),
    _s("updates.auto", "Install updates by itself",
       "Every start, TwoFace checks GitHub and installs the newest version. Off: it only tells you.",
       "bool", "updates", False),

    # Discord: friends in your voice channel. All live: the bot joins, leaves or logs in again straight away.
    _s("discord.listen", "Listen on Discord",
       "Chat hears your friends in your Discord voice channel and reacts to them. What they say is turned into text "
       "and sent to Claude, like what you say, so let them know. Same as the switch on the control panel.",
       "bool", "discord", True),
    _s("discord.token", "Bot token",
       "From the Discord bot you made (see \"Hear your friends on Discord\" in the README). Stays on this PC.",
       "secret", "discord", True, maxlen=120, local_only=True),
    _s("discord.me", "You on Discord",
       "Only you can call the bot in with /silahkan, and it doesn't hear you twice (TwoFace already hears your mic). "
       "Set by itself the first time you type /silahkan in Discord. Or pick yourself here; \"Not picked\" resets it.",
       "discord_me", "discord", True, blank=True),

    # Advanced
    _s("claude.cli_path", "Claude Code location",
       "Only if TwoFace can't find Claude Code by itself: the full path to claude.exe (Windows) or claude.",
       "str", "advanced", False, local_only=True, blank=True, maxlen=400),
    _s("updates.repo", "Update source (GitHub repo)", "Leave as it is unless you run your own copy of TwoFace.",
       "str", "advanced", False, local_only=True),
    _s("updates.branch", "Update branch", "Leave as it is unless you run your own copy of TwoFace.",
       "str", "advanced", False, local_only=True),
    _s("server.host", "Server address",
       "Keep 127.0.0.1 unless OBS runs on another PC. 0.0.0.0 lets other devices on your network reach TwoFace.",
       "str", "advanced", False, local_only=True),
    _s("server.port", "Server port", "The overlay and control panel are served on this port.", "int", "advanced",
       False, local_only=True, min=1024, max=65535),
    _s("server.token", "Access token",
       "Only matters when other devices can reach TwoFace. Leave empty and TwoFace makes one.",
       "secret", "advanced", False, local_only=True),
]

BY_KEY: dict[str, Setting] = {s.key: s for s in SETTINGS}


def public_schema() -> list[dict]:
    """The list for the control panel."""
    return [{**asdict(s), "choices": list(s.choices)} for s in SETTINGS]


def current(cfg, key: str) -> Any:
    """The value TwoFace is using now."""
    return _get(cfg, key)


def _get(cfg, key: str) -> Any:
    table, name = key.split(".", 1)
    return getattr(getattr(cfg, table), name)


def values(cfg, category: str) -> dict[str, Any]:
    """Every setting's current value. Secrets only say whether they're set."""
    out: dict[str, Any] = {}
    for s in SETTINGS:
        if s.key == "streamer.category":
            out[s.key] = category
        elif s.kind == "secret":
            out[s.key] = {"set": bool(str(_get(cfg, s.key) or "").strip())}
        elif s.kind in ("regulars", "mods"):
            out[s.key] = [dict(r) for r in (_get(cfg, s.key) or []) if isinstance(r, dict)]
        elif s.kind in ("words", "moods"):
            value = _get(cfg, s.key)
            out[s.key] = list(value) if isinstance(value, (list, tuple)) else ([value] if value else [])
        else:
            out[s.key] = _get(cfg, s.key)
    return out


class Invalid(ValueError):
    pass


def _text(value: Any, s: Setting) -> str:
    if not isinstance(value, str):
        raise Invalid("This needs to be text.")
    value = value.strip()
    if len(value) > s.maxlen:
        raise Invalid(f"At most {s.maxlen} characters.")
    if not value and not s.blank:
        raise Invalid("This can't be empty.")
    if any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise Invalid("That has characters that can't be saved.")
    return value


def _number(value: Any, s: Setting) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Invalid("This needs to be a number.")
    if isinstance(value, float) and not math.isfinite(value):
        raise Invalid("This needs to be a number.")
    if s.kind == "int":
        if isinstance(value, float):
            if not value.is_integer():
                raise Invalid("This needs to be a whole number.")
            value = int(value)
    else:
        value = float(value)
    if s.min is not None and value < s.min or s.max is not None and value > s.max:
        lo = int(s.min) if s.kind == "int" else s.min
        hi = int(s.max) if s.kind == "int" else s.max
        raise Invalid(f"Pick a number from {lo} to {hi}.")
    return value


def _check(s: Setting, value: Any) -> Any:
    kind = s.kind
    if kind == "bool":
        if not isinstance(value, bool):
            raise Invalid("This needs to be on or off.")
        return value
    if kind in ("int", "float"):
        return _number(value, s)
    if kind in ("str", "text", "choice_or_text", "category", "mic"):
        return _text(value, s)
    if kind == "choice":
        if value not in s.choices:
            raise Invalid("Pick one of the options.")
        return value
    if kind == "secret":
        if value is None:
            return ""  # Clear
        return _text(value, Setting(s.key, s.label, s.help, "str", s.group, s.live, maxlen=s.maxlen, blank=True))
    if kind == "moods":
        if not isinstance(value, list) or not all(isinstance(m, str) and m in MOODS for m in value):
            raise Invalid("Pick moods from the list.")
        return list(dict.fromkeys(value))
    if kind == "words":
        if not isinstance(value, list) or not all(isinstance(w, str) for w in value):
            raise Invalid("This needs to be a list of words.")
        words = [w.strip() for w in value if w.strip()]
        if len(words) > MAX_WORDS or any(len(w) > 60 for w in words):
            raise Invalid(f"At most {MAX_WORDS} words, of 60 characters each.")
        return list(dict.fromkeys(words))
    if kind == "regulars":
        if not isinstance(value, list) or len(value) > MAX_REGULARS:
            raise Invalid(f"At most {MAX_REGULARS} regulars.")
        out, names = [], set()
        for reg in value:
            if not isinstance(reg, dict):
                raise Invalid("Each regular needs a name.")
            name = reg.get("name")
            if not isinstance(name, str) or not (1 <= len(name.strip()) <= 25):
                raise Invalid("Each regular needs a name of 1 to 25 characters.")
            name = name.strip()
            if name.lower() in ("note", "memory"):
                raise Invalid(f"\"{name}\" can't be a viewer's name: TwoFace uses it for chat's notes.")
            if name.lower() in names:
                raise Invalid(f"{name} is in the list twice.")
            names.add(name.lower())
            personality = reg.get("personality", "")
            if not isinstance(personality, str) or len(personality) > 200:
                raise Invalid(f"{name}'s personality: at most 200 characters of text.")
            badges = reg.get("badges", [])
            if not isinstance(badges, list) or not all(b in BADGES for b in badges):
                raise Invalid(f"{name}'s badges can only be mod, vip and sub.")
            entry = {"name": name}
            if personality.strip():
                entry["personality"] = personality.strip()
            if badges:
                entry["badges"] = list(dict.fromkeys(badges))
            out.append(entry)
        return out
    if kind == "discord_me":
        if not isinstance(value, str) or not (value == "" or (value.isdigit() and 15 <= len(value) <= 25)):
            raise Invalid("Pick yourself from the list.")
        return value
    if kind == "mods":
        from .mods import clean_team

        try:
            return clean_team(value)
        except ValueError as e:
            raise Invalid(str(e)) from None
    raise Invalid("This setting can't be changed here.")


def validate(changes: dict, local: bool) -> tuple[dict[str, Any], dict[str, str]]:
    """(clean values, errors by key). Only keys in `changes` are checked; nothing else changes."""
    clean: dict[str, Any] = {}
    errors: dict[str, str] = {}
    if not isinstance(changes, dict):
        return {}, {"": "Nothing to save."}
    for key, value in changes.items():
        s = BY_KEY.get(key) if isinstance(key, str) else None
        if s is None:
            errors[str(key)[:80]] = "Unknown setting."
            continue
        if s.local_only and not local:
            errors[key] = "Change this on the PC running TwoFace."
            continue
        try:
            clean[key] = _check(s, value)
        except Invalid as e:
            errors[key] = str(e)
    return clean, errors


# Set through the director, which keeps its own copy and restyles chat when they change.
DIRECTOR_SETTERS = {
    "chat.mood": "set_moods",
    "chat.glaze": "set_glaze",
    "chat.emote_only": "set_emote_only",
    "streamer.category": "set_category",
    "mods.team": "set_mods",
}
# Tell the Discord call (it joins, leaves or logs in again).
CALL_KEYS = {"discord.listen", "discord.token", "discord.me"}
PROMPT_KEYS = {"streamer.name", "streamer.description", "streamer.language", "streamer.camera"}


def apply(cfg, director, clean: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Use checked settings now where TwoFace can. Returns (applied now, waiting for a restart), sorted.
    Settings that need a restart are left alone in cfg: they're used when TwoFace starts again."""
    now, later = [], []
    for key, value in clean.items():
        s = BY_KEY[key]
        if not s.live:
            later.append(key)
            continue
        now.append(key)
        if key != "streamer.category":
            table, name = key.split(".", 1)
            setattr(getattr(cfg, table), name, value)
        if key == "chat.speed":
            director.speed = value
        elif key in DIRECTOR_SETTERS:
            getattr(director, DIRECTOR_SETTERS[key])(value)
    if PROMPT_KEYS & set(now):
        director.refresh_prompt()
    call = getattr(director, "call", None)
    if CALL_KEYS & set(now) and call is not None:
        call.settings_changed()
    return sorted(now), sorted(later)


class QuickSaver:
    """Saves the control panel's quick buttons (speed, mood, glaze, emote only) to config.toml. Clicks come in
    bursts, so it writes once they stop for `delay` seconds. flush() writes anything still waiting."""

    def __init__(self, cfg_path: Path | None, delay: float = 1.0):
        self.cfg_path = cfg_path
        self.delay = delay
        self.waiting: dict[str, Any] = {}
        self._timer: asyncio.TimerHandle | None = None

    def queue(self, changes: dict[str, Any]) -> None:
        if self.cfg_path is None or not changes:
            return
        self.waiting.update(changes)
        if self._timer is not None:
            self._timer.cancel()
        self._timer = asyncio.get_running_loop().call_later(self.delay, self.flush)

    def flush(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if not self.waiting or self.cfg_path is None:
            return
        from . import config

        changes, self.waiting = self.waiting, {}
        try:
            config.save(self.cfg_path, changes)
        except config.SaveError as e:
            self.waiting = {**changes, **self.waiting}  # tried again with the next change, or when TwoFace stops
            log.warning("Couldn't remember your chat settings: %s", e)
