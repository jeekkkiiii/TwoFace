import pytest
from aiohttp.test_utils import TestClient, TestServer

from twoface.brain import DemoBrain
from twoface.director import Director
from twoface.mods import team_of
from twoface.server import Hub, make_app
from twoface.viewers import build_roster
from tests.test_memory import Grabber
from tests.test_server_settings import first_of_type, panel


@pytest.fixture
async def real(cfg_file):
    cfg, path = cfg_file
    hub = Hub()
    roster = build_roster(10, 1, [], team_of(cfg))
    director = Director(cfg, roster, DemoBrain(cfg, roster), Grabber(), hub)
    app = make_app(cfg, hub, {"director": director}, {}, None, cfg_path=path)
    client = TestClient(TestServer(app))
    await client.start_server()
    yield client, path, director
    await client.close()


async def test_memory_commands_roundtrip(real):
    client, _, d = real
    ws = await panel(client)
    hello_mem = await first_of_type(ws, "memory")
    assert hello_mem["items"] == []
    await ws.send_json({"type": "memory_add", "text": "cat is called Biscuit"})
    ev = await first_of_type(ws, "memory")
    item = ev["items"][0]
    assert item["text"] == "cat is called Biscuit" and item["source"] == "typed" and item["clock"]
    await ws.send_json({"type": "memory_edit", "id": item["id"], "text": "cat: Biscuit"})
    assert (await first_of_type(ws, "memory"))["items"][0]["text"] == "cat: Biscuit"
    await ws.send_json({"type": "memory_delete", "id": item["id"]})
    assert (await first_of_type(ws, "memory"))["items"] == []


async def test_mods_by_voice_saved_to_config(real):
    client, path, d = real
    ws = await panel(client)
    mods = await first_of_type(ws, "mods")
    assert [m["name"] for m in mods["team"]] == ["Biscuit", "Nova", "Rex"]
    await ws.send_json({"type": "say", "text": "mods, emote only on"})
    await first_of_type(ws, "settings")
    await d.desk.idle()
    assert d.emote_only is True
    import asyncio
    await asyncio.sleep(1.2)  # the quick-button saver writes after a second
    assert "emote_only = true" in path.read_text()


async def test_polls_dock(real):
    client, _, d = real
    page = await client.get("/polls")
    assert page.status == 200 and "role=polls" in await page.text()
    ws = await client.ws_connect("/ws?role=polls")
    await ws.send_json({"type": "poll_start", "question": "which", "options": ["left", "", "  ", 5, "right"], "seconds": 30})
    ev = await first_of_type(ws, "poll")  # the poll goes up first, then the dock hears it worked
    assert ev["question"] == "which" and ev["options"] == ["left", "right"] and ev["seconds"] == 30
    ok = await first_of_type(ws, "poll_result")
    assert ok["ok"] and ok["started"]
    await ws.send_json({"type": "poll_start", "options": ["x", "y"], "seconds": "soon"})
    assert "already running" in (await first_of_type(ws, "poll_result"))["message"]
    await ws.send_json({"type": "poll_end"})
    assert (await first_of_type(ws, "poll_result"))["ok"]
    import time
    await d.desk.tick(time.time() + 1)
    assert (await first_of_type(ws, "poll"))["ended"]

    # A dock or overlay opened later still gets the result: it stays until the next poll.
    late = await client.ws_connect("/ws?role=polls")
    assert (await first_of_type(late, "poll"))["ended"]
    overlay = await client.ws_connect("/ws?role=overlay")
    assert (await first_of_type(overlay, "poll"))["ended"]

    await late.send_json({"type": "poll_hide"})
    assert (await first_of_type(ws, "poll")) == {"type": "poll", "hidden": True}


async def test_polls_dock_gets_no_chat(real):
    client, _, d = real
    ws = await client.ws_connect("/ws?role=polls")
    await d.show(next(iter(d.roster)), "hello")
    await d.desk.start_poll(["a", "b"], 30, "", "Nova")
    assert (await first_of_type(ws, "poll"))["options"] == ["a", "b"]
    import asyncio
    seen = []
    try:
        while True:
            msg = await asyncio.wait_for(ws.receive(), 0.3)
            seen.append(msg.json()["type"])
    except asyncio.TimeoutError:
        pass
    assert "chat" not in seen


async def test_dock_gets_the_panels_choices(real, tmp_path, monkeypatch):
    """The Macro Deck plugin's controls widget builds its game picker and mood buttons from this."""
    from twoface import categories
    monkeypatch.setattr(categories, "STATE", tmp_path / "twoface_state.json")  # not your real picked game
    client, _, d = real
    ws = await client.ws_connect("/ws?role=dock")
    options = await first_of_type(ws, "options")
    assert {"name": "Just Chatting", "group": "Not a game"} in options["categories"]
    assert "troll" in options["moods"] and "normal" not in options["moods"]
    status = await first_of_type(ws, "status")
    assert {"speed", "moods", "category", "discord_listen", "discord"} <= set(status)
    await ws.send_json({"type": "speed", "value": "busy"})
    await ws.send_json({"type": "mood", "value": ["troll", "hype"]})
    await ws.send_json({"type": "category", "value": "Minecraft"})
    import asyncio
    for _ in range(50):
        if d.speed == "busy" and d.moods == ["troll", "hype"] and d.category == "Minecraft":
            break
        await asyncio.sleep(0.05)
    assert (d.speed, d.moods, d.category) == ("busy", ["troll", "hype"], "Minecraft")
