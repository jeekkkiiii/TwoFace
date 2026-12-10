"""Fixes from the final review of the Settings page."""
import asyncio
import tomllib

import pytest

from twoface import __main__ as app_main
from twoface import server, settings, updater
from tests.test_server_settings import app_client, first_of_type, panel  # noqa: F401  (fixture)


# 1. Only Save & restart restarts: any other way amain ends must not.
def _run_main(monkeypatch, tmp_path, result):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[performance]\ngame_first = false\n[updates]\nauto = false\n')
    calls = []

    async def fake_amain(*a, **k):
        return result

    monkeypatch.setattr(app_main, "amain", fake_amain)
    monkeypatch.setattr(updater, "restart", lambda *a, **k: calls.append((a, k)))
    app_main.main(["--no-update", "--config", str(cfg)])
    return calls


def test_plain_return_does_not_restart(monkeypatch, tmp_path):
    assert _run_main(monkeypatch, tmp_path, None) == []
    assert _run_main(monkeypatch, tmp_path, False) == []


def test_save_and_restart_restarts(monkeypatch, tmp_path):
    assert _run_main(monkeypatch, tmp_path, app_main.Restart(new_port=None)) == [(("settings",), {"drop_port": False})]
    assert _run_main(monkeypatch, tmp_path, app_main.Restart(new_port=9001)) == [(("settings",), {"drop_port": True})]


# 2. A quick-button change still waiting must not overwrite a newer Settings save.
async def test_settings_save_wins_over_waiting_quick_button(app_client):
    client, path = app_client[:2]
    ws = await panel(client)
    await ws.send_json({"type": "speed", "value": "busy"})
    await first_of_type(ws, "settings")
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "quiet"}})
    assert (await first_of_type(ws, "settings_result"))["ok"]
    await asyncio.sleep(1.4)
    assert tomllib.loads(path.read_text())["chat"]["speed"] == "quiet"


def test_failed_quick_save_is_kept_for_later(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("[chat\n")
    saver = settings.QuickSaver(p, delay=60)
    saver.waiting = {"chat.glaze": True}
    saver.flush()
    assert saver.waiting == {"chat.glaze": True}
    p.write_text("")
    saver.flush()
    assert tomllib.loads(p.read_text())["chat"]["glaze"] is True and saver.waiting == {}


# 3. A server address TwoFace can't listen on is refused before it's saved.
async def test_unusable_host_is_refused(app_client):
    client, path = app_client[:2]
    before = path.read_text()
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"server.host": "192.0.2.77"}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "server.host" in r["errors"] and path.read_text() == before


async def test_usable_hosts_are_fine(app_client):
    client = app_client[0]
    ws = await panel(client)
    for host in ("0.0.0.0", "127.0.0.1"):
        await ws.send_json({"type": "settings_save", "values": {"server.host": host}})
        assert (await first_of_type(ws, "settings_result"))["ok"], host


async def test_restart_checks_port_when_only_host_changes(app_client, monkeypatch):
    client, _, hub = app_client[:3]
    checked = []
    monkeypatch.setattr(server, "port_free", lambda host, port: checked.append((host, port)) or False)
    ws = await panel(client)
    await ws.send_json({"type": "settings_restart", "values": {"server.host": "0.0.0.0"}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and not hub.restart.is_set() and ("0.0.0.0", 8765) in checked


# 4. On Windows without a console (the desktop icon), the old TwoFace doesn't stay behind waiting.
def test_windowed_windows_restart_does_not_wait(monkeypatch):
    started = []
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.sys, "executable", r"C:\TwoFace\.venv\Scripts\pythonw.exe")
    monkeypatch.setattr(updater.subprocess, "Popen", lambda args, **k: started.append(args))
    monkeypatch.setattr(updater.subprocess, "call", lambda *a, **k: pytest.fail("waited for the new TwoFace"))
    with pytest.raises(SystemExit) as e:
        updater.restart("settings")
    assert e.value.code == 0 and started and started[0][1:3] == ["-m", "twoface"]


def test_console_windows_restart_still_waits(monkeypatch):
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.sys, "executable", r"C:\TwoFace\.venv\Scripts\python.exe")
    monkeypatch.setattr(updater.subprocess, "call", lambda *a, **k: 3)
    with pytest.raises(SystemExit) as e:
        updater.restart("settings")
    assert e.value.code == 3


# 6. What you're streaming stays in twoface_state.json, not config.toml.
async def test_category_from_settings_not_written_to_config(app_client):
    client, path, _, director, _ = app_client
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"streamer.category": "Valorant", "chat.speed": "busy"}})
    assert (await first_of_type(ws, "settings_result"))["ok"]
    data = tomllib.loads(path.read_text())
    assert "category" not in data.get("streamer", {}) and data["chat"]["speed"] == "busy"
    assert director.category == "Valorant"
