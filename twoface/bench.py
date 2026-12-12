"""Compares speech-to-text models on your own voice and your own PC:  python -m twoface.bench  (or bench.bat)

The first run records you talking for a minute and saves it as bench-recording.wav. Every run after that reuses
the recording, so each model hears exactly the same words. Run it once with nothing else open and once while
your game and OBS are running: the second one is what your stream will be like.

The recording is cut into sentences and transcribed the way TwoFace does it live: same sentence cutting, same
settings (voice.language, voice.words), on the CPU, at lower priority with performance.game_first. When a model
falls behind, it switches to the quick way and skips sentences, just as it would on stream, and that's counted.

  python -m twoface.bench                      record (the first time), then compare Whisper small, cohere, fluid,
                                               qwen3 and phonon
  python -m twoface.bench --record             record a new minute, replacing the old recording
  python -m twoface.bench --file talk.wav      use your own recording (a .wav file)
  python -m twoface.bench --models small,cohere compare only these (Whisper model names, cohere, fluid, qwen3, phonon)

Phonon-2.5 needs its one-time install (see phonon.py). Without it, it's left out and the comparison says how to add it.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import config as config_mod
from .config import ROOT
from .voice import FRAME, LATE, SAMPLE_RATE, TOO_LATE, Segmenter, hint_words, language_code

RECORDING = ROOT / "bench-recording.wav"
RESULTS = ROOT / "bench-results.txt"
DEFAULT_MODELS = "small,cohere,fluid,qwen3,phonon"


# ---------------------------------------------------------------- audio in and out

def read_wav(path: Path):
    """A .wav file as 16 kHz mono float32, the way the microphone gives it to TwoFace."""
    import numpy as np

    with wave.open(str(path), "rb") as w:
        channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if width == 2:
        audio = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768
    elif width == 4:
        audio = np.frombuffer(raw, dtype="<i4").astype("float32") / 2147483648
    elif width == 1:
        audio = (np.frombuffer(raw, dtype="u1").astype("float32") - 128) / 128
    else:
        raise ValueError(f"{path.name}: {width * 8}-bit audio isn't supported. Save it as 16-bit PCM.")
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE and len(audio):
        n = int(round(len(audio) * SAMPLE_RATE / rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype("float32")
    return audio


def write_wav(path: Path, audio) -> None:
    import numpy as np

    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())


def record(cfg, seconds: int):
    """`seconds` of the microphone TwoFace listens to (voice.mic)."""
    import numpy as np
    import sounddevice as sd

    from .voice import _pick_device

    dev = _pick_device(cfg.voice.mic)
    name = sd.query_devices(dev if dev is not None else sd.default.device[0])["name"]
    print(f"\nRecording {seconds} seconds from {name}.")
    print("Talk the way you do on stream: quick reactions (\"no way\", \"chat look\"), longer sentences,")
    print("the names of your games and friends. Leave short pauses between sentences, like you normally would.")
    input("Press Enter to start... ")
    frames = []
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME, device=dev) as s:
        end = time.time() + seconds
        while (left := end - time.time()) > 0:
            block, _ = s.read(FRAME)
            frames.append(block[:, 0].copy())
            level = min(1.0, float(np.sqrt(np.mean(block * block))) * 12)
            print(f"\r  {left:4.0f}s left  [{'#' * int(level * 30):<30}]", end="", flush=True)
    print("\r  done." + " " * 50)
    return np.concatenate(frames) if frames else np.zeros(0, dtype="float32")


def sentences(audio, cfg) -> list[tuple[float, object]]:
    """The recording cut into sentences the way TwoFace cuts the microphone live:
    (seconds into the recording when the sentence counted as finished, its audio)."""
    import numpy as np

    seg = Segmenter(float(cfg.voice.sensitivity), float(cfg.voice.pause_seconds))
    tail = np.zeros(SAMPLE_RATE * 2, dtype="float32")  # a pause after the end, so the last sentence finishes
    audio = np.concatenate([audio, tail])
    found = []
    for i in range(0, len(audio) - FRAME + 1, FRAME):
        done = seg.feed(audio[i:i + FRAME])
        if done is not None:
            found.append(((i + FRAME) / SAMPLE_RATE, done))
    return found


# ---------------------------------------------------------------- replaying the stream

@dataclass
class Heard:
    ended: float  # seconds into the recording when the sentence finished
    late: float  # how long it waited for the model to be free
    took: float = 0.0  # seconds to transcribe
    delay: float = 0.0  # from the end of the sentence until chat would have the text
    quick: bool = False  # transcribed the quick way (the model was behind)
    skipped: bool = False  # too late: TwoFace would have dropped it
    text: str = ""


def replay(found: list[tuple[float, object]], run: Callable[[object, bool], str], has_quick_way: bool = True,
           timer: Callable[[], float] = time.perf_counter) -> list[Heard]:
    """Transcribes the sentences one at a time, as if they came in live: a sentence that finishes while the model
    is still busy waits. Like WhisperListener._transcribe_loop, a sentence that's waited over LATE seconds, or
    has another one waiting behind it, goes the quick way, and one that's waited over TOO_LATE is skipped."""
    free = 0.0  # when the model is done with the sentence before
    heard = []
    for i, (ended, audio) in enumerate(found):
        start = max(free, ended)
        late = start - ended
        if late > TOO_LATE:
            heard.append(Heard(ended, late, skipped=True))
            continue
        quick = has_quick_way and (late > LATE or (i + 1 < len(found) and found[i + 1][0] <= start))
        t0 = timer()
        text = run(audio, quick)
        took = timer() - t0
        free = start + took
        heard.append(Heard(ended, late, took, free - ended, quick, text=text))
    return heard


# ---------------------------------------------------------------- the models

def whisper_runner(name: str, cfg) -> Callable[[object, bool], str]:
    """Whisper `name` on the CPU, loaded and run with the same settings as voice.load_whisper and the live loop."""
    from faster_whisper import WhisperModel

    from .voice import transcribe

    model = WhisperModel(name, device="cpu", compute_type="int8", num_workers=1)
    lang, hints = language_code(cfg), hint_words(cfg)
    recent = [""]  # the last language Whisper was sure of, carried over like in TwoFace

    def run(audio, quick: bool) -> str:
        text, sure = transcribe(model, audio, lang, recent[0], hints, quick)
        recent[0] = sure or recent[0]
        return text

    return run


def qwen3_runner(cfg) -> Callable[[object, bool], str]:
    from . import qwen3

    model = qwen3.load(cfg, lambda msg: print(f"  {msg}"))
    lang, hints = qwen3.language_name(cfg), hint_words(cfg)
    return lambda audio, quick: qwen3.transcribe(model, audio, lang, hints)


def phonon_runner(cfg) -> Callable[[object, bool], str]:
    from . import phonon

    model = phonon.load(cfg, lambda msg: print(f"  {msg}"))
    hints = hint_words(cfg)
    return lambda audio, quick: phonon.transcribe(model, audio, hints)


def engine_runner(key: str, cfg) -> Callable[[object, bool], str]:
    """Cohere Transcribe or Fluid Speech Pro (engines.py), run as in TwoFace."""
    from . import engines

    model = engines.load(key, cfg, lambda msg: print(f"  {msg}"))
    lang = engines.language_for(key, cfg)
    return lambda audio, quick: engines.transcribe(key, model, audio, lang)


def engine_of(name: str) -> str:
    """Which engine a --models name is: "qwen3", "phonon", "cohere", "fluid" or "whisper" (any other name is a Whisper
    model)."""
    name = name.lower()
    if name in ("qwen3", "qwen"):
        return "qwen3"
    if name in ("cohere", "fluid"):
        return name
    if name in ("phonon", "phonon-2.5", "phonon2.5"):
        return "phonon"
    return "whisper"


def label_of(name: str, cfg) -> str:
    engine = engine_of(name)
    if engine in ("cohere", "fluid"):
        from .engines import ENGINES

        return ENGINES[engine].name
    return {"qwen3": "Qwen3-ASR 0.6B", "phonon": "Phonon-2.5"}.get(engine) or f"Whisper {whisper_name(name, cfg)}"


def load_runner(name: str, cfg) -> Callable[[object, bool], str]:
    engine = engine_of(name)
    if engine == "qwen3":
        return qwen3_runner(cfg)
    if engine == "phonon":
        return phonon_runner(cfg)
    if engine in ("cohere", "fluid"):
        return engine_runner(engine, cfg)
    return whisper_runner(whisper_name(name, cfg), cfg)


def whisper_name(name: str, cfg) -> str:
    """English-only models (small.en, ...) can't hear other languages, as in voice.whisper_model_name."""
    if name.endswith(".en") and language_code(cfg) != "en":
        return name[:-3]
    return name


# ---------------------------------------------------------------- the report

def summary(label: str, load: float, heard: list[Heard]) -> list[str]:
    done = [h for h in heard if not h.skipped]
    quick = sum(h.quick for h in done)
    skipped = len(heard) - len(done)
    lines = [f"{label}  (loading took {load:.0f}s; the first time, that includes the download)"]
    if done:
        took = [h.took for h in done]
        delay = [h.delay for h in done]
        lines.append(f"  time to transcribe a sentence: typically {statistics.median(took):.1f}s, "
                     f"slowest {max(took):.1f}s")
        lines.append(f"  from you finishing a sentence to chat having it: typically {statistics.median(delay):.1f}s, "
                     f"worst {max(delay):.1f}s")
    if quick:
        lines.append(f"  fell behind: {quick} of {len(heard)} sentences done the quick, less accurate way")
    if skipped:
        lines.append(f"  too slow: {skipped} of {len(heard)} sentences would have been skipped")
    if skipped:
        verdict = "too slow on this PC right now"
    elif quick > len(heard) * 0.1:
        verdict = "falls behind often: what you'd get is less accurate than the model can do"
    elif done and statistics.median(h.delay for h in done) <= 2.0:
        verdict = "keeps up comfortably"
    else:
        verdict = "keeps up, but chat hears you slowly"
    lines.append(f"  verdict: {verdict}")
    return lines


def transcripts(labels: list[str], results: list[list[Heard]]) -> list[str]:
    lines = ["What each one heard (compare with what you actually said):"]
    for i in range(len(results[0])):
        lines.append(f"\n  sentence {i + 1} (ended at {results[0][i].ended:.0f}s)")
        for label, heard in zip(labels, results):
            h = heard[i]
            text = "(skipped: too late)" if h.skipped else (h.text or "(nothing)")
            mark = "  [quick way]" if h.quick else ""
            lines.append(f"    {label:<16} {text}{mark}")
    return lines


# ---------------------------------------------------------------- running it

def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="python -m twoface.bench",
                                description="Compare speech-to-text models on your voice and your PC.")
    p.add_argument("--config", help="path to a config file (default: config.toml next to this app)")
    p.add_argument("--record", action="store_true", help="record a new minute, replacing bench-recording.wav")
    p.add_argument("--seconds", type=int, default=60, help="how long to record (default 60)")
    p.add_argument("--file", help="a .wav recording to use instead of bench-recording.wav")
    p.add_argument("--models", default=DEFAULT_MODELS,
                   help=f"comma-separated: Whisper model names and/or cohere, fluid, qwen3, phonon "
                        f"(default {DEFAULT_MODELS})")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    cfg, _ = config_mod.load(args.config)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models:
        print("No models to compare: give some with --models, e.g. --models small,cohere")
        return 2

    if args.file:
        path = Path(args.file)
        if not path.exists():
            print(f"Can't find {path}.")
            return 2
        audio = read_wav(path)
    elif args.record or not RECORDING.exists():
        try:
            audio = record(cfg, args.seconds)
        except (ImportError, OSError, ValueError) as e:
            print(f"Couldn't record from the microphone: {e}")
            return 1
        write_wav(RECORDING, audio)
        path = RECORDING
        print(f"Saved as {RECORDING.name}. Next time it's reused: run this again while your game is running.")
    else:
        path = RECORDING
        audio = read_wav(path)
        print(f"Using {RECORDING.name} (--record makes a new one).")

    found = sentences(audio, cfg)
    if not found:
        print("No sentences heard in the recording. Check the microphone (voice.mic), or raise voice.sensitivity.")
        return 1
    print(f"{len(found)} sentences in {len(audio) / SAMPLE_RATE:.0f}s of audio.")

    if bool(cfg.performance.game_first):
        from .__main__ import lower_priority

        lower_priority()  # like TwoFace on stream, so a busy PC gives your game the CPU first

    labels, results, report = [], [], []
    for m in models:
        engine, label = engine_of(m), label_of(m, cfg)
        print(f"\n{label}: loading (the first time, it downloads it)...")
        t0 = time.perf_counter()
        try:
            run = load_runner(m, cfg)
        except ImportError as e:
            if engine != "phonon":
                print(f"  couldn't load {label}: {e}")
                continue
            from . import phonon

            print(f"  left out: Phonon-2.5 isn't installed ({e}). To compare it too, close this window, open a "
                  f"terminal in the TwoFace folder and run:\n    {phonon.install_command()}")
            report += ["", f"{label}  left out: not installed (see README: Trying Phonon-2.5)"]
            continue
        except Exception as e:
            print(f"  couldn't load {label}: {e}")
            continue
        if engine == "phonon":
            from . import phonon

            if lang := phonon.unsupported_language(cfg):
                print(f"  note: Phonon-2.5 doesn't understand {lang} (voice.language), so expect it to get it wrong.")
        load = time.perf_counter() - t0
        print("  warming up...")
        run(found[0][1], False)  # the first sentence a model hears is slow once; on stream that's long before you talk
        print(f"  transcribing {len(found)} sentences as if live...")
        heard = replay(found, run, has_quick_way=engine == "whisper")
        labels.append(label)
        results.append(heard)
        report += [""] + summary(label, load, heard)

    if not results:
        return 1
    import os

    header = [f"TwoFace speech-to-text comparison, {time.strftime('%Y-%m-%d %H:%M')}",
              f"recording: {path.name}, {len(found)} sentences; {os.cpu_count()} CPU threads; "
              f"voice.language = {cfg.voice.language!r}; performance.game_first = {bool(cfg.performance.game_first)}"]
    text = "\n".join(header + report + ["", ""] + transcripts(labels, results)) + "\n"
    print("\n" + text)
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(text + "\n" + "=" * 80 + "\n\n")
    print(f"Also saved in {RESULTS.name} (each run is added to the end).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
