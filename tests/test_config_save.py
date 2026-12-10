import os
import shutil
import tomllib

import pytest

from twoface import config


def comments(text):
    return [line for line in text.splitlines() if line.lstrip().startswith("#")]


def test_keeps_comments_and_order(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(config.EXAMPLE, p)
    before = p.read_text()
    config.save(p, {"chat.speed": "busy", "streamer.name": "Jack"})
    after = p.read_text()
    assert 'speed = "busy"' in after and 'name = "Jack"' in after
    assert comments(before) == comments(after)
    data = tomllib.loads(after)
    assert data["chat"]["speed"] == "busy" and data["streamer"]["name"] == "Jack"
    # Only the two lines changed.
    changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
    assert len(changed) == 2 and len(before.splitlines()) == len(after.splitlines())


def test_adds_missing_table_and_key(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('# mine\n[chat]\nspeed = "quiet"\n')
    config.save(p, {"performance.game_first": False, "chat.follow_up": 10})
    d = tomllib.loads(p.read_text())
    assert d["performance"]["game_first"] is False and d["chat"] == {"speed": "quiet", "follow_up": 10}
    assert p.read_text().startswith("# mine")


def test_mood_clears_old_tone(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('[chat]\ntone = "roast"\n')
    config.save(p, {"chat.mood": ["roast"]})
    assert tomllib.loads(p.read_text())["chat"] == {"mood": ["roast"]}


def test_regulars_written_as_inline_tables(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(config.EXAMPLE, p)
    regs = [{"name": "pea", "personality": "asks songs", "badges": ["mod"]}, {"name": "Noodle"}]
    config.save(p, {"viewers.regulars": regs})
    assert tomllib.loads(p.read_text())["viewers"]["regulars"] == regs
    assert "[[viewers.regulars]]" not in p.read_text()
    config.save(p, {"viewers.regulars": []})
    assert tomllib.loads(p.read_text())["viewers"]["regulars"] == []


def test_broken_file_is_left_alone(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("[chat\nspeed = 1\n")
    with pytest.raises(config.SaveError, match="line 1"):
        config.save(p, {"chat.speed": "busy"})
    assert p.read_text() == "[chat\nspeed = 1\n"


def test_missing_file_is_created(tmp_path):
    p = tmp_path / "config.toml"
    config.save(p, {"chat.speed": "busy"})
    assert tomllib.loads(p.read_text()) == {"chat": {"speed": "busy"}}


def test_no_temp_file_left_and_private(tmp_path):
    p = tmp_path / "config.toml"
    config.save(p, {"obs.password": "pw"})
    assert [f.name for f in tmp_path.iterdir()] == ["config.toml"]
    if os.name != "nt":
        assert p.stat().st_mode & 0o777 == 0o600


def test_saved_file_loads_back(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(config.EXAMPLE, p)
    config.save(p, {"voice.words": ["Elden Ring"], "voice.sensitivity": 1.5, "chat.mood": ["troll", "hype"]})
    cfg, _ = config.load(str(p))
    assert cfg.voice.words == ["Elden Ring"] and cfg.voice.sensitivity == 1.5 and cfg.chat.mood == ["troll", "hype"]
