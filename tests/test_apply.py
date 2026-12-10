from twoface import settings
from twoface.brain import ClaudeBrain, DemoBrain
from twoface.viewers import build_roster


class FakeDirector:
    def __init__(self):
        self.speed = "normal"
        self.calls = {}
        self.refreshes = 0

    def set_moods(self, moods):
        self.calls["set_moods"] = moods

    def set_glaze(self, on):
        self.calls["set_glaze"] = on

    def set_emote_only(self, on):
        self.calls["set_emote_only"] = on

    def set_category(self, name):
        self.calls["set_category"] = name

    def refresh_prompt(self):
        self.refreshes += 1


def test_live_goes_into_cfg_restart_does_not(cfg):
    d = FakeDirector()
    now, later = settings.apply(cfg, d, {"chat.ambient_interval": 30, "claude.model": "claude-haiku-5-5"})
    assert now == ["chat.ambient_interval"] and later == ["claude.model"]
    assert cfg.chat.ambient_interval == 30 and cfg.claude.model != "claude-haiku-5-5"
    assert d.refreshes == 0


def test_quick_settings_reach_director(cfg):
    d = FakeDirector()
    now, later = settings.apply(cfg, d, {"chat.speed": "busy", "chat.mood": ["troll"], "chat.glaze": True,
                                         "chat.emote_only": False, "streamer.category": "Valorant"})
    assert d.speed == "busy"
    assert d.calls == {"set_moods": ["troll"], "set_glaze": True, "set_emote_only": False, "set_category": "Valorant"}
    assert cfg.chat.mood == ["troll"] and cfg.chat.speed == "busy"
    assert later == [] and "streamer.category" in now
    assert d.refreshes == 0  # the category isn't part of chat's fixed instructions


def test_streamer_change_refreshes_prompt_once(cfg):
    d = FakeDirector()
    settings.apply(cfg, d, {"streamer.name": "Jack", "streamer.description": "speedruns"})
    assert d.refreshes == 1 and cfg.streamer.name == "Jack"


def test_claude_brain_prompt_uses_new_name(cfg):
    brain = ClaudeBrain(cfg, build_roster(3, 1, []))
    assert "Jack" not in brain.system[0]["text"]
    cfg.streamer.name = "Jack"
    brain.refresh_prompt(cfg)
    assert "Jack" in brain.system[0]["text"]


def test_subscription_brain_rewrites_prompt_file(cfg):
    from twoface.subscription import SubscriptionBrain

    brain = SubscriptionBrain(cfg, build_roster(3, 1, []))
    cfg.streamer.description = "A cozy farming stream"
    brain.refresh_prompt(cfg)
    assert "A cozy farming stream" in brain.prompt_file.read_text("utf-8")


def test_demo_brain_refresh_is_harmless(cfg):
    DemoBrain(cfg, build_roster(3, 1, [])).refresh_prompt(cfg)


def test_director_refreshes_brain_and_filler(cfg):
    from twoface.director import Director

    roster = build_roster(3, 1, [])
    seen = []

    class Brain(DemoBrain):
        def refresh_prompt(self, c):
            seen.append("brain")

    d = Director(cfg, roster, Brain(cfg, roster), None, None)
    d._filler.refresh_prompt = lambda c: seen.append("filler")
    d.refresh_prompt()
    assert seen == ["brain", "filler"]
