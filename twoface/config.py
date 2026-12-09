"""Loads config.toml, filling in defaults for anything missing."""

from __future__ import annotations

import copy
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
        "engine": "whisper",  # or "qwen3" (Qwen3-ASR on the CPU), "browser", "off"
        "mic": "",
        "whisper_model": "auto",  # the most accurate model that's quick on this PC
        "language": "auto",  # what Whisper listens for: "auto" = any language, worked out per sentence
        "words": [],  # names and words Whisper should expect: games, friends, your channel
        "device": "auto",  # an NVIDIA graphics card when it works, else the CPU
        "sensitivity": 1.0,
        "pause_seconds": 0.7,
    },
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
    cfg = _to_ns(merged)
    cfg.viewers.regulars = regulars
    return cfg, cfg_path
