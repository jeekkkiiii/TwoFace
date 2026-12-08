"""Qwen3-ASR speech-to-text (voice.engine = "qwen3"): Qwen3-ASR 0.6B, 8-bit, run on the CPU with sherpa-onnx.

A tryout next to Whisper. It uses the same microphone and sentence code (voice.py); only turning a sentence into
text is different. It understands about 30 languages (Whisper about 99), and it never says which language it heard
or how sure it is, so the language can't carry over from one sentence to the next the way it does with Whisper.
"""

from __future__ import annotations

import logging
import os
import shutil
import tarfile
import threading
import urllib.request
from pathlib import Path
from typing import Callable

from .config import ROOT
from .voice import LANGUAGES, SAMPLE_RATE, _bare, clean_transcript, language_code

log = logging.getLogger("twoface.qwen3")

MODEL = "sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{MODEL}.tar.bz2"
MODELS = ROOT / "models"
FILES = ("conv_frontend.onnx", "encoder.int8.onnx", "decoder.int8.onnx", "tokenizer")
# Qwen3-ASR is told a language by its English name. Codes for the ones TwoFace knows by name, plus a few more.
NAMES = {code: name.capitalize() for name, code in LANGUAGES.items()} | {
    "yue": "Cantonese", "ar": "Arabic", "id": "Indonesian", "th": "Thai", "vi": "Vietnamese", "hi": "Hindi",
    "ms": "Malay", "sv": "Swedish", "da": "Danish", "fi": "Finnish", "cs": "Czech", "fil": "Filipino",
    "fa": "Persian", "el": "Greek", "hu": "Hungarian", "mk": "Macedonian", "ro": "Romanian",
}

model_info = ""  # which model is loaded, and where, for the control panel

_model = None
_model_lock = threading.Lock()


def language_name(cfg) -> str:
    """The language Qwen3-ASR is told to listen for, or "" to let it work out each sentence's language."""
    code = language_code(cfg)
    return NAMES.get(code, "") if code else ""


def _download(report: Callable[[str], None]) -> Path:
    """The model's folder, downloaded and unpacked the first time (about 880 MB)."""
    folder = MODELS / MODEL
    if all((folder / f).exists() for f in FILES):
        return folder
    MODELS.mkdir(parents=True, exist_ok=True)
    archive = MODELS / f"{MODEL}.tar.bz2"
    part = archive.with_name(archive.name + ".part")
    log.info("Downloading Qwen3-ASR (about 880 MB, once) from %s", URL)
    with urllib.request.urlopen(URL, timeout=60) as r, open(part, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        got, shown = 0, -1
        while chunk := r.read(1 << 20):
            out.write(chunk)
            got += len(chunk)
            pct = got * 100 // total if total else -1
            if pct != shown:
                shown = pct
                report(f"downloading Qwen3-ASR (about 880 MB, once): {pct}%" if pct >= 0
                       else f"downloading Qwen3-ASR: {got >> 20} MB")
    os.replace(part, archive)

    report("unpacking Qwen3-ASR...")
    unpack = MODELS / f"{MODEL}.unpacking"
    shutil.rmtree(unpack, ignore_errors=True)
    with tarfile.open(archive, "r:bz2") as tar:
        try:
            tar.extractall(unpack, filter="data")
        except TypeError:  # a Python without extraction filters: check the paths ourselves
            for m in tar.getmembers():
                if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts or not (m.isfile() or m.isdir()):
                    raise RuntimeError(f"unexpected file in the Qwen3-ASR download: {m.name}")
            tar.extractall(unpack)
    shutil.rmtree(folder, ignore_errors=True)
    os.replace(unpack / MODEL, folder)
    shutil.rmtree(unpack, ignore_errors=True)
    archive.unlink(missing_ok=True)
    return folder


def load(cfg, report: Callable[[str], None]):
    """The Qwen3-ASR recognizer, loaded once. Always on the CPU: the graphics card stays with your game and OBS."""
    global _model, model_info
    with _model_lock:
        if _model is not None:
            return _model
        import sherpa_onnx

        folder = _download(report)
        report("loading Qwen3-ASR 0.6B on the CPU...")
        _model = sherpa_onnx.OfflineRecognizer.from_qwen3_asr(
            conv_frontend=str(folder / "conv_frontend.onnx"),
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            tokenizer=str(folder / "tokenizer"),
            num_threads=max(1, min(4, os.cpu_count() or 4)),  # like Whisper on the CPU
            max_new_tokens=256,  # sentences are cut at 20 s: room for fast talking
        )
        model_info = "Qwen3-ASR 0.6B on the CPU"
        log.info("Loaded %s", model_info)
        return _model


def _speech_only(audio):
    """Only the parts of `audio` with talking in them (Silero VAD, the one Whisper's noise filter uses), or None
    when there's no talking at all. Game sound and music on their own are then never transcribed."""
    import numpy as np

    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        parts = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=160), sampling_rate=SAMPLE_RATE)
    except Exception as e:  # the filter is a nicety: without it, transcribe everything
        log.debug("Speech filter unavailable (%s)", e)
        return audio
    if not parts:
        return None
    return np.concatenate([audio[p["start"]:p["end"]] for p in parts])


def transcribe(model, audio, language: str, hints: str = "") -> str:
    """Text of what's said in `audio` ("" for nothing, noise or music).
    `language`: an English language name ("English") to listen for only that one, or "" for any.
    `hints`: names and words to expect, comma-separated, so they're spelled right."""
    audio = _speech_only(audio)
    if audio is None or len(audio) < SAMPLE_RATE * 0.2:
        return ""
    stream = model.create_stream()
    if language:
        stream.set_option("language", language)
    words = ",".join(w.strip() for w in hints.split(",") if w.strip())
    if words:
        stream.set_option("hotwords", words)
    stream.accept_waveform(SAMPLE_RATE, audio)
    model.decode_stream(stream)
    text = clean_transcript(stream.result.text)
    if hints and len(hints) > 6 and _bare(text) == _bare(hints):
        return ""  # it read the hint words back out of noise
    return text
