"""Your friends in a Discord voice channel: a bot you made joins the channel you're in, hears each person
separately (Discord says whose audio it is), and hands each friend's lines to the speech-to-text engine, after yours.

Uses py-cord, installed the first time you turn Listen on Discord on (see install_pycord)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

log = logging.getLogger("twoface.discord")

RATE = 48000  # Discord's audio decodes to 48 kHz, 2 channels, 16-bit
BYTES_PER_SECOND = RATE * 2 * 2
SHORTEST = 0.4  # seconds: shorter lines (a cough, a click) are dropped
LONGEST = 15.0  # someone talking non-stop is cut into lines this long


def to_16k_mono(pcm: bytes):
    """Discord audio (48 kHz stereo int16) as the engines want it: 16 kHz mono float32."""
    import numpy as np

    usable = len(pcm) // 4 * 4
    samples = np.frombuffer(pcm[:usable], dtype=np.int16).reshape(-1, 2)
    mono = samples.mean(axis=1) / 32768.0
    mono = mono[: len(mono) // 3 * 3].reshape(-1, 3).mean(axis=1)  # each 3 samples averaged: 48 kHz -> 16 kHz
    return mono.astype(np.float32)


@dataclass
class CallLine:
    user_id: int
    name: str
    audio: object  # 16 kHz mono float32 (numpy)
    ended: float


class _Open:
    __slots__ = ("name", "pcm", "last")

    def __init__(self, name: str, now: float):
        self.name = name
        self.pcm = bytearray()
        self.last = now


class LineCutter:
    """Cuts each person's call audio into lines. Discord sends nothing while someone is quiet, so a line ends when
    their audio stops for `pause` seconds. `ignore`: account IDs never heard (you, the bot); can be replaced."""

    def __init__(self, pause: float, ignore: set[int]):
        self.pause = max(0.2, float(pause))
        self.ignore = set(ignore)
        self._open: dict[int, _Open] = {}

    def feed(self, user_id: int, name: str, pcm: bytes, now: float) -> list[CallLine]:
        """20 ms of someone's audio. Returns a line when they've talked non-stop for LONGEST seconds."""
        if user_id in self.ignore or not pcm:
            return []
        line = self._open.get(user_id)
        if line is None:
            line = self._open[user_id] = _Open(name, now)
        line.name, line.last = name, now
        line.pcm += pcm
        if len(line.pcm) >= LONGEST * BYTES_PER_SECOND:
            return self._finish(self._open.pop(user_id), user_id)
        return []

    def due(self, now: float) -> list[CallLine]:
        """Lines of people who stopped talking `pause` seconds ago."""
        out: list[CallLine] = []
        for user_id in [u for u, line in self._open.items() if now - line.last >= self.pause]:
            out += self._finish(self._open.pop(user_id), user_id)
        return out

    def flush(self) -> list[CallLine]:
        out: list[CallLine] = []
        for user_id in list(self._open):
            out += self._finish(self._open.pop(user_id), user_id)
        return out

    def _finish(self, line: _Open, user_id: int) -> list[CallLine]:
        if user_id in self.ignore or len(line.pcm) < SHORTEST * BYTES_PER_SECOND:
            return []
        return [CallLine(user_id, line.name, to_16k_mono(bytes(line.pcm)), line.last)]
