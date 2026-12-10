# Settings page in the control panel

## Why

Changing anything in TwoFace today means: close it, find `config.toml`, edit it by hand, start it again.
The streamer wants a Settings page in the control panel where every setting in `config.toml` can be
changed while TwoFace runs.

## Goals

- Every setting in `config.toml` (54, in 11 tables) can be seen and changed from the control panel.
- Two buttons: **Save** and **Save & restart** (the streamer's choice).
  - **Save** writes `config.toml`. Settings that can take effect right away do; the rest wait for the
    next start and are marked "applies after restart".
  - **Save & restart** saves, then TwoFace restarts itself. The control panel window stays open and
    reconnects; chat is gone for about 5–10 seconds.
- `config.toml` stays the one place settings live, so hand-editing still works and its comments survive.
- The quick buttons already in the panel (speed, mood, glaze, emote-only) become saved settings too
  (the streamer's choice: "one source of truth"). Clicking "roast" means TwoFace opens in "roast" next
  time, and the Settings page always shows the same value as the quick buttons.

## Non-goals

- No live swapping of components that are built once at startup (Claude connection/model, OBS
  connection, screen mode, voice engine/mic/model, viewer roster, server). Those use Save & restart.
  (Option "swap just that piece while running" was offered and not chosen.)
- No change to how `config.toml` is read at startup, beyond the panel being able to write it.
- No profiles/presets, import/export, or undo history.

## Anti-goals (would be a failure even if it works)

- Saving from the panel strips the comments out of `config.toml` or reorders it into something the
  streamer no longer recognises.
- The panel shows the API key or OBS password, or sends them to the browser at all.
- A bad value saved from the panel stops TwoFace from starting.
- Save & restart leaves the streamer with no TwoFace running and no window to tell them why.
- Someone who only has the OBS overlay/dock link, or another device on the network, can make TwoFace
  run a different program or expose itself more widely.

## Constraints (from the code as it is)

- `twoface/config.py` loads `config.toml` with `tomllib` (read-only) merged over `DEFAULTS` into a
  `SimpleNamespace` tree. Every component keeps a reference to that same `cfg` object.
- Many values are read fresh from `cfg` every time they're used (most of `chat.*`, `screen.max_size`,
  `screen.ambient_max_size`, `screen.resend_after`, `screen.skip_unchanged`, `chat.only_when_live`,
  `claude.effort`, `chat.max_message_chars`, `chat.when_stopped`). Changing the value in the shared
  `cfg` object applies them on the next batch.
- The system prompt (`brain.build_system_prompt`) is built once when the brain starts. It uses
  `streamer.name`, `description`, `language`, `camera`. `ClaudeBrain` keeps it in `self.system`;
  `SubscriptionBrain` writes it to `self.prompt_file`.
- Built once at startup: brain (`claude.connection`, `model`, `api_key`, `cli_path`, `stop_at_percent`,
  `ambient_model`), roster (`viewers.*`), grabber (`screen.mode`, `source`, `monitor`, `obs.*`), voice
  listener (`voice.*`), web server (`server.*`), priority (`performance.game_first`), update check
  (`updates.*`), first emote download (`emotes.auto_download`).
- The control panel (`twoface/static/panel.html`) talks to the server over one WebSocket (`/ws?role=panel`)
  and reconnects by itself every 1.5 s when it drops. In TwoFace's own window (`--app`), TwoFace stops
  4 s after the window closes; a reload or reconnect keeps it alive.
- Navigating the app window to another page fires `pagehide`, which tells TwoFace the window is closing.
  So Settings must live inside `panel.html`, not on a separate page.
- `updater.restart()` already restarts TwoFace in place (`os.execve` on Mac/Linux; on Windows, starts the
  new process and waits for it). It's called before the server starts; restarting from a running
  TwoFace must stop the server first so the port is free.
- Speed, mood, glaze and emote-only are set from `config.toml` at launch and changed live by panel
  commands (`Director.speed`, `set_moods`, `set_glaze`, `set_emote_only`) but never saved. The
  "What you're streaming" category is already saved, in `twoface_state.json`.
- The server guard already checks Host, Origin and (when reachable from the network) the access token
  for every WebSocket and POST.

## Approaches considered

1. **Swap just the changed piece while running.** Smoothest, most work. Not chosen.
2. **Save & restart.** Save, TwoFace restarts itself, the window reconnects. **Chosen.**
3. **Save, applies next time.** Least work, but it keeps the old close-and-reopen routine for anything
   not live. **Chosen alongside 2**, as the plain **Save** button.

How the page is built (my call, the streamer left it to me):

- **Chosen: settings are described once on the server** (a list of every setting with its label, help text,
  type, allowed values, limits, whether it applies live, whether it's secret or advanced). The server
  sends that list to the panel; the panel draws the form from it; the server checks every value against
  it before saving. One list drives the form, validation and the live/restart tags, so adding a setting
  later is one entry.
- Not chosen: writing ~55 fields by hand in `panel.html` with validation repeated in Python. It's more
  code, and the two copies drift apart.
- Not chosen: a separate `/settings` page. Moving the app window to another page triggers TwoFace's
  "window closed" shutdown, and the page would need its own connection.

## Design

### Where it lives and what it looks like (my call)

- A **Settings** button in the panel header. It swaps the panel's three columns for the Settings view;
  **Back to control panel** returns. The WebSocket stays connected the whole time, and chat keeps running.
- Same look as the rest of the panel (dark cards, existing CSS variables).
- Left: a list of groups to jump to. Right: one card per group, top to bottom:
  **You & your stream** (streamer), **Chat**, **Viewers**, **Claude**, **Screen**, **OBS**, **Voice**,
  **Emotes**, **Performance**, **Updates**, and a collapsed **Advanced** card (all of `[server]`,
  `claude.cli_path`, `updates.repo`, `updates.branch`).
- Each field has a label, a one-line explanation (shortened from the comments in
  `config.example.toml`), and a small "applies after restart" tag when it isn't live.
- A sticky bar at the bottom: "You have unsaved changes", plus **Save** and **Save & restart**. The bar
  says after saving what applied now and what waits for a restart. Leaving Settings with unsaved
  changes asks first.

```
┌ TwoFace  connected  v1.x                                   [Settings] ┐
│ You & your stream │  YOU & YOUR STREAM                                  │
│ Chat              │  Your name        [ Jack            ]               │
│ Viewers           │  About the stream [ A small, chill ... ]            │
│ Claude            │  Chat's language  [ auto        ▾]                  │
│ Screen            │  Webcam corner    [ top-left    ▾]                  │
│ OBS               │  CHAT                                               │
│ Voice             │  How busy         [quiet|normal|busy]               │
│ ...               │  Seconds between batches [ 45 ]                     │
│ Advanced ▸        │  ...                                                │
│                   │  CLAUDE                              applies after restart
│                   │  Model            [ claude-opus-5-5 ▾]              │
├───────────────────┴─────────────────────────────────────────────────────┤
│ You have unsaved changes          [Save]  [Save & restart]              │
└─────────────────────────────────────────────────────────────────────────┘
```

### Kinds of field (my call)

- On/off → toggle. Fixed choices (speed, connection, screen mode, voice engine, camera corner,
  when_stopped, effort, model, whisper_model, device) → dropdown or segmented buttons, with "Other…"
  free text where the config accepts free values (model, language).
- Numbers → number input with the min/max the code already clamps to (e.g. `ambient_interval` ≥ 5,
  `stop_at_percent` 10–100, `port` 1–65535).
- Text → text input; long text (`streamer.description`) → textarea.
- Lists of words (`voice.words`) → chips with "add".
- Moods → the same chips the panel already uses (multi-select).
- `viewers.regulars` → a small table: name, personality, badges; add/remove rows.
- `streamer.category` → the same list as the panel's "What you're streaming" dropdown; changing it in
  either place does the same thing (`Director.set_category`, saved in `twoface_state.json` only, as
  today; `config.toml`'s `streamer.category` is just the first-launch default and isn't rewritten).
- `chat.tone` (the old setting from before moods) isn't shown.
- Microphone (`voice.mic`) → a dropdown of the mics TwoFace can see (the same list as `--list-mics`),
  plus "System default" and free text.
- Screen source (`screen.source`) → text input. A dropdown of OBS scenes/sources is left out (it needs
  OBS connected); the builder may add it if it's cheap.

### Secrets (my call)

- `claude.api_key` and `obs.password` are never sent to the panel. The panel gets only "set / not set".
- `server.token` is the exception: the panel already receives the access token in its `hello` message
  so it can show the OBS URLs, and that stays as it is. The Settings field still shows it masked.
- The field shows "•••••• (saved)" when set. Typing replaces the value; leaving it blank keeps it;
  a **Clear** link empties it.

### Settings can only be changed from this PC (my call)

With `server.host = "0.0.0.0"` (OBS on another PC), the one access token opens the overlay, the dock
*and* the panel, so whoever has the OBS link could reach Settings. Many settings are dangerous in those
hands, not only the obvious ones: `claude.cli_path` and `updates.repo/branch` run other code,
`screen.mode = "monitor"` would put the whole desktop on `/api/last-shot.jpg`, `obs.host` could point
TwoFace's OBS login at someone else's machine, `claude.connection/api_key` change where screenshots go
and who pays. So, rather than a list of risky settings:

- **Settings saves and Save & restart are accepted only from this PC** (the WebSocket's remote address is
  a loopback address *and* the request's Host is a local name). From another device the Settings view
  is read-only, with "Change settings on the PC running TwoFace" and no Save buttons.
- The quick buttons (speed, mood, glaze, emote-only, category) keep working from any device that has
  the panel, as today, and they also save (they only affect chat's style).
- Changing `server.host` to `0.0.0.0` shows a warning that other devices on the network can then reach
  TwoFace with the access token.

### Saving

- New dependency: **tomlkit** (keeps comments and layout when writing TOML). Add it to
  `requirements.txt`; the start scripts already reinstall when that file changes.
- Save sends `{type: "settings_save", values: {...only changed keys...}}` over the panel WebSocket.
- The server checks each value against the settings list (type, allowed values, range, length).
  If anything is wrong, nothing is saved, and the panel shows the message next to the field.
- Writing: open `config.toml` with tomlkit, set each changed key in its table (add the table or key at
  the end of its table if the streamer's older file lacks it), write to a temp file next to it, then
  replace `config.toml` atomically. Keep the file readable by the owner only (as `config.load` does today).
- If `config.toml` has changed on disk since TwoFace loaded it (hand-edited while running), the
  changed keys are still written over the current file contents. Keys the panel didn't touch keep
  whatever is in the file.
- Live settings are then copied into the shared `cfg` object, so they apply on the next batch.
- If `streamer.name`, `description`, `language` or `camera` changed, the brain rebuilds its system
  prompt (`ClaudeBrain.system`, `SubscriptionBrain.prompt_file`; for a prewarmed Claude Code, the change
  may apply one batch later). That makes these four live, not restart.
- The server replies with what applied now and what waits for a restart. Every open panel gets the
  new values, so two windows never disagree.
- A settings group that waits for a restart stays marked "saved, waiting for restart" in the panel until
  TwoFace restarts.

### Quick buttons save too

- Speed, mood, glaze and emote-only buttons also write `chat.speed`, `chat.mood`, `chat.glaze`,
  `chat.emote_only` to `config.toml` (the same writer). Mood clicks come in bursts, so the write waits
  until ~1 s after the last click.
- Saving `chat.mood` clears the old `chat.tone` key (from before moods existed) so it can't come back.

### Save & restart

- Saves first (as above). If saving fails, no restart.
- Before restarting, checks what it can: the new port is free (when it changed). If not, it says so and
  doesn't restart.
- Restarts with the same command-line options, except: if the port was changed in Settings, `--port`
  is dropped (otherwise it would override the new port). `--config` is kept, and the writer always
  writes the file that was actually loaded (`cfg_path`).
- Tells every panel "Restarting…" (the panel shows a banner with a spinner instead of the usual
  "TwoFace has stopped" message), stops the director, voice listener, brain and web server cleanly,
  then restarts the same way `updater.restart()` does, with the same command-line options.
- The restarted TwoFace knows it was a settings restart (an environment variable, like the update
  restart uses) so it:
  - doesn't open a second window: the existing window reconnects by itself;
  - skips the update check, so the restart is quick;
  - logs "Restarted with your new settings." to the panel.
- If the port changed, the open window can't reconnect to the old address. In that case the restarted
  TwoFace opens a new window at the new address (when running with `--app`), and the panel tells the
  streamer the OBS overlay/dock URLs changed.
- If the restarted TwoFace can't start (e.g. a setting stops OBS or Claude from working), it behaves
  as at any start: it still serves the panel and reports the problem there, where it can be fixed in
  Settings again. If the server itself can't start, the existing pop-up (`desktop.tell`) explains why.

## Which settings are live and which need a restart

Starting point for the builder (confirm against the code; if a value is read fresh from `cfg` it's live):

- **Live:** all of `streamer.*`, all of `chat.*`, `claude.effort`, `screen.max_size`,
  `screen.ambient_max_size`, `screen.skip_unchanged`, `screen.resend_after`.
- **Restart:** the rest of `claude.*`, all of `viewers.*`, `screen.mode`, `screen.source`,
  `screen.monitor`, all of `obs.*`, all of `voice.*`, all of `server.*`, `performance.game_first`,
  `emotes.auto_download`, `updates.*`.

## Left to the builder

- Exact help-text wording (short, plain, in the README's voice), field order inside each card, CSS.
- Whether the settings list lives in `config.py` or a new `twoface/settings.py`.
- Which existing values each field checks against (moods from `moods.MOODS`, categories from
  `categories.public()`, mic list from `voice.list_mics`).
- How `cfg` is updated in place (walk the `SimpleNamespace` tree) and how the restart is wired into
  `__main__` (e.g. a "restart requested" flag that ends `amain` and then calls the restart helper).
- Tests: the TOML writer (comments kept, missing keys/tables added, secrets kept when blank, bad values
  rejected), live apply, and a browser check of the Settings view.
- README: replace "edit config.toml, then restart" wording with the Settings page; keep a line saying
  `config.toml` still works by hand.
