import time

from twoface.brain import Batch, Context, DemoBrain, build_user_text, parse_reply
from twoface.director import Director
from twoface.memory import Memory
from twoface.viewers import build_roster


def test_newest_first_and_limit():
    m = Memory()
    for i in range(11):
        m.add(f"m{i}", "typed")
    assert len(m.items) == 10
    assert m.items[0]["text"] == "m10"
    assert "m0" not in m.texts()


def test_edit_delete():
    m = Memory()
    a = m.add("one", "typed")
    m.add("two", "you")
    assert m.edit(a["id"], "uno")
    assert m.texts() == ["two", "uno"]
    assert m.delete(a["id"])
    assert m.texts() == ["two"]
    assert not m.delete(999) and not m.edit(999, "x") and not m.edit(m.items[0]["id"], "  ")


def test_empty_ignored():
    m = Memory()
    assert m.add("   ", "typed") is None
    assert m.items == []
    assert len(m.add("x" * 500, "typed")["text"]) == 200


def test_cut_leaves_no_trailing_space():
    m = Memory()
    assert m.add("x" * 199 + " " + "y" * 100, "typed")["text"] == "x" * 199


def test_parse_memory_line():
    batch = parse_reply("a: hi\nMEMORY: beat the boss", {"a"}, 140)
    assert batch.memory == "beat the boss"
    assert batch.messages == [("a", "hi")]


def _ctx(**kw):
    base = dict(trigger="ambient", stream_seconds=10, scene="", image=None, image_skipped="", speech=[],
                recent_chat=[], notes=[], count=(1, 2))
    base.update(kw)
    return Context(**base)


def test_user_text_lists_memories(cfg):
    text = build_user_text(cfg, _ctx(memories=["cat is called Biscuit"]))
    assert "Chat remembers" in text and "cat is called Biscuit" in text


def test_user_text_asks_for_memory(cfg):
    assert "MEMORY:" in build_user_text(cfg, _ctx(want_memory=True))
    assert "MEMORY:" not in build_user_text(cfg, _ctx(want_memory=False))


class Hub:
    def __init__(self):
        self.events = []

    async def broadcast(self, e):
        self.events.append(e)

    async def to_panels(self, e):
        self.events.append(e)


class Grabber:
    status = "off"

    async def grab(self, size):
        return None


class FakeBrain(DemoBrain):
    def __init__(self, cfg, roster):
        super().__init__(cfg, roster)
        self.seen = []

    async def generate(self, ctx, on_message=None):
        self.seen.append(ctx)
        return Batch(messages=[], memory="x")


async def test_auto_memory_timer(cfg):
    roster = build_roster(10, 1, [])
    brain = FakeBrain(cfg, roster)
    d = Director(cfg, roster, brain, Grabber(), Hub())
    d._last_memory_at = time.time() - 181
    await d._one_batch()
    assert brain.seen[-1].want_memory
    assert d.memory.items[0]["text"] == "x" and d.memory.items[0]["source"] == "stream"
    await d._one_batch()  # the timer restarted
    assert not brain.seen[-1].want_memory
    assert len(d.memory.items) == 1
