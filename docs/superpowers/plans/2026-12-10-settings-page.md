# Settings Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Settings view in the control panel that shows and edits every `config.toml` setting, with **Save** (live where possible) and **Save & restart**, and quick buttons that persist.

**Architecture:** One server-side list of settings (`twoface/settings.py`) drives the form, validation and the live/restart split. `config.save()` writes `config.toml` with tomlkit (comments kept). The panel WebSocket carries the settings, saves and the restart request; `__main__` restarts TwoFace in place the way updates already do.

**Tech Stack:** Python 3.11+, aiohttp, tomlkit (new), plain HTML/CSS/JS in `twoface/static/`, pytest + pytest-asyncio (dev only), Playwright for the browser check.

**Spec:** `docs/superpowers/specs/2026-12-10-settings-page-design.md`

## Global Constraints

- Add `tomlkit>=0.12` to `requirements.txt` (under `# Core`). Dev-only test packages go in a new `requirements-dev.txt` (`pytest>=8`, `pytest-asyncio>=0.23`), never in `requirements.txt`.
- Python 3.11 floor stays (`tomllib` for reading, tomlkit only for writing).
- `claude.api_key` and `obs.password` values are never sent to any browser. The panel gets `{"set": true|false}` for secrets. `server.token` is also masked in Settings (the `hello.token` field that already exists stays).
- Settings saves and Save & restart are accepted only from this PC: WebSocket `request.remote` is a loopback address **and** the request Host is one of `localhost`, `127.0.0.1`, `::1`. From anywhere else Settings is read-only. Quick buttons work from any panel.
- Writes to `config.toml` are atomic (temp file in the same folder, then `os.replace`) and keep mode 0600 (ignore `OSError` on Windows).
- Nothing invalid is ever written: a save with any bad value writes nothing.
- User-facing copy follows the README's voice: plain, short, second person, no jargon.
- No model identifiers or attribution beyond the repo's existing style in code comments.

## Review Focus

1. **`config.toml` hand-edited into invalid TOML while TwoFace runs** → Save writes nothing and the panel says "config.toml has a mistake (line N), so nothing was saved: fix it or remove the line". (Test in Task 2.)
2. **An older `config.toml` missing a table or key** (no `[performance]`, no `chat.follow_up`) → the key is added in the right table, the rest of the file and its comments are unchanged. (Test in Task 2.)
3. **A quick-button click or a save from another window arriving while Settings has unsaved edits** → only fields the user hasn't touched update. Their edits stay. (Browser check in Task 6.)
4. **Numbers that aren't numbers**: `true` for an int (Python's `bool` is an `int`), `NaN`, `"45"`, `4.5` for an int, an empty field → rejected with a message next to the field. (Tests in Task 1.)
5. **A quick-button save still waiting (1 s debounce) when TwoFace restarts or stops** → it's written first, not lost. (Test in Task 4.)

---

## File Structure

- Create `twoface/settings.py`: the settings list (`SETTINGS`), `public_schema()`, `values(cfg)`, `validate(changes, local)`, `apply(cfg, director, clean)`, `QuickSaver`.
- Modify `twoface/config.py`: add `save(cfg_path, changes)`.
- Modify `twoface/brain.py`, `twoface/subscription.py`: `refresh_prompt(cfg)` on each brain (DemoBrain no-op).
- Modify `twoface/director.py`: `refresh_prompt()` that calls the brain's.
- Modify `twoface/voice.py`: `mic_names()`.
- Modify `twoface/server.py`: settings in `hello`, `settings_save` / `settings_restart` commands, quick buttons persist, `Hub.restart` event.
- Modify `twoface/updater.py`: `restart()` takes the reason and argv; `restart_args()`.
- Modify `twoface/__main__.py`: end `amain` on restart request, restart afterwards, settings-restart startup behaviour.
- Create `twoface/static/settings.js`, `twoface/static/settings.css`; modify `twoface/static/panel.html` (header button, view container, hooks).
- Create `tests/conftest.py`, `tests/test_settings.py`, `tests/test_config_save.py`, `tests/test_apply.py`, `tests/test_server_settings.py`, `tests/test_restart.py`; `pytest.ini` with `asyncio_mode = auto`.
- Modify `README.md`, `config.example.toml` (header line).

Dotted keys (`"chat.speed"`) are the one naming scheme everywhere: schema, `values()`, saves, results.

---

### Task 1: The settings list and validation

**Files:**
- Create: `twoface/settings.py`, `tests/test_settings.py`, `tests/conftest.py`, `pytest.ini`, `requirements-dev.txt`
- Modify: `requirements.txt` (add `tomlkit>=0.12`, used from Task 2)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Setting: key: str; label: str; help: str; kind: str; group: str; live: bool; choices: tuple = (); min: float | None = None; max: float | None = None; maxlen: int = 200; local_only: bool = False`
  - `kind` is one of: `"bool"`, `"int"`, `"float"`, `"str"`, `"text"` (textarea), `"choice"`, `"choice_or_text"`, `"words"` (list of strings), `"moods"`, `"regulars"`, `"secret"`, `"category"`, `"mic"`.
  - `group` is one of, in display order: `"streamer"` ("You & your stream"), `"chat"`, `"viewers"`, `"claude"`, `"screen"`, `"obs"`, `"voice"`, `"emotes"`, `"performance"`, `"updates"`, `"advanced"`.
  - `SETTINGS: list[Setting]` (every key in `config.DEFAULTS` except `chat.tone`: 53 entries); `BY_KEY: dict[str, Setting]`.
  - `public_schema() -> list[dict]`: each `Setting` as a dict (`choices` as list), plus `{"groups": [...]}` is not needed; the panel groups by `group` in the order above.
  - `values(cfg, category: str) -> dict[str, Any]`: current value of every key from `cfg`; secrets as `{"set": bool}`; `streamer.category` = the `category` argument (the director's current one).
  - `validate(changes: dict, local: bool) -> tuple[dict[str, Any], dict[str, str]]`: `(clean, errors)`. Unknown keys → error `"Unknown setting."`. `local_only` keys when `local` is False → error. Secrets: `None` → `""` (clear); a string → that string; absent → not changed.

- [ ] **Step 1: Write the failing tests**

```python
from twoface import config, settings

def test_every_config_key_has_a_setting():
    keys = {f"{t}.{k}" for t, sub in config.DEFAULTS.items() for k in sub} - {"chat.tone"}
    assert keys == set(settings.BY_KEY)

def test_live_and_restart_split_matches_spec():
    live = {s.key for s in settings.SETTINGS if s.live}
    assert {"streamer.name", "streamer.description", "chat.ambient_interval", "claude.effort",
            "screen.max_size", "screen.resend_after"} <= live
    assert not live & {"claude.model", "claude.connection", "viewers.count", "screen.mode", "obs.port",
                       "voice.mic", "server.port", "performance.game_first", "updates.auto", "emotes.auto_download"}

def test_local_only_keys():
    assert {s.key for s in settings.SETTINGS if s.local_only} == {
        "claude.cli_path", "updates.repo", "updates.branch", "server.host", "server.port", "server.token"}

def test_secrets_never_leave(cfg):  # cfg fixture: config.load() of a temp file with api_key="sk-x", obs password "pw"
    v = settings.values(cfg, "")
    assert v["claude.api_key"] == {"set": True} and v["obs.password"] == {"set": True}
    assert "sk-x" not in repr(v) and "pw" not in repr(v)

def test_valid_values_pass():
    clean, errors = settings.validate({"chat.speed": "busy", "chat.ambient_interval": 30,
                                       "voice.sensitivity": 1.5, "chat.mood": ["troll", "cheerful"],
                                       "viewers.regulars": [{"name": "pea", "personality": "asks songs", "badges": ["mod"]}]}, local=True)
    assert errors == {} and clean["chat.ambient_interval"] == 30

@pytest.mark.parametrize("key,bad", [
    ("chat.ambient_interval", True), ("chat.ambient_interval", "45"), ("chat.ambient_interval", 4.5),
    ("chat.ambient_interval", 2), ("voice.sensitivity", float("nan")), ("chat.speed", "fast"),
    ("chat.mood", ["nope"]), ("viewers.regulars", [{"name": ""}]), ("viewers.regulars", [{"name": "a", "badges": ["admin"]}]),
    ("streamer.name", "x" * 61), ("chat.glaze", 1), ("voice.words", "notalist"), ("server.port", 80),
])
def test_bad_values_rejected(key, bad):
    clean, errors = settings.validate({key: bad}, local=True)
    assert key in errors and key not in clean

def test_unknown_and_remote():
    _, errors = settings.validate({"chat.nope": 1, "claude.cli_path": "/bin/sh"}, local=False)
    assert set(errors) == {"chat.nope", "claude.cli_path"}

def test_secret_blank_vs_clear():
    clean, _ = settings.validate({"obs.password": None, "claude.api_key": "new"}, local=True)
    assert clean == {"obs.password": "", "claude.api_key": "new"}
```

`tests/conftest.py`: a `cfg` fixture that writes a minimal TOML to `tmp_path` and returns `config.load(str(path))[0]`; a `cfg_file` fixture returning `(cfg, path)`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pip install -r requirements-dev.txt tomlkit && pytest tests/test_settings.py -v`
Expected: FAIL, `ModuleNotFoundError: twoface.settings`

- [ ] **Step 3: Implement `twoface/settings.py` (list + `public_schema`, `values`, `validate`)**

Labels and help are shortened from `config.example.toml`'s comments. Limits (min–max, inclusive):
`chat.ambient_interval` 5–600, `chat.min_gap` 1–120, `chat.talk_gap` 0–300, `chat.follow_up` 0–120, `chat.max_message_chars` 20–500, `claude.stop_at_percent` 10–100, `viewers.count` 1–200, `viewers.seed` 0–999999, `screen.monitor` 1–16, `screen.max_size` 256–4096, `screen.ambient_max_size` 128–4096, `screen.resend_after` 0–600, `obs.port` 1–65535, `server.port` 1024–65535, `voice.sensitivity` 0.1–5.0, `voice.pause_seconds` 0.2–3.0. Text maxlen: `streamer.name` 60, `streamer.description` 500, everything else 200; `voice.words` up to 100 words of 60 chars.
Choices: `chat.speed` quiet/normal/busy; `chat.when_stopped` canned/silent; `claude.connection` subscription/api; `claude.effort` low/medium/high; `claude.model` (`choice_or_text`) claude-opus-5-5/claude-sonnet-5-5/claude-haiku-5-5; `claude.ambient_model` (`choice_or_text`) ""/the same three; `streamer.language` and `voice.language` (`choice_or_text`) auto/English/Spanish/French/German/Portuguese/Japanese/Korean/Chinese; `streamer.camera` ""/top-left/top-right/bottom-left/bottom-right; `screen.mode` obs/monitor/off; `voice.engine` whisper/qwen3/browser/off; `voice.whisper_model` auto/tiny/base/small/medium/large-v3-turbo/tiny.en/base.en/small.en; `voice.device` auto/cuda/cpu. Moods are checked against `moods.MOODS`; badges against mod/vip/sub; regulars: up to 50, name 1–25 chars, personality ≤200. `int` rejects `bool` and non-integral floats; `float` accepts int and float but rejects `bool`, NaN and infinity.
Groups: `claude.cli_path`, `updates.repo`, `updates.branch` and all `server.*` go in `"advanced"`.

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_settings.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add twoface/settings.py tests/ pytest.ini requirements.txt requirements-dev.txt
git commit -m "Describe every setting once, with checks, for the Settings page"
```

---

### Task 2: Writing config.toml without losing comments

**Files:**
- Modify: `twoface/config.py`
- Test: `tests/test_config_save.py`

**Interfaces:**
- Consumes: dotted keys and clean values from `settings.validate` (Task 1).
- Produces: `config.save(cfg_path: Path, changes: dict[str, Any]) -> None`. Raises `config.SaveError(message: str)` with a user-facing message when the file can't be parsed or written.

- [ ] **Step 1: Write the failing tests**

```python
def test_keeps_comments_and_order(tmp_path):
    p = tmp_path / "config.toml"; shutil.copy(config.EXAMPLE, p)
    before = p.read_text()
    config.save(p, {"chat.speed": "busy", "streamer.name": "Jack"})
    after = p.read_text()
    assert 'speed = "busy"' in after and 'name = "Jack"' in after
    assert [l for l in before.splitlines() if l.startswith("#")] == [l for l in after.splitlines() if l.startswith("#")]
    assert tomllib.loads(after)["chat"]["speed"] == "busy"

def test_adds_missing_table_and_key(tmp_path):
    p = tmp_path / "config.toml"; p.write_text('# mine\n[chat]\nspeed = "quiet"\n')
    config.save(p, {"performance.game_first": False, "chat.follow_up": 10})
    d = tomllib.loads(p.read_text())
    assert d["performance"]["game_first"] is False and d["chat"] == {"speed": "quiet", "follow_up": 10}
    assert p.read_text().startswith("# mine")

def test_mood_clears_old_tone(tmp_path):
    p = tmp_path / "config.toml"; p.write_text('[chat]\ntone = "roast"\n')
    config.save(p, {"chat.mood": ["roast"]})
    assert "tone" not in tomllib.loads(p.read_text())["chat"]

def test_regulars_written_as_inline_tables(tmp_path):
    p = tmp_path / "config.toml"; shutil.copy(config.EXAMPLE, p)
    regs = [{"name": "pea", "personality": "asks songs", "badges": ["mod"]}]
    config.save(p, {"viewers.regulars": regs})
    assert tomllib.loads(p.read_text())["viewers"]["regulars"] == regs
    assert "[[viewers.regulars]]" not in p.read_text()

def test_broken_file_is_left_alone(tmp_path):
    p = tmp_path / "config.toml"; p.write_text("[chat\nspeed = 1\n")
    with pytest.raises(config.SaveError, match="line 1"):
        config.save(p, {"chat.speed": "busy"})
    assert p.read_text() == "[chat\nspeed = 1\n"

def test_missing_file_is_created(tmp_path):
    p = tmp_path / "config.toml"
    config.save(p, {"chat.speed": "busy"})
    assert tomllib.loads(p.read_text()) == {"chat": {"speed": "busy"}}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_config_save.py -v`
Expected: FAIL, `AttributeError: module 'twoface.config' has no attribute 'save'`

- [ ] **Step 3: Implement `save(cfg_path, changes)` and `SaveError` in `twoface/config.py`**

`tomlkit.parse` the current text (wrap `tomlkit.exceptions.ParseError`, using its `.line`, in `SaveError("config.toml has a mistake (line N), so nothing was saved: fix it or remove that line.")`); set each `doc[table][key]`, adding a `tomlkit.table()` at the end when the table is missing; `viewers.regulars` as a multiline `tomlkit.array()` of `tomlkit.inline_table()`s; delete `chat.tone` when `chat.mood` is saved; write to `cfg_path.with_suffix(".toml.tmp")`, chmod 0600, `os.replace`. Update the top comment of `config.example.toml` to: `# Change these in the control panel's Settings, or edit config.toml and restart.`

- [ ] **Step 4: Run tests**

Run: `pytest tests/ -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add twoface/config.py config.example.toml tests/test_config_save.py
git commit -m "Save settings to config.toml, keeping its comments"
```

---

### Task 3: Applying settings while running

**Files:**
- Modify: `twoface/settings.py`, `twoface/director.py`, `twoface/brain.py`, `twoface/subscription.py`
- Test: `tests/test_apply.py`

**Interfaces:**
- Consumes: `Setting.live`, `BY_KEY` (Task 1).
- Produces:
  - `settings.apply(cfg, director, clean: dict) -> tuple[list[str], list[str]]`: `(applied_now, needs_restart)`, each sorted. Live keys are written into the shared `cfg` namespace (`setattr(getattr(cfg, table), key, value)`); `chat.speed`, `chat.mood`, `chat.glaze`, `chat.emote_only` also go through `director.speed = ...`, `director.set_moods(...)`, `director.set_glaze(...)`, `director.set_emote_only(...)`; `streamer.category` goes through `director.set_category(...)` and is always "applied now"; any `streamer.*` change other than category calls `director.refresh_prompt()` once. Restart keys aren't written into `cfg`.
  - `Director.refresh_prompt() -> None`: calls `self.brain.refresh_prompt(self.cfg)` and `self._filler.refresh_prompt(self.cfg)` when present.
  - `ClaudeBrain.refresh_prompt(cfg) -> None`: rebuilds `self.system` with `build_system_prompt(cfg, roster, self.emotes)` (keep the roster the brain was built with: store it as `self.roster` in `__init__`).
  - `SubscriptionBrain.refresh_prompt(cfg) -> None`: rewrites `self.prompt_file`. A waiting spare Claude Code already read the old file: close it (the existing spare-discard path) so the next batch uses the new prompt.
  - `DemoBrain.refresh_prompt(cfg) -> None`: no-op.

- [ ] **Step 1: Write the failing tests**

```python
def test_live_goes_into_cfg_restart_does_not(cfg):
    d = FakeDirector()  # records calls; has speed, set_moods, set_glaze, set_emote_only, set_category, refresh_prompt
    now, later = settings.apply(cfg, d, {"chat.ambient_interval": 30, "claude.model": "claude-haiku-5-5"})
    assert now == ["chat.ambient_interval"] and later == ["claude.model"]
    assert cfg.chat.ambient_interval == 30 and cfg.claude.model != "claude-haiku-5-5"

def test_quick_settings_reach_director(cfg):
    d = FakeDirector()
    settings.apply(cfg, d, {"chat.speed": "busy", "chat.mood": ["troll"], "chat.glaze": True, "streamer.category": "Valorant"})
    assert d.speed == "busy" and d.calls == {"set_moods": ["troll"], "set_glaze": True, "set_category": "Valorant"}
    assert cfg.chat.mood == ["troll"]

def test_streamer_change_refreshes_prompt_once(cfg):
    d = FakeDirector()
    settings.apply(cfg, d, {"streamer.name": "Jack", "streamer.description": "speedruns"})
    assert d.refreshes == 1

def test_claude_brain_prompt_uses_new_name(cfg):
    brain = ClaudeBrain(cfg, build_roster(3, 1, []))  # cfg.claude.api_key set in the fixture; no network used
    cfg.streamer.name = "Jack"; brain.refresh_prompt(cfg)
    assert "Jack" in brain.system[0]["text"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_apply.py -v`
Expected: FAIL, `AttributeError: ... 'apply'`

- [ ] **Step 3: Implement `apply`, `Director.refresh_prompt`, and each brain's `refresh_prompt`**

- [ ] **Step 4: Run tests**

Run: `pytest tests/ -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add twoface/ tests/test_apply.py
git commit -m "Apply chat, screen and stream settings without a restart"
```

---

### Task 4: Settings over the panel connection, and quick buttons that save

**Files:**
- Modify: `twoface/server.py`, `twoface/settings.py`, `twoface/voice.py`, `twoface/__main__.py` (pass `cfg_path` to `make_app`, flush saver on exit)
- Test: `tests/test_server_settings.py`

**Interfaces:**
- Consumes: `settings.public_schema`, `values`, `validate`, `apply` (Tasks 1, 3); `config.save`, `config.SaveError` (Task 2).
- Produces:
  - `make_app(cfg, hub, director_ref, voice_ref, emotes=None, cfg_path: Path | None = None)`.
  - `settings.QuickSaver(cfg_path: Path, delay: float = 1.0)`: `queue(changes: dict) -> None` merges and writes after `delay` seconds of quiet (using the running loop); `flush() -> None` writes anything waiting now. Write errors are logged as a warning, never raised.
  - `voice.mic_names() -> list[str]`: input device names, `[]` if sounddevice is missing or fails.
  - `server.is_local(request) -> bool`: the rule in Global Constraints.
  - `Hub.pending_restart: set[str]` (keys saved but waiting for a restart).
  - Messages:
    - `hello` gains `"settings": {"schema": [...], "values": {...}, "pending_restart": [...], "can_edit": bool, "mics": [...]}` (`can_edit` = `is_local` of that connection).
    - panel → server `{"type": "settings_save", "values": {dotted: value}}`.
    - server → sender `{"type": "settings_result", "ok": bool, "errors": {key: msg}, "message": str, "applied": [...], "restart": [...]}`. `"message"` carries `SaveError`'s text, or `"Settings can only be changed on the PC running TwoFace."` when not local.
    - server → all panels `{"type": "settings", "values": {...}, "pending_restart": [...]}` after any save and after every quick-button command (speed, mood, glaze, emote_only, category).
  - Quick-button commands now also update `cfg` (via `settings.apply`) and `saver.queue(...)` the `chat.*` key (category keeps using `twoface_state.json` only).
  - `handle_command(cmd, ws, local)` (it needs to reply to its sender and know `local`).
  - `amain` calls `saver.flush()` in its `finally`.

- [ ] **Step 1: Write the failing tests** (aiohttp `TestClient`/`TestServer`, a stub director with `history`, `transcript`, `status()`, `push_status()`, the setters and `category`)

```python
async def test_hello_has_settings_without_secrets(client):
    hello = await first_of_type(ws, "hello")
    s = hello["settings"]
    assert s["can_edit"] is True and s["values"]["obs.password"] == {"set": True}
    assert "pw" not in json.dumps(hello)

async def test_save_writes_file_and_applies(client, cfg_file):
    await ws.send_json({"type": "settings_save", "values": {"chat.ambient_interval": 30, "claude.model": "claude-haiku-5-5"}})
    r = await first_of_type(ws, "settings_result")
    assert r["ok"] and r["applied"] == ["chat.ambient_interval"] and r["restart"] == ["claude.model"]
    assert tomllib.loads(path.read_text())["claude"]["model"] == "claude-haiku-5-5"
    b = await first_of_type(ws, "settings")
    assert b["pending_restart"] == ["claude.model"]

async def test_bad_value_writes_nothing(client, cfg_file):
    before = path.read_text()
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy", "chat.min_gap": True}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "chat.min_gap" in r["errors"] and path.read_text() == before

async def test_broken_file_reported(client, cfg_file):
    path.write_text("[chat\n")
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    r = await first_of_type(ws, "settings_result")
    assert not r["ok"] and "line 1" in r["message"]

async def test_remote_panel_cannot_save(client, monkeypatch):
    monkeypatch.setattr(server, "is_local", lambda request: False)
    # reconnect, then:
    assert (await first_of_type(ws, "hello"))["settings"]["can_edit"] is False
    await ws.send_json({"type": "settings_save", "values": {"chat.speed": "busy"}})
    assert not (await first_of_type(ws, "settings_result"))["ok"]

async def test_quick_button_saves_after_a_second(client, cfg_file):
    await ws.send_json({"type": "speed", "value": "busy"})
    assert (await first_of_type(ws, "settings"))["values"]["chat.speed"] == "busy"
    await asyncio.sleep(1.3)
    assert tomllib.loads(path.read_text())["chat"]["speed"] == "busy"

async def test_flush_writes_waiting_change(tmp_path):
    p = tmp_path / "config.toml"; saver = settings.QuickSaver(p, delay=60)
    saver.queue({"chat.glaze": True}); saver.flush()
    assert tomllib.loads(p.read_text())["chat"]["glaze"] is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_server_settings.py -v`
Expected: FAIL (no `settings` in hello)

- [ ] **Step 3: Implement the server side, `QuickSaver`, `mic_names`, `is_local`, and the `__main__` wiring**

- [ ] **Step 4: Run tests**

Run: `pytest tests/ -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add twoface/ tests/test_server_settings.py
git commit -m "Send settings to the control panel, save them, and remember the quick buttons"
```

---

### Task 5: Save & restart

**Files:**
- Modify: `twoface/server.py`, `twoface/updater.py`, `twoface/__main__.py`
- Test: `tests/test_restart.py`

**Interfaces:**
- Consumes: the `settings_save` path from Task 4 (reuse it; restart only when it succeeds).
- Produces:
  - Panel → server `{"type": "settings_restart", "values": {...}}` (values may be `{}`: "restart for what I already saved").
  - Server → all panels, before stopping: `{"type": "restarting", "new_port": int | null}` (`new_port` set only when `server.port` changed).
  - `Hub.restart: asyncio.Event`; `Hub.restart_new_port: int | None`.
  - `server.port_free(host: str, port: int) -> bool`: tries to bind a socket. A changed port that isn't free → `settings_result` `ok: false`, message `"Port N is in use by another program: pick another one."`, nothing saved, no restart.
  - `updater.restart_args(argv: list[str], drop_port: bool) -> list[str]`: `sys.argv[1:]` without `--port N` / `--port=N` when `drop_port`.
  - `updater.restart(reason: str = "update", drop_port: bool = False) -> None`: as today for `"update"`; for `"settings"` sets env `TWOFACE_RESTARTED=settings` (instead of the update marker) and uses `restart_args`.
  - `amain(...)` returns `"restart"` when `hub.restart` fired (add a task awaiting it to the `asyncio.wait` set), after its normal `finally` cleanup (which now includes `saver.flush()`). `main()` then calls `updater.restart("settings", drop_port=hub.restart_new_port is not None)`.
  - At startup, `main()` pops `TWOFACE_RESTARTED` from `os.environ` (so a later update restart doesn't inherit it). When it was `settings`: skip the update check; log `"Restarted with your new settings."`; with `--app`, don't open a window at once. Instead, if no app window has connected after 15 s, open one (this also covers a port change and a window closed during the restart).

- [ ] **Step 1: Write the failing tests**

```python
def test_restart_args_drop_port():
    assert updater.restart_args(["--app", "--port", "9000", "--demo"], drop_port=True) == ["--app", "--demo"]
    assert updater.restart_args(["--port=9000", "--app"], drop_port=True) == ["--app"]
    assert updater.restart_args(["--port", "9000"], drop_port=False) == ["--port", "9000"]

def test_port_free():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(); taken = s.getsockname()[1]
    assert server.port_free("127.0.0.1", taken) is False
    s.close()

async def test_restart_saves_then_signals(client, cfg_file, hub):
    await ws.send_json({"type": "settings_restart", "values": {"chat.speed": "busy"}})
    ev = await first_of_type(ws, "restarting")
    assert ev["new_port"] is None and hub.restart.is_set()
    assert tomllib.loads(path.read_text())["chat"]["speed"] == "busy"

async def test_restart_refused_when_save_fails(client, hub):
    await ws.send_json({"type": "settings_restart", "values": {"chat.speed": "fast"}})
    assert not (await first_of_type(ws, "settings_result"))["ok"] and not hub.restart.is_set()

async def test_restart_refused_on_busy_port(client, hub):
    # bind a port, then ask to move to it
    ...
    assert "in use" in r["message"] and not hub.restart.is_set()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_restart.py -v`
Expected: FAIL (`restart_args` missing)

- [ ] **Step 3: Implement as in Interfaces**

- [ ] **Step 4: Run tests, then a real restart**

Run: `pytest tests/ -v` → all PASS.
Then, with a temp config (`[screen] mode = "off"`, `[voice] engine = "off"`, `[emotes] auto_download = false`, `[updates] auto = false`): start `python -m twoface --demo --no-update --config <tmp>`, connect a panel WebSocket, send `settings_restart` with `{"chat.speed": "busy"}`.
Expected: the process logs "Restarted with your new settings." within ~10 s, `/panel` answers again on the same port, and the new `hello` has `values["chat.speed"] == "busy"`. Stop the process by its PID afterwards.

- [ ] **Step 5: Commit**

```bash
git add twoface/ tests/test_restart.py
git commit -m "Save & restart: TwoFace restarts itself and the window reconnects"
```

---

### Task 6: The Settings view in the control panel

**Files:**
- Create: `twoface/static/settings.js`, `twoface/static/settings.css`
- Modify: `twoface/static/panel.html`

**Interfaces:**
- Consumes: the `hello.settings`, `settings`, `settings_result` and `restarting` messages, and `settings_save` / `settings_restart` (Tasks 4, 5).
- Produces (in `panel.html`, for `settings.js`): `window.TwoFace = { send(obj), on(type, fn) }`. `panel.html`'s `ws.onmessage` calls the registered handlers for `hello`, `settings`, `settings_result`, `restarting`. `settings.js` loads with `defer` after the inline script.

Behaviour (from the spec, *Where it lives* and *Kinds of field*):
- A **Settings** button at the right of the header (before `#app-hint`). It hides `<main>` and shows `<div id="settings-view">`. **Back to control panel** returns. With unsaved changes, Back asks `confirm("You have unsaved changes. Leave without saving?")`.
- Left: the group list (`streamer` shown as "You & your stream", then Chat, Viewers, Claude, Screen, OBS, Voice, Emotes, Performance, Updates, Advanced), click to scroll. Right: one card per group, built from `schema`; Advanced is collapsed (`<details>`).
- Each field: label, help line, an "applies after restart" tag when `live` is false. Groups/fields in `pending_restart` show "saved, waiting for restart".
- Field per kind as listed in the spec. `secret`: placeholder "•••••• (saved)" when `set`, blank input means unchanged, a **Clear** link sends `null`. `mic`: dropdown of `mics` plus "System default" (`""`) and "Other…" text. `category`: the same list as `#category`. `moods`: chips from `hello.moods`. `regulars`: rows of name / personality / badges (mod, vip, sub checkboxes) with Add / Remove.
- Track touched fields. Only touched keys are sent. An incoming `settings` message updates untouched fields only (Review Focus 3).
- Sticky bottom bar, shown when anything is touched: "You have unsaved changes", **Save**, **Save & restart**. After `settings_result`: success → "Saved. Applied now: N. Waiting for a restart: M." and clear touched; failure → the message, plus each error shown under its field.
- `can_edit` false: all inputs disabled, the bar replaced by "Change settings on the PC running TwoFace."
- `server.host` set to `0.0.0.0` shows: "Other devices on your network can then open TwoFace with the access token."
- On `restarting`: a full-width banner "Restarting TwoFace with your new settings…", and suppress the usual "TwoFace has stopped" text in `ws.onclose`. The next `hello` removes the banner. If `new_port` is set, after 2 s go to `location.protocol//location.hostname:new_port/panel` with the current query string (`app`, `win`, `token` kept). The banner says first: "TwoFace moved to port N. Update the overlay and dock URLs in OBS (Add to OBS shows the new ones)."
- Styling uses the existing CSS variables and the `section`/`h2` card look.

- [ ] **Step 1: Build the view (header button, `window.TwoFace` hooks, `settings.js`, `settings.css`)**

- [ ] **Step 2: Browser check with Playwright**

Start `python -m twoface --demo --no-update --config <tmp>` (the same temp config as Task 5). Script, at deviceScaleFactor 1:
1. Open `/panel`, click Settings: every group card is present and `#settings-view` shows 53 fields (`[data-key]`).
2. Change "How busy" to busy and "Seconds between batches" to 30, click Save: the bar says "Applied now: 2"; the quick speed button shows busy; `config.toml` has both.
3. Type a name in "Your name" (don't save), then click the quick glaze **On** button in a second page: the first page's name field keeps the typed text, and its glaze field shows On (Review Focus 3).
4. Type `4` in "Seconds between batches", Save: an error under that field; the file is unchanged.
5. Change the model, click Save & restart: the banner appears, then disappears after the reconnect; the model field shows the new model with no "waiting for restart" tag.
6. Screenshots of the Settings view (top and Advanced open) to the scratchpad; check them by eye for layout.
Expected: every step passes; no console errors.

- [ ] **Step 3: Commit**

```bash
git add twoface/static/
git commit -m "Settings page in the control panel"
```

---

### Task 7: README

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Update the wording.** Where the README says to edit `config.toml` and restart (setup steps 2–3, the settings sections), say to use **Settings** in the control panel instead, and mention once that `config.toml` can still be edited by hand. Add a short "Settings" paragraph: Save vs Save & restart, the "applies after restart" tag, settings can only be changed on the PC running TwoFace, quick buttons are remembered.

- [ ] **Step 2: Check**

Run: `grep -n "restart" README.md`
Expected: every remaining "edit config.toml … restart" instruction either mentions Settings or is in the hand-editing note.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "README: change settings from the control panel"
```
