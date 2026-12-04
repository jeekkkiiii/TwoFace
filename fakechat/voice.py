"""Listens to the microphone and turns finished sentences into text with local Whisper."""

from __future__ import annotations

import asyncio
import logging
import queue
import re
import threading
import time
from collections import deque
from typing import Awaitable, Callable

log = logging.getLogger("fakechat.voice")

SAMPLE_RATE = 16000
FRAME = 480  # 30 ms

# Things Whisper likes to "hear" in silence or noise.
HALLUCINATIONS = {
    "thank you", "thanks for watching", "thank you for watching", "thanks for watching!",
    "you", "bye", "subtitles by the amara.org community", "please subscribe",
    "thank you so much for watching", "see you next time", "so", "okay", "uh", "um",
}


def list_mics() -> str:
    import sounddevice as sd

    lines = []
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0:
            lines.append(f"  {i:>3}: {d['name']}")
    return "Microphones:\n" + "\n".join(lines) if lines else "No microphones found."


def _pick_device(spec: str):
    if not str(spec).strip():
        return None
    spec = str(spec).strip()
    if spec.isdigit():
        return int(spec)
    import sounddevice as sd

    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0 and spec.lower() in d["name"].lower():
            return i
    raise ValueError(f"No microphone matching '{spec}'. Run: python -m fakechat --list-mics")


def clean_transcript(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    bare = re.sub(r"[^\w\s']", "", text).strip().lower()
    if not bare or bare in HALLUCINATIONS or len(bare) < 2:
        return ""
    return text


class Segmenter:
    """Cuts a stream of 30 ms mic frames into sentences, using loudness against a self-adjusting noise floor."""

    def __init__(self, sensitivity: float = 1.0, pause_seconds: float = 0.7):
        self.sensitivity = max(0.1, sensitivity)
        self.silence_needed = max(5, int(pause_seconds * 1000 / 30))
        self.max_frames = int(20_000 / 30)  # cut sentences at 20 s
        self.noise = 0.003
        self.level = 0.0
        self.speaking = False
        self._warmup = 30  # first ~1 s only measures the room
        self._preroll: deque = deque(maxlen=10)
        self._recent: deque = deque(maxlen=33)  # loudness over the last second
        self._speech: list = []
        self._loud = 0
        self._quiet = 0
        self._voiced = 0

    def _threshold(self) -> float:
        return max(0.006, self.noise * 2.5) / self.sensitivity

    def feed(self, frame):
        """Add one frame. Returns the audio of a finished sentence, or None."""
        import numpy as np

        rms = float(np.sqrt(np.mean(frame * frame)))
        self.level = min(1.0, rms * 12)
        self._recent.append(rms)

        if self._warmup > 0:
            self._warmup -= 1
            self.noise = float(np.median(self._recent))
            return None

        threshold = self._threshold()
        if not self.speaking:
            # Track background noise: drop quickly, rise slowly (so a fan or hum gets ignored after a few seconds).
            self.noise += (rms - self.noise) * (0.1 if rms < self.noise else 0.01)
            self._preroll.append(frame)
            self._loud = self._loud + 1 if rms > threshold else 0
            if self._loud >= 3:
                self.speaking = True
                self._speech = list(self._preroll)
                self._quiet = 0
                self._voiced = 0
            return None

        self._speech.append(frame)
        # A full second with no dip at all after 3 s means the background got louder, not that you're talking.
        if len(self._speech) >= 100 and min(self._recent) > threshold * 0.7:
            self.noise = min(self._recent)
            threshold = self._threshold()
        if rms > threshold:
            self._voiced += 1
        self._quiet = self._quiet + 1 if rms < threshold * 0.7 else 0
        if self._quiet < self.silence_needed and len(self._speech) < self.max_frames:
            return None
        self.speaking = False
        self._loud = 0
        self._preroll.clear()
        audio = np.concatenate(self._speech)
        self._speech = []
        # Ignore clicks and bumps: need about a quarter second of actual sound.
        if self._voiced < 8 or len(audio) < SAMPLE_RATE * 0.4:
            return None
        return audio

class WhisperListener:
    """Runs on its own threads; hands finished sentences to `on_text` on the asyncio loop."""

    def __init__(self, cfg, loop: asyncio.AbstractEventLoop, on_text: Callable[[str], Awaitable[None]]):
        self.cfg = cfg
        self.loop = loop
        self.on_text = on_text
        self.status = "starting..."
        self.level = 0.0  # 0..1 mic level for the control panel meter
        self.speaking = False
        self._frames: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        lang = str(cfg.streamer.language or "").strip().lower()
        self._lang = {"english": "en", "spanish": "es", "french": "fr", "german": "de", "portuguese": "pt",
                      "italian": "it", "dutch": "nl", "japanese": "ja", "korean": "ko", "polish": "pl",
                      "russian": "ru", "turkish": "tr", "chinese": "zh"}.get(lang)

    def start(self) -> None:
        threading.Thread(target=self._run, name="whisper", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            import numpy  # noqa: F401  (checked here so a missing install shows in the panel)
            import sounddevice as sd
            from faster_whisper import WhisperModel
        except (ImportError, OSError) as e:
            self.status = f"voice isn't set up ({e}). Run: pip install -r requirements.txt"
            log.error(self.status)
            return

        model_name = str(self.cfg.voice.whisper_model)
        device = str(self.cfg.voice.device or "cpu")
        self.status = f"loading Whisper '{model_name}' (first run downloads it)..."
        log.info(self.status)
        try:
            model = WhisperModel(model_name, device=device, compute_type="int8" if device == "cpu" else "default")
        except Exception as e:
            self.status = f"couldn't load Whisper: {e}"
            log.error(self.status)
            return

        try:
            dev = _pick_device(self.cfg.voice.mic)
        except Exception as e:
            self.status = str(e)
            log.error(self.status)
            return

        def callback(indata, frames, t, status):  # audio thread: keep it tiny
            self._frames.put(indata[:, 0].copy())

        try:
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                    blocksize=FRAME, device=dev, callback=callback)
            stream.start()
        except Exception as e:
            self.status = f"couldn't open microphone: {e}"
            log.error(self.status)
            return

        try:
            mic_name = sd.query_devices(dev if dev is not None else sd.default.device[0])["name"]
        except Exception:
            mic_name = "default microphone"
        self.status = f"listening on {mic_name}"
        log.info(self.status)

        seg = Segmenter(float(self.cfg.voice.sensitivity), float(self.cfg.voice.pause_seconds))
        while not self._stop.is_set():
            try:
                frame = self._frames.get(timeout=0.5)
            except queue.Empty:
                continue
            audio = seg.feed(frame)
            self.level, self.speaking = seg.level, seg.speaking
            if audio is not None:
                self._transcribe(model, audio)

        stream.stop()
        stream.close()

    def _transcribe(self, model, audio) -> None:
        t0 = time.time()
        try:
            segments, _info = model.transcribe(
                audio, language=self._lang, beam_size=1, vad_filter=True,
                condition_on_previous_text=False,
            )
            parts = [s.text for s in segments if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0]
        except Exception as e:
            log.warning("Transcription failed: %s", e)
            return
        text = clean_transcript(" ".join(parts))
        if text:
            log.info("Heard (%.1fs): %s", time.time() - t0, text)
            asyncio.run_coroutine_threadsafe(self.on_text(text), self.loop)
