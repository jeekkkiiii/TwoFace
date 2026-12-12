import wave

import numpy as np

from twoface import bench
from twoface.voice import SAMPLE_RATE


class Clock:
    """A pretend timer: each transcription takes as long as the test says."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def runner(clock, seconds):
    calls = []

    def run(audio, quick):
        calls.append((audio, quick))
        clock.now += seconds[len(calls) - 1]
        return f"text {audio}"

    return run, calls


def test_replay_keeps_up_when_the_model_is_quick():
    clock = Clock()
    run, calls = runner(clock, [1.0, 1.0, 1.0])
    heard = bench.replay([(5.0, 1), (10.0, 2), (15.0, 3)], run, timer=clock)
    assert [h.text for h in heard] == ["text 1", "text 2", "text 3"]
    assert [h.delay for h in heard] == [1.0, 1.0, 1.0]
    assert not any(h.quick or h.skipped for h in heard)
    assert [q for _, q in calls] == [False, False, False]


def test_replay_waits_then_goes_the_quick_way_then_skips_like_live():
    clock = Clock()
    # The first sentence takes 20 s: the second has waited 18 s by then (skipped), the third 4 s (quick way).
    run, calls = runner(clock, [20.0, 1.0])
    heard = bench.replay([(1.0, 1), (3.0, 2), (17.0, 3)], run, timer=clock)
    assert heard[0].delay == 20.0 and not heard[0].quick
    assert heard[1].skipped and heard[1].late == 18.0
    assert heard[2].quick and heard[2].late == 4.0 and heard[2].delay == 5.0
    assert [a for a, _ in calls] == [1, 3]


def test_replay_goes_the_quick_way_when_another_sentence_is_waiting():
    clock = Clock()
    run, _ = runner(clock, [2.0, 1.0, 1.0])
    heard = bench.replay([(1.0, 1), (2.0, 2), (2.5, 3)], run, timer=clock)
    assert heard[1].quick  # sentence 3 was already waiting behind it
    assert not heard[2].quick and heard[2].late == 1.5  # waited, but not long, and nothing behind it


def test_replay_never_goes_the_quick_way_without_one():
    clock = Clock()
    run, calls = runner(clock, [6.0, 1.0])
    heard = bench.replay([(1.0, 1), (2.0, 2)], run, has_quick_way=False, timer=clock)
    assert not heard[1].quick and heard[1].late == 5.0
    assert [q for _, q in calls] == [False, False]


def test_wav_round_trip(tmp_path):
    audio = (np.sin(np.arange(SAMPLE_RATE) / 10) * 0.5).astype("float32")
    path = tmp_path / "a.wav"
    bench.write_wav(path, audio)
    back = bench.read_wav(path)
    assert back.dtype == np.float32 and len(back) == len(audio)
    assert np.max(np.abs(back - audio)) < 1e-3


def test_read_wav_makes_stereo_44k_into_16k_mono(tmp_path):
    rate = 44100
    left = (np.ones(rate) * 0.5 * 32767).astype("<i2")
    right = np.zeros(rate, dtype="<i2")
    path = tmp_path / "stereo.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.column_stack([left, right]).tobytes())
    audio = bench.read_wav(path)
    assert abs(len(audio) - SAMPLE_RATE) <= 1
    assert np.allclose(audio, 0.25, atol=1e-3)


def test_sentences_are_cut_like_live(cfg):
    rng = np.random.default_rng(1)

    def quiet(s):
        return (rng.normal(0, 0.001, int(SAMPLE_RATE * s))).astype("float32")

    def talk(s):
        t = np.arange(int(SAMPLE_RATE * s)) / SAMPLE_RATE
        return (np.sin(2 * np.pi * 220 * t) * 0.2).astype("float32")

    audio = np.concatenate([quiet(2), talk(1.5), quiet(2), talk(1), quiet(1)])
    found = bench.sentences(audio, cfg)
    assert len(found) == 2
    # Each one counts as finished after the pause (voice.pause_seconds, 0.7 s by default), not at the last word.
    assert 3.5 + 0.6 < found[0][0] < 3.5 + 1.0
    assert 6.5 + 0.6 < found[1][0] < 6.5 + 1.0
    assert abs(len(found[0][1]) / SAMPLE_RATE - 2.4) < 0.5


def test_summary_verdicts():
    ok = [bench.Heard(1, 0, took=0.8, delay=0.8, text="hi")] * 10
    assert "keeps up comfortably" in bench.summary("x", 1, ok)[-1]
    slow = [bench.Heard(1, 0, took=3.0, delay=3.0, text="hi")] * 10
    assert "slowly" in bench.summary("x", 1, slow)[-1]
    behind = ok[:8] + [bench.Heard(1, 4, took=1, delay=5, quick=True)] * 2
    lines = bench.summary("x", 1, behind)
    assert "2 of 10 sentences done the quick" in "\n".join(lines) and "falls behind often" in lines[-1]
    skipped = ok[:9] + [bench.Heard(1, 13, skipped=True)]
    lines = bench.summary("x", 1, skipped)
    assert "1 of 10 sentences would have been skipped" in "\n".join(lines) and "too slow" in lines[-1]


def test_english_only_models_need_english(cfg):
    cfg.voice.language = "auto"
    assert bench.whisper_name("small.en", cfg) == "small"
    cfg.voice.language = "English"
    assert bench.whisper_name("small.en", cfg) == "small.en"
    assert bench.whisper_name("medium", cfg) == "medium"


def test_model_names(cfg):
    cfg.voice.language = "auto"
    assert [bench.engine_of(m) for m in ("small", "medium.en", "qwen3", "Qwen", "phonon", "phonon-2.5")] == [
        "whisper", "whisper", "qwen3", "qwen3", "phonon", "phonon"]
    assert bench.label_of("phonon", cfg) == "Phonon-2.5"
    assert bench.label_of("qwen3", cfg) == "Qwen3-ASR 0.6B"
    assert bench.label_of("small.en", cfg) == "Whisper small"
    assert "phonon" in bench.DEFAULT_MODELS.split(",")


def test_phonon_runner_transcribes_with_your_words(cfg, monkeypatch):
    from twoface import phonon

    seen = []
    monkeypatch.setattr(phonon, "load", lambda cfg, report: "model")
    monkeypatch.setattr(phonon, "transcribe", lambda model, audio, hints: seen.append((model, audio, hints)) or "hi")
    run = bench.load_runner("phonon", cfg)
    assert run("audio", True) == "hi"  # no quicker way: the flag is ignored
    assert seen == [("model", "audio", bench.hint_words(cfg))]


def _talk_recording(path):
    t = np.arange(SAMPLE_RATE) / SAMPLE_RATE
    talk = (np.sin(2 * np.pi * 220 * t) * 0.2).astype("float32")
    quiet = np.random.default_rng(1).normal(0, 0.001, SAMPLE_RATE * 2).astype("float32")
    bench.write_wav(path, np.concatenate([quiet, talk, quiet]))


def test_phonon_not_installed_is_left_out_with_how_to_add_it(cfg_file, tmp_path, monkeypatch, capsys):
    from twoface import phonon

    _, cfg_path = cfg_file
    wav = tmp_path / "talk.wav"
    _talk_recording(wav)
    monkeypatch.setattr(bench, "RESULTS", tmp_path / "results.txt")

    def missing(cfg, report):
        raise ImportError("No module named 'fermion'")

    monkeypatch.setattr(phonon, "load", missing)
    monkeypatch.setattr(bench, "whisper_runner", lambda name, cfg: lambda audio, quick: "hello chat")
    monkeypatch.setattr("twoface.__main__.lower_priority", lambda: None)
    assert bench.main(["--config", str(cfg_path), "--file", str(wav), "--models", "small,phonon"]) == 0
    out = capsys.readouterr().out
    assert "Phonon-2.5 isn't installed" in out and phonon.install_command() in out
    assert "Whisper small" in out and "hello chat" in out
    assert "Phonon-2.5  left out: not installed" in (tmp_path / "results.txt").read_text()
