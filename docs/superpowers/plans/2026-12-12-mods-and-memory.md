# Mods and the memory box: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A memory box of 10 things chat remembers, and a team of named mods the streamer talks to by voice.
The mods change live settings, run polls, set reminders, save memories and answer questions in character.

**Architecture:** Three new modules hold the pure logic:
- `twoface/memory.py`: the memory list.
- `twoface/mods.py`: mod specs, address detection, fallback phrases, polls and reminders.
- `twoface/moddesk.py`: understands and carries out mod commands, through Claude or the fallback.

The director owns the memory and a `ModDesk`. `on_speech` hands mod lines to the desk. Brains get an `ask()`
for one-off requests. The panel, the Settings page and the overlay get new events and boxes.

**Tech Stack:** Python 3.11, aiohttp, anthropic SDK, Claude Code CLI (subscription), vanilla JS, pytest +
pytest-asyncio.

**Spec:** `docs/superpowers/specs/2026-12-12-mods-and-memory-design.md`

## Global Constraints

- The memory holds at most 10 items, newest first. The auto memory comes every 180 s; when there's no
  `MEMORY:` line, nothing is dropped and the timer restarts.
- At most 5 mods. A mod's name: 2 to 20 of `[A-Za-z0-9_]`, unique among the mods and the regulars, case
  ignored.
- Personality ≤ 200 chars, catchphrase ≤ 60, emote ≤ 30, backstory ≤ 200 chars.
- Jobs: `settings`, `polls`, `questions`, `memory`. Answer: `short`, `detailed`. Chatty: `rarely`,
  `sometimes`, `often`.
- Polls: 2 to 4 options, default 60 s, 10 to 600 s, one at a time.
- Reminders: 1 min to 6 h, at most 10.
- `detailed` mod answers are up to 300 chars. Everything shown passes `brain.allowed()`.
- Voice can change settings that are live, not local_only, not secret, and not `mods.team`. Remote lines
  may change only `chat.speed`, `chat.mood`, `chat.glaze`, `chat.emote_only` and `streamer.category`.
- The Claude mod request times out after 20 s, then the fallback runs.
- Mod commands work while paused, with react_to_voice off, and while not live.

## Review Focus

1. **"Mods are broken in this game" / "mod abuse lol":** no mod reply, no memory. Pinned in Task 3
   (`test_not_addressed_without_comma`) and Task 5 (`test_claude_says_not_for_us`).
2. **Claude replies with junk or an invalid setting value** (e.g. speed "turbo"): nothing changes, and the
   mod says what was wrong. Task 5 (`test_bad_value_not_applied`).
3. **A mod renamed or removed while a poll or reminder they own is running:** the result is still posted,
   by another mod or the first one left. Task 6 (`test_reminder_owner_removed`).
4. **All mods removed:** "mods, …" is normal speech, and nothing crashes. Task 3
   (`test_no_team_no_address`).
5. **A remote device asks to change `chat.ambient_interval`:** refused, with a reply. Task 5
   (`test_remote_cannot_change_other_settings`).

---

### Task 1: Memory box (logic + chat integration)

**Files:**
- Create: `twoface/memory.py`, `tests/test_memory.py`
- Modify: `twoface/brain.py` (Context, Batch, parse_line, system prompt, build_user_text, LineFeed),
  `twoface/director.py`

**Interfaces:**
- Produces: `Memory(limit=10)`, which has:
  - `.items -> list[dict]`, each `{"id": int, "t": float, "text": str, "source": "stream"|"you"|"typed"}`,
    newest first,
  - `.add(text, source, t=None) -> dict | None` (None for empty text; trims to 200 chars),
  - `.edit(id, text) -> bool`,
  - `.delete(id) -> bool`,
  - `.texts() -> list[str]`,
  - `.public(started: float) -> list[dict]` (adds `"clock"` as h:mm:ss stream time).
- Produces: `Batch.memory: str`, `Context.memories: list[str]`, `Context.want_memory: bool`.
- Produces: `Director.memory`, `Director.add_memory(text, source)` (async; pushes
  `{"type":"memory","items":[...]}` to panels), and `Director.memory_event() -> dict`.
- Produces: `Director.show(user, text)`, unchanged.

- [ ] Step 1: Tests in `tests/test_memory.py`:
  - `test_newest_first_and_limit`: add 11, `len == 10`, `items[0].text == "m10"`, "m0" gone.
  - `test_edit_delete`
  - `test_empty_ignored`
  - `test_parse_memory_line`: `parse_reply("a: hi\nMEMORY: beat the boss", {"a"}, 140).memory == "beat the boss"`.
  - `test_user_text_lists_memories`: `build_user_text` with memories contains "Chat remembers".
  - `test_user_text_asks_for_memory`: with `want_memory=True` contains "MEMORY:".
  - `test_auto_memory_timer`: a Director with a FakeBrain returning `Batch(memory="x")`.
    - With `_last_memory_at` 181 s ago: memory gets "x", source "stream".
    - With it 10 s ago: `want_memory` is False.
- [ ] Step 2: Run them and see them fail.
- [ ] Step 3: Implement.
  - `parse_line` returns `("MEMORY", text)`. `parse_reply` and `LineFeed.batch` fill `Batch.memory`.
  - The system prompt's reply-format section adds: "When asked for a memory, add one line `MEMORY: <one
    fact worth remembering from the last few minutes, under 15 words>`, or leave it out if nothing new
    happened."
  - `build_user_text` adds "Chat remembers (newest first):" plus the items, and, when `want_memory`,
    "Add a MEMORY line this time."
  - Director:
    - `_last_memory_at = started`.
    - `want_memory = now - _last_memory_at >= 180`.
    - After the batch, if `want_memory`: reset the timer, and add `batch.memory` when present.
- [ ] Step 4: Run all tests and see them pass. Commit.

### Task 2: Mods in config, settings and the roster (live)

**Files:**
- Create: `tests/test_mods_config.py`
- Modify: `twoface/config.py`, `twoface/settings.py`, `twoface/viewers.py`, `twoface/director.py`,
  `twoface/brain.py`, `twoface/subscription.py`, `twoface/voice.py`, `twoface/__main__.py`,
  `config.example.toml`

**Interfaces:**
- Produces in `twoface/mods.py`:
  - `JOBS`, `ANSWERS`, `CHATTY`, `MAX_MODS = 5`, `DEFAULT_TEAM: list[dict]` (Biscuit, Nova, Rex),
  - `mod_viewer(spec: dict) -> Viewer` (badge `["mod"]`, personality text built from the fields, starting
    `"moderator:"`).
- `config.DEFAULTS["mods"] = {"team": DEFAULT_TEAM}`. `load` keeps `cfg.mods.team` as a list of dicts.
  `_toml_value` writes `mods.team` like the regulars.
- `settings`:
  - group `("mods", "Mods")` after viewers,
  - `Setting("mods.team", kind "mods", live True)`,
  - `_check` for `"mods"` returns clean dicts with all fields (defaults filled),
  - `values()` returns copies,
  - `apply` calls `director.set_mods(value)` for `mods.team`.
- `build_roster(count, seed, regulars, mods=())`: no random mods. Mods are appended as `mod_viewer(spec)`.
  A generated viewer's name never equals a mod's name.
- `TALKATIVE` weight for mods comes from chatty: rarely 0.3, sometimes 0.7, often 1.5 (`Crowd.weight`
  looks it up via `Viewer.chatty: str = ""`).
- `Director.set_mods(team)` updates:
  - the roster dict and list, `crowd.roster` and `here`,
  - each brain's `names` and `roster` (also `_filler`),
  - then `refresh_prompt()`.
- `voice.hint_words` appends the mod names.

- [ ] Step 1: Tests:
  - `test_defaults_have_three_mods`
  - `test_check_mods_rejects`: two words in a name, a duplicate name, 6 mods, a bad job, 201-char
    personality. Each raises `Invalid` with a message.
  - `test_empty_team_saved_stays_empty`: `config.save(path, {"mods.team": []})`, then load: `team == []`.
  - `test_roster_has_mods_not_random`: `build_roster(30, 7, [], DEFAULT_TEAM)` has exactly 3 `mod` badges,
    with the default names.
  - `test_apply_mods_live`: a real Director with DemoBrain. After `settings.apply(cfg, d, {"mods.team":
    [one mod "Zed"]})`, "Zed" is in `d.roster` and "Biscuit" is not.
  - `test_hint_words_has_mod_names`
- [ ] Step 2: Run and see them fail. Step 3: implement. Step 4: pass. Commit.

### Task 3: Address detection, fallback phrases, polls and reminders (pure logic)

**Files:**
- Modify: `twoface/mods.py`
- Create: `tests/test_mods_logic.py`

**Interfaces:**
- `addressed(text, team: list[dict]) -> Address | None`:
  - `Address(mod: str | None, rest: str, strict: bool)`.
  - `mod` is None for the whole team.
  - `strict` is True when the word was followed by `,`/`:`/`!`, preceded by hey/yo/ok/okay, or followed by
    can/could/please/would.
  - Words matched: mods, mod, moderators, moderator, or a mod's name, at the start, case-insensitive.
  - Returns None when the team is empty.
- `fallback(rest: str) -> list[dict] | None`: the actions it recognises, or None (not recognised). Actions:
  - `{"do":"set","key":k,"value":v}`
  - `{"do":"pause"|"resume"|"clear"|"chat_now"}`
  - `{"do":"poll","options":[...],"seconds":n,"question":""}`
  - `{"do":"end_poll"}`
  - `{"do":"remind","seconds":n,"text":t}`
  - `{"do":"cancel_reminder","text":t}`
- `Poll(options, seconds, question, by, now)` has:
  - `.vote(viewer, option_index)`, one vote per viewer,
  - `.hear(viewer, text)` (counts a typed vote by number or option text; returns bool),
  - `.tally() -> list[int]`, `.winner() -> str | None` (None on a tie),
  - `.public(now) -> dict`,
  - `.plan_silent(viewers, rng)`: schedules silent votes at random times in the poll window,
  - `.due_votes(now) -> list[(viewer, idx)]`: silent votes lean to the typed tally (weights = 1 +
    typed votes for each option).
- `Reminders` has `.add(seconds, text, by, now) -> dict | str` (str = error), `.cancel(text) -> bool`,
  `.cancel_id(id)`, `.due(now) -> list[dict]` and `.public(now)`.

- [ ] Step 1: Tests:
  - `test_address_team_and_name`: "Mods, emote only on" → team, rest "emote only on", strict.
    "biscuit: poll left or right" → "Biscuit".
  - `test_not_addressed_without_comma`: "mods are broken in this game" → strict False.
    "I installed mods" → None.
  - `test_no_team_no_address`
  - `test_fallback_phrases`, which covers:
    - "emote only on",
    - "turn off glazing",
    - "make chat busy",
    - "calm",
    - "troll mood",
    - "pause chat",
    - "poll: left or right for 2 minutes" → seconds 120,
    - "remind me in 20 minutes to drink water" → 1200,
    - "the boss is called Gorlak" → None.
  - `test_poll_typed_and_silent_votes`
  - `test_poll_tie`
  - `test_reminder_limits`: 0 min and 7 h are rejected; the 11th is rejected.
  - `test_reminders_due`
- [ ] Steps 2 to 4 and commit.

### Task 4: `ask()` on the brains

**Files:**
- Modify: `twoface/brain.py` (ClaudeBrain, DemoBrain), `twoface/subscription.py`
- Create: `tests/test_ask.py`

**Interfaces:**
- `async ask(system: str, content: list[dict], timeout: float = 20) -> str | None`.
  - It counts usage. It returns None on any failure, timeout, `cooling_down`, `auth_failed`, or
    DemoBrain.
- ClaudeBrain: `client.messages.create(model=self.model, max_tokens=800, system=system, messages=[...],
  output_config={"effort": "low"})` inside `asyncio.wait_for`.
- SubscriptionBrain:
  - a separate spare, `self._ask_spare`, started with `--system-prompt-file <workdir>/mods-prompt.txt
    --max-turns 1 --effort low`,
  - the prompt file is rewritten when `system` changes (the spare is discarded then),
  - after each ask, prepare the next ask spare.
- [ ] Step 1: Tests:
  - `test_demo_ask_none`
  - `test_claude_ask_timeout`: a fake client sleeps past the timeout → None.
  - `test_claude_ask_text`: a fake client returns text.
  - `test_subscription_ask_stopped`: `stop_reason` set → None without spawning.
- [ ] Steps 2 to 4 and commit.

### Task 5: ModDesk (understand and carry out)

**Files:**
- Create: `twoface/moddesk.py`, `tests/test_moddesk.py`
- Modify: `twoface/director.py` (`on_speech(text, local=True)`), `twoface/server.py` (passes `local`, and
  gives the desk an `apply_settings(clean)` callback that does `quick()` + `settings_changed()`)

**Interfaces:**
- `ModDesk(director, apply_settings: Callable[[dict], Awaitable[None]])` has:
  - `async handle(addr: Address, text: str, local: bool) -> bool`: True if it was for the mods, else the
    director treats the line as normal speech,
  - `async tick(now)`: polls and reminders,
  - `public(now) -> dict`: `{"type":"mods","team":[{name,color,job}],"poll":...,"reminders":[...]}`.
- Claude path:
  - `build_system()` covers the mods, the actions JSON schema and the rules: in character, truthful, say
    when unsure, "not_for_us".
  - `build_content(addr, text)` includes the screenshot (`director.last_shot` shrunk to
    `ambient_max_size`), the memory, the recent chat and speech, stream info, the voice-changeable
    settings with their current values, the poll and the reminders.
  - The reply is JSON: `{"for_us": bool, "mod": name, "actions": [...], "reply": str}`.
    `parse_answer(text) -> dict | None` takes the first `{...}` block.
- Execution:
  - `set` actions go through `settings.validate({key: value}, local)`, plus the voice-allowed checks.
  - Errors → the reply is replaced by `f"can't do that: {error}"`, in a short form, and nothing is
    applied.
  - Valid values go to `apply_settings`.
  - Actions with `"do":"answer"` / `"remember"` add a memory (source "you") for remember.
- Fallback:
  - `addr.strict` is required, unless `fallback()` recognised the line.
  - Canned replies per action. A non-strict, unrecognised line → `handle` returns False.
  - A question (ends with "?" or starts with what/who/how/why/when/where/is/are/can/does) gets the reply
    "can't check that right now".
- Who replies:
  - the named mod,
  - else the mod named in Claude's reply,
  - else the first mod with the matching job (set → settings, poll/remind → polls, answer → questions,
    remember → memory),
  - else the first mod.
- The reply is shown via `director.show(mod, text[:limit])`, where limit = 300 for `detailed` answers,
  else `max_message_chars`. It is passed through `allowed()`, even while paused.
- [ ] Step 1: Tests, with a FakeBrain whose `ask` returns set JSON:
  - `test_claude_set_applies`
  - `test_bad_value_not_applied`
  - `test_claude_says_not_for_us`
  - `test_remote_cannot_change_other_settings`
  - `test_fallback_when_ask_none`
  - `test_question_fallback_reply`
  - `test_remember_adds_memory`
  - `test_named_mod_replies`
  - `test_works_while_paused`
- [ ] Steps 2 to 4 and commit.

### Task 6: Polls and reminders at runtime

**Files:**
- Modify: `twoface/moddesk.py`, `twoface/director.py` (a tick loop every 1 s calls `desk.tick`; `show()`
  feeds `poll.hear`; batches add "A poll is running: …" to the context), `twoface/brain.py`
  (`Context.poll: str`)
- Test: `tests/test_moddesk.py`

**Interfaces:**
- Broadcast `{"type":"poll", ...poll.public(now)}` to overlays and panels on start, each second while it
  runs, and at the end (with `"ended": true, "winner"`), then `{"type":"poll","hidden":true}` after 8 s.
- When a reminder is due → the owner (or the first mod if the owner is gone) shows
  `f"@{streamer or 'streamer'} {text} ⏰"`, and it's logged with `log.info`.
- [ ] Step 1: Tests:
  - `test_poll_runs_and_posts_winner` (fake time),
  - `test_reminder_fires`,
  - `test_reminder_owner_removed`.
- [ ] Steps 2 to 4 and commit.

### Task 7: Panel, Settings editor, overlay poll card, README

**Files:**
- Modify: `twoface/static/panel.html`, `twoface/static/settings.js`, `twoface/static/settings.css`,
  `twoface/static/overlay.html`, `twoface/server.py` (commands `memory_add`, `memory_edit`,
  `memory_delete`, `reminder_cancel`; the hello includes the `memory` and `mods` events), `README.md`
- Test: `tests/test_server_mods.py` (WebSocket commands), `tests/js/settings_page.cjs` scenario `mods`
  (if Playwright is available)

- The panel's right column: the "Chat's memory" box replaces "What chat thinks is happening":
  - an input (Enter adds),
  - a list with the clock, a source tag and the text (click → contenteditable, Enter saves, Esc cancels),
  - ✕ to delete,
  - a count of n/10.
- The panel's "Mods" box shows team chips in their colours, the reminders with a countdown and ✕, and the
  running poll with bars.
- Settings `mods` editor: a collapsible `<details>` per mod with every field. "Add mod" is disabled at 5.
  "Remove".
- Overlay: a poll card at the top (question, options, bars, countdown, then the winner), styled like the
  glass theme.
- [ ] Step 1: Server test `test_memory_commands_roundtrip` (add → a memory event with the item, edit,
  delete).
- [ ] Step 2: Implement the UI.
- [ ] Step 3: Load the panel and the overlay in Playwright with demo mode, add a memory, type "mods, poll:
  left or right", and screenshot both.
- [ ] Step 4: README section "Mods and the memory box". Commit.
