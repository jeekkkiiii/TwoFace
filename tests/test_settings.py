import pytest

from twoface import config, settings


def test_every_config_key_has_a_setting():
    keys = {f"{t}.{k}" for t, sub in config.DEFAULTS.items() for k in sub} - {"chat.tone"}
    assert keys == set(settings.BY_KEY)
    assert len(settings.SETTINGS) == 57


def test_live_and_restart_split_matches_spec():
    live = {s.key for s in settings.SETTINGS if s.live}
    assert {"streamer.name", "streamer.description", "chat.ambient_interval", "claude.effort",
            "screen.max_size", "screen.resend_after"} <= live
    assert not live & {"claude.model", "claude.connection", "viewers.count", "screen.mode", "obs.port",
                       "voice.mic", "server.port", "performance.game_first", "updates.auto",
                       "emotes.auto_download"}


def test_local_only_keys():
    assert {s.key for s in settings.SETTINGS if s.local_only} == {
        "claude.cli_path", "updates.repo", "updates.branch", "server.host", "server.port", "server.token",
        "discord.token"}


def test_groups_in_display_order():
    order = [g for g, _ in settings.GROUPS]
    assert order == ["streamer", "chat", "viewers", "mods", "claude", "screen", "obs", "voice", "discord",
                     "emotes", "performance", "updates", "advanced"]
    assert all(s.group in order for s in settings.SETTINGS)
    assert {s.key for s in settings.SETTINGS if s.group == "advanced"} >= {
        "claude.cli_path", "updates.repo", "updates.branch", "server.host", "server.port", "server.token"}


def test_public_schema_is_plain_data():
    schema = settings.public_schema()
    first = schema[0]
    assert set(first) >= {"key", "label", "help", "kind", "group", "live", "choices", "min", "max", "local_only"}
    assert isinstance(first["choices"], list)


def test_secrets_never_leave(cfg):
    v = settings.values(cfg, "")
    assert v["claude.api_key"] == {"set": True} and v["obs.password"] == {"set": True}
    assert v["server.token"] == {"set": False}
    assert "sk-x" not in repr(v) and "'pw'" not in repr(v)


def test_values_cover_everything(cfg):
    v = settings.values(cfg, "Valorant")
    assert set(v) == set(settings.BY_KEY)
    assert v["streamer.name"] == "Sam" and v["streamer.category"] == "Valorant"
    assert v["chat.mood"] == [] and v["viewers.regulars"] == []


def test_valid_values_pass():
    clean, errors = settings.validate({
        "chat.speed": "busy", "chat.ambient_interval": 30, "voice.sensitivity": 1.5, "voice.pause_seconds": 1,
        "chat.mood": ["troll", "cheerful"], "claude.model": "some-other-model", "streamer.camera": "",
        "viewers.regulars": [{"name": "pea", "personality": "asks songs", "badges": ["mod"]}],
        "voice.words": ["Elden Ring", "Malenia"], "chat.glaze": True,
    }, local=True)
    assert errors == {}
    assert clean["chat.ambient_interval"] == 30 and clean["voice.pause_seconds"] == 1.0
    assert clean["viewers.regulars"] == [{"name": "pea", "personality": "asks songs", "badges": ["mod"]}]


@pytest.mark.parametrize("key,bad", [
    ("chat.ambient_interval", True), ("chat.ambient_interval", "45"), ("chat.ambient_interval", 4.5),
    ("chat.ambient_interval", 2), ("chat.ambient_interval", None), ("voice.sensitivity", float("nan")),
    ("voice.sensitivity", float("inf")), ("voice.sensitivity", False), ("chat.speed", "fast"),
    ("chat.mood", ["nope"]), ("chat.mood", "troll"), ("viewers.regulars", [{"name": ""}]),
    ("viewers.regulars", [{"name": "a", "badges": ["admin"]}]), ("viewers.regulars", "x"),
    ("streamer.name", "x" * 61), ("chat.glaze", 1), ("voice.words", "notalist"), ("voice.words", [3]),
    ("server.port", 80), ("claude.model", ""), ("streamer.description", 5),
])
def test_bad_values_rejected(key, bad):
    clean, errors = settings.validate({key: bad}, local=True)
    assert key in errors and key not in clean


def test_unknown_and_remote():
    clean, errors = settings.validate({"chat.nope": 1, "claude.cli_path": "/bin/sh", "chat.speed": "busy"},
                                      local=False)
    assert set(errors) == {"chat.nope", "claude.cli_path"}


def test_secret_blank_vs_clear():
    clean, errors = settings.validate({"obs.password": None, "claude.api_key": "new"}, local=True)
    assert errors == {} and clean == {"obs.password": "", "claude.api_key": "new"}


def test_discord_defaults(cfg):
    assert (cfg.discord.listen, cfg.discord.token, cfg.discord.me) == (False, "", "")


def test_discord_me_must_be_an_account_id():
    assert settings.validate({"discord.me": "123456789012345678"}, True) == ({"discord.me": "123456789012345678"}, {})
    assert settings.validate({"discord.me": ""}, True)[0] == {"discord.me": ""}
    assert "discord.me" in settings.validate({"discord.me": "Jeki"}, True)[1]


def test_discord_token_is_local_only():
    assert "discord.token" in settings.validate({"discord.token": "abc"}, False)[1]


def test_call_keys_tell_the_call(cfg):
    class Call:
        n = 0

        def settings_changed(self):
            Call.n += 1

    class D:
        call = Call()

    settings.apply(cfg, D(), {"discord.listen": True})
    assert cfg.discord.listen is True and Call.n == 1
