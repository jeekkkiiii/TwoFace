import asyncio
from types import SimpleNamespace

from twoface.brain import ClaudeBrain, DemoBrain
from twoface.viewers import build_roster

CONTENT = [{"type": "text", "text": "hi"}]


async def test_demo_ask_none(cfg):
    assert await DemoBrain(cfg, build_roster(3, 1, [])).ask("sys", CONTENT) is None


class FakeMessages:
    def __init__(self, delay=0.0, text='{"for_us": true}'):
        self.delay, self.text, self.calls = delay, text, []

    async def create(self, **kw):
        self.calls.append(kw)
        await asyncio.sleep(self.delay)
        usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                                cache_creation_input_tokens=0)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)], usage=usage,
                               stop_reason="end_turn", model="m")


def _brain(cfg, messages):
    cfg.claude.api_key = "sk-test"
    brain = ClaudeBrain(cfg, build_roster(3, 1, []))
    brain.client = SimpleNamespace(messages=messages)
    return brain


async def test_claude_ask_text(cfg):
    m = FakeMessages()
    brain = _brain(cfg, m)
    assert await brain.ask("sys", CONTENT) == '{"for_us": true}'
    assert m.calls[0]["system"] == "sys" and brain.usage.calls == 1


async def test_claude_ask_timeout(cfg):
    brain = _brain(cfg, FakeMessages(delay=1))
    assert await brain.ask("sys", CONTENT, timeout=0.05) is None


async def test_subscription_ask_stopped(cfg, monkeypatch):
    from twoface import subscription

    monkeypatch.setattr(subscription, "find_claude", lambda custom="": "/bin/false")
    brain = subscription.SubscriptionBrain(cfg, build_roster(3, 1, []))
    brain.stop_reason = "limit"

    async def boom(*a, **k):
        raise AssertionError("must not start Claude Code")

    monkeypatch.setattr(brain, "_spawn", boom)
    assert await brain.ask("sys", CONTENT) is None
