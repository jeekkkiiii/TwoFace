"""Phonon-2 speech-to-text (voice.engine = "phonon"): Fermion Research's Phonon-2, run on the CPU.

Another tryout next to Whisper, like Qwen3-ASR (qwen3.py). It uses the same microphone and sentence code (voice.py);
only turning a sentence into text is different. Phonon-2 is a 158 MB compressed version of NVIDIA's Parakeet: quick on
the CPU, with punctuation and capitals, but it only understands English.

It runs on Fermion Research's own engine (the `fermion-research` package), which needs PyTorch. That's a big download
most people don't need, so it isn't in requirements.txt: install_command() says how to add it.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
import threading
from typing import Callable

from .config import ROOT
from .voice import SAMPLE_RATE, _bare, clean_transcript, game_first, language_code, speech_only

log = logging.getLogger("twoface.phonon")

MODEL = "phonon-2"
MAX_HOTWORDS = 25  # Phonon-2 favours at most this many names and words; it ignores the rest
CACHE = ROOT / "models" / "fermion"  # next to the Qwen3-ASR download, so it's found (and removed) with TwoFace

model_info = ""  # which model is loaded, and where, for the control panel

_model = None
_model_lock = threading.Lock()


def install_command() -> str:
    """How to add Phonon's engine to TwoFace's Python (once)."""
    if sys.platform == "win32":
        return r".venv\Scripts\python.exe -m pip install fermion-research"
    if sys.platform == "darwin":
        # Apple silicon runs Phonon on its graphics chip through MLX, which is an extra.
        return ('.venv/bin/python -m pip install "fermion-research[mlx]"' if platform.machine() == "arm64"
                else ".venv/bin/python -m pip install fermion-research")
    # On Linux the plain torch download is the 2.5 GB graphics card build: get the CPU one first.
    return (".venv/bin/python -m pip install --no-deps torch --index-url https://download.pytorch.org/whl/cpu && "
            ".venv/bin/python -m pip install fermion-research")


def not_english(cfg) -> bool:
    """voice.language asks for a language Phonon-2 can't hear ("auto" is taken as English)."""
    return language_code(cfg) not in (None, "en")


def load(cfg, report: Callable[[str], None]):
    """The Phonon-2 model, loaded once. On the CPU, so the graphics card stays with your game and OBS (on a Mac with
    Apple silicon, Phonon runs on the Mac's own graphics chip instead)."""
    global _model, model_info
    with _model_lock:
        if _model is not None:
            return _model
        os.environ.setdefault("FERMION_CACHE_DIR", str(CACHE))
        if game_first(cfg):
            # Phonon uses every core by default. Leave the rest to the game and OBS, like Whisper on the CPU.
            os.environ.setdefault("FERMION_CPU_THREADS", str(max(1, min(4, os.cpu_count() or 4))))
        import fermion

        report("loading Phonon-2 (the first time, it downloads about 160 MB)...")
        log.info("Loading Phonon-2...")
        try:
            _model = fermion.load_speech(MODEL, quiet=True)
        except SystemExit as e:  # Phonon refuses (an unsupported PC, a missing library) by exiting with a message
            raise RuntimeError(str(e) or "Phonon-2 can't run on this PC") from None
        where = "Apple silicon" if sys.platform == "darwin" and platform.machine() == "arm64" else "the CPU"
        model_info = f"Phonon-2 on {where}, English only"
        log.info("Loaded %s", model_info)
        return _model


def transcribe(model, audio, hints: str = "") -> str:
    """Text of what's said in `audio` ("" for nothing, noise or music).
    `hints`: names and words to expect, comma-separated, so they're spelled right."""
    import numpy as np

    audio = speech_only(audio)
    if audio is None or len(audio) < SAMPLE_RATE * 0.2:
        return ""
    words = [w.strip() for w in hints.split(",") if w.strip()][:MAX_HOTWORDS]
    try:
        text, _decode_seconds, _audio_seconds = model.transcribe_array(np.asarray(audio, dtype=np.float32),
                                                                       hotwords=words)
    except SystemExit as e:  # Phonon's refusals exit; here they'd end the listening thread without a word
        raise RuntimeError(str(e) or "Phonon-2 couldn't transcribe") from None
    text = clean_transcript(text)
    if hints and len(hints) > 6 and _bare(text) == _bare(hints):
        return ""  # it read the hint words back out of noise
    return text
