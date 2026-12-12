import json

import pytest

from twoface import settings
from twoface.mods import addressed, fallback, team_of
from tests.test_moddesk import make, say, shown, events


@pytest.mark.parametrize("line", ["mods are glazing so hard lol", "mods were so slow today chat",
                                  "Rex hates emote only, it is so bad", "mods are the reason emote only exists"])
async def test_loose_talk_changes_nothing(cfg, line):
    d, _ = make(cfg, None)
    assert await say(d, line) is False
    assert d.glaze is False and d.emote_only is False and d.speed == "normal" and shown(d) == []


def test_no_means_off():
    assert fallback("no emote only") == [{"do": "set", "key": "chat.emote_only", "value": False}]
    assert fallback("don't glaze") == [{"do": "set", "key": "chat.glaze", "value": False}]


async def test_reminder_without_mods_reaches_panel(cfg):
    d, _ = make(cfg, None)
    await say(d, "Biscuit, remind me in 1 minute to stretch")
    due = d.desk.reminders.items[0]["due"]
    d.set_mods([])
    await d.desk.tick(due + 1)
    notes = events(d, "log")
    assert any("stretch" in n["text"] for n in notes)


async def test_reminder_due_shows_in_panel(cfg):
    d, _ = make(cfg, None)
    await say(d, "Biscuit, remind me in 1 minute to stretch")
    due = d.desk.reminders.items[0]["due"]
    await d.desk.tick(due + 1)
    assert any("stretch" in n["text"] for n in events(d, "log"))


@pytest.mark.parametrize("reply", [{"for_us": True, "actions": 5, "reply": "ok"},
                                   {"for_us": True, "actions": [{"do": "set", "key": "chat.speed"}], "reply": "ok"}])
async def test_junk_actions_get_a_reply(cfg, reply):
    d, _ = make(cfg, reply)
    assert await say(d, "mods, set speed to turbo")
    assert d.speed == "normal" and len(shown(d)) == 1


async def test_for_us_string_false(cfg):
    d, _ = make(cfg, {"for_us": "false", "actions": [], "reply": ""})
    assert await say(d, "mods are broken") is False


async def test_crash_still_replies(cfg, monkeypatch):
    d, _ = make(cfg, None)

    async def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(d.desk, "_do", boom)
    d.desk.start(addressed("mods, pause chat", team_of(cfg)), "mods, pause chat", True, lambda used: _noop())
    await d.desk.idle()
    assert len(shown(d)) == 1


async def _noop():
    pass


@pytest.mark.parametrize("name", ["Chat", "mods", "Note", "memory", "Moderator"])
def test_reserved_mod_names(name):
    _, errors = settings.validate({"mods.team": [{"name": name}]}, True)
    assert "mods.team" in errors


async def test_mods_dont_vote(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, poll: left or right")
    await d.show("Rex", "left is clearly better")
    assert sum(d.desk.poll.tally()) == 0


async def test_end_poll_order(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, poll: left or right")
    await say(d, "mods, end the poll")
    import time
    await d.desk.tick(time.time() + 0.01)
    texts = [t for _, t in shown(d)]
    assert "poll's closed" in texts[-1] and "closing the poll" in texts[-2]


def test_overlay_clears_poll_on_reconnect():
    from pathlib import Path
    html = (Path(__file__).parent.parent / "twoface/static/overlay.html").read_text()
    assert 'ws.onopen = () => { retry = 500; chat.replaceChildren(); pollBox.className = ""; };' in html
