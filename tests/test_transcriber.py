"""One speech-to-text engine for your mic and your friends on Discord: your lines first, friends' old lines dropped."""
import asyncio
import time

import numpy as np

from twoface import voice
from twoface.voice import FRIEND, LATE, YOU, Transcriber


def make(cfg, monkeypatch):
    calls = []

    def fake_text(self, model, audio, fast, hints):
        calls.append((len(audio), fast, hints))
        return f"text{len(audio)}"

    monkeypatch.setattr(Transcriber, "_load", lambda self, report: ("model", "test engine"))
    monkeypatch.setattr(Transcriber, "_text", fake_text)
    t = Transcriber(cfg, asyncio.get_running_loop(), "whisper")
    return t, calls


async def collect(t, heard, n, timeout=3.0):
    t.start()
    end = time.time() + timeout
    while len(heard) < n and time.time() < end:
        await asyncio.sleep(0.02)
    t.stop()


async def test_you_before_friends(cfg, monkeypatch):
    t, calls = make(cfg, monkeypatch)
    heard = []

    async def on(text):
        heard.append(text)

    now = time.time()
    t.put(np.zeros(100, np.float32), now - 0.3, on, FRIEND)
    t.put(np.zeros(200, np.float32), now - 0.2, on, FRIEND)
    t.put(np.zeros(300, np.float32), now - 0.1, on, YOU)
    await collect(t, heard, 3)
    assert heard == ["text300", "text100", "text200"]


async def test_old_friend_lines_are_dropped(cfg, monkeypatch):
    t, calls = make(cfg, monkeypatch)
    heard = []

    async def on(text):
        heard.append(text)

    old = time.time() - (LATE + 1)
    t.put(np.zeros(100, np.float32), old, on, FRIEND)
    t.put(np.zeros(300, np.float32), old, on, YOU)
    await collect(t, heard, 1)
    await asyncio.sleep(0.1)
    assert heard == ["text300"]


async def test_hints_reach_the_engine(cfg, monkeypatch):
    t, calls = make(cfg, monkeypatch)
    heard = []

    async def on(text):
        heard.append(text)

    t.put(np.zeros(100, np.float32), time.time(), on, FRIEND, hints="Sam, Alex")
    await collect(t, heard, 1)
    assert "Sam, Alex" in calls[0][2] and "Chat" in calls[0][2]


async def test_status_says_what_is_loaded(cfg, monkeypatch):
    t, _ = make(cfg, monkeypatch)
    assert not t.ready
    assert t.load() and t.ready and t.info == "test engine"


def test_listener_keeps_its_engine_name(cfg):
    lst = voice.WhisperListener(cfg, None, None)
    assert lst.name == "Whisper" and lst.transcriber.name == "Whisper"
