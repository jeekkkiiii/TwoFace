"""Chat's memory box: up to 10 things chat remembers, newest first. From the stream (every few minutes),
from what you tell the mods, or typed in the control panel. A new one pushes the oldest out."""

from __future__ import annotations

import itertools
import re
import time

LIMIT = 10
MAX_CHARS = 200
SOURCES = ("stream", "you", "typed")


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:MAX_CHARS].rstrip()


def _clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


class Memory:
    def __init__(self, limit: int = LIMIT):
        self.limit = limit
        self.items: list[dict] = []  # newest first
        self._ids = itertools.count(1)

    def add(self, text, source: str, t: float | None = None) -> dict | None:
        text = _clean(text)
        if not text:
            return None
        item = {"id": next(self._ids), "t": time.time() if t is None else t, "text": text,
                "source": source if source in SOURCES else "typed"}
        self.items.insert(0, item)
        del self.items[self.limit:]
        return item

    def edit(self, item_id, text) -> bool:
        text = _clean(text)
        for item in self.items:
            if item["id"] == item_id and text:
                item["text"] = text
                return True
        return False

    def delete(self, item_id) -> bool:
        for i, item in enumerate(self.items):
            if item["id"] == item_id:
                del self.items[i]
                return True
        return False

    def texts(self) -> list[str]:
        return [item["text"] for item in self.items]

    def public(self, started: float) -> list[dict]:
        return [{**item, "clock": _clock(item["t"] - started)} for item in self.items]
