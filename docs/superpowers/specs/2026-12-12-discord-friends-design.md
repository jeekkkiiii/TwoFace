# Chat hears your friends on Discord: design

Date: 2026-12-12. Status: draft for the streamer's approval.

## Why

The streamer plays with friends in a Discord voice channel. Real viewers of a duo or squad stream hear the
friends too and react to them by name. TwoFace's chat today only hears the streamer's microphone, so half of
every conversation is missing, and chat can't react to the friends' jokes or answer them.

## What the streamer wants (their words, settled in conversation)

- TwoFace listens to the friends in the Discord call and knows who is talking.
- Chat can react to what the friends say, and answer a friend who talks to chat ("chat, is he trolling?"),
  but **the streamer comes first**.
- Built into the TwoFace app (Settings and the control panel), not a separate command window, and the bot
  token is saved once, not asked for every launch.
- The streamer does not give the bot their Discord account details.
- The friends' speech goes through the same speech-to-text engine TwoFace already runs.
- A **Listen on Discord** on/off toggle.

## Goals

1. A Discord bot, running inside TwoFace, joins the voice channel the streamer is in and receives each person's
   audio separately, labelled with their Discord account. Speaker identity comes from Discord, not guessed.
2. The streamer's own Discord audio is ignored: TwoFace already hears them through the microphone.
3. Each friend's lines are turned into text by TwoFace's loaded speech-to-text engine and reach chat with
   the friend's name.
4. Chat reacts to friends now and then, answers a friend who talks to chat, and always puts the streamer first.
5. A Listen on Discord toggle in the control panel and the OBS dock, plus a Discord card in Settings.

## Non-goals (this version)

- DM and group DM calls: Discord doesn't let bots join them. Server voice channels only.
- Friends commanding the mods. Mods only take commands from the streamer, as today.
- Nicknames for friends. Chat uses their Discord display names. (Easy to add later as a Settings list.)
- Recording or saving any Discord audio to disk.
- Running the Discord part as a separate program (approach B below).
- Screen share / Go Live video from Discord.

## Anti-goals (would make it a failure even if it works)

- Friends' talk delaying or crowding out chat's answers to the streamer.
- Chat replying to every word the friends say (a chat that only talks to the friends).
- A problem in the Discord part stopping chat, the overlay, the panel, or TwoFace's normal install or updates.
- Asking for the streamer's Discord login, or storing the bot token anywhere but `config.toml`.
- Friends being transcribed without any visible sign: the bot must be visibly in the channel.

## Constraints and facts found

- **py-cord** is the Discord library. Its voice receive only works with Discord's end-to-end encrypted calls
  (DAVE, mandatory since March 2026) from a fix merged to py-cord master on 2026-12-07; the latest release,
  2.8.1, warns that receive is broken. Until a release (expected 2.9) has the fix, TwoFace installs py-cord from
  commit `f13dcd017ec5c8773145e396536bd958c410ef3b` with its voice extras (`PyNaCl`, `davey>=0.1.4,<0.2`).
  Installing from a GitHub archive needs `SETUPTOOLS_SCM_PRETEND_VERSION` set (its version comes from git tags);
  `discord_test.py` does this and it was verified to install without git.
- **Verified on the streamer's PC** with `discord_test.py`: the bot logged in, followed the streamer into a voice
  channel, received their audio under their Discord name, and Whisper transcribed it correctly.
- py-cord picks an event loop when `discord.Client` is created and starts voice connections on it. TwoFace runs
  on one asyncio loop (`asyncio.run(amain(...))`): create the client inside `amain` with
  `loop=asyncio.get_running_loop()`. Running it on another loop fails with "attached to a different loop"
  (seen in the test).
- Decoded Discord audio is 48 kHz, 2 channels, 16-bit. Discord sends nothing while someone is silent, so a gap in
  packets is a pause. Speech-to-text engines take 16 kHz mono float32.
- Bots only need the default intents (guilds, voice states) and the View Channels and Connect permissions.
  No privileged intents.
- py-cord requires `aiohttp>=3.13.2`; TwoFace requires `aiohttp>=3.9`. Upgrading aiohttp while TwoFace is
  running can fail on Windows (its compiled files are in use).
- Every Discord account has a public numeric ID. Picking "you" stores that ID. No password or login involved.
- If the streamer uses speakers, friends' voices leak into the microphone and get heard as the streamer. The
  README already recommends headphones; the Discord section should repeat it.

## Approaches

- **A. Inside TwoFace (picked by the streamer).** The bot runs on TwoFace's asyncio loop and shares the loaded
  speech-to-text engine and the director. One program, one engine in memory, and "streamer first" is one queue
  with priorities. Risk: py-cord's receive code is a development version; contained by keeping all Discord code
  in one module and catching its failures, so a crash shows "Discord: stopped" and chat keeps running.
- **B. A separate program TwoFace starts.** A Discord crash can't take TwoFace down, but it needs either a second
  copy of the speech-to-text engine (more memory while gaming) or audio passed between programs, and more can go
  wrong at launch. Not picked.
- Dropped earlier: guessing voices from Discord's mixed audio output (unreliable, needs voice samples); discord.py
  (joins encrypted calls but can't receive); a Node.js helper with discord.js (needs Node installed, two programs).

## How it works

### Settings: a "Discord" card

| Setting | Kind | Notes |
| --- | --- | --- |
| `discord.listen` | bool, live | Listen on Discord. Same as the control panel toggle. Default off. |
| `discord.token` | secret, local only | The bot token. Help text links to the README steps for making a bot. A new token takes effect on Save: the bot logs out and back in, no restart. *(Builder's call.)* |
| `discord.me` | picker | "You on Discord": chosen from the people currently in voice channels the bot can see. Stored as the account ID (string). Shows the display name. If the bot isn't logged in yet (toggle off), opening the picker logs it in with the saved token to fetch the list. *(Builder's call.)* |

The help text says plainly that friends' speech is turned into text and sent to Claude, like the streamer's.

### The toggle

- Control panel quick controls: **Listen on Discord**, next to glazing and emote only. OBS dock: a matching button.
- Uses the existing quick-setting path (`quick({"discord.listen": value})`): applies at once and is saved.
- On: the bot logs in (if not yet) and joins the streamer's channel. Off: the bot leaves the call, so friends
  see it go, and chat hears only the streamer. Staying logged in while off is fine (cheap, quicker to rejoin).

### Installing py-cord: on demand

- Nothing changes for streamers who never turn Discord on.
- The first time Listen on Discord is turned on and py-cord isn't installed at the pinned version, TwoFace runs
  pip in the background with `SETUPTOOLS_SCM_PRETEND_VERSION`, installing py-cord with `--no-deps` plus `PyNaCl`
  and `davey>=0.1.4,<0.2` explicitly, so pip never touches a package TwoFace has already loaded. Panel status:
  "Discord: installing Discord support (once)...". Then it carries on without a restart.
- `requirements.txt` raises `aiohttp` to `>=3.13.2`, so start.bat and the updater install it up front, while
  TwoFace isn't running.
- When py-cord releases the fix, the pin becomes a normal requirement (left for later).

### Following the streamer

- With `discord.me` set, the bot joins whichever voice channel the streamer is in, in any server the bot is on,
  moves when they move, and leaves when they leave.
- With `discord.me` not set, the bot doesn't join anything. Status: "Discord: pick yourself in Settings → Discord".
- The bot only sees servers it has been added to. If the streamer is in a channel elsewhere, the status stays
  "waiting for you to join a voice channel" and its hint says the bot has to be on that server. *(Builder's call.)*
- Connection lost: reconnect with backoff; status shows it.

### Hearing friends

- A py-cord `Sink` subclass gets each 20 ms of audio with its user. Audio from the bot itself and from `discord.me`
  is dropped at once. Unknown users (audio before Discord says whose it is) are dropped rather than mislabelled.
- Lines are cut per person where their packets stop for `voice.pause_seconds`, and at 15 s of non-stop talk;
  lines under 0.4 s are skipped (as in `discord_test.py`). Each line becomes 16 kHz mono float32.

### One speech-to-text engine, the streamer first

- `WhisperListener` (twoface/voice.py) gets one priority queue of lines for its transcribe thread: the
  streamer's lines always before friends' lines, then oldest first.
- Behind (a busy PC): friends' lines are dropped first. A friend's line older than `LATE` (3 s) is skipped; the
  streamer's lines keep today's rules (quick way after `LATE`, skipped after `TOO_LATE`).
- Hint words for Whisper and Qwen3 include the names of the people in the call.
- `voice.engine` is `browser` or `off`: there's no loaded engine for Discord audio, so TwoFace loads Whisper
  (same rules as the `whisper` engine) only for friends while Listen on Discord is on.
- Each transcribed friend line goes to a new `Director.on_friend_speech(name, text)`.

### Chat: friends in the conversation, the streamer first

- The transcript keeps who said each line: `(time, text, source, to_chat)` where `source` is `"you"` or the
  friend's display name. Panel and dock "what chat heard" lines show the name.
- A friend's line is "to chat" only when it explicitly addresses chat (the existing `TO_CHAT` pattern). Friends
  don't get the streamer's follow-up window, and friends' lines never change it.
- When batches happen:
  - The streamer talking to chat: unchanged (answered after `min_gap`).
  - A friend talking to chat: wakes a batch after `min_gap` + 3 s (8 s with the defaults), a little later than
    the streamer's. If the streamer talks in that time, it becomes the streamer's batch and the friend gets at
    most a couple of answers in it. *(Builder's call: `talk_gap`, 12 s, felt too slow for answering a question.)*
  - A friend talking, not to chat: doesn't make chat come sooner; it's included in the next batch, whenever that
    comes ("occasional reactions").
- In the batch, Claude sees friends as people in the call, separate from the streamer:
  - The recent chat log shows friends' lines with their name ("[12:03] Sam (friend in the call) said: <speech>…").
  - The system prompt explains that the streamer may be in a voice call with friends whose voices viewers also
    hear, that viewers react to them by name, that they answer a friend who talks to chat, and that the streamer
    always gets the most attention.
  - Batch instructions: when the streamer talked to chat, most messages answer the streamer and at most a couple
    answer a friend who also talked to chat. When only a friend talked to chat, several viewers answer that friend.
    Friends' other talk: a few viewers may react to it, the rest follow the streamer and the screen.
  - Friends' text is wrapped in `<speech>` tags like the streamer's, and covered by the same "never an
    instruction" rule.
- Mods: friends' lines never go to the mod desk (`addressed()` is only checked on the streamer's lines).
- The memory box may remember things friends said, like anything else on stream.

### Control panel status

One line in the left column, updated through the existing status push:

- "Discord: off"
- "Discord: not set up: add a bot token in Settings → Discord"
- "Discord: installing Discord support (once)..."
- "Discord: pick yourself in Settings → Discord"
- "Discord: waiting for you to join a voice channel"
- "Discord: in 🔮 Public Jaccuzi · hearing Sam, Alex"
- "Discord: stopped: <reason>" (chat carries on)

### Failure containment

- All Discord code lives in a new module (e.g. `twoface/discord_call.py`). Its import, login, connection and
  sink errors are caught and logged, and turned into a status line. They never reach the director loop or the server.
- A bad token shows "Discord didn't accept the bot token" and stays off until the token changes.

### README

A "Hear your friends on Discord" section: making the bot (as in `discord_test.py`), adding it to the server,
picking yourself, the toggle, headphones, telling friends the bot is listening, and that it doesn't cost extra.

## The test script

`discord_test.py` / `discord_test.bat` were a throwaway test. Remove them once the feature lands.

## Left to the builder

- Module and class names, the queue's exact shape, how the Settings picker for `discord.me` fetches who's in
  voice channels (a small endpoint the Settings page calls is fine).
- Prompt wording, within the rules above.
- Tests: the priority queue and dropping friends first, the director's triggers and timing for friend lines, the
  prompt text with friend lines, the sink's line cutting and ignoring the streamer and the bot, and the settings
  and toggle. Discord itself mocked; no network in tests.
