# Mods and the memory box

## Why

The streamer wants chat to feel like a real community with a real mod team, and wants to run TwoFace
hands-free while streaming. Two parts:

- **A memory box**: up to 10 things chat remembers, which the streamer can see and change, so chat keeps
  track of the stream and of facts the streamer tells it.
- **Mods**: a small team of named moderators the streamer creates. The streamer talks to them out loud
  ("mods, emote only on", "Biscuit, remind me in 20 minutes to drink water", "Nova, what's this boss weak
  to?"), and they act on it and answer in chat, in character.

## Goals

### Memory box

- At most 10 memories, listed newest first in a new control-panel box. It replaces the "What chat thinks
  is happening" box.
- **Every 3 minutes, a new memory from the stream.** The next chat batch after 3 minutes have passed also
  asks Claude for one memory about what it saw and heard since the last one (a `MEMORY:` line next to the
  existing `NOTE:` line, so no extra Claude call). It goes on top, and the oldest drops off when there are
  already 10. If Claude says nothing new happened (no `MEMORY:` line), nothing is dropped and the
  3-minute timer starts again. *(Builder's call, agreed with the streamer.)*
- **Typed memories.** A text box at the top: type and press Enter. The memory goes on top, and the oldest
  drops off when there are already 10.
- **Spoken memories.** Anything said to the mods that isn't a command or a question (for example "mods,
  remember my cat is called Biscuit", "mods, the boss's name is Gorlak") is saved the same way.
- Each memory shows its time (stream clock), where it came from (`stream`, `you`, `typed`) and its text.
  Clicking the text edits it in place (Enter saves, Esc cancels). ✕ deletes it.
- The streamer's own memories rotate out like any other, as the streamer described. There's no pinning.
- Chat (Claude) sees all memories with every batch, as things it knows and can bring up. The mods use
  them to answer questions.
- The memory box starts empty every launch (each stream is new). It isn't saved to disk.
- The existing `NOTE:` mechanism stays as it is internally: it's chat's short-term "what's happening
  now". It's just no longer shown in the panel; the memory box takes its place.

### Mods: the team

- The streamer creates their own mods in Settings, in a new **Mods** card. Each mod has its own panel
  (collapsible), with **Add mod** and **Remove** buttons. There are at most 5 mods *(builder's call: a
  small team)*. TwoFace ships 3 default mods that the streamer can edit or remove.
- Fields for each mod:
  | Field | What it is | Limits |
  |---|---|---|
  | Name | One word, used in chat and to address them by voice | 2 to 20 letters, digits or `_`; unique among the mods and the regulars, case ignored |
  | Colour | Their name colour in chat | hex colour |
  | Personality | Free text: traits, how they talk | ≤ 200 chars |
  | Job | Which "mods, …" requests they pick up: `settings`, `polls & reminders`, `questions`, `memory` | one of these |
  | How they answer | `short` (one line) or `detailed` (up to ~300 chars, for questions) | choice |
  | How chatty | How often they chat in normal batches: `rarely`, `sometimes`, `often` | choice |
  | Catchphrase | Comes up in their messages now and then | ≤ 60 chars, may be empty |
  | Favourite emote | Their go-to emote | ≤ 30 chars, may be empty |
  | Backstory | Flavour that chat and the mod can refer to | ≤ 200 chars, may be empty |
- Mods are viewers in chat with the `mod` badge. In normal batches they chat like viewers, in their own
  personality, as often as "How chatty" says.
- **Mods apply live.** Adding, removing or editing a mod takes effect on Save, with no restart: the roster,
  the crowd, the brains' viewer names and chat's instructions are updated (the same way `refresh_prompt`
  works today).
- Mod names are added to the speech-to-text hint words (`voice.hint_words`, which is read for every
  transcription, so this is live too).
- The old random mods are gone: `build_roster` no longer turns generated viewers into mods. Regulars keep
  their badges exactly as they are today. A regular with the `mod` badge just looks like a mod in chat; it
  doesn't take commands. Only mods from the Mods card take commands.

### Mods: talking to them

- **When speech counts as a mod command.** The streamer must be talking *to* the mods, because "mods" is
  an everyday gaming word ("I installed mods for this"). A line counts when it **starts** with (case and
  punctuation ignored, an optional leading "hey", "yo", "ok" or "okay"):
  - `mods`, `mod`, `moderators`, `moderator`: for the whole team, or
  - a mod's name: for that mod only.

  Anything else is normal speech, as today. The same applies to lines typed in the panel's "say" box
  (it goes through `on_speech`).
- A mod command still shows in "What chat heard". Chat treats it like the streamer talking, but not to
  chat (trigger `talk`), so viewers may react to it ("mod abuse KEKW") but don't answer it.
- **Who answers:** the named mod, or, for "mods, …", the mod whose Job fits the request (picked from
  Claude's reading of the request). If no mod has that job, any mod answers. If there are no mods, the
  detection is off.
- **One mod always replies in chat** within a few seconds, in character, saying what they did ("emote
  only is on ✅", "poll's up", "noted", or the answer to a question).
- **What a mod command can do:**
  1. **Change a setting**: any setting that is `live`, not `local_only`, not a `secret`, and not
     `mods.team` itself. Values go through the same checks as the Settings page (`settings.py`), are
     applied (`settings.apply`) and saved (the same saver the quick buttons use), and the open Settings
     page and quick buttons update. A request for a restart-only setting gets a reply in character saying
     it needs Settings and a restart. A value that fails the checks gets a reply saying what was wrong,
     and nothing changes. One command may change several settings ("busy and hype").
  2. **Panel actions**: pause chat, resume chat, clear chat, "chat now".
  3. **Start a poll**: 2 to 4 options. It lasts 60 seconds unless a length is said (10 seconds to
     10 minutes). There's one poll at a time: a new poll replaces a running one.
  4. **End the poll** early.
  5. **Set a reminder**: "in N minutes/hours" (1 minute to 6 hours) plus what to remind about. At most
     10 at once.
  6. **Cancel a reminder** (by what it's about).
  7. **Answer a question** (see below).
  8. **Remember**: everything else said to the mods becomes a memory.
- **Answering questions truthfully, in character.** The mod keeps their personality (dry, chaotic,
  wholesome…), but the content must be true. Sources:
  - the latest screenshot (sent with every mod request, at the "just watching" size),
  - the memory box,
  - recent chat and what the streamer said,
  - stream info: uptime, category, current settings,
  - Claude's general knowledge (for example a game's lore or a boss's weakness).

  When the mod doesn't know, or can't see it, they say so in their own way rather than guessing.
  `short` mods answer in one chat-length line. `detailed` mods may use up to ~300 characters, longer than
  `chat.max_message_chars`.

### Polls

- When a poll starts, a poll card appears at the top of the overlay with the question (when one was
  said), the options, live bars and a countdown. The panel's Mods box shows the same.
- Viewers vote like on Twitch, where polls are buttons, not chat messages:
  - Each viewer who's "here" votes at most once, at a random time during the poll.
  - Their pick leans towards what chat is saying: a chat message during the poll that names an option or
    its number counts as that viewer's vote, and also nudges the odds for silent voters.
  - While a poll runs, each batch tells Claude about it, so viewers may talk about it.
  *(Builder's call; the streamer agreed to "viewers vote, bars fill up live".)*
- When it ends, the card shows the winner for a few seconds, then hides. A mod posts the result in chat
  ("left wins 7–4", or "it's a tie").

### Reminders

- They're listed in the panel's Mods box with a live countdown and ✕ to cancel.
- When one is due, the mod who set it posts it in chat, addressed to the streamer ("@name drink water ⏰",
  in the mod's style). The panel also shows it as a TwoFace message.
- They're kept in memory only: a restart forgets them.

### How a mod command is understood

- **Claude reads it (main path).** A separate one-off Claude request (not the chat batch, so chat keeps
  flowing) gets:
  - the line,
  - which mod was addressed,
  - the mods (name, job, personality, answer style, catchphrase, favourite emote, backstory),
  - the voice-changeable settings: key, label, kind, choices or range, current value,
  - the memory box, recent chat and speech, stream info,
  - the running poll and reminders,
  - the latest screenshot.

  It replies with one JSON object: the action or actions, their values, which mod replies, and the
  reply text. Speech inside it is fenced and treated as data, as the chat prompt already does.
- The request goes through whichever brain is active:
  - `ClaudeBrain` (API): a plain `messages.create`.
  - `SubscriptionBrain`: a fresh Claude Code process with its own system prompt file. It doesn't take
    the chat's spare process.

  Usage is counted in the session's usage the same way as chat batches. *(The builder adds an `ask`
  method to each brain for this.)*
- **Fixed phrases (fallback).** They're used when the brain is `DemoBrain`, when Claude is stopped
  (`cooling_down`) or `auth_failed`, or when the Claude request fails, times out or returns something
  unreadable. They cover:
  - on/off switches: emote only, glazing, react to voice, only when live, skip unchanged; "on/off",
    "enable/disable", "turn on/off",
  - speed: quiet, normal, busy, "calm"/"slow" → quiet, "faster"/"busier" → busy,
  - moods, by name,
  - pause, resume, clear chat, chat now,
  - `poll[:] A or B [or C [or D]]` with an optional "for N seconds/minutes",
  - end the poll,
  - `remind me in N (minute|minutes|hour|hours) to X`,
  - cancel reminders.

  Anything else is a memory. Questions can't be answered here: the mod replies, in style, that they can't
  check right now. Fallback replies are canned templates per action, with the mod's catchphrase or
  favourite emote now and then.

### Calls settled after the builder check *(builder's calls, for the streamer to check)*

- **"Not for the mods."** A line that starts with "mods" or a mod's name can still be ordinary talk
  ("mods are broken in this game", "Nova is so OP"). Claude's reply may say the line isn't addressed to
  the mods: then it goes on as normal speech, with no mod reply and no memory. The fallback is stricter:
  it only treats a line as a mod command when the word is followed by a comma, colon or "can/could/
  please", has a leading "hey/yo/ok", or the rest matches one of its fixed phrases. Otherwise it's
  normal speech.
- **Paused, react-to-voice off, not live.** Mod commands always work: while chat is paused (so "mods,
  resume chat" works), with "react to voice" off, and with "only when live" on while OBS isn't live.
  The streamer is asking on purpose, so one small request is fine. A mod's reply is shown even while
  chat is paused, like a real mod typing in a quiet chat.
- **Speed on the subscription.** The mod request keeps its own Claude Code process started ahead of
  time (the same `_spare` pattern as chat, separate from chat's). If Claude hasn't answered within
  20 seconds, the fixed phrases take over for that line.
- **Other devices.** A "say" line or the browser mic from a device that isn't the TwoFace PC may do what
  the panel's quick buttons already allow remotely (speed, mood, glazing, emote only, category, pause,
  resume, clear, chat now), plus polls, reminders, memories and questions. Any other setting change by
  voice only works from the TwoFace PC, the same rule as the Settings page. Otherwise the mod replies
  that it has to be done from the streaming PC. A "local" flag is carried from the server into
  `on_speech`. TwoFace's own mic (whisper/qwen3) counts as local.
- **Default mods for existing installs.** The 3 default mods go in `config.py` `DEFAULTS`, so the
  streamer gets them after updating. Removing every mod saves `team = []`, which stays empty.

## Non-goals

- Mod timeouts or deleting viewers' messages, and clipping (offered, not picked).
- Mods moderating the fake chat on their own.
- Changing restart-only settings, secrets, or the mods themselves by voice.
- Saving memories, polls or reminders across restarts.
- Pinning memories.
- Any real Twitch integration.

## Anti-goals (would be a failure even if it works)

- The streamer saying "I downloaded some mods" or "this mod is broken" triggers a mod command.
- A misheard command changes something it shouldn't, or saves a value the Settings page would reject.
- A mod states made-up facts confidently when asked something.
- Mod commands make chat stall: normal batches keep their timing while a mod request runs.
- Mods sound like support bots instead of their personalities.
- A mod change in Settings needs a restart.

## Constraints (from the code as it is)

- Settings are described once in `settings.py` (`Setting`, `live`, kinds). The Settings page
  (`settings.js`) draws from it. A new kind `mods` is needed, like the existing `regulars` editor. The
  key is `mods.team`, in a new `[mods]` table in `config.toml` / `config.example.toml`, with group
  `mods` and `live=True`.
- `settings.apply(cfg, director, clean)` applies live settings. `server.quick()` plus `saver.queue()` is
  the path for "apply and remember", and `settings_changed()` tells open pages.
- The roster is built once in `__main__.py` (`build_roster`) and shared by the director, the `Crowd` and
  the brains (`names`, `roster`, system prompt). Live mod changes must update all of them.
- Chat messages are capped by `chat.max_message_chars` in `parse_line` and `LineFeed`. Mod answers are
  shown through the director's `show()` directly, so the longer limit for `detailed` mods doesn't touch
  the chat parser.
- Everything shown on stream must still pass `allowed()` (no links or slurs). That includes mod replies
  and memories typed or spoken by the streamer *(the builder decides whether typed memories are
  filtered or only what goes on stream)*.
- Three brains (`SubscriptionBrain`, `ClaudeBrain`, `DemoBrain`) and three voice engines. Typed "say"
  lines in the panel go through `Director.on_speech` as well.

## Approaches considered (for understanding mod commands)

- **A. Claude reads the command**: handles any wording and every live setting, including future ones.
  It costs a small request from the plan and takes a couple of seconds.
- **B. Fixed phrases**: instant, free, works in demo mode, but only understands phrases built in.
  Anything worded differently silently becomes a memory.
- **C. Both, with fixed phrases first**: the most responsive, but the most to build and two places to
  go wrong.

**Picked by the streamer: A, with B as the fallback** when Claude isn't available or fails.

## Left to the builder

- Module layout (for example `twoface/mods.py` for address detection, fallback phrases, polls and
  reminders, and `twoface/memory.py` for the memory box), event names on the WebSocket, and the exact
  JSON shape of the mod request and reply.
- The three default mods' names and fields.
- Exact wording of the prompts and the canned fallback replies.
- Poll card and Mods-box styling, following the existing overlay themes and panel look.
- Tests: unit tests for address detection (including the "game mods" anti-goal), the fallback parser,
  memory rotation, poll tallying, reminder timing, the settings-validation path for voice changes, and
  parsing Claude's JSON reply. A JS test for the Mods settings editor, like `tests/js/settings_page.cjs`.
- README: a section on mods and the memory box.
