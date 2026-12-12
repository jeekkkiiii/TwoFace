import random

import pytest

from twoface.mods import DEFAULT_TEAM, Poll, Reminders, addressed, fallback

TEAM = DEFAULT_TEAM


def test_address_team_and_name():
    a = addressed("Mods, emote only on.", TEAM)
    assert a.mod is None and a.rest == "emote only on" and a.strict
    b = addressed("biscuit: poll left or right", TEAM)
    assert b.mod == "Biscuit" and b.rest == "poll left or right" and b.strict
    c = addressed("Hey mods remind me in 5 minutes to stretch", TEAM)
    assert c.mod is None and c.strict and c.rest == "remind me in 5 minutes to stretch"
    d = addressed("mod can you clear chat", TEAM)
    assert d.strict and d.rest == "can you clear chat"
    assert addressed("Moderators, pause chat", TEAM).rest == "pause chat"


def test_not_addressed_without_comma():
    a = addressed("mods are broken in this game", TEAM)
    assert a is not None and not a.strict
    assert addressed("I installed mods for this", TEAM) is None
    assert addressed("modsomething happened", TEAM) is None
    assert addressed("Nova is so OP", TEAM).strict is False


def test_no_team_no_address():
    assert addressed("mods, emote only on", []) is None


@pytest.mark.parametrize("rest, want", [
    ("emote only on", [{"do": "set", "key": "chat.emote_only", "value": True}]),
    ("turn off glazing", [{"do": "set", "key": "chat.glaze", "value": False}]),
    ("make chat busy", [{"do": "set", "key": "chat.speed", "value": "busy"}]),
    ("calm chat down", [{"do": "set", "key": "chat.speed", "value": "quiet"}]),
    ("troll mood", [{"do": "set", "key": "chat.mood", "value": ["troll"]}]),
    ("normal mood", [{"do": "set", "key": "chat.mood", "value": []}]),
    ("pause chat", [{"do": "pause"}]),
    ("resume chat", [{"do": "resume"}]),
    ("clear chat", [{"do": "clear"}]),
    ("end the poll", [{"do": "end_poll"}]),
    ("poll: left or right for 2 minutes", [{"do": "poll", "options": ["left", "right"], "seconds": 120,
                                            "question": ""}]),
    ("start a poll red, blue or green", [{"do": "poll", "options": ["red", "blue", "green"], "seconds": 60,
                                          "question": ""}]),
    ("remind me in 20 minutes to drink water", [{"do": "remind", "seconds": 1200, "text": "drink water"}]),
    ("remind me to stretch in 1 hour", [{"do": "remind", "seconds": 3600, "text": "stretch"}]),
    ("cancel the water reminder", [{"do": "cancel_reminder", "text": "water"}]),
    ("the boss is called Gorlak", None),
])
def test_fallback_phrases(rest, want):
    assert fallback(rest) == want


def test_poll_typed_and_silent_votes():
    p = Poll(["left", "right"], 60, "", "Nova", now=0)
    assert p.hear("a", "LEFT obviously")
    assert p.hear("b", "2")
    assert not p.hear("a", "right")  # one vote each
    assert not p.hear("c", "what game is this")
    assert p.tally() == [1, 1]
    rng = random.Random(1)
    p.plan_silent(["a", "d", "e", "f"], rng)
    assert all(0 <= t <= 60 for t, _ in p._silent)
    votes = p.due_votes(61, rng)
    assert {v for v, _ in votes} == {"d", "e", "f"}  # "a" already voted
    assert sum(p.tally()) == 5
    pub = p.public(30)
    assert pub["options"] == ["left", "right"] and pub["left"] == 30


def test_poll_tie_and_winner():
    p = Poll(["a", "b"], 60, "", "Nova", now=0)
    assert p.winner() is None
    p.vote("x", 1)
    assert p.winner() == "b"
    p.vote("y", 0)
    assert p.winner() is None


def test_reminder_limits():
    r = Reminders()
    assert isinstance(r.add(30, "x", "Biscuit", now=0), str)
    assert isinstance(r.add(7 * 3600, "x", "Biscuit", now=0), str)
    for i in range(10):
        assert isinstance(r.add(60, f"r{i}", "Biscuit", now=0), dict)
    assert isinstance(r.add(60, "eleven", "Biscuit", now=0), str)


def test_reminders_due_and_cancel():
    r = Reminders()
    r.add(60, "drink water", "Biscuit", now=0)
    r.add(120, "stretch", "Nova", now=0)
    assert r.cancel("water")
    assert not r.cancel("nothing like it")
    assert r.due(100) == []
    due = r.due(121)
    assert [x["text"] for x in due] == ["stretch"]
    assert r.public(0) == []
