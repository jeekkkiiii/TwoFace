import asyncio
import socket
import tomllib

from twoface import server, updater
from tests.test_server_settings import app_client, first_of_type, panel  # noqa: F401  (fixture)


def test_restart_args_drop_port():
    assert updater.restart_args(["--app", "--port", "9000", "--demo"], drop_port=True) == ["--app", "--demo"]
    assert updater.restart_args(["--port=9000", "--app"], drop_port=True) == ["--app"]
    assert updater.restart_args(["--port", "9000"], drop_port=False) == ["--port", "9000"]


def test_settings_restart_env(monkeypatch):
    monkeypatch.setenv(updater.JUST_UPDATED, "abc1234")
    env = updater.restart_env("settings")
    assert env[updater.RESTARTED] == "settings" and updater.JUST_UPDATED not in env
    env = updater.restart_env("update")
    assert env[updater.JUST_UPDATED] and updater.RESTARTED not in env


def test_port_free():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    taken = s.getsockname()[1]
    try:
        assert server.port_free("127.0.0.1", taken) is False
    finally:
        s.close()
    assert server.port_free("127.0.0.1", taken) is True


async def test_restart_saves_then_signals(app_client):
    client, path, hub = app_client[:3]
    ws = await panel(client)
    await ws.send_json({"type": "settings_restart", "values": {"chat.speed": "busy"}})
    ev = await first_of_type(ws, "restarting")
    assert ev["new_port"] is None and hub.restart.is_set() and hub.restart_new_port is None
    assert tomllib.loads(path.read_text())["chat"]["speed"] == "busy"


async def test_restart_with_nothing_new(app_client):
    client, _, hub = app_client[:3]
    ws = await panel(client)
    await ws.send_json({"type": "settings_restart", "values": {}})
    await first_of_type(ws, "restarting")
    assert hub.restart.is_set()


async def test_restart_refused_when_save_fails(app_client):
    client, _, hub = app_client[:3]
    ws = await panel(client)
    await ws.send_json({"type": "settings_restart", "values": {"chat.speed": "fast"}})
    assert not (await first_of_type(ws, "settings_result"))["ok"] and not hub.restart.is_set()


async def test_restart_refused_from_another_device(app_client, monkeypatch):
    client, _, hub = app_client[:3]
    monkeypatch.setattr(server, "is_local", lambda request: False)
    ws = await panel(client)
    await ws.send_json({"type": "settings_restart", "values": {}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and not hub.restart.is_set()


async def test_restart_refused_on_busy_port(app_client):
    client, path, hub = app_client[:3]
    before = path.read_text()
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    taken = s.getsockname()[1]
    try:
        ws = await panel(client)
        await ws.send_json({"type": "settings_restart", "values": {"server.port": taken}})
        r = await first_of_type(ws, "settings_result")
    finally:
        s.close()
    assert not r["ok"] and "in use" in r["message"] and not hub.restart.is_set()
    assert path.read_text() == before


async def test_restart_to_new_port(app_client):
    client, _, hub = app_client[:3]
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    free = s.getsockname()[1]
    s.close()
    ws = await panel(client)
    await ws.send_json({"type": "settings_restart", "values": {"server.port": free}})
    ev = await first_of_type(ws, "restarting")
    assert ev["new_port"] == free and hub.restart_new_port == free


async def test_close_all_ends_connections(app_client):
    # Shutting down waits for open connections, so they're closed first: otherwise a restart takes ~20 s
    # with the control panel and the OBS overlay connected.
    import aiohttp

    client, _, hub = app_client[:3]
    ws_panel = await panel(client)
    ws_overlay = await client.ws_connect("/ws?role=overlay")
    await first_of_type(ws_panel, "hello")
    await hub.close_all()
    for ws in (ws_panel, ws_overlay):
        msg = await asyncio.wait_for(ws.receive(), 2)
        while msg.type == aiohttp.WSMsgType.TEXT:
            msg = await asyncio.wait_for(ws.receive(), 2)
        assert msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING)
    assert not hub.panels and not hub.overlays
