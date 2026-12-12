"""Friends in the Discord call: chat hears them, answers them after you, and they never reach the mods."""
import time

from twoface.brain import FRIEND_MARK, DemoBrain
from twoface.director import Director
from twoface.mods import team_of
from twoface.viewers import build_roster
from tests.test_memory import Grabber, Hub


class CtxBrain(DemoBrain):
    def __init__(self, cfg, roster):
        super().__init__(cfg, roster)
        self.ctxs = []

    async def generate(self, ctx, on_message=None):
        self.ctxs.append(ctx)
        return None


def make(cfg):
    roster = build_roster(10, 1, [], team_of(cfg))
    brain = CtxBrain(cfg, roster)
    return Director(cfg, roster, brain, Grabber(), Hub()), brain


async def test_friend_to_chat_is_answered_after_you(cfg):
    d, _ = make(cfg)
    d._force = False
    d._last_call = time.time()
    await d.on_friend_speech("Sam", "chat is he trolling")
    assert 7.5 < d._due_in() <= 8.0
    await d.on_speech("chat left or right")
    assert d._due_in() <= 5.0


async def test_friend_chatter_doesnt_hurry_chat(cfg):
    d, _ = make(cfg)
    d._force = False
    d._last_call = time.time()
    await d.on_friend_speech("Sam", "bro push B")
    assert d._due_in() > 40


async def test_friend_never_opens_your_follow_up_window(cfg):
    d, _ = make(cfg)
    await d.on_friend_speech("Sam", "chat what do you think")
    assert d._chat_until == 0.0
    assert d.transcript[-1][2:] == ("Sam", True)


async def test_friend_lines_never_reach_mods(cfg, monkeypatch):
    d, _ = make(cfg)
    started = []
    monkeypatch.setattr(d.desk, "start", lambda *a: started.append(a))
    await d.on_friend_speech("Sam", "mods, emote only on")
    assert started == [] and not d.emote_only


async def test_panel_hears_the_friend_by_name(cfg):
    d, _ = make(cfg)
    await d.on_friend_speech("Sam", "nice")
    ev = [e for e in d.hub.events if e.get("type") == "transcript"][-1]
    assert ev["source"] == "Sam" and ev["text"] == "nice"


async def test_batch_context_has_friends_and_said_before(cfg):
    d, brain = make(cfg)
    await d.on_speech("hello chat")
    await d._one_batch()
    await d.on_friend_speech("Sam", "nice")
    await d.on_speech("chat look")
    await d._one_batch()
    ctx = brain.ctxs[-1]
    assert ctx.trigger == "voice" and ctx.speech == ["chat look"]
    assert ctx.friends == [("Sam", "nice", False)]
    said = [(who, text) for _, who, text in ctx.recent_chat]
    assert ("", "hello chat") in said
    assert ("", "chat look") not in said and (FRIEND_MARK + "Sam", "nice") not in said


async def test_friend_only_batch(cfg):
    d, brain = make(cfg)
    await d.on_friend_speech("Sam", "chat is he lying")
    await d._one_batch()
    ctx = brain.ctxs[-1]
    assert ctx.trigger == "friend" and ctx.speech == [] and ctx.friends == [("Sam", "chat is he lying", True)]
    await d.on_friend_speech("Alex", "lol")
    await d._one_batch()
    said = [(who, text) for _, who, text in brain.ctxs[-1].recent_chat]
    assert (FRIEND_MARK + "Sam", "chat is he lying") in said


async def test_status_reports_discord(cfg):
    d, _ = make(cfg)
    assert d.status()["discord"] == "" and d.status()["discord_listen"] is False

    class Call:
        status = "Discord: off"

    d.call = Call()
    assert d.status()["discord"] == "Discord: off"
