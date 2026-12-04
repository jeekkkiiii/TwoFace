# Fake Chat for OBS

An AI chat audience for your stream. Fake viewers type into a chat box on your stream, and they react to:

- **what's on screen**: the game, a boss fight, your menu, a "be right back" screen,
- **what you say**: ask "chat, left or right?" and a few seconds later they answer (and argue about it).

Each viewer has a name, a colour, and a personality: a backseat gamer, a lurker who only says "lol", a friendly roaster, a newcomer asking questions, a mod who reminds you to drink water. They remember what happened earlier in the stream and refer back to it.

![The chat overlay on top of a game (demo-mode messages)](docs/preview.png)

It's handy for practising talking on stream, for keeping your energy up when nobody's watching yet, or just for fun.

```
 OBS  ── screenshot every few seconds ──┐
                                         ├─►  Fake Chat (runs on your PC)  ──►  Claude writes the messages
 Mic  ── your voice → text (Whisper) ───┘                 │
                                                          ▼
                              Chat overlay in OBS (Browser Source) + control panel in your browser
```

---

## What you need

- **OBS Studio 28 or newer** (it has the WebSocket server built in).
- **Python 3.11 or newer**: [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer.
- **A Claude API account** to write the messages (see [Costs](#costs)). Want to try it for free first? Use [demo mode](#try-it-free-first).
- Headphones are best, so the mic doesn't pick up game audio and think it's you talking.

## Setup

### 1. Download this folder

Click **Code → Download ZIP** on GitHub and unzip it somewhere, for example `Documents\FakeChat`.

### 2. Connect it to Claude

Pick one:

- **Sign in:** install the `ant` command ([Windows zip](https://github.com/anthropics/anthropic-cli/releases), or `brew install anthropics/tap/ant` on Mac), then run `ant auth login` and approve in your browser.
- **API key:** create a key at [platform.claude.com/settings/keys](https://platform.claude.com/settings/keys) and paste it into `config.toml` (it's created on first launch) under `[claude]` as `api_key = "..."`. You can also set it as the `ANTHROPIC_API_KEY` environment variable.

This is a Claude Console account, separate from a claude.ai subscription, and it's billed on its own. Some claude.ai plans include monthly API credits you can claim in claude.ai under Settings → Billing.

### 3. Turn on OBS's WebSocket

In OBS: **Tools → WebSocket Server Settings**. Tick **Enable WebSocket server**, then click **Show Connect Info** and copy the password into `config.toml`:

```toml
[obs]
port = 4455
password = "the password from OBS"
```

### 4. Start Fake Chat

- **Windows:** double-click `start.bat`.
- **Mac/Linux:** run `./start.sh` in a terminal.

The first launch takes a few minutes. It installs what it needs and downloads the speech-to-text model (about 150 MB). After that it starts in seconds.

### 5. Add the chat to OBS

In OBS: **Sources → + → Browser**, then:

- URL: `http://localhost:8765/overlay`
- Width `420`, height `800` (or whatever fits your layout)

Drag it where you want it. Done!

### 6. Open the control panel

Go to **http://localhost:8765/panel** in your browser. Here you can:

- check that chat can see your screen (it shows the last screenshot) and hear you (mic level meter and "what chat heard you say"),
- pause chat, make it talk now, clear it, or switch between quiet, normal and busy,
- type a line to chat instead of saying it (good for testing),
- watch a running estimate of the cost.

## Try it free first

Run `start.bat --demo` (or `./start.sh --demo`). Chat uses canned lines instead of Claude: it doesn't see your screen and only loosely reacts to what you say, but you can set up the overlay and check your mic without spending anything.

## Make it yours

Everything is in `config.toml`, with comments. The most useful settings:

| Setting | What it does |
| --- | --- |
| `streamer.name` | What chat calls you. |
| `streamer.description` | A sentence or two about your stream, so chat sounds like they know you. |
| `chat.tone` | `wholesome`, `playful` (light teasing) or `roast`. |
| `chat.speed` | `quiet`, `normal` or `busy`. |
| `viewers.count` / `viewers.seed` | How many viewers. Keep the same seed to get the same "regulars" every stream. |
| `viewers.regulars` | Add your own named characters with their own personalities. |
| `screen.source` | Point chat at one OBS source (like your Game Capture) instead of the whole scene. |
| `voice.engine` | `whisper` (local, private), `browser` (Chrome/Edge speech recognition, nothing to download) or `off`. |
| `voice.mic` | Which microphone. Run `start.bat --list-mics` to see the names. |
| `claude.model` | Which Claude model writes chat (see [Costs](#costs)). |

**Overlay styles** go at the end of the Browser Source URL:

- `?theme=clean`: just text with an outline. Also `bubble` and `light`. The default is `glass`.
- `&size=22`: bigger text.
- `&fade=45`: messages fade out after 45 seconds.
- `&header=Chat`: a small title above chat.
- `&badges=0`: hide the mod/VIP/subscriber badges.

Example: `http://localhost:8765/overlay?theme=bubble&size=20&fade=60`

## Costs

Fake Chat sends Claude a small screenshot and the latest chat every ~20 seconds, plus once more each time you finish a sentence. With the default model (`claude-opus-5-5`) that's roughly **US$4–5 per hour** of streaming. To spend less:

- `claude.model = "claude-haiku-5-5"`: a few cents per hour, though reactions are simpler.
- `claude.model = "claude-sonnet-5-5"`: in between.
- Raise `chat.ambient_interval` and `chat.min_gap` so chat talks less often.
- Pause chat from the control panel when you're away. Nothing is sent while it's paused.

The control panel shows a running estimate of what you've spent. Your Claude Console usage page has the exact numbers.

## Tips

- **Chat seeing itself:** if the chat overlay is in the scene chat watches, it can see its own messages. It's told to ignore them, but setting `screen.source` to your game or display capture source is cleaner.
- **Talk to chat.** Questions get the best reactions: "chat, should I buy this?", "what do we name him?".
- **Starting soon / BRB screens:** name your OBS scenes clearly ("Starting Soon", "BRB"). Chat sees the scene name and acts like it.
- **Being upfront:** if real viewers start showing up, consider letting them know the chat box is AI, for example with `&header=AI chat`. Real viewers may try to talk to the fake ones, and some platforms have rules about faked engagement.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Panel says "can't reach OBS" | OBS must be open, with Tools → WebSocket Server Settings → Enable ticked, and the port and password in `config.toml` must match. Restart Fake Chat after changing the config. |
| Panel says "No Claude credentials found" | Do [step 2](#2-connect-it-to-claude). Chat runs in demo mode until then. |
| "Your credit balance is too low" | Add credits in the Claude Console under Billing. |
| Chat doesn't hear me | Check the level meter in the panel while you talk. Pick the right mic with `voice.mic`, or raise `voice.sensitivity` (try `1.5`–`2`). |
| Chat reacts to my keyboard or game sound | Lower `voice.sensitivity` (try `0.7`) and use headphones. |
| The overlay is blank in OBS | Is Fake Chat still running? Right-click the Browser Source → Refresh. |
| Port 8765 is already in use | Start with `--port 8790` and use that port in the URLs. |
| Whisper is slow | Use `voice.whisper_model = "tiny.en"`, or `voice.device = "cuda"` with an NVIDIA GPU. |

## For the curious

```
fakechat/
  __main__.py    starts everything
  director.py    decides when chat talks and spaces messages out like real typing
  brain.py       the Claude prompt and the demo-mode lines
  viewers.py     generates the viewers (names, colours, badges, personalities)
  screen.py      screenshots from OBS or a monitor
  voice.py       mic → sentences → text with faster-whisper
  server.py      the local web server for the overlay and the control panel
  static/        overlay.html and panel.html
```

Command-line options: `--demo`, `--list-mics`, `--port N`, `--config path`, `--verbose`.
