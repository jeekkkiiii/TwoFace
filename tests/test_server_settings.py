import asyncio
import json
import tomllib
from collections import deque

import pytest
from aiohttp.test_utils import TestClient, TestServer

from twoface import server, settings, voice
from twoface.server import Hub, make_app


class StubDesk:
    poll = None
    apply_settings = None

    def public(self):
        return {"type": "mods", "team": [], "poll": None, "reminders": []}

    def poll_event(self):
        return {"type": "poll", "hidden": True}

    async def push(self):
        pass


class StubDirector:
    def memory_event(self):
        return {"type": "memory", "items": [], "limit": 10}

    def __init__(self):
        self.desk = StubDesk()
        self.history, self.transcript = deque(), deque()
        self.speed, self.category, self.moods = "normal", "", []
        self.last_shot = None
        self.refreshes = 0
        self.pushes = 0

    def status(self):
        return {"type": "status"}

    async def push_status(self):
        self.pushes += 1

    def set_moods(self, moods):
        self.moods = moods

    def set_glaze(self, on):
        self.glaze = on

    def set_emote_only(self, on):
        self.emote_only = on

    def set_category(self, name):
        self.category = name

    def refresh_prompt(self):
        self.refreshes += 1


@pytest.fixture
async def app_client(cfg_file):
    cfg, path = cfg_file
    hub = Hub()
    director = StubDirector()
    app = make_app(cfg, hub, {"director": director}, {}, None, cfg_path=path)
    client = TestClient(TestServer(app))
    await client.start_server()
    yield client, path, hub, director, app
    await client.close()


async def first_of_type(ws, kind, timeout=3.0):
    async def read():
        while True:
            msg = await ws.receive()
            data = json.loads(msg.data)
            if data.get("type") == kind:
                return data
    return await asyncio.wait_for(read(), timeout)


async def panel(client):
    return await client.ws_connect("/ws?role=panel")


async def test_hello_has_settings_without_secrets(app_client):
    client = app_client[0]
    ws = await panel(client)
    hello = await first_of_type(ws, "hello")
    s = hello["settings"]
    assert s["can_edit"] is True and s["values"]["obs.password"] == {"set": True}
    assert s["pending_restart"] == [] and isinstance(s["mics"], list)
    assert [g["key"] for g in s["groups"]][0] == "streamer" and len(s["schema"]) == 57
    assert "sk-x" not in json.dumps(hello) and '"pw"' not in json.dumps(hello)


async def test_save_writes_file_and_applies(app_client):
    client, path, hub, director, _ = app_client
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"chat.ambient_interval": 30,
                                                            "claude.model": "claude-haiku-5-5"}})
    r = await first_of_type(ws, "settings_result")
    assert r["ok"] and r["applied"] == ["chat.ambient_interval"] and r["restart"] == ["claude.model"]
    data = tomllib.loads(path.read_text())
    assert data["claude"]["model"] == "claude-haiku-5-5" and data["chat"]["ambient_interval"] == 30
    b = await first_of_type(ws, "settings")
    assert b["pending_restart"] == ["claude.model"] and b["values"]["chat.ambient_interval"] == 30
    assert hub.pending_restart == {"claude.model"}


async def test_saved_restart_value_shows_in_settings(app_client):
    # A restart setting is shown as saved, even though the running TwoFace still uses the old one.
    client = app_client[0]
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"claude.model": "claude-haiku-5-5"}})
    b = await first_of_type(ws, "settings")
    assert b["values"]["claude.model"] == "claude-haiku-5-5"
    ws2 = await panel(client)
    hello = await first_of_type(ws2, "hello")
    assert hello["settings"]["values"]["claude.model"] == "claude-haiku-5-5"
    assert hello["settings"]["pending_restart"] == ["claude.model"]


async def test_bad_value_writes_nothing(app_client):
    client, path = app_client[:2]
    before = path.read_text()
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy", "chat.min_gap": True}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "chat.min_gap" in r["errors"] and path.read_text() == before


async def test_broken_file_reported(app_client):
    client, path = app_client[:2]
    path.write_text("[chat\n")
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "line 1" in r["message"] and path.read_text() == "[chat\n"


async def test_remote_panel_cannot_save(app_client, monkeypatch):
    client, path = app_client[:2]
    before = path.read_text()
    monkeypatch.setattr(server, "is_local", lambda request: False)
    ws = await panel(client)
    assert (await first_of_type(ws, "hello"))["settings"]["can_edit"] is False
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "PC running TwoFace" in r["message"] and path.read_text() == before


async def test_quick_button_saves_after_a_second(app_client):
    client, path, _, director, _ = app_client
    ws = await panel(client)
    await ws.send_json({"type": "speed", "value": "busy"})
    assert (await first_of_type(ws, "settings"))["values"]["chat.speed"] == "busy"
    assert director.speed == "busy"
    await asyncio.sleep(1.4)
    assert tomllib.loads(path.read_text())["chat"]["speed"] == "busy"


async def test_quick_mood_and_glaze_save(app_client):
    client, path, _, director, _ = app_client
    ws = await panel(client)
    await ws.send_json({"type": "mood", "value": ["troll"]})
    await ws.send_json({"type": "glaze", "value": True})
    await first_of_type(ws, "settings")
    await asyncio.sleep(1.4)
    chat = tomllib.loads(path.read_text())["chat"]
    assert chat["mood"] == ["troll"] and chat["glaze"] is True and director.moods == ["troll"]


async def test_quick_category_keeps_state_file(app_client):
    client, path, _, director, _ = app_client
    ws = await panel(client)
    await ws.send_json({"type": "category", "value": "Valorant"})
    b = await first_of_type(ws, "settings")
    assert b["values"]["streamer.category"] == "Valorant" and director.category == "Valorant"
    await asyncio.sleep(1.4)
    assert "category" not in tomllib.loads(path.read_text()).get("streamer", {})


async def test_flush_writes_waiting_change(tmp_path):
    p = tmp_path / "config.toml"
    saver = settings.QuickSaver(p, delay=60)
    saver.queue({"chat.glaze": True})
    saver.flush()
    assert tomllib.loads(p.read_text())["chat"]["glaze"] is True


async def test_saver_waits_for_quiet(tmp_path):
    p = tmp_path / "config.toml"
    saver = settings.QuickSaver(p, delay=0.3)
    saver.queue({"chat.mood": ["troll"]})
    await asyncio.sleep(0.2)
    saver.queue({"chat.mood": ["troll", "hype"]})
    await asyncio.sleep(0.2)
    assert not p.exists()
    await asyncio.sleep(0.3)
    assert tomllib.loads(p.read_text())["chat"]["mood"] == ["troll", "hype"]


def test_mic_names_without_sounddevice(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_sd(name, *a, **k):
        if name == "sounddevice":
            raise ImportError("nope")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_sd)
    assert voice.mic_names() == []


async def test_save_refreshes_quick_buttons(app_client):
    # The quick speed/mood buttons show the director's status: saving in Settings must push it at once.
    client, _, _, director, _ = app_client
    ws = await panel(client)
    await first_of_type(ws, "hello")
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    await first_of_type(ws, "settings")
    assert director.pushes == 1


class StubCall:
    def __init__(self):
        self.changes, self.asked = 0, 0
        self.status = "Discord: off"

    def settings_changed(self):
        self.changes += 1

    async def people(self):
        self.asked += 1
        return [{"id": "111111111111111111", "name": "Jeki", "channel": "Gaming"}]


async def test_discord_listen_quick_toggle(app_client):
    client, path, _, director, _ = app_client
    director.call = StubCall()
    ws = await panel(client)
    await ws.send_json({"type": "discord_listen", "value": True})
    assert (await first_of_type(ws, "settings"))["values"]["discord.listen"] is True
    assert director.call.changes == 1
    await asyncio.sleep(1.4)
    assert tomllib.loads(path.read_text())["discord"]["listen"] is True


async def test_discord_people(app_client):
    client, _, _, director, _ = app_client
    director.call = StubCall()
    ws = await panel(client)
    await ws.send_json({"type": "discord_people"})
    r = await first_of_type(ws, "discord_people")
    assert r["people"][0]["name"] == "Jeki"


async def test_discord_people_local_only(app_client, monkeypatch):
    client, _, _, director, _ = app_client
    director.call = StubCall()
    monkeypatch.setattr(server, "is_local", lambda request: False)
    ws = await panel(client)
    await first_of_type(ws, "hello")
    await ws.send_json({"type": "discord_people"})
    with pytest.raises(asyncio.TimeoutError):
        await first_of_type(ws, "discord_people", timeout=0.5)
    assert director.call.asked == 0
