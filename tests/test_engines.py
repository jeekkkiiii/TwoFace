import io
import types

import numpy as np
import pytest

from twoface import bench, engines, settings
from twoface.voice import SAMPLE_RATE, WhisperListener


def with_language(cfg, language):
    cfg.voice.language = language
    return cfg


def test_cohere_is_told_the_language_you_speak(cfg):
    assert engines.language_for("cohere", with_language(cfg, "German")) == "de"
    assert engines.language_for("cohere", with_language(cfg, "ja")) == "ja"


def test_cohere_listens_for_english_when_the_language_is_auto_or_one_it_doesnt_know(cfg):
    # It can't work the language out itself, but told "en" it still writes other languages down as spoken.
    assert engines.language_for("cohere", with_language(cfg, "auto")) == "en"
    assert engines.language_for("cohere", with_language(cfg, "Russian")) == "en"


def test_fluid_works_the_language_out_itself(cfg):
    assert engines.language_for("fluid", with_language(cfg, "German")) == ""


def test_marks_for_characters_the_model_cant_write_are_dropped():
    assert engines.tidy('the<unk>obscenity initiative in 2005<unk> and') == "the obscenity initiative in 2005 and"
    assert engines.tidy("<|nospeech|>") == ""


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_download_fetches_each_file_from_the_pinned_version(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "MODELS", tmp_path)
    asked = []

    def urlopen(url, timeout=None):
        asked.append(url)
        return FakeResponse(b"x" * 10)

    monkeypatch.setattr(engines.urllib.request, "urlopen", urlopen)
    engine = engines.ENGINES["cohere"]
    folder = engines.download(engine, lambda msg: None)

    assert sorted(p.name for p in folder.iterdir()) == sorted(engine.files)
    assert all(f"/{engine.repo}/resolve/{engine.revision}/" in url for url in asked)
    assert len(asked) == len(engine.files)


def test_download_skips_files_it_already_has_and_leaves_no_half_files(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "MODELS", tmp_path)
    engine = engines.ENGINES["fluid"]
    folder = engines.model_folder(engine)
    folder.mkdir(parents=True)
    for name in engine.files[1:]:
        (folder / name).write_bytes(b"done")
    asked = []
    monkeypatch.setattr(engines.urllib.request, "urlopen",
                        lambda url, timeout=None: asked.append(url) or FakeResponse(b"new"))

    engines.download(engine, lambda msg: None)

    assert len(asked) == 1 and asked[0].endswith("/" + engine.files[0])
    assert not list(folder.glob("*.part"))


def test_download_leaves_nothing_behind_when_it_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "MODELS", tmp_path)

    class Broken(FakeResponse):
        def read(self, n=-1):
            raise OSError("connection lost")

    monkeypatch.setattr(engines.urllib.request, "urlopen", lambda url, timeout=None: Broken(b""))
    with pytest.raises(OSError):
        engines.download(engines.ENGINES["cohere"], lambda msg: None)
    assert not list(engines.model_folder(engines.ENGINES["cohere"]).glob("*"))


class FakeStream:
    def __init__(self, text):
        self.result = types.SimpleNamespace(text=text)
        self.options = {}
        self.audio = None

    def set_option(self, key, value):
        self.options[key] = value

    def accept_waveform(self, rate, audio):
        self.audio = (rate, audio)


class FakeModel:
    def __init__(self, text):
        self.text = text
        self.streams = []

    def create_stream(self):
        self.streams.append(FakeStream(self.text))
        return self.streams[-1]

    def decode_stream(self, stream):
        pass


def test_transcribe_tells_cohere_the_language_and_returns_tidy_text(monkeypatch):
    monkeypatch.setattr(engines, "speech_only", lambda audio: audio)
    model = FakeModel("Hello chat<unk> how are you?")
    audio = np.zeros(SAMPLE_RATE, dtype="float32")
    assert engines.transcribe("cohere", model, audio, "de") == "Hello chat how are you?"
    assert model.streams[0].options == {"language": "de"}
    assert model.streams[0].audio[0] == SAMPLE_RATE


def test_transcribe_doesnt_set_a_language_for_fluid(monkeypatch):
    monkeypatch.setattr(engines, "speech_only", lambda audio: audio)
    model = FakeModel("Hallo Chat")
    assert engines.transcribe("fluid", model, np.zeros(SAMPLE_RATE, dtype="float32"), "") == "Hallo Chat"
    assert model.streams[0].options == {}


def test_transcribe_skips_audio_with_no_talking(monkeypatch):
    monkeypatch.setattr(engines, "speech_only", lambda audio: None)
    model = FakeModel("Thanks for watching!")
    assert engines.transcribe("cohere", model, np.zeros(SAMPLE_RATE, dtype="float32"), "en") == ""
    assert not model.streams


def test_the_listener_names_the_engine_it_uses(cfg):
    for key, name in (("cohere", "Cohere Transcribe 2.0 nano"), ("fluid", "Fluid Speech Pro"),
                      ("qwen3", "Qwen3-ASR"), ("whisper", "Whisper")):
        cfg.voice.engine = key
        assert WhisperListener(cfg, None, None).name == name


def test_settings_offer_the_new_engines():
    choices = next(s for s in settings.SETTINGS if s.key == "voice.engine").choices
    assert {"cohere", "fluid"} <= set(choices)


def test_bench_knows_the_new_engines(cfg):
    assert [bench.engine_of(m) for m in ("cohere", "Fluid", "small")] == ["cohere", "fluid", "whisper"]
    assert bench.label_of("cohere", cfg) == "Cohere Transcribe 2.0 nano"
    assert bench.label_of("fluid", cfg) == "Fluid Speech Pro"
    assert {"cohere", "fluid"} <= set(bench.DEFAULT_MODELS.split(","))


def test_bench_runs_the_new_engines_like_twoface(cfg, monkeypatch):
    monkeypatch.setattr(engines, "load", lambda key, cfg, report: FakeModel(f"heard by {key}"))
    monkeypatch.setattr(engines, "speech_only", lambda audio: audio)
    audio = np.zeros(SAMPLE_RATE, dtype="float32")
    assert bench.load_runner("cohere", cfg)(audio, False) == "heard by cohere"
    assert bench.load_runner("fluid", cfg)(audio, False) == "heard by fluid"
