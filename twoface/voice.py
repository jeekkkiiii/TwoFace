"""Listens to the microphone, and optionally to what the PC plays, and turns what's said into text with local Whisper."""

from __future__ import annotations

import asyncio
import logging
import queue
import re
import sys
import threading
import time
import warnings
from collections import deque
from typing import Awaitable, Callable

log = logging.getLogger("twoface.voice")

SAMPLE_RATE = 16000
FRAME = 480  # 30 ms
LANGUAGES = {"english": "en", "spanish": "es", "french": "fr", "german": "de", "portuguese": "pt",
             "italian": "it", "dutch": "nl", "japanese": "ja", "korean": "ko", "polish": "pl",
             "russian": "ru", "turkish": "tr", "chinese": "zh"}

# Things Whisper likes to "hear" in silence or noise, in several languages.
HALLUCINATIONS = {
    "thank you", "thanks for watching", "thank you for watching", "thanks for watching!",
    "you", "bye", "subtitles by the amara.org community", "please subscribe",
    "thank you so much for watching", "see you next time", "so", "okay", "uh", "um",
    "gracias por ver", "gracias por ver el video", "merci d'avoir regardé", "danke fürs zuschauen",
    "vielen dank fürs zuschauen", "obrigado por assistir", "grazie per la visione", "продолжение следует",
    "спасибо за просмотр", "ご視聴ありがとうございました", "시청해주셔서 감사합니다", "谢谢观看", "謝謝觀看",
}
# Subtitle credits Whisper makes up from noise (it learned them from subtitled videos).
CREDITS = re.compile(r"amara\.org|субтитры (сделал|создавал)|редактор субтитров|untertitel(ung)? im auftrag|"
                     r"sous-titrage|字幕由|字幕志愿者", re.I)
SURE = 0.7  # Whisper this sure (0..1) of a sentence's language: trust it. Less: keep the last language


def list_mics() -> str:
    import sounddevice as sd

    lines = []
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0:
            lines.append(f"  {i:>3}: {d['name']}")
    return "Microphones:\n" + "\n".join(lines) if lines else "No microphones found."


def list_pc_sound() -> str:
    """What PC sound can listen to (for voice.pc_sound_device)."""
    sc = _soundcard()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        loops = [m.name for m in sc.all_microphones(include_loopback=True) if m.isloopback]
    try:
        default = f", blank = what you play through now: {sc.default_speaker().name}"
    except Exception:
        default = ""
    if not loops:
        return "PC sound: nothing to listen to here." + (MAC_HINT if sys.platform == "darwin" else "")
    return f"PC sound (for voice.pc_sound_device{default}):\n" + "\n".join(f"       {n}" for n in loops)


def language_code(cfg) -> str | None:
    """The language Whisper listens for, or None to work it out for every sentence (voice.language = "auto")."""
    lang = str(getattr(cfg.voice, "language", "auto") or "auto").strip().lower()
    if lang in ("", "auto", "any", "all"):
        return None
    return LANGUAGES.get(lang, lang if len(lang) in (2, 3) and lang.isalpha() else None)


def whisper_model_name(cfg, device: str = "cpu") -> str:
    """The Whisper model to load. "auto": the most accurate one that's still quick on this device.
    English-only models (base.en, ...) can't hear other languages: listening for any language uses the
    multilingual model of the same size."""
    name = str(cfg.voice.whisper_model or "auto").strip()
    lang = language_code(cfg)
    if name.lower() == "auto":
        # On an NVIDIA graphics card, large-v3-turbo: close to Whisper's best and quick there.
        # On the CPU, small: much more accurate than base and still about a second per sentence.
        name = "large-v3-turbo" if device == "cuda" else ("small.en" if lang == "en" else "small")
    if name.endswith(".en") and lang != "en":
        return name[:-3]
    return name


def _has_gpu() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _gpu_libraries() -> None:
    """On Windows, lets Whisper find NVIDIA's CUDA libraries when they were installed with pip
    (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    if sys.platform != "win32":
        return
    import os
    import site

    for base in site.getsitepackages():
        for lib in ("cublas", "cudnn", "cuda_runtime"):
            path = os.path.join(base, "nvidia", lib, "bin")
            if os.path.isdir(path):
                os.add_dll_directory(path)
                os.environ["PATH"] = path + os.pathsep + os.environ.get("PATH", "")


def game_first(cfg) -> bool:
    """performance.game_first: the game and OBS go first (Whisper off the graphics card, lower priority)."""
    return bool(getattr(getattr(cfg, "performance", None), "game_first", True))


def _gpu_fix(error: Exception) -> str:
    """How to fix a missing NVIDIA library, for the message that says Whisper can't use the graphics card."""
    if not re.search(r"cublas|cudnn|cudart|\.dll|\.so", str(error), re.I):
        return ""
    pip = r".venv\Scripts\python.exe" if sys.platform == "win32" else ".venv/bin/python"
    return (" NVIDIA's CUDA libraries are missing: close TwoFace, open a terminal in the TwoFace folder and run "
            f'{pip} -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*" (about 1 GB, once).')


def hint_words(cfg) -> str:
    """Words Whisper should expect: "chat" (otherwise often heard as "Chad"), your name and voice.words."""
    words = ["Chat", str(cfg.streamer.name or "").strip()]
    extra = getattr(cfg.voice, "words", []) or []
    words += [extra] if isinstance(extra, str) else [str(w) for w in extra]
    return ", ".join(w.strip() for w in words if w and w.strip())[:300]


model_info = ""  # which model is loaded, and where, for the control panel


_model = None
_model_lock = threading.Lock()


def load_whisper(cfg, report: Callable[[str], None]):
    """The Whisper model, loaded once and shared by the mic and PC sound (both can transcribe at the same time).
    voice.device "auto" uses the CPU while performance.game_first is on, so the game and OBS keep the graphics
    card. Otherwise it uses an NVIDIA graphics card when it works, and the CPU when it doesn't."""
    global _model, model_info
    with _model_lock:
        if _model is not None:
            return _model
        from faster_whisper import WhisperModel

        want = str(cfg.voice.device or "auto").strip().lower()
        if want in ("auto", "gpu") and game_first(cfg):
            devices = ["cpu"]
            log.info("Whisper runs on the CPU so your game and OBS keep the graphics card (performance.game_first).")
        elif want in ("auto", "gpu"):
            devices = ["cuda", "cpu"] if _has_gpu() else ["cpu"]
        elif want == "cuda":
            devices = ["cuda", "cpu"]  # asked for, but if it can't work, the CPU still can
        else:
            devices = ["cpu"]
        for device in devices:
            name = whisper_model_name(cfg, device)
            where = "graphics card" if device == "cuda" else "CPU"
            report(f"loading Whisper '{name}' on the {where} (the first time, it downloads it)...")
            log.info("Loading Whisper '%s' on the %s...", name, where)
            try:
                if device == "cuda":
                    _gpu_libraries()
                # int8 everywhere: on the graphics card that's about half the memory of the default (float16)
                # and lighter to run, so it takes less from your game. Accuracy is practically the same.
                model = WhisperModel(name, device=device, compute_type="int8" if device == "cpu" else "int8_float16",
                                     num_workers=2)
                if device == "cuda":
                    # A missing CUDA library only shows up once Whisper runs: try it on a second of silence.
                    import numpy as np

                    list(model.transcribe(np.zeros(SAMPLE_RATE, dtype="float32"), language="en", beam_size=1)[0])
            except Exception as e:
                if device == devices[-1]:
                    raise
                log.warning("Whisper can't use the graphics card (%s); using the CPU instead.%s", e, _gpu_fix(e))
                continue
            _model, model_info = model, f"Whisper {name} on the {where}"
            log.info("Loaded %s", model_info)
            return _model


def transcribe(model, audio, language: str | None, recent: str = "", hints: str = "") -> tuple[str, str]:
    """Text of what's said in `audio` ("" for nothing, noise or music), and the language Whisper is sure it's in
    ("" when unsure). Parts with no talking are skipped first.
    With language None, Whisper works out the language of each sentence. A short sentence is hard to tell:
    when it isn't sure, it's taken as `recent`, the last language it was sure of.
    `hints`: names and words to expect, so they're spelled right."""
    # beam_size 5 weighs several guesses at each word instead of taking the first: fewer mistakes.
    opts = dict(beam_size=5, vad_filter=True, condition_on_previous_text=False, hotwords=hints or None)
    segments, info = model.transcribe(audio, language=language, **opts)
    sure = ""
    if language is None:
        if info.language_probability >= SURE:
            sure = info.language
        elif recent and info.language != recent:
            segments, info = model.transcribe(audio, language=recent, **opts)
    parts = [s.text for s in segments if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0]
    text = clean_transcript(" ".join(parts))
    if hints and len(hints) > 6 and _bare(text) == _bare(hints):
        return "", sure  # Whisper read the hint words back out of noise
    return text, sure


def _bare(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text).strip().lower()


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
    raise ValueError(f"No microphone matching '{spec}'. Run: python -m twoface --list-mics")


def clean_transcript(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|[♪♫♬]", " ", text)  # [Music], (laughs), song notes
    text = re.sub(r"\s+", " ", text).strip()
    bare = re.sub(r"[^\w\s']", "", text).strip().lower()
    if not bare or bare in HALLUCINATIONS or text.lower().rstrip(".!。！") in HALLUCINATIONS or len(bare) < 2:
        return ""
    if CREDITS.search(text):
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
        self._lang = language_code(cfg)
        self._recent = ""  # the last language Whisper was sure you spoke

    def start(self) -> None:
        threading.Thread(target=self._run, name="whisper", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            import numpy  # noqa: F401  (checked here so a missing install shows in the panel)
            import sounddevice as sd
            import faster_whisper  # noqa: F401
        except (ImportError, OSError) as e:
            self.status = f"voice isn't set up ({e}). Run: pip install -r requirements.txt"
            log.error(self.status)
            return

        try:
            model = load_whisper(self.cfg, lambda msg: setattr(self, "status", msg))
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
        self.status = f"listening on {mic_name} ({model_info})" if model_info else f"listening on {mic_name}"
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
            text, sure = transcribe(model, audio, self._lang, self._recent, hint_words(self.cfg))
        except Exception as e:
            log.warning("Transcription failed: %s", e)
            return
        self._recent = sure or self._recent
        if text:
            log.info("Heard (%.1fs): %s", time.time() - t0, text)
            asyncio.run_coroutine_threadsafe(self.on_text(text), self.loop)


# ---- PC sound: what the game, videos and people in voice chat say ------------------------------------

MAC_HINT = (" A Mac can't record its own sound without a loopback driver: install one such as BlackHole,"
            " send your sound to it, then set voice.pc_sound_device to its name.")
QUIET = 0.0015  # quieter than this is nothing playing


def _soundcard():
    """The soundcard library, which can record what the PC plays (Windows, Linux; Mac with a loopback driver)."""
    import soundcard

    return soundcard


class SoundCutter:
    """Cuts PC sound into pieces to transcribe: at a pause where it can, and at 8 s at the most.

    Unlike your mic there's usually music or game noise under the talking, so it doesn't wait for
    silence. Whisper's voice detector then skips the parts where nobody talks, so music alone costs little."""

    def __init__(self, min_seconds: float = 2.5, max_seconds: float = 8.0):
        self.min_frames = int(min_seconds * SAMPLE_RATE / FRAME)
        self.max_frames = int(max_seconds * SAMPLE_RATE / FRAME)
        self.reset()

    def reset(self) -> None:
        self._frames: list = []
        self._loudness: list[float] = []

    def feed(self, frame, rms: float):
        """Add one 30 ms frame. Returns a piece of audio to transcribe, or None."""
        import numpy as np

        if not self._frames and rms < QUIET:
            return None  # nothing playing: don't collect silence
        self._frames.append(frame)
        self._loudness.append(rms)
        n = len(self._frames)
        if n < self.min_frames:
            return None
        # A pause: the last 0.3 s much quieter than the piece so far (between sentences, or the sound stopped).
        pause = max(self._loudness[-10:]) < max(QUIET, float(np.median(self._loudness)) * 0.25)
        if not pause and n < self.max_frames:
            return None
        audio = np.concatenate(self._frames)
        sounding = sum(r >= QUIET for r in self._loudness)
        self.reset()
        return audio if sounding * FRAME >= SAMPLE_RATE * 0.5 else None


class PcSoundListener:
    """Listens to what your PC plays (the game, videos, people in voice chat) and hands what's said to `on_text`.

    Switched on and off from the control panel. Every sound-card call stays on one thread (Windows needs
    that), and transcribing happens on another so no sound is missed meanwhile."""

    BLOCK = 1600 if sys.platform == "win32" else FRAME  # Windows: 100 ms of buffer in case Python is busy

    def __init__(self, cfg, loop: asyncio.AbstractEventLoop, on_text: Callable[[str], Awaitable[None]]):
        self.cfg = cfg
        self.loop = loop
        self.on_text = on_text
        self.enabled = False
        self.level = 0.0
        self._error = ""
        self._loading = ""
        self._model = None
        self._device = ""
        self._lang = language_code(cfg)
        self._recent = ""  # the last language Whisper was sure the PC played
        self._frames: queue.Queue = queue.Queue(maxsize=1000)  # 30 s; older sound is dropped on a very busy PC
        self._stop = threading.Event()
        self._threads: dict[str, threading.Thread] = {}

    @property
    def status(self) -> str:
        if self._error:
            return self._error
        if not self.enabled:
            return "off"
        if self._model is None:
            return self._loading or "starting..."
        if not self._device:
            return "starting..."
        return f"listening to {self._device}"

    def panel_event(self) -> dict:
        return {"type": "pc", "on": self.enabled, "level": round(self.level, 3), "status": self.status}

    def set_enabled(self, on: bool) -> None:
        if not on:
            self._error = ""  # clicking Off clears an error message
        if on == self.enabled:
            return
        self.enabled = on
        self.level = 0.0
        if on:
            self._error = ""
            log.info("PC sound on: chat hears what your PC plays.")
            # Started the first time it's switched on, then kept for as long as TwoFace runs.
            for target, name in ((self._capture, "pc-sound"), (self._listen, "pc-sound-whisper")):
                if name not in self._threads:
                    self._threads[name] = threading.Thread(target=target, name=name, daemon=True)
                    self._threads[name].start()
        else:
            log.info("PC sound off.")

    def stop(self) -> None:
        self._stop.set()
        self.enabled = False

    def _fail(self, message: str) -> None:
        self._error = message
        self.enabled = False
        self.level = 0.0
        log.error(message)

    # ---- recording (sound-card thread) ----

    def _source(self, sc):
        """The default speakers' "what you hear", or the device named in voice.pc_sound_device."""
        spec = str(getattr(self.cfg.voice, "pc_sound_device", "") or "").strip()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # a Mac warns that it has no loopback
            devices = sc.all_microphones(include_loopback=True)
        if spec:
            for m in sorted(devices, key=lambda m: not m.isloopback):
                if m.id == spec or spec.lower() in m.name.lower():
                    return m
            raise LookupError(f"No PC sound device matching '{spec}'. Run: python -m twoface --list-mics")
        speaker = sc.default_speaker()
        loops = [m for m in devices if m.isloopback]
        for m in loops:  # Windows: the speakers' own loopback
            if m.id == speaker.id:
                return m
        for m in loops:  # Linux: "Monitor of <speakers>"
            if speaker.name in m.name:
                return m
        if sys.platform == "darwin":
            raise LookupError("Can't listen to PC sound." + MAC_HINT)
        raise LookupError(f"Can't listen to {speaker.name}. Pick what to listen to with voice.pc_sound_device "
                          "(see python -m twoface --list-mics).")

    def _capture(self) -> None:
        import numpy as np

        warnings.filterwarnings("ignore", message=".*discontinuity.*")  # a hiccup when the PC was busy
        sc = None
        while not self._stop.is_set():
            if not self.enabled:
                self._stop.wait(0.2)
                continue
            if sc is None:
                try:
                    sc = _soundcard()  # loaded on this thread: Windows ties it to the thread that loads it
                except ImportError as e:
                    self._fail(f"PC sound isn't installed yet ({e}). Close TwoFace and run start.bat "
                               "(or start.sh) once to install it.")
                    continue
                except Exception as e:  # e.g. no sound server on Linux
                    self._fail(f"couldn't open PC sound: {e or type(e).__name__}")
                    continue
            worked = False
            try:
                src = self._source(sc)
                with src.recorder(samplerate=SAMPLE_RATE, blocksize=self.BLOCK) as rec:
                    self._device = src.name
                    log.info("PC sound: listening to %s", src.name)
                    while self.enabled and not self._stop.is_set():
                        data = rec.record(numframes=FRAME)
                        worked = True
                        mono = data.mean(axis=1) if data.ndim > 1 else data
                        mono = np.ascontiguousarray(mono, dtype=np.float32)
                        rms = float(np.sqrt(np.mean(mono * mono)))
                        self.level = min(1.0, rms * 12)
                        try:
                            self._frames.put_nowait((mono, rms))
                        except queue.Full:
                            pass
            except LookupError as e:
                self._fail(str(e))
            except Exception as e:
                if worked and not self._stop.is_set():
                    # It was working: the device went away (headphones unplugged?). Listen to what plays now.
                    log.warning("PC sound stopped (%s). Trying again...", e)
                    self._stop.wait(1.0)
                else:
                    self._fail(f"couldn't listen to PC sound: {e or type(e).__name__}")
            finally:
                self._device = ""
                self.level = 0.0

    # ---- transcribing (its own thread) ----

    def _listen(self) -> None:
        cutter = SoundCutter()
        while not self._stop.is_set():
            if self._model is None:
                if not self.enabled:
                    self._stop.wait(0.2)
                    continue
                try:
                    import faster_whisper  # noqa: F401

                    self._model = load_whisper(self.cfg, lambda msg: setattr(self, "_loading", msg))
                except ImportError as e:
                    self._fail(f"voice isn't set up ({e}). Close TwoFace and run start.bat (or start.sh) once.")
                    continue
                except Exception as e:
                    self._fail(f"couldn't load Whisper: {e}")
                    continue
            try:
                frame, rms = self._frames.get(timeout=0.5)
            except queue.Empty:
                continue
            if not self.enabled:
                cutter.reset()
                continue
            audio = cutter.feed(frame, rms)
            if audio is None:
                continue
            t0 = time.time()
            try:
                text, sure = transcribe(self._model, audio, self._lang, self._recent, hint_words(self.cfg))
            except Exception as e:
                log.warning("Transcription of PC sound failed: %s", e)
                continue
            self._recent = sure or self._recent
            if text and self.enabled:
                log.info("Heard from the PC (%.1fs): %s", time.time() - t0, text)
                asyncio.run_coroutine_threadsafe(self.on_text(text), self.loop)
