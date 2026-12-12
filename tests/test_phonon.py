"""Phonon-2.5 (voice.engine = "phonon"), with a stand-in for Fermion Research's `fermion` package."""

import sys
import types

import numpy as np
import pytest

from twoface import phonon, settings, voice


class FakeSpeech:
    def __init__(self, text="Chat, left or right?"):
        self.text = text
        self.calls = []

    def transcribe_array(self, audio, *, hotwords=None, hotword_lambda=None):
        self.calls.append((audio, hotwords))
        return self.text, 0.1, len(audio) / voice.SAMPLE_RATE


@pytest.fixture
def fake_fermion(monkeypatch):
    mod = types.SimpleNamespace(loaded=[])

    def load_speech(model, *, quiet=True):
        mod.loaded.append(model)
        return FakeSpeech()

    mod.load_speech = load_speech
    monkeypatch.setitem(sys.modules, "fermion", mod)
    monkeypatch.setattr(phonon, "_model", None)
    monkeypatch.delenv("FERMION_CACHE_DIR", raising=False)
    monkeypatch.delenv("FERMION_CPU_THREADS", raising=False)
    return mod


@pytest.fixture
def no_filter(monkeypatch):
    """Skip the speech filter (it needs faster-whisper's VAD): all of the audio counts as talking."""
    monkeypatch.setattr(phonon, "speech_only", lambda audio: audio)


def test_engine_is_a_choice_on_the_settings_page():
    assert "phonon" in settings.BY_KEY["voice.engine"].choices


def test_load_once_with_models_folder_and_few_threads(fake_fermion, cfg):
    import os

    reports = []
    model = phonon.load(cfg, reports.append)
    assert phonon.load(cfg, reports.append) is model
    assert fake_fermion.loaded == ["phonon-2.5"]
    assert os.environ["FERMION_CACHE_DIR"] == str(phonon.CACHE)
    assert 1 <= int(os.environ["FERMION_CPU_THREADS"]) <= 4  # performance.game_first is on by default
    assert "Phonon-2.5" in phonon.model_info
    assert reports and "160 MB" in reports[0]


def test_all_cores_when_the_game_doesnt_come_first(fake_fermion, cfg):
    import os

    cfg.performance.game_first = False
    phonon.load(cfg, lambda _: None)
    assert "FERMION_CPU_THREADS" not in os.environ


def test_refusal_is_an_error_not_an_exit(fake_fermion, cfg):
    def refuse(model, *, quiet=True):
        raise SystemExit("Phonon-2 needs a 64-bit processor")

    fake_fermion.load_speech = refuse
    with pytest.raises(RuntimeError, match="64-bit"):
        phonon.load(cfg, lambda _: None)


def test_transcribe_passes_words_as_hotwords(no_filter):
    model = FakeSpeech()
    audio = np.zeros(voice.SAMPLE_RATE, dtype=np.float64)
    assert phonon.transcribe(model, audio, "Chat, Sam, Elden Ring") == "Chat, left or right?"
    sent, hotwords = model.calls[0]
    assert sent.dtype == np.float32
    assert hotwords == ["Chat", "Sam", "Elden Ring"]


def test_at_most_25_hotwords(no_filter):
    model = FakeSpeech()
    phonon.transcribe(model, np.zeros(voice.SAMPLE_RATE, dtype=np.float32), ", ".join(f"w{i}" for i in range(40)))
    assert len(model.calls[0][1]) == phonon.MAX_HOTWORDS


def test_no_talking_or_too_short_is_skipped(monkeypatch):
    model = FakeSpeech()
    monkeypatch.setattr(phonon, "speech_only", lambda audio: None)
    assert phonon.transcribe(model, np.zeros(voice.SAMPLE_RATE, dtype=np.float32)) == ""
    monkeypatch.setattr(phonon, "speech_only", lambda audio: audio)
    assert phonon.transcribe(model, np.zeros(voice.SAMPLE_RATE // 10, dtype=np.float32)) == ""
    assert model.calls == []


def test_hint_words_read_back_from_noise_are_dropped(no_filter):
    model = FakeSpeech("Chat, Sam, Elden Ring.")
    assert phonon.transcribe(model, np.zeros(voice.SAMPLE_RATE, dtype=np.float32), "Chat, Sam, Elden Ring") == ""


def test_hallucinations_are_cleaned(no_filter):
    assert phonon.transcribe(FakeSpeech("Thank you."), np.zeros(voice.SAMPLE_RATE, dtype=np.float32)) == ""


@pytest.mark.parametrize("lang, unsupported", [
    ("auto", ""), ("English", ""), ("en", ""), ("Spanish", ""), ("polish", ""), ("uk", ""),
    ("Japanese", "Japanese"), ("Chinese", "Chinese"), ("ko", "ko"), ("Turkish", "Turkish"),
])
def test_warns_about_languages_it_cant_hear(cfg, lang, unsupported):
    cfg.voice.language = lang
    assert phonon.unsupported_language(cfg) == unsupported


def test_25_languages():
    assert len(phonon.LANGUAGES) == 25


@pytest.mark.parametrize("platform_name, machine, expect", [
    ("win32", "AMD64", r".venv\Scripts\python.exe -m pip install fermion-research"),
    ("darwin", "arm64", '.venv/bin/python -m pip install "fermion-research[mlx]"'),
    ("darwin", "x86_64", ".venv/bin/python -m pip install fermion-research"),
])
def test_install_command(monkeypatch, platform_name, machine, expect):
    monkeypatch.setattr(phonon.sys, "platform", platform_name)
    monkeypatch.setattr(phonon.platform, "machine", lambda: machine)
    assert phonon.install_command() == expect


def test_install_command_linux_gets_cpu_torch_first(monkeypatch):
    monkeypatch.setattr(phonon.sys, "platform", "linux")
    cmd = phonon.install_command()
    assert cmd.index("download.pytorch.org/whl/cpu") < cmd.index("install fermion-research")


def test_listener_names_the_engine(cfg):
    cfg.voice.engine = "phonon"
    listener = voice.WhisperListener(cfg, None, None)
    assert listener.phonon and not listener.qwen and listener.name == "Phonon-2.5"
