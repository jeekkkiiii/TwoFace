"""Fixes for the review of the mods and memory box pull request."""
import asyncio
import json

import pytest

from twoface import settings, subscription
from twoface.brain import parse_reply
from twoface.mods import fallback
from twoface.viewers import build_roster
from tests.test_moddesk import make, say, shown, events

CONTENT = [{"type": "text", "text": "hi"}]


# ---- fixed phrases ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line, on", [
    ("emote only on, no links", True),
    ("turn on emote only, no links", True),
    ("emote only: off", False),
    ("emote only on and no spam", True),
    ("emote only off", False),
    ("turn off emote only", False),
    ("no emote only", False),
    ("emote only", True),
    ("no more glazing", False),
    ("no links please, emote only on", True),
])
def test_on_off_comes_from_the_words_next_to_the_setting(line, on):
    assert fallback(line) == [{"do": "set", "key": "chat.emote_only" if "emote" in line else "chat.glaze",
                               "value": on}]


@pytest.mark.parametrize("line", ["remind me in 2 months to renew", "remind me in 3 weeks to renew",
                                  "remind me to renew in 2 days"])
def test_reminder_units_other_than_minutes_and_hours_are_not_guessed(line):
    assert fallback(line)[0]["seconds"] == 0


def test_reminder_units():
    assert fallback("remind me in 2 minutes to stretch")[0]["seconds"] == 120
    assert fallback("remind me in 2 mins to stretch")[0]["seconds"] == 120
    assert fallback("remind me in 1 hour to stretch")[0]["seconds"] == 3600
    assert fallback("remind me to stretch in 2 hrs")[0]["seconds"] == 7200


async def test_reminder_in_months_says_what_is_possible(cfg):
    d, _ = make(cfg, None)
    await say(d, "Biscuit, remind me in 2 months to renew")
    assert d.desk.reminders.items == []
    assert "1 minute to 6 hours" in shown(d)[-1][1]


def test_up_inside_a_word_is_not_a_speed():
    assert fallback("the game got faster after the update") is None
    assert fallback("chat faster") == [{"do": "set", "key": "chat.speed", "value": "busy"}]
    assert fallback("slow it down") == [{"do": "set", "key": "chat.speed", "value": "quiet"}]
    assert fallback("fast setup, group of us") is None


# ---- doing it all or nothing --------------------------------------------------------------------------------

async def test_nothing_changes_when_part_of_a_command_fails(cfg):
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "set", "key": "chat.emote_only", "value": True},
                                                  {"do": "end_poll"}], "reply": "done"})
    assert await say(d, "mods, emote only on and end the poll")
    assert d.emote_only is False and cfg.chat.emote_only is False
    assert shown(d)[-1][1].startswith("can't do that: there's no poll running")


async def test_reminder_that_fails_leaves_settings_alone(cfg):
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "set", "key": "chat.glaze", "value": True},
                                                  {"do": "remind", "seconds": 5, "text": "x"}], "reply": "ok"})
    await say(d, "mods, glaze on and remind me in 5 seconds")
    assert d.glaze is False and d.desk.reminders.items == []


async def test_second_poll_does_not_replace_a_running_one(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, poll: left or right")
    first = d.desk.poll
    await say(d, "mods, poll: up or down")
    assert d.desk.poll is first and first.options == ["left", "right"]
    assert "already running" in shown(d)[-1][1]
    await d.desk.tick(first.ends + 0.1)
    await say(d, "mods, poll: up or down")
    assert d.desk.poll.options == ["up", "down"]
    assert events(d, "poll")[-1]["options"] == ["up", "down"]


# ---- the memory box -----------------------------------------------------------------------------------------

def test_json_reply_keeps_its_memory():
    batch = parse_reply(json.dumps({"messages": [{"user": "Ann", "text": "hi"}], "memory": "the boss took 9 tries"}),
                        {"Ann"}, 200)
    assert batch.memory == "the boss took 9 tries" and batch.messages == [("Ann", "hi")]


@pytest.mark.parametrize("name", ["Note", "memory", "NOTE"])
def test_viewer_cannot_be_called_note_or_memory(name):
    roster = build_roster(5, 1, [{"name": name}])
    assert all(v.name.lower() not in ("note", "memory") for v in roster)
    _, errs = settings.validate({"viewers.regulars": [{"name": name}]}, True)
    assert "viewers.regulars" in errs


# ---- the mods' Claude Code ----------------------------------------------------------------------------------

class FakeProc:
    def __init__(self, lines=(), hang=False):
        self.returncode = None
        self.killed = False
        self.sent = b""
        self._lines = [json.dumps(x).encode() + b"\n" for x in lines]
        self._hang = hang
        outer = self

        class In:
            def write(self, b):
                outer.sent += b

            async def drain(self):
                pass

            def close(self):
                pass

        class Out:
            async def readline(self):
                if outer._hang:
                    await asyncio.sleep(3600)
                return outer._lines.pop(0) if outer._lines else b""

        self.stdin, self.stdout = In(), Out()

    async def wait(self):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


RESULT = {"type": "result", "subtype": "success", "result": "ok", "usage": {}}


def _sub(cfg, monkeypatch, procs):
    monkeypatch.setattr(subscription, "find_claude", lambda custom="": "/bin/false")
    brain = subscription.SubscriptionBrain(cfg, build_roster(3, 1, []))
    spawned = []

    async def spawn(extra):
        proc = procs.pop(0) if procs else FakeProc([RESULT])
        spawned.append(proc)
        return proc

    monkeypatch.setattr(brain, "_spawn", spawn)
    return brain, spawned


@pytest.mark.parametrize("why", ["auth_failed", "stop_reason"])
async def test_no_waiting_claude_code_while_stopped(cfg, monkeypatch, why):
    brain, spawned = _sub(cfg, monkeypatch, [])
    brain.ask_file.write_text("sys", encoding="utf-8")
    setattr(brain, why, True if why == "auth_failed" else "limit")
    await brain._prepare_ask()
    assert spawned == [] and brain._ask_spare is None


async def test_spare_started_with_old_instructions_is_not_used(cfg, monkeypatch):
    brain, spawned = _sub(cfg, monkeypatch, [])
    assert await brain.ask("old", CONTENT) == "ok"
    await asyncio.sleep(0)  # the next one starts ahead of time, with "old"
    await asyncio.sleep(0)
    stale = brain._ask_spare[0]
    brain._ask_system = "new"  # another request changed the instructions while that one waited
    brain.ask_file.write_text("new", encoding="utf-8")
    assert await brain.ask("new", CONTENT) == "ok"
    assert stale.sent == b""  # the stale one never got the request


async def test_close_kills_a_mod_request_still_working(cfg, monkeypatch):
    hung = FakeProc(hang=True)
    brain, _ = _sub(cfg, monkeypatch, [hung])
    task = asyncio.create_task(brain.ask("sys", CONTENT, timeout=30))
    await asyncio.sleep(0.01)
    brain.close()
    assert hung.killed
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_poll_vote_failure_still_shows_the_message(cfg, monkeypatch):
    d, _ = make(cfg, None)

    def boom(user, text):
        raise RuntimeError("bad poll")

    monkeypatch.setattr(d.desk, "hear", boom)
    viewer = next(n for n in d.roster if n not in ("Biscuit", "Nova", "Rex"))
    await d.show(viewer, "first")
    await d.show(viewer, "second")
    assert [t for _, t in shown(d)] == ["first", "second"]
