"""Listens to the microphone and turns what you say into text with local Whisper (or another engine: Qwen3-ASR,
see qwen3.py; Phonon-2.5, see phonon.py; Cohere Transcribe and Fluid Speech Pro, see engines.py)."""

from __future__ import annotations

import asyncio
import logging
import queue
import re
import sys
import threading
import time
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
# Whisper behind (a busy CPU or graphics card): a sentence waiting LATE seconds is transcribed the quick way,
# and one waiting TOO_LATE seconds is skipped, so a slow patch never builds up minutes of delay.
LATE = 3.0
TOO_LATE = 12.0


def list_mics() -> str:
    import sounddevice as sd

    lines = []
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0:
            lines.append(f"  {i:>3}: {d['name']}")
    return "Microphones:\n" + "\n".join(lines) if lines else "No microphones found."


def mic_names() -> list[str]:
    """The microphones TwoFace can hear, for the Settings page. Empty if they can't be listed."""
    try:
        import sounddevice as sd

        return list(dict.fromkeys(str(d["name"]) for d in sd.query_devices() if d.get("max_input_channels", 0) > 0))
    except Exception:
        return []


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
    words += ["mods"] + [str(m.get("name", "")) for m in (getattr(getattr(cfg, "mods", None), "team", None) or [])
                         if isinstance(m, dict)]
    return ", ".join(w.strip() for w in words if w and w.strip())[:300]


model_info = ""  # which model is loaded, and where, for the control panel


_model = None
_model_lock = threading.Lock()


def load_whisper(cfg, report: Callable[[str], None]):
    """The Whisper model, loaded once.
    voice.device "auto" uses the CPU while performance.game_first is on, so the game and OBS keep the graphics
    card. Otherwise it uses an NVIDIA graphics card when it works, and the CPU when it doesn't."""
    global _model, model_info
    with _model_lock:
        if _model is not None:
            return _model
        from faster_whisper import WhisperModel

        # The model downloads from Hugging Face, which suggests signing in for faster downloads. Not needed.
        logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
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
                                     num_workers=1)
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


def transcribe(model, audio, language: str | None, recent: str = "", hints: str = "",
               fast: bool = False) -> tuple[str, str]:
    """Text of what's said in `audio` ("" for nothing, noise or music), and the language Whisper is sure it's in
    ("" when unsure). Parts with no talking are skipped first.
    With language None, Whisper works out the language of each sentence. A short sentence is hard to tell:
    when it isn't sure, it's taken as `recent`, the last language it was sure of.
    `hints`: names and words to expect, so they're spelled right.
    `fast`: Whisper is behind, so transcribe once, the quick way: a little less accurate, several times quicker."""
    # beam_size 5 weighs several guesses at each word instead of taking the first: fewer mistakes.
    opts = dict(beam_size=1 if fast else 5, vad_filter=True, condition_on_previous_text=False,
                hotwords=hints or None)
    if fast:
        # No second tries when a sentence comes out garbled (noise, game sound): those can take many seconds.
        opts["temperature"] = 0.0
        if language is None and recent:
            language = recent  # no time to work out the language: it's most likely the last one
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


def speech_only(audio):
    """Only the parts of `audio` with talking in them, or None when there's no talking at all, for the engines other
    than Whisper (Silero VAD, the filter Whisper uses on itself). Game sound and music alone are then never transcribed."""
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

YOU, FRIEND = 0, 1  # whose line it is, for the transcriber's queue: yours always go first


class Transcriber:
    """The speech-to-text engine, loaded once, and one thread that turns lines into text in order: your lines
    first, then your friends' (from Discord), oldest first. When it falls behind, it catches up the quick way,
    skips your lines too old for chat to answer, and drops friends' lines sooner than yours."""

    def __init__(self, cfg, loop: asyncio.AbstractEventLoop | None, engine: str):
        self.cfg = cfg
        self.loop = loop
        self.engine = str(engine).strip().lower()
        self.qwen = self.engine == "qwen3"
        self.phonon = self.engine == "phonon"
        if self.engine in ("cohere", "fluid"):
            from .engines import ENGINES

            self.name = ENGINES[self.engine].name
        else:
            self.name = "Qwen3-ASR" if self.qwen else "Phonon-2.5" if self.phonon else "Whisper"
        self.status = "starting..."
        self.info = ""  # which model is loaded, and where
        self.ready = False
        self._model = None
        self._load_lock = threading.Lock()
        self._lines: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = 0
        self._seq_lock = threading.Lock()
        self._stop = threading.Event()
        self._started = False
        self._lang = language_code(cfg)
        self._recent = ""  # the last language Whisper was sure was spoken

    def load(self, report: Callable[[str], None] | None = None) -> bool:
        """Loads the engine (once). False, with the reason in `status`, if it can't."""
        with self._load_lock:
            if self.ready:
                return True

            def say(msg: str) -> None:
                self.status = msg
                if report is not None:
                    report(msg)

            try:
                self._model, self.info = self._load(say)
            except Exception as e:
                self.status = f"couldn't load {self.name}: {e}"
                log.error(self.status)
                if report is not None:
                    report(self.status)
                return False
            self.ready = True
            self.status = f"{self.name} ready" + (f" ({self.info})" if self.info else "")
            return True

    def _load(self, report: Callable[[str], None]):
        """(model, what's loaded and where) for this engine."""
        if self.engine == "qwen3":
            from . import qwen3

            return qwen3.load(self.cfg, report), qwen3.model_info
        if self.phonon:
            from . import phonon

            return phonon.load(self.cfg, report), phonon.model_info
        if self.engine in ("cohere", "fluid"):
            from . import engines

            return engines.load(self.engine, self.cfg, report), engines.model_info(self.engine)
        return load_whisper(self.cfg, report), model_info

    def start(self) -> None:
        """Starts the transcribing thread (loading the engine first if needed). Once only."""
        if self._started:
            return
        self._started = True
        threading.Thread(target=self._run, name="whisper-text", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def put(self, audio, ended: float, on_text: Callable[[str], Awaitable[None]], priority: int,
            hints: str = "") -> None:
        """A line to turn into text. `ended`: when it was said. `on_text` gets the text on the asyncio loop.
        `hints`: extra names to expect (who's in the Discord call)."""
        with self._seq_lock:
            self._seq += 1
            seq = self._seq
        self._lines.put((priority, ended, seq, audio, on_text, hints))

    def _run(self) -> None:
        if not self.load():
            return
        while not self._stop.is_set():
            try:
                priority, ended, _, audio, on_text, hints = self._lines.get(timeout=0.5)
            except queue.Empty:
                continue
            late = time.time() - ended
            if priority != YOU and late > LATE:
                log.info("Skipped a friend's line: %s is %.0fs behind.", self.name, late)
                continue
            if late > TOO_LATE:
                log.warning("Skipped a sentence: %s is %.0fs behind (the PC or graphics card is busy).",
                            self.name, late)
                continue
            self._one(audio, ended, on_text, hints, fast=late > LATE or not self._lines.empty())

    def _one(self, audio, ended: float, on_text, hints: str, fast: bool) -> None:
        t0 = time.time()
        words = hint_words(self.cfg)
        if hints:
            words = (words + ", " + hints)[:400] if words else hints[:400]
        try:
            text = self._text(self._model, audio, fast, words)
        except Exception as e:
            log.warning("Transcription failed: %s", e)
            return
        if text:
            now = time.time()
            log.info("Heard (%.1fs after it was said, %.1fs to transcribe%s): %s",
                     now - ended, now - t0, ", quick way" if fast and self.engine == "whisper" else "", text)
            if self.loop is not None:
                asyncio.run_coroutine_threadsafe(on_text(text), self.loop)

    def _text(self, model, audio, fast: bool, words: str) -> str:
        """The text of one line with this engine ("" for nothing). `words`: names and words to expect."""
        # The other engines have no quicker way when they're behind, and don't say which language they heard.
        if self.engine == "qwen3":
            from . import qwen3

            return qwen3.transcribe(model, audio, qwen3.language_name(self.cfg), words)
        if self.phonon:
            from . import phonon

            return phonon.transcribe(model, audio, words)
        if self.engine in ("cohere", "fluid"):
            from . import engines

            return engines.transcribe(self.engine, model, audio, engines.language_for(self.engine, self.cfg))
        text, sure = transcribe(model, audio, self._lang, self._recent, words, fast)
        self._recent = sure or self._recent
        return text


class WhisperListener:
    """Listens to your mic on its own thread and hands finished sentences to `on_text` on the asyncio loop,
    through the Transcriber (which your friends on Discord share: your lines go first).
    Another voice.engine ("qwen3", "phonon", "cohere", "fluid") turns sentences into text instead of Whisper;
    everything else is the same."""

    def __init__(self, cfg, loop: asyncio.AbstractEventLoop, on_text: Callable[[str], Awaitable[None]]):
        self.cfg = cfg
        self.loop = loop
        self.on_text = on_text
        self.status = "starting..."
        self.level = 0.0  # 0..1 mic level for the control panel meter
        self.speaking = False
        self._frames: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self.transcriber = Transcriber(cfg, loop, cfg.voice.engine)
        self.engine = self.transcriber.engine
        self.qwen, self.phonon, self.name = self.transcriber.qwen, self.transcriber.phonon, self.transcriber.name

    def start(self) -> None:
        threading.Thread(target=self._run, name="whisper", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.transcriber.stop()

    def _run(self) -> None:
        try:
            import numpy  # noqa: F401  (checked here so a missing install shows in the panel)
            import sounddevice as sd

            if self.engine == "whisper":
                import faster_whisper  # noqa: F401
            elif not self.phonon:
                import sherpa_onnx  # noqa: F401
        except (ImportError, OSError) as e:
            self.status = f"voice isn't set up ({e}). Run: pip install -r requirements.txt"
            log.error(self.status)
            return
        if self.phonon:
            from . import phonon

            try:
                import fermion  # noqa: F401
            except (ImportError, OSError) as e:
                self.status = (f"Phonon-2.5 isn't installed ({e}). Close TwoFace, open a terminal in the TwoFace folder "
                               f"and run: {phonon.install_command()}")
                log.error(self.status)
                return

        if not self.transcriber.load(lambda msg: setattr(self, "status", msg)):
            self.status = self.transcriber.status
            return
        info = self.transcriber.info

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
        self.status = f"listening on {mic_name} ({info})" if info else f"listening on {mic_name}"
        log.info(self.status)
        if self.phonon:
            from . import phonon

            lang = phonon.unsupported_language(self.cfg)
            if lang:
                self.status += f". Phonon-2.5 doesn't understand {lang}: use Whisper for it"
                log.warning("voice.language is %s, which Phonon-2.5 doesn't understand.", lang)

        # Speech-to-text has its own thread, so listening never stops while it works.
        self.transcriber.start()
        seg = Segmenter(float(self.cfg.voice.sensitivity), float(self.cfg.voice.pause_seconds))
        while not self._stop.is_set():
            try:
                frame = self._frames.get(timeout=0.5)
            except queue.Empty:
                continue
            audio = seg.feed(frame)
            self.level, self.speaking = seg.level, seg.speaking
            if audio is not None:
                self.transcriber.put(audio, time.time(), self.on_text, YOU)

        stream.stop()
        stream.close()
