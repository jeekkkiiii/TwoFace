import pytest

from twoface import config, settings
from twoface.brain import DemoBrain
from twoface.director import Director
from twoface.mods import DEFAULT_TEAM
from twoface.viewers import build_roster
from twoface.voice import hint_words
from tests.test_memory import Grabber, Hub


def test_defaults_have_three_mods(cfg):
    assert [m["name"] for m in cfg.mods.team] == ["Biscuit", "Nova", "Rex"]


def _mod(**kw):
    return {"name": "Zed", **kw}


@pytest.mark.parametrize("team, words", [
    ([_mod(name="Big Zed")], "one word"),
    ([_mod(), _mod(name="zed")], "twice"),
    ([_mod(name=f"M{i}") for i in range(6)], "5"),
    ([_mod(job="boss")], "job"),
    ([_mod(personality="x" * 201)], "200"),
    ([_mod(name="Z")], "one word"),
])
def test_check_mods_rejects(team, words):
    _, errors = settings.validate({"mods.team": team}, True)
    assert words in errors["mods.team"]


def test_all_job_saves():
    clean, errors = settings.validate({"mods.team": [_mod(job="all")]}, True)
    assert not errors and clean["mods.team"][0]["job"] == "all"


def test_check_mods_fills_defaults():
    clean, errors = settings.validate({"mods.team": [_mod()]}, True)
    assert not errors
    m = clean["mods.team"][0]
    assert m["job"] == "settings" and m["answer"] == "short" and m["chatty"] == "sometimes"
    assert m["color"].startswith("#")


def test_mod_name_clashes_with_regular(cfg):
    cfg.viewers.regulars = [{"name": "Zed"}]
    clean, errors = settings.validate({"mods.team": [_mod()]}, True)
    assert not errors  # validate alone can't see regulars; build_roster keeps the mod and drops the regular
    roster = build_roster(5, 1, cfg.viewers.regulars, clean["mods.team"])
    assert [v.name for v in roster].count("Zed") == 1
    assert "mod" in next(v for v in roster if v.name == "Zed").badges


def test_empty_team_saved_stays_empty(cfg_file):
    _, path = cfg_file
    config.save(path, {"mods.team": []})
    cfg, _ = config.load(str(path))
    assert cfg.mods.team == []


def test_team_saved_roundtrip(cfg_file):
    _, path = cfg_file
    config.save(path, {"mods.team": [_mod(job="polls")]})
    cfg, _ = config.load(str(path))
    assert cfg.mods.team == [{"name": "Zed", "job": "polls"}]


def test_roster_has_mods_not_random():
    roster = build_roster(30, 7, [], DEFAULT_TEAM)
    mods = [v for v in roster if "mod" in v.badges]
    assert [v.name for v in mods] == ["Biscuit", "Nova", "Rex"]
    assert all(v.personality.startswith("moderator:") for v in mods)
    assert len(build_roster(30, 7, [], [])) == 30
    assert not any("mod" in v.badges for v in build_roster(30, 7, [], []))


def test_apply_mods_live(cfg):
    roster = build_roster(10, 1, [], cfg.mods.team)
    brain = DemoBrain(cfg, roster)
    d = Director(cfg, roster, brain, Grabber(), Hub())
    clean, _ = settings.validate({"mods.team": [_mod()]}, True)
    now, later = settings.apply(cfg, d, clean)
    assert now == ["mods.team"] and not later
    assert "Zed" in d.roster and "Biscuit" not in d.roster
    assert any(v.name == "Zed" for v in d.crowd.roster)
    assert "Zed" in d.crowd.here
    assert cfg.mods.team[0]["name"] == "Zed"


def test_hint_words_has_mod_names(cfg):
    assert "Biscuit" in hint_words(cfg)
