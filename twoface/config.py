"""Loads config.toml, filling in defaults for anything missing."""

from __future__ import annotations

import copy
import os
import shutil
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "config.example.toml"

DEFAULTS: dict[str, Any] = {
    "streamer": {"name": "", "description": "", "language": "auto", "category": "",
                 "camera": "top-left"},  # where your webcam sits in the picture; "" = no webcam
    "claude": {"connection": "subscription", "model": "claude-opus-5-5", "effort": "low", "api_key": "", "cli_path": "",
               "stop_at_percent": 95, "ambient_model": ""},
    "chat": {
        "speed": "normal",
        "mood": [],
        "glaze": False,  # True: chat showers you with praise. Also a button in the control panel
        "emote_only": False,  # True: chat only types emoji. Also a button in the control panel
        "tone": "",  # before moods existed: "wholesome", "playful" or "roast"
        "ambient_interval": 45,
        "react_to_voice": True,
        "min_gap": 5,
        "talk_gap": 12,
        "follow_up": 20,  # seconds a conversation with chat stays open for follow-ups like "no? okay"
        "max_message_chars": 140,
        "when_stopped": "canned",
        "only_when_live": False,
    },
    "viewers": {"count": 30, "seed": 7, "regulars": []},
    # Your mods (Settings > Mods): talk to them out loud, "mods, ..." or by name.
    "mods": {"team": None},  # None: the starter team (filled in by load); [] = no mods
    "screen": {
        "mode": "obs",
        "source": "",
        "monitor": 1,
        "max_size": 1024,
        "ambient_max_size": 512,
        "skip_unchanged": True,
        "resend_after": 15,
    },
    "obs": {"host": "localhost", "port": 4455, "password": ""},
    "voice": {
        "engine": "whisper",  # or "cohere", "fluid", "qwen3", "phonon" (other models, on the CPU), "browser", "off"
        "mic": "",
        "whisper_model": "auto",  # the most accurate model that's quick on this PC
        "language": "auto",  # what Whisper listens for: "auto" = any language, worked out per sentence
        "words": [],  # names and words Whisper should expect: games, friends, your channel
        "device": "auto",  # an NVIDIA graphics card when it works, else the CPU
        "sensitivity": 1.0,
        "pause_seconds": 0.7,
    },
    # Your friends in a Discord voice channel (Settings > Discord): a bot you make hears them, chat reacts.
    "discord": {"listen": False, "token": "", "me": ""},
    "server": {"host": "127.0.0.1", "port": 8765, "token": ""},
    # auto_download: on first launch, fetch Twitch, BTTV and 7TV emote pictures into the emotes/ folder.
    "emotes": {"auto_download": True},
    # auto: at launch, install the newest TwoFace from GitHub (repo, branch). Your settings and emotes stay.
    "updates": {"auto": True, "repo": "jeekkkiiii/twoface", "branch": "main"},
    # game_first: keep the graphics card for your game and OBS (Whisper on the CPU unless voice.device = "cuda"),
    # and run TwoFace at lower priority so the game and OBS always go first.
    "performance": {"game_first": True},
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _to_ns(value: Any) -> Any:
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _to_ns(v) for k, v in value.items()})
    return value


def load(path: str | None = None) -> tuple[SimpleNamespace, Path]:
    """Return (config, path_used). Creates config.toml from the example on first run."""
    cfg_path = Path(path) if path else ROOT / "config.toml"
    if not cfg_path.exists() and path is None and EXAMPLE.exists():
        shutil.copyfile(EXAMPLE, cfg_path)
        print(f"Created {cfg_path.name} from the example. Edit it to customise your chat.")
    data: dict[str, Any] = {}
    if cfg_path.exists():
        try:  # it may hold your API key and OBS password: readable by you only (no effect on Windows)
            cfg_path.chmod(0o600)
        except OSError:
            pass
        with cfg_path.open("rb") as f:
            data = tomllib.load(f)
    merged = _merge(DEFAULTS, data)
    # Regulars stay plain dicts: they're a list of tables.
    regulars = merged["viewers"].pop("regulars", []) or []
    team = merged["mods"].pop("team", None)
    if team is None:
        from .mods import DEFAULT_TEAM

        team = DEFAULT_TEAM
    cfg = _to_ns(merged)
    cfg.viewers.regulars = regulars
    cfg.mods.team = [dict(m) for m in team if isinstance(m, dict)] if isinstance(team, list) else []
    return cfg, cfg_path


class SaveError(Exception):
    """Settings couldn't be saved. The message is for the streamer."""


def _toml_value(tomlkit, key: str, value: Any):
    if key in ("viewers.regulars", "mods.team"):
        arr = tomlkit.array()
        for reg in value:
            table = tomlkit.inline_table()
            table.update(reg)
            arr.append(table)
        return arr.multiline(bool(value))
    return value


def save(cfg_path: Path, changes: dict[str, Any]) -> None:
    """Write changed settings ("chat.speed": "busy") into config.toml, keeping its comments and layout.
    A missing table or key is added at the end of its table. Nothing is written if the file can't be read."""
    cfg_path = Path(cfg_path)
    try:  # imported here: an install from before Settings existed may not have it, and must still start
        import tomlkit
        from tomlkit.exceptions import ParseError
    except ImportError as e:
        raise SaveError("Settings can't be saved yet: TwoFace needs one more thing installed. Close TwoFace "
                        "and start it once with start.bat (Windows) or start.sh (Mac, Linux).") from e
    try:
        text = cfg_path.read_text("utf-8") if cfg_path.exists() else ""
    except OSError as e:
        raise SaveError(f"Couldn't read {cfg_path.name} ({e.strerror}), so nothing was saved.") from e
    try:
        doc = tomlkit.parse(text)
    except ParseError as e:
        raise SaveError(f"{cfg_path.name} has a mistake (line {e.line}), so nothing was saved: "
                        "fix it or remove that line.") from e
    for dotted, value in changes.items():
        table_name, key = dotted.split(".", 1)
        if table_name not in doc:
            doc.add(table_name, tomlkit.table())
        table = doc[table_name]
        if not isinstance(table, dict):  # say "chat = 5" where a [chat] section belongs
            raise SaveError(f"In {cfg_path.name}, {table_name} should be a section ([{table_name}]) but it's set "
                            f"to a single value, so nothing was saved: fix it or remove that line.")
        try:
            table[key] = _toml_value(tomlkit, dotted, value)
        except (TypeError, ValueError) as e:
            raise SaveError(f"Couldn't save {dotted} into {cfg_path.name}: the file isn't laid out as TwoFace "
                            "expects, so nothing was saved.") from e
        if dotted == "chat.mood" and "tone" in table:
            del table["tone"]  # the setting from before moods existed: it would come back otherwise
    dumped = tomlkit.dumps(doc)
    try:  # never replace a file TwoFace could read with one it can't
        tomllib.loads(dumped)
    except tomllib.TOMLDecodeError as e:
        raise SaveError(f"Saving would have broken {cfg_path.name}, so nothing was saved.") from e
    tmp = cfg_path.with_name(cfg_path.name + ".tmp")
    try:
        tmp.write_text(dumped, "utf-8")
        try:  # it may hold your API key and OBS password: readable by you only (no effect on Windows)
            tmp.chmod(0o600)
        except OSError:
            pass
        os.replace(tmp, cfg_path)
    except OSError as e:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise SaveError(f"Couldn't save {cfg_path.name} ({e.strerror}).") from e
