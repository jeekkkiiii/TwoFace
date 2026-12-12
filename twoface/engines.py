"""Two more speech-to-text engines, both run on the CPU with sherpa-onnx (like Qwen3-ASR, see qwen3.py):

  voice.engine = "cohere"  Cohere Transcribe 2.0 nano, 8-bit. The most accurate small model on the Open ASR
                           Leaderboard (5.77% average word error rate, December 2026). 14 languages.
  voice.engine = "fluid"   Fluid Speech Pro, 8-bit, a tuned NVIDIA Parakeet (6.06%). 25 European languages,
                           and it works out which one you speak by itself.

Both are free: the files download from Hugging Face the first time, pinned to one version so they never change
under you, and everything runs on your PC. They use the same microphone and sentence code as Whisper (voice.py);
only turning a sentence into text is different. Neither can be told words to expect (voice.words).
"""

from __future__ import annotations

import logging
import os
import re
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import ROOT
from .voice import SAMPLE_RATE, clean_transcript, language_code, speech_only

log = logging.getLogger("twoface.engines")

MODELS = ROOT / "models"


@dataclass(frozen=True)
class Engine:
    key: str  # its voice.engine value
    name: str  # for the control panel and twoface.log
    repo: str  # on Hugging Face
    revision: str  # the exact version downloaded
    files: tuple[str, ...]
    size_mb: int  # all the files together
    languages: frozenset[str]  # language codes it can be told; empty: it works the language out itself


ENGINES = {
    # Cohere's model, made into sherpa-onnx's format by Sporer (Apache 2.0).
    "cohere": Engine(
        "cohere", "Cohere Transcribe 2.0 nano", "Sporer/sherpa-onnx-cohere-transcribe-2.0-nano-int8",
        "9bff1a1247b6d156ed361deecbebbc644faeba79",
        ("encoder.onnx", "encoder.onnx.data", "decoder.onnx", "decoder.onnx.data", "tokens.txt"), 520,
        frozenset({"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"})),
    # FluidVoice's own ONNX version (CC BY 4.0).
    "fluid": Engine(
        "fluid", "Fluid Speech Pro", "FluidVoice-Labs/fluid-speech-pro-onnx",
        "fa588e9f87f1b9ad0ca2e2d8f7eaf84dc3803581",
        ("encoder-model.int8.onnx", "encoder-model.int8.onnx.data", "decoder.int8.onnx", "decoder.int8.onnx.data",
         "joiner.int8.onnx", "joiner.int8.onnx.data", "vocab.txt"), 800,
        frozenset()),
}

_models: dict[str, object] = {}
_lock = threading.Lock()


def model_folder(engine: Engine) -> Path:
    return MODELS / engine.repo.replace("/", "--")


def download(engine: Engine, report: Callable[[str], None]) -> Path:
    """The engine's folder, with any missing files downloaded. Each file is saved under a temporary name and only
    renamed once it's complete, so a download that stops halfway is simply picked up again next time."""
    folder = model_folder(engine)
    missing = [f for f in engine.files if not (folder / f).exists()]
    if not missing:
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    total, got, shown = engine.size_mb << 20, 0, -1
    log.info("Downloading %s (about %d MB, once) from huggingface.co/%s", engine.name, engine.size_mb, engine.repo)
    for name in missing:
        url = f"https://huggingface.co/{engine.repo}/resolve/{engine.revision}/{name}"
        part = folder / (name + ".part")
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
                    got += len(chunk)
                    pct = min(99, got * 100 // total)
                    if pct != shown:
                        shown = pct
                        report(f"downloading {engine.name} (about {engine.size_mb} MB, once): {pct}%")
        except BaseException:
            part.unlink(missing_ok=True)
            if not any(folder.iterdir()):
                folder.rmdir()
            raise
        os.replace(part, folder / name)
    return folder


def load(key: str, cfg, report: Callable[[str], None]):
    """The engine's recognizer, loaded once. Always on the CPU: the graphics card stays with your game and OBS."""
    engine = ENGINES[key]
    with _lock:
        if key in _models:
            return _models[key]
        import sherpa_onnx

        folder = download(engine, report)
        report(f"loading {engine.name} on the CPU...")
        threads = max(1, min(4, os.cpu_count() or 4))  # like Whisper on the CPU
        if key == "cohere":
            model = sherpa_onnx.OfflineRecognizer.from_cohere_transcribe(
                encoder=str(folder / "encoder.onnx"), decoder=str(folder / "decoder.onnx"),
                tokens=str(folder / "tokens.txt"), language="en", num_threads=threads)
        else:
            model = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=str(folder / "encoder-model.int8.onnx"), decoder=str(folder / "decoder.int8.onnx"),
                joiner=str(folder / "joiner.int8.onnx"), tokens=str(folder / "vocab.txt"),
                model_type="nemo_transducer", num_threads=threads)
        _models[key] = model
        log.info("Loaded %s on the CPU", engine.name)
        return model


def model_info(key: str) -> str:
    return f"{ENGINES[key].name} on the CPU"


def language_for(key: str, cfg) -> str:
    """The language code to tell the engine, or "" when it works the language out itself.
    Cohere Transcribe has to be told one. Given "en", it still writes other languages down as they're spoken,
    so that's what it gets for voice.language = "auto" and for languages it doesn't know."""
    engine = ENGINES[key]
    if not engine.languages:
        return ""
    code = language_code(cfg)
    return code if code in engine.languages else "en"


def tidy(text: str) -> str:
    """Drops the marks a model writes for things it has no letter for, like <unk> for some quote marks."""
    text = re.sub(r"<\|?[a-z]+\|?>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def transcribe(key: str, model, audio, language: str) -> str:
    """Text of what's said in `audio` ("" for nothing, noise or music). `language`: from language_for."""
    audio = speech_only(audio)
    if audio is None or len(audio) < SAMPLE_RATE * 0.2:
        return ""
    stream = model.create_stream()
    if language:
        stream.set_option("language", language)
    stream.accept_waveform(SAMPLE_RATE, audio)
    model.decode_stream(stream)
    return clean_transcript(tidy(stream.result.text))
