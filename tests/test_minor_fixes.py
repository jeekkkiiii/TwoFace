"""Minor fixes from the final review of the Settings page."""
import subprocess
import sys
import tomllib
from unittest import mock

import pytest
from aiohttp.test_utils import make_mocked_request

from twoface import config, desktop, server
from tests.test_server_settings import app_client, first_of_type, panel  # noqa: F401  (fixture)


# 2. A config.toml that is valid TOML but the wrong shape gives a SaveError, not a crash.
@pytest.mark.parametrize("text", ["chat = 5\n", 'chat = "busy"\n', "chat = [1, 2]\n"])
def test_wrong_shaped_config_is_a_save_error(tmp_path, text):
    p = tmp_path / "config.toml"
    p.write_text(text)
    with pytest.raises(config.SaveError, match="config.toml"):
        config.save(p, {"chat.speed": "busy"})
    assert p.read_text() == text


async def test_wrong_shaped_config_answers_the_panel(app_client):
    client, path = app_client[:2]
    path.write_text("chat = 5\n")
    ws = await panel(client)
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "config.toml" in r["message"]
    assert path.read_text() == "chat = 5\n"
    # The connection is still there.
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    assert not (await first_of_type(ws, "settings_result"))["ok"]


# 3. Restarting keeps the previous run's log.
def test_log_file_keeps_previous_run(tmp_path, monkeypatch):
    log = tmp_path / "twoface.log"
    log.write_text("the run before\n", "utf-8")
    monkeypatch.setattr(desktop, "LOG_FILE", log)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    desktop.write_to_log_file()
    try:
        print("this run")
    finally:
        sys.stdout.close()
    assert (tmp_path / "twoface.log.1").read_text("utf-8") == "the run before\n"
    assert log.read_text("utf-8") == "this run\n"


def test_log_file_first_run(tmp_path, monkeypatch):
    log = tmp_path / "twoface.log"
    monkeypatch.setattr(desktop, "LOG_FILE", log)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    desktop.write_to_log_file()
    sys.stdout.close()
    assert log.exists() and not (tmp_path / "twoface.log.1").exists()


def _replace_failing(times, calls):
    real = desktop.os.replace

    def fake(src, dst):
        calls.append(1)
        if len(calls) <= times:
            raise PermissionError(13, "in use by another process")
        return real(src, dst)
    return fake


def test_log_rotation_waits_for_the_old_twoface(tmp_path, monkeypatch):
    # Windows: the TwoFace being replaced may still have twoface.log open for a moment.
    log = tmp_path / "twoface.log"
    log.write_text("the run before\n", "utf-8")
    calls = []
    monkeypatch.setattr(desktop, "LOG_FILE", log)
    monkeypatch.setattr(desktop.os, "replace", _replace_failing(2, calls))
    monkeypatch.setattr(desktop.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    desktop.write_to_log_file()
    sys.stdout.close()
    assert len(calls) == 3 and (tmp_path / "twoface.log.1").read_text("utf-8") == "the run before\n"


def test_log_appends_when_it_cant_rotate(tmp_path, monkeypatch):
    log = tmp_path / "twoface.log"
    log.write_text("the run before\n", "utf-8")
    monkeypatch.setattr(desktop, "LOG_FILE", log)
    monkeypatch.setattr(desktop.os, "replace", _replace_failing(999, []))
    monkeypatch.setattr(desktop.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    desktop.write_to_log_file()
    try:
        print("this run")
    finally:
        sys.stdout.close()
    assert log.read_text("utf-8") == "the run before\nthis run\n"


# 5. Only a page opened on this PC can change settings.
def _request(remote, host):
    transport = mock.Mock()
    transport.get_extra_info.side_effect = lambda name, default=None: (remote, 1234) if name == "peername" else default
    return make_mocked_request("GET", "/ws", headers={"Host": host}, transport=transport)


@pytest.mark.parametrize("remote, host, local", [
    ("127.0.0.1", "localhost:8765", True),
    ("127.0.0.1", "127.0.0.1:8765", True),
    ("::1", "[::1]:8765", True),
    ("::1", "localhost", True),
    ("192.168.1.20", "localhost:8765", False),  # another device, whatever Host it sends
    ("192.168.1.20", "192.168.1.10:8765", False),
    ("127.0.0.1", "evil.example:8765", False),  # a web page using DNS rebinding
])
def test_is_local(remote, host, local):
    assert server.is_local(_request(remote, host)) is local


# 6. An old install without tomlkit still starts; only saving says what to do.
def test_starts_without_tomlkit():
    code = ("import sys; sys.modules['tomlkit'] = None\n"
            "from twoface import config\n"
            "cfg, _ = config.load(sys.argv[1])\n"
            "print(cfg.chat.speed)\n")
    r = subprocess.run([sys.executable, "-c", code, "nonexistent.toml"], capture_output=True, text=True,
                       cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "normal"


def test_save_without_tomlkit_is_a_save_error(tmp_path, monkeypatch):
    p = tmp_path / "config.toml"
    p.write_text('[chat]\nspeed = "quiet"\n')
    monkeypatch.setitem(sys.modules, "tomlkit", None)
    monkeypatch.setitem(sys.modules, "tomlkit.exceptions", None)
    with pytest.raises(config.SaveError, match="start"):
        config.save(p, {"chat.speed": "busy"})
    assert tomllib.loads(p.read_text())["chat"]["speed"] == "quiet"


# A browser that goes away while TwoFace is still sending it the welcome messages.
async def test_window_gone_during_hello_is_forgotten(app_client, monkeypatch, caplog):
    import asyncio
    from aiohttp import web

    client, _, hub = app_client[:3]
    real_send = web.WebSocketResponse.send_str

    async def send_str(self, data, *a, **k):
        if '"type": "hello"' in data:
            raise ConnectionResetError("Cannot write to closing transport")
        return await real_send(self, data, *a, **k)

    monkeypatch.setattr(web.WebSocketResponse, "send_str", send_str)
    ws = await client.ws_connect("/ws?role=panel&app=1&win=abc")
    await ws.receive()  # the server ends the connection
    await asyncio.sleep(0.1)
    assert not hub.panels and not hub.app_windows
    assert hub.last_window == "abc"  # TwoFace knows the window went away
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
