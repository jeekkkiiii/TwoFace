import json

import pytest

from twoface.brain import DemoBrain
from twoface.director import Director
from twoface.moddesk import ModDesk, parse_answer
from twoface.mods import addressed, team_of
from twoface.viewers import build_roster
from tests.test_memory import Grabber, Hub


class AskBrain(DemoBrain):
    def __init__(self, cfg, roster, reply=None):
        super().__init__(cfg, roster)
        self.reply, self.asked = reply, []

    async def ask(self, system, content, timeout=20):
        self.asked.append((system, content))
        return None if self.reply is None else (self.reply if isinstance(self.reply, str) else json.dumps(self.reply))


def make(cfg, reply=None):
    roster = build_roster(10, 1, [], team_of(cfg))
    brain = AskBrain(cfg, roster, reply)
    d = Director(cfg, roster, brain, Grabber(), Hub())
    return d, brain


def shown(d):
    return [(e["name"], e["text"]) for e in d.hub.events if e.get("type") == "chat"]


async def say(d, text, local=True):
    return await d.desk.handle(addressed(text, team_of(d.cfg)), text, local)


async def test_claude_set_applies(cfg):
    d, brain = make(cfg, {"for_us": True, "mod": "Biscuit",
                          "actions": [{"do": "set", "key": "chat.emote_only", "value": True}],
                          "reply": "emote only is on ✅"})
    assert await say(d, "mods, emote only on")
    assert d.emote_only is True and cfg.chat.emote_only is True
    assert shown(d) == [("Biscuit", "emote only is on ✅")]
    system, content = brain.asked[0]
    assert "chat.emote_only" in json.dumps(content) and "Biscuit" in system


async def test_bad_value_not_applied(cfg):
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "set", "key": "chat.speed", "value": "turbo"},
                                                  {"do": "set", "key": "chat.glaze", "value": True}],
                      "reply": "done"})
    assert await say(d, "mods, chat speed turbo and glaze on")
    assert d.speed == "normal" and d.glaze is False
    (who, text), = shown(d)
    assert "can't" in text and "done" not in text


async def test_restart_setting_refused(cfg):
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "set", "key": "claude.model", "value": "claude-haiku-5-5"}],
                      "reply": "switched"})
    await say(d, "mods, use haiku")
    assert cfg.claude.model != "claude-haiku-5-5"
    assert "restart" in shown(d)[0][1]


async def test_claude_says_not_for_us(cfg):
    d, _ = make(cfg, {"for_us": False, "actions": [], "reply": ""})
    assert await say(d, "mods are broken in this game") is False
    assert shown(d) == [] and d.memory.items == []


async def test_remote_cannot_change_other_settings(cfg):
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "set", "key": "chat.ambient_interval", "value": 20}],
                      "reply": "done"})
    await say(d, "mods, react every 20 seconds", local=False)
    assert cfg.chat.ambient_interval != 20
    assert "streaming PC" in shown(d)[0][1]
    d2, _ = make(cfg, {"for_us": True, "actions": [{"do": "set", "key": "chat.speed", "value": "busy"}], "reply": "ok"})
    await say(d2, "mods, busy chat", local=False)
    assert d2.speed == "busy"


async def test_fallback_when_ask_none(cfg):
    d, _ = make(cfg, None)
    assert await say(d, "Nova, poll: left or right")
    assert d.desk.poll is not None and d.desk.poll.options == ["left", "right"]
    assert shown(d)[0][0] == "Nova"
    assert await say(d, "mods are broken in this game") is False  # not strict and not a known phrase


async def test_question_fallback_reply(cfg):
    d, _ = make(cfg, None)
    assert await say(d, "Rex, what's this boss weak to?")
    assert shown(d)[0][0] == "Rex" and "check" in shown(d)[0][1]
    assert d.memory.items == []


async def test_remember_adds_memory(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, my cat is called Biscuit")
    assert d.memory.items[0]["text"] == "my cat is called Biscuit" and d.memory.items[0]["source"] == "you"
    d2, _ = make(cfg, {"for_us": True, "actions": [{"do": "remember", "text": "cat: Biscuit"}], "reply": "noted"})
    await say(d2, "mods, remember my cat is Biscuit")
    assert d2.memory.texts() == ["cat: Biscuit"]


async def test_named_mod_replies(cfg):
    d, _ = make(cfg, {"for_us": True, "mod": "Nova", "actions": [{"do": "answer"}], "reply": "it's 2 hours in"})
    await say(d, "Rex, how long have I been live?")
    assert shown(d)[0][0] == "Rex"


async def test_job_picks_mod(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, remind me in 20 minutes to drink water")
    assert shown(d)[0][0] == "Nova"  # Nova's job is polls & reminders
    assert d.desk.reminders.items[0]["text"] == "drink water"


async def test_detailed_answers_longer(cfg):
    long = "x " * 200
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "answer"}], "reply": long})
    await say(d, "Rex, explain the lore")
    assert 140 < len(shown(d)[0][1]) <= 300
    d2, _ = make(cfg, {"for_us": True, "actions": [{"do": "answer"}], "reply": long})
    await say(d2, "Biscuit, explain the lore")
    assert len(shown(d2)[0][1]) <= 140


async def test_works_while_paused(cfg):
    d, _ = make(cfg, {"for_us": True, "actions": [{"do": "resume"}], "reply": "chat's back"})
    d.set_paused(True)
    await say(d, "mods, resume chat")
    assert d.paused is False and shown(d) == [("Biscuit", "chat's back")]


async def test_on_speech_routes_to_mods(cfg):
    d, _ = make(cfg, None)
    await d.on_speech("mods, emote only on")
    await d.desk.idle()
    assert d.emote_only is True
    assert d._speech == ["mods, emote only on"] and d._to_chat is False


def test_parse_answer():
    assert parse_answer('sure: {"for_us": true, "reply": "x"} trailing') == {"for_us": True, "reply": "x"}
    assert parse_answer("no json here") is None
    assert parse_answer("[1, 2]") is None


def events(d, kind):
    return [e for e in d.hub.events if e.get("type") == kind]


async def test_poll_runs_and_posts_winner(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, poll: left or right")
    p = d.desk.poll
    assert events(d, "poll")[-1]["options"] == ["left", "right"]
    assert "A poll is running" in d.desk.poll_text()
    await d.show(next(iter(n for n in d.roster if n not in ("Biscuit", "Nova", "Rex"))), "left obviously")
    assert sum(p.tally()) == 1
    await d.desk.tick(p.started + 30)
    assert events(d, "poll")[-1]["left"] == 30
    await d.desk.tick(p.ends + 0.1)
    assert d.desk.poll is None
    end = events(d, "poll")[-1]
    assert end["ended"] and sum(end["votes"]) >= 1
    who, text = shown(d)[-1]
    assert who == "Nova" and "poll's closed" in text
    # The result stays up until the next poll: it doesn't take itself off stream.
    await d.desk.tick(p.ends + 600)
    assert events(d, "poll")[-1] == end
    assert d.desk.poll_event() == end and d.desk.public()["poll"] == end


async def test_result_stays_until_next_poll(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, poll: left or right")
    first = d.desk.poll
    await d.desk.tick(first.ends + 1)
    assert d.desk.poll_event()["ended"] and d.desk.poll_event()["options"] == ["left", "right"]
    await say(d, "mods, poll: cats or dogs")
    ev = d.desk.poll_event()
    assert "ended" not in ev and ev["options"] == ["cats", "dogs"] and d.desk.result is None


async def test_hide_result(cfg):
    d, _ = make(cfg, None)
    await say(d, "mods, poll: left or right")
    await d.desk.tick(d.desk.poll.ends + 1)
    await d.desk.hide_result()
    assert events(d, "poll")[-1] == {"type": "poll", "hidden": True}
    assert d.desk.poll_event() == {"type": "poll", "hidden": True} and d.desk.public()["poll"] is None
    n = len(d.hub.events)
    await d.desk.hide_result()  # nothing up: nothing sent
    assert len(d.hub.events) == n


async def test_dock_command_starts_poll_and_polls_mod_answers(cfg):
    d, _ = make(cfg, None)
    assert await d.desk.command([{"do": "poll", "options": ["a", "b", "c"], "seconds": 30, "question": "pick"}]) == ""
    assert d.desk.poll.options == ["a", "b", "c"] and d.desk.poll.by == "Nova"
    assert shown(d)[-1][0] == "Nova"
    err = await d.desk.command([{"do": "poll", "options": ["x", "y"], "seconds": 30, "question": ""}])
    assert "already running" in err and d.desk.poll.options == ["a", "b", "c"]
    assert await d.desk.command([{"do": "end_poll"}]) == ""
    await d.desk.tick(d.desk.poll.ends + 0.1)
    assert d.desk.poll is None and d.desk.result["ended"]
    assert "no poll running" in await d.desk.command([{"do": "end_poll"}])
    assert "2 to 4" in await d.desk.command([{"do": "poll", "options": ["solo"], "seconds": 30, "question": ""}])


async def test_dock_command_without_mods(cfg):
    cfg.mods.team = []
    d, _ = make(cfg, None)
    assert await d.desk.command([{"do": "poll", "options": ["a", "b"], "seconds": 30, "question": ""}]) == ""
    assert d.desk.poll is not None and shown(d) == []


async def test_reminder_fires(cfg):
    cfg.streamer.name = "Sam"
    d, _ = make(cfg, None)
    await say(d, "Biscuit, remind me in 1 minute to drink water")
    r = d.desk.reminders.items[0]
    await d.desk.tick(r["due"] - 1)
    assert shown(d)[-1][1] != "@Sam drink water ⏰"
    await d.desk.tick(r["due"] + 0.1)
    assert shown(d)[-1] == ("Biscuit", "@Sam drink water ⏰")
    assert d.desk.reminders.items == []


async def test_reminder_owner_removed(cfg):
    d, _ = make(cfg, None)
    await say(d, "Biscuit, remind me in 1 minute to stretch")
    due = d.desk.reminders.items[0]["due"]
    d.set_mods([{"name": "Zed", "color": "#FFFFFF", "job": "settings", "answer": "short", "chatty": "rarely",
                 "personality": "", "catchphrase": "", "emote": "", "backstory": ""}])
    await d.desk.tick(due + 1)
    assert shown(d)[-1][0] == "Zed"


async def test_batch_tells_chat_about_poll(cfg):
    from tests.test_memory import FakeBrain
    roster = build_roster(10, 1, [], team_of(cfg))
    brain = FakeBrain(cfg, roster)
    d = Director(cfg, roster, brain, Grabber(), Hub())
    await d.desk.start_poll(["a", "b"], 60, "which", "Nova")
    await d._one_batch()
    assert "A poll is running: which" in brain.seen[-1].poll


async def test_all_job_takes_any_request(cfg):
    base = {"color": "#FFFFFF", "answer": "short", "chatty": "rarely", "personality": "", "catchphrase": "",
            "emote": "", "backstory": ""}
    cfg.mods.team = [{**base, "name": "Rex", "job": "questions"}, {**base, "name": "Ace", "job": "all"},
                     {**base, "name": "Nova", "job": "polls"}]
    d, _ = make(cfg, None)
    await say(d, "mods, emote only on")  # nobody's job is settings: the all-rounder takes it
    assert d.emote_only is True and shown(d)[-1][0] == "Ace"
    await say(d, "mods, poll: left or right")  # Nova's job is polls: she still comes first
    assert shown(d)[-1][0] == "Nova"
    assert {m["name"]: m["job"] for m in d.desk.public()["team"]}["Ace"] == "does everything"
