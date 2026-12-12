"""The streamer's mods: who they are, when you're talking to them, and the polls and reminders they run."""

from __future__ import annotations

import itertools
import random
import re
from dataclasses import dataclass

from .viewers import COLORS, Viewer

MAX_MODS = 5
JOBS = ("settings", "polls", "questions", "memory")
JOB_LABELS = {"settings": "settings", "polls": "polls & reminders", "questions": "answers questions",
              "memory": "remembers things"}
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
