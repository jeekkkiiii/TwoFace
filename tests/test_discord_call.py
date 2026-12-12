"""The Discord call: each friend's audio cut into lines, and the bot that follows you (with a fake py-cord)."""
import numpy as np

from twoface.discord_call import LineCutter, to_16k_mono

FRAME = 3840  # 20 ms of 48 kHz stereo int16


def frames(n, value=1000):
    return [np.full(FRAME // 2, value, np.int16).tobytes() for _ in range(n)]


def feed(cut, user_id, name, n, start, value=1000):
    out = []
    for i, pcm in enumerate(frames(n, value)):
        out += cut.feed(user_id, name, pcm, start + i * 0.02)
    return out


def test_line_ends_after_pause():
    cut = LineCutter(0.7, set())
    assert feed(cut, 1, "Sam", 50, 100.0) == []
    assert cut.due(100.0 + 0.98 + 0.5) == []
    lines = cut.due(100.0 + 0.98 + 0.8)
    assert len(lines) == 1 and lines[0].name == "Sam" and lines[0].user_id == 1
    assert abs(len(lines[0].audio) / 16000 - 1.0) < 0.01


def test_short_blips_dropped():
    cut = LineCutter(0.7, set())
    feed(cut, 1, "Sam", 10, 100.0)
    assert cut.due(105.0) == []


def test_cut_at_15_seconds():
    cut = LineCutter(0.7, set())
    early = feed(cut, 1, "Sam", 800, 100.0)
    assert len(early) == 1 and abs(len(early[0].audio) / 16000 - 15.0) < 0.01
    rest = cut.flush()
    assert len(rest) == 1 and abs(len(rest[0].audio) / 16000 - 1.0) < 0.01


def test_ignored_ids_dropped():
    cut = LineCutter(0.7, {7})
    feed(cut, 7, "Jeki", 50, 100.0)
    assert cut.due(105.0) == [] and cut.flush() == []
    cut.ignore = set()
    feed(cut, 7, "Jeki", 50, 106.0)
    assert len(cut.due(110.0)) == 1


def test_two_people_two_lines():
    cut = LineCutter(0.7, set())
    feed(cut, 1, "Sam", 50, 100.0)
    feed(cut, 2, "Alex", 50, 100.0)
    assert sorted(line.name for line in cut.due(105.0)) == ["Alex", "Sam"]


def test_resample():
    pcm = np.full(48000 * 2, 16384, np.int16).tobytes() + b"\x01"  # one stray byte is ignored
    out = to_16k_mono(pcm)
    assert out.dtype == np.float32 and len(out) == 16000
    assert np.all(np.abs(out) <= 1.0) and abs(float(out[0]) - 0.5) < 0.001
