"""The Settings page's own behaviour (settings.js), in a headless browser. Needs Node.js with Playwright and its
Chromium; skipped otherwise."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_server_settings import app_client, first_of_type, panel  # noqa: F401  (fixture)

SCRIPT = Path(__file__).parent / "js" / "settings_page.cjs"


def _have_playwright() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    r = subprocess.run([node, "-e", "require('playwright')"], capture_output=True, cwd=SCRIPT.parent)
    return r.returncode == 0


pytestmark = pytest.mark.skipif(not _have_playwright(), reason="needs Node.js with Playwright")


@pytest.fixture
async def hello_file(app_client, tmp_path):
    ws = await panel(app_client[0])
    hello = await first_of_type(ws, "hello")
    await ws.close()
    path = tmp_path / "hello.json"
    path.write_text(json.dumps(hello), "utf-8")
    return path


def run(scenario: str, hello_file: Path) -> dict:
    r = subprocess.run(["node", str(SCRIPT), scenario, str(hello_file)], capture_output=True, text=True,
                       timeout=60, cwd=SCRIPT.parent)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_save_while_disconnected_says_so(hello_file):
    r = run("save_while_disconnected", hello_file)
    assert r["sendResult"] is False
    assert r["bar"] == "Not connected to TwoFace"


def test_error_bar_clears_once_every_field_is_fixed(hello_file):
    r = run("error_bar_clears", hello_file)
    assert r["before"] == "Some settings need fixing, so nothing was saved."
    assert r["oneFixed"] == r["before"]  # one still needs fixing
    assert "need fixing" not in r["allFixed"] and r["allFixed"].startswith("You have unsaved changes")


def test_secret_inputs_are_new_passwords(hello_file):
    r = run("secret_autocomplete", hello_file)
    assert r["autocomplete"] and set(r["autocomplete"]) == {"new-password"}


def test_port_change_waits_for_the_new_address(hello_file):
    r = run("port_change_waits_for_new_address", hello_file)
    assert r["urlWhileDown"] == "http://twoface.test:8765/panel"  # didn't leave for an error page
    assert r["pollsWhileDown"] >= 2 and r["pagesWhileDown"] == 0
    assert r["urlAfter"] == "http://twoface.test:9001/panel" and "TwoFace" in r["title"]


def test_heard_shows_friends_by_name(hello_file):
    lines = run("heard_friend", hello_file)["lines"]
    assert any("Sam" in line and "push b" in line for line in lines)
    assert not any("chat left" in line and "Sam" in line for line in lines)


def test_discord_picker_lists_people(hello_file):
    r = run("discord_picker", hello_file)
    assert r["options"] == ["Not picked", "Jeki — Gaming"]
