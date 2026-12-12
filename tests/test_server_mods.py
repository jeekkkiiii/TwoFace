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
