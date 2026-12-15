<p align="center"><img src="twoface/static/logo.svg" alt="TwoFace logo" width="160"></p>

<h1 align="center">TwoFace</h1>

An AI chat audience for your stream. Fake viewers type into a chat box on your stream, and they react to:

- **what's on screen**: the game, a boss fight, your menu, a "be right back" screen,
- **what you say**: ask "chat, left or right?" and a few seconds later they answer (and argue about it).

Chat types like real Twitch chat: short, lowercase, sarcastic, with emotes like KEKW and Pog shown as pictures (see [Emotes](#7-emotes)), and spam waves ("????", "W W W") when something big happens. Each viewer has a name, a colour, and their own way of typing: a backseater, a lurker who only says "KEKW", a playful hater, a newcomer asking "what game is this", a doomer, a mod who says "hydrate". They remember what happened earlier in the stream and refer back to it.

![The chat overlay on top of a game (demo-mode messages)](docs/preview.png)

It's handy for practising talking on stream, for keeping your energy up when nobody's watching yet, or just for fun.

```
 OBS  ── screenshot every few seconds ──┐
                                         ├─►  TwoFace (runs on your PC)  ──►  Claude writes the messages
 Mic  ── your voice → text (Whisper) ───┘                 │
                                                          ▼
                              Chat overlay in OBS (Browser Source) + control panel in your browser
```

---

## What you need

- **OBS Studio 28 or newer** (it has the WebSocket server built in).
- **Python 3.11 or newer**: [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer.
- **A Claude Pro, Max or Ultra subscription** with **Claude Code** installed (see step 2), or a Claude API account instead. Want to try it for free first? Use [demo mode](#try-it-free-first).
- Headphones are best, so the mic doesn't pick up game audio and think it's you talking.

## Setup

### 1. Download this folder

Click **Code → Download ZIP** on GitHub and unzip it somewhere, for example `Documents\TwoFace`.

You only do this once: after that, TwoFace [updates itself](#updates) every time it starts.

### 2. Connect it to your Claude subscription

TwoFace uses your own Claude plan through **Claude Code**, Anthropic's command-line app. You sign in to Claude Code yourself, and TwoFace runs it in the background. TwoFace never sees or stores your login.

1. Install Claude Code:
   - **Windows** (PowerShell): `irm https://claude.ai/install.ps1 | iex`
   - **Mac/Linux**: `curl -fsSL https://claude.ai/install.sh | bash`
2. Open a **new** terminal, type `claude` and press Enter, then sign in with your Claude account in the browser window that opens. You can close Claude Code afterwards.

That's it: `config.toml` uses `connection = "subscription"` by default.

What you should know:
- **It uses your plan's usage limits, and never costs extra.** TwoFace's messages come out of the same allowance as your Claude chats and Claude Code. Before you reach a limit, TwoFace stops asking Claude, then starts again by itself when the limit resets (see [Will it cost me extra?](#will-it-cost-me-extra)).
- **It's for you only.** Anthropic's terms allow signing in to Claude Code with your own subscription. Don't share your Claude login or run this for other people on your plan.
- TwoFace starts Claude Code with no tools, no plugins and no project files, and doesn't save these runs in your Claude Code history.
- To answer quicker, TwoFace starts the next batch's Claude Code as soon as one batch is done. It waits, loaded, until chat needs it. Waiting doesn't use any of your allowance, so you may see an extra Claude Code in Task Manager.

<details>
<summary>Using a Claude API account instead</summary>

In the control panel, open **Settings → Claude** and set **How TwoFace reaches Claude** to `api` (or set `connection = "api"` in `config.toml`). Then either sign in with `ant auth login` (install `ant` from its [releases page](https://github.com/anthropics/anthropic-cli/releases), or `brew install anthropics/tap/ant` on Mac), or create a key at [platform.claude.com/settings/keys](https://platform.claude.com/settings/keys) and paste it in **Settings → Claude → API key**. Click **Save & restart**. API usage is billed per use to your Console account, separately from any subscription.
</details>

### 3. Turn on OBS's WebSocket

In OBS: **Tools → WebSocket Server Settings**. Tick **Enable WebSocket server**, then click **Show Connect Info** and copy the password. Once TwoFace is running (step 4), paste it in **Settings → OBS → OBS password** and click **Save & restart**. Or put it in `config.toml` before you start:

```toml
[obs]
port = 4455
password = "the password from OBS"
```

### 4. Start TwoFace

- **Windows:** double-click `start.bat`. It puts a **TwoFace** icon on your desktop and opens the control panel in its own window. From then on, start TwoFace from the desktop icon.
- **Mac/Linux:** run `./start.sh` in a terminal (or `./start.sh --app` for the control panel in its own window).

The first launch takes a few minutes. It installs what it needs and downloads the speech-to-text model (about 500 MB). After that it starts in seconds.

On Windows, TwoFace runs as one window: **closing the window stops TwoFace** (and the chat in OBS), so minimise it while you stream: it goes to the system tray (by the clock), and clicking the TwoFace icon there brings it back. Right-click the icon to quit TwoFace. Prefer the old terminal window? Run `start.bat --console`.

### 5. Add the chat to OBS

In OBS: **Sources → + → Browser**, then:

- URL: `http://localhost:8765/overlay`
- Width `420`, height `800` (or whatever fits your layout)

Drag it where you want it. Done!

**Optional: chat inside OBS.** You can also have chat as a dock in OBS itself, with quick buttons: pause, chat now, emote only, glazing, clear, and a box to type a line to chat. In OBS: **Docks → Custom Browser Docks** (in OBS 28–29: **View → Docks → Custom Browser Docks**). Name it `TwoFace`, URL `http://localhost:8765/dock`, click **Apply**, then drag the dock where you like. Add `?controls=0` for chat only, or `?size=15` for bigger text.

**Optional: polls inside OBS.** A second dock just for your mods' polls: type a question and 2 to 4 options, pick how long, and click **Start poll**. Watch the votes come in, end it early, or hide the result. Add it the same way, named `Polls`, URL `http://localhost:8765/polls`. Add `?controls=0` to only watch the poll.

**Optional: chat on Macro Deck.** If you use [Macro Deck 3](https://macro-deck.app), the TwoFace plugin in [`macrodeck/`](macrodeck/README.md) adds two widgets: **TwoFace chat** with the live chat, and **TwoFace controls** with the same quick buttons as the OBS dock (pause, chat now, emote only, glazing, clear), and from 3x3 (or 2x4) the whole control panel: what you're streaming, chat speed, chat mood, glazing, emote only and Listen on Discord. It also adds a **TwoFace control** action for ordinary deck buttons. In Macro Deck, open **Integrations → Install from file…** and pick the `.macroDeckPlugin` file, then add each widget from an empty cell. It finds TwoFace on this PC by itself; see [its README](macrodeck/README.md) for TwoFace on another PC and for building the file.

### 6. The control panel

On Windows it opens by itself as the TwoFace window. You can also open **http://localhost:8765/panel** in any browser. Chat is in the middle, with the box to type to chat under it; the controls are on the left and chat's memory, your mods, emotes, usage and the OBS links on the right. Here you can:

- check that chat can see your screen (it shows the last screenshot) and hear you (mic level meter and "what chat heard"),
- pick what you're streaming (Overwatch 2, Valorant, League of Legends, Just Chatting and about 50 more, or type in any other game): chat then talks like that game's community, with its characters, maps, slang and memes,
- pause chat, make it talk now, clear it, or switch between quiet, normal and busy,
- change chat's mood: cheerful, hype, troll, prank, roast and more, or a mix of several,
- turn glazing on or off: on, chat showers you with compliments; off (the default), no flattery, just reactions,
- turn emote only on or off: on, viewers only type emotes and emoji (KEKW, Pog, 😂, 🔥), like Twitch's emote-only chat,
- manage emotes: download Twitch, BTTV and 7TV emotes again, add your own pictures, or remove any (see [Emotes](#7-emotes)),
- type a line to chat instead of saying it (good for testing),
- watch a running estimate of the cost, and how quickly chat answers (seconds until the first message goes up, and until the whole batch is written),
- read TwoFace's messages, like which Claude account it's using or why it stopped.

### 7. Emotes

Chat types emotes the way Twitch chat does (KEKW, OMEGALUL, Sadge, Pog...), and the overlay, the OBS dock and the control panel show them as pictures.

- **Downloaded emotes.** On the first launch TwoFace downloads about 160 emotes (around 7 MB) into the `emotes` folder: Twitch's global emotes (Kappa, LUL, PogChamp...), BTTV's and 7TV's global emotes, and the most used community emotes from 7TV. After that they're on your PC and nothing is fetched again unless you click **Download emotes again** under **Emotes** in the control panel. Set `emotes.auto_download = false` to download nothing by itself.
- **Your own emotes.** Under **Emotes** in the control panel, choose a picture (PNG, GIF, WebP or JPG, animated is fine, up to 2 MB), give it a one-word name and click **Add emote**. Chat starts using it within a few seconds, and it's kept for every stream after that. A name you add wins over a downloaded emote with the same name.
- **Removing one.** Hover over an emote in the control panel and click **×**. A removed downloaded emote comes back when you download emotes again.

The emotes belong to their creators, and Twitch, BTTV and 7TV host them. TwoFace downloads them for your own overlay, so don't share the `emotes` folder. Want emote names as plain text in OBS? Add `?emotes=0` to the overlay URL.

### 8. Mods and chat's memory

**Chat's memory.** The **Chat's memory** box in the control panel holds up to 10 things chat remembers, newest first. Chat brings them up now and then, like regulars would.

- Every 3 minutes chat saves one thing worth remembering from what it saw and heard. If nothing new happened, it skips that round.
- Type a memory in the box and press Enter, or say "mods, remember ...".
- A new memory pushes out the oldest one. Click a memory to edit it, or ✕ to delete it.
- The box starts empty every time TwoFace starts.

**Your mods.** You get 3 mods to start with: Biscuit, Nova and Rex. Change them, add more (up to 5) or remove them in **Settings → Mods**. Each mod has:

- a one-word name,
- a colour,
- a personality,
- a job (settings, polls & reminders, answering questions, remembering things, or **all**: any of them),
- short or detailed answers,
- how chatty they are,
- a catchphrase, a favourite emote and a backstory.

Changes apply straight away. Mods show in chat with the mod badge: a white sword on green, on the overlay, the OBS dock and the control panel.

Talk to them out loud. Start your sentence with "mods" ("mods, ...", "hey mods ...") for the whole team, or with a mod's name for just that one. The mod whose job fits answers in chat, in character; a mod whose job is **All** answers anything no other mod's job covers. They can:

- **change settings** that don't need a restart: "mods, emote only on", "mods, make chat busy and hype", "mods, set my game to Elden Ring". This works for mood, speed, glazing, picture size, your stream description and more. The change is saved, just like in Settings,
- **press the panel's buttons**: "mods, pause chat", "mods, clear chat", "mods, chat now",
- **run a poll**: "mods, poll: left or right", "mods, poll red, blue or green for 2 minutes". A poll card shows on the overlay while viewers vote, and a mod posts the winner. The result stays on the overlay until the next poll starts; click **Hide** in the **Mods** box (or **Hide result** in the Polls dock) to take it off sooner. You can also start and end polls from the [Polls dock](#5-add-the-chat-to-obs) in OBS. Add `?polls=0` to the overlay URL to hide the card,
- **remind you**: "Nova, remind me in 20 minutes to drink water". Reminders count down in the **Mods** box,
- **answer your questions**: "Rex, what's this boss weak to?". They stay in character, but they answer truthfully from what's on screen, chat's memory, the chat and what they know. If they don't know, they say so,
- **remember** anything else you tell them.

TwoFace only treats a line as a mod command when you're talking *to* them, so "I installed some mods" stays normal talk. A line that starts with "mods" but isn't really for them ("mods are broken in this game") is also left alone.

Each mod command asks Claude once, using a little of your plan. In demo mode, or while TwoFace has stopped asking Claude to protect your plan, the mods only understand simple phrases like the examples above, and can't answer questions. From a phone or another device, voice commands can only change speed, mood, glazing, emote only and what you're streaming. Other settings have to be changed from the streaming PC.

### 9. Hear your friends on Discord

Playing with friends in a Discord voice channel? Chat can hear them too, like viewers of a duo or squad stream: they react to your friends by name, and answer a friend who talks to chat ("chat, is he trolling?"). You always come first: chat answers you before your friends, and mods only listen to you.

It works with a Discord bot you make yourself (free, once). You call it into your voice channel by typing **/silahkan** in Discord, and Discord tells it who is talking, so names are never guessed. It only works in **server voice channels**: Discord doesn't let bots join DM or group DM calls.

**Make the bot:**

1. Go to [discord.com/developers/applications](https://discord.com/developers/applications) and click **New Application**. Name it, for example TwoFace.
2. Open **Bot** on the left, click **Reset Token** and copy the token. Keep it secret: it's the bot's password. None of the "Privileged Gateway Intents" switches are needed.
3. Open **OAuth2** on the left. Under **OAuth2 URL Generator** tick **bot** and **applications.commands**, then under **Bot Permissions** tick **View Channels** and **Connect**. Open the URL at the bottom and add the bot to your server. You need the Manage Server permission there; on a friend's server, they add it. Added the bot before /silahkan existed? Open a new URL with both ticked and add it again: it stays in the server and gets the commands.

**Set it up in TwoFace:**

1. Open **Settings → Discord**, paste the token in **Bot token** and click **Save**.
2. Turn on **Listen on Discord** (on the control panel, in Settings, or the **Discord** button in the OBS dock). The first time, TwoFace installs what it needs for Discord, which takes a minute. The bot comes online and the control panel says "Discord: ready: type /silahkan in Discord".
3. Join your voice channel in Discord, then type **/silahkan** in any text channel of that server (pick it from the list that pops up). The bot joins your voice channel and answers "Listening in …" (only you see its answers).

The first person to type /silahkan becomes "you": it's saved in **Settings → Discord → You on Discord**, and after that only you can call the bot in or send it away. The bot ignores your Discord audio, since TwoFace already hears your mic. Set the wrong person? Pick "Not picked" there, click **Save**, and type /silahkan again.

The bot stays in that channel until you type **/pulang**, leave the channel, or turn **Listen on Discord** off. It doesn't follow you to another channel: type /silahkan again there. The control panel shows what it's doing, for example "Discord: in Gaming · hearing Sam, Alex", and **What chat heard** shows each friend's lines with their name.

Good to know:

- **Tell your friends.** What they say is turned into text and sent to Claude, the same as what you say. The bot sits in the channel where everyone can see it. No audio is saved.
- **Wear headphones.** If your friends come through your speakers, your mic hears them too and chat thinks it was you.
- **It costs nothing extra.** The bot runs inside TwoFace on your PC. Your friends' lines go through the same speech-to-text engine, with yours first, so there's no second copy in memory. When the PC is busy, friends' lines are dropped before yours. With the "browser" speech-to-text engine (or voice off), TwoFace loads Whisper for your friends.
- Your friends' lines make each batch a bit longer, so they use a little more of your Claude plan.

## Try it free first

Run `start.bat --demo` (or `./start.sh --demo`). Chat uses canned lines instead of Claude: it doesn't see your screen and only loosely reacts to what you say, but you can set up the overlay and check your mic without spending anything.

## Make it yours

Click **Settings** at the top of the control panel to change any setting while TwoFace runs:

- **Save** applies chat, screen and stream settings straight away. Settings tagged *applies after restart* (the Claude model, your mic, OBS, viewers...) need **Save & restart**: TwoFace restarts itself, chat is gone for a moment, and the window reconnects by itself.
- Settings can only be changed on the PC running TwoFace. From another device they're view-only.
- The quick buttons on the control panel (how busy, mood, glazing, emote only, what you're streaming) are remembered for next time too.
- Everything is saved in `config.toml`, with comments, so you can still edit it by hand (restart TwoFace afterwards).

The most useful settings, with their names in `config.toml`:

| Setting | What it does |
| --- | --- |
| `streamer.name` | What chat calls you. |
| `streamer.category` | What you're streaming, like `"Overwatch 2"` or `"Just Chatting"`, so chat talks like that community. Easier to pick in the control panel, which remembers it. |
| `streamer.description` | A sentence or two about your stream, so chat sounds like they know you. |
| `streamer.camera` | Where your webcam is on screen: `"top-left"` (default), `"top-right"`, `"bottom-left"` or `"bottom-right"`, so chat knows the person in that corner is you. `""` if there's no webcam. |
| `chat.mood` | Chat's mood: `cheerful`, `hype`, `wholesome`, `empathetic`, `chill`, `troll`, `prank`, `stupid`, `roast` or `brainrot`. Pick several for a mix, or leave it empty for normal chat. Change it live in the control panel. |
| `chat.glaze` | `true`: chat showers you with praise. `false` (default): no flattery, just reactions. Also a button in the control panel. |
| `chat.emote_only` | `true`: like Twitch's emote-only chat, viewers only type emotes and emoji (KEKW 😂 🔥). `false` (default): normal messages. Also a button in the control panel. |
| `updates.auto` | `true` (default): TwoFace installs the newest version from GitHub each time it starts. `false`: it only tells you. See [Updates](#updates). |
| `emotes.auto_download` | `true` (default): on the first launch, download Twitch, BTTV and 7TV emotes so they show as pictures. `false`: only when you click Download in the control panel. |
| `chat.speed` | `quiet`, `normal` or `busy`. |
| `viewers.count` / `viewers.seed` | How many viewers. Keep the same seed to get the same "regulars" every stream. |
| `viewers.regulars` | Add your own named characters with their own personalities. |
| `screen.source` | Point chat at one OBS source (like your Game Capture) instead of the whole scene. |
| `streamer.language` | The language chat types in. `auto` (default): whatever language you're speaking, switching when you do. Or a name like `English` to always use that one. |
| `voice.language` | The language you speak. `auto` (default): any language, worked out for each sentence, so you can switch mid-stream. Or a name or code (`Spanish`, `ja`) if you only speak one: a little more accurate. |
| `voice.words` | Names and words chat should hear right: your games, friends, channel. Example: `["Elden Ring", "Malenia", "Sam"]`. Your name and "chat" are always included. |
| `voice.whisper_model` | `auto` (default): the most accurate speech-to-text model that's quick where it runs (`large-v3-turbo` on an NVIDIA graphics card, otherwise `small`). Or name one: `tiny`, `base`, `small`, `medium`, `large-v3-turbo`. |
| `performance.game_first` | `true` (default): your game and OBS go first. Speech-to-text stays off the graphics card and TwoFace runs at lower priority. `false`: speech-to-text uses an NVIDIA graphics card when it can. See [Keeping your game smooth](#keeping-your-game-smooth). |
| `voice.engine` | `whisper` (local, private, hears every language), `cohere` or `fluid` (local, fewer mistakes than Whisper, see [More accurate speech-to-text on the CPU](#more-accurate-speech-to-text-on-the-cpu)), `qwen3` (a tryout: local Qwen3-ASR, see [Trying Qwen3-ASR](#trying-qwen3-asr-instead-of-whisper)), `phonon` (a tryout: local Phonon-2.5, English and 24 more mostly European languages, see [Trying Phonon-2.5](#trying-phonon-25-instead-of-whisper)), `browser` (Chrome/Edge speech recognition, nothing to download, one language at a time) or `off`. |
| `voice.mic` | Which microphone. Run `start.bat --list-mics` to see the names. |
| `claude.model` | Which Claude model writes chat (see [Usage](#usage-and-costs)). |
| `claude.connection` | `subscription` (your Claude plan via Claude Code) or `api` (an API account). |
| `claude.stop_at_percent` | Stop asking Claude when a plan limit reaches this % (default 95). |
| `chat.when_stopped` | While stopped: `canned` (free pre-written lines) or `silent`. |
| `chat.only_when_live` | `true`: chat stays quiet, and uses nothing, unless OBS is streaming or recording. Default `false`. |
| `chat.ambient_interval` | Seconds between batches while you're quiet (default 45). Each batch is spread over that time. |
| `chat.talk_gap` | When you talk but not to chat, chat reacts to it like viewers watching a video, at most every this many seconds (default 12). Things you say to chat are answered within seconds. |
| `chat.follow_up` | After you talk to chat, how many seconds your next lines still count as talking to them, so follow-ups like "no? okay" get answered (default 20). `0` = only lines that name chat. |
| `screen.max_size` | Screenshot size sent to Claude (default 1024). `1280` for tiny on-screen text, `768` to save more. |
| `screen.ambient_max_size` | A smaller screenshot for batches where chat is just watching (default 512). Replies to what you say still use `max_size`. |
| `server.host` | Keep `127.0.0.1`. Set `0.0.0.0` only if OBS runs on another PC: every URL then needs the access token TwoFace prints when it starts (`?token=...`, also saved in `access_token.txt`). |
| `screen.resend_after` | While you talk, a new screenshot at most every this many seconds (default 15), unless the scene changes or you say "look". |

**Overlay styles:** the easy way is **Chat style in OBS** under **Add to OBS** in the control panel. Pick a theme, font, alignment and so on, watch the live preview, then copy the URL into your Browser Source. Your choices are remembered. Or add the options to the end of the Browser Source URL yourself:

- `?theme=clean`: just text with an outline. Also `bubble`, `light`, `neon` (glowing cards), `pill` (names in tags), `terminal` (green console text) and `minimal` (small text, a thin line). The default is `glass`.
- `&size=22`: bigger text.
- `&font=serif`: also `mono`, `rounded`, `condensed` and `comic`, or the name of any font installed on your PC (`&font=Bahnschrift`).
- `&align=right`: messages on the right. Also `center`.
- `&order=down`: the newest message at the top instead of the bottom.
- `&layout=stacked`: each name on its own line above its message.
- `&anim=pop`: how new messages come in. Also `fade`, `side` and `none`. The default is `slide`.
- `&fade=45`: messages fade out after 45 seconds.
- `&max=20`: at most 20 messages on screen (default 40).
- `&bg=40`: how solid the message boxes are, from `0` (no box) to `100` (solid).
- `&radius=0`: square corners. Higher numbers are rounder.
- `&gap=12`: more space between messages (default 6).
- `&color=ffd54f`: the text colour (no `#`). `&accent=22d3ee`: the colour of the title, the poll card and the neon glow.
- `&namecolor=0`: every name in the text colour instead of its own.
- `&colon=0`: no `:` after names.
- `&edge=0`: old messages don't fade out at the top edge.
- `&header=Chat`: a small title above chat.
- `&badges=0`: hide the mod/VIP/subscriber badges.
- `&emotes=0`: show emote names as text instead of pictures.

Example: `http://localhost:8765/overlay?theme=neon&accent=22d3ee&size=20&align=right&fade=60`

## Usage and costs

TwoFace asks Claude for a batch of messages about every 45 seconds while you're quiet. When you talk to chat, they answer within a few seconds; everything else you say is gathered up into one batch of reactions about every 12 seconds. That's roughly 80–300 requests per hour, depending on how much you talk. It's set up to use as little of your plan as it can without making chat worse:

- **Screenshots only when they add something.** A 1024-pixel screenshot goes with each "just watching" batch. While you're talking, chat reuses what it saw a few seconds ago unless the scene changes or you say something like "look at this". A screen that hasn't changed is never sent again.
- **Bigger, rarer batches.** Each batch writes enough messages for the next 45 seconds, with reactions to the screen first, so chat is just as busy with a third fewer requests.
- **Short replies.** Claude answers in plain `name: message` lines instead of JSON (about half the tokens), and only updates its memory notes when something new happens.
- **Slower on still screens.** On a BRB or starting-soon screen with nobody talking, chat slows to half speed, like real chat does.
- **Chat's instructions are cached.** Claude Code reuses them between requests, so each request mostly costs the screenshot, the recent chat and the reply.
- **The app does the fiddly parts, not Claude.** TwoFace picks which viewers are typing in each batch (lurkers rarely, spammers often, with people coming and going), fills out spam waves itself once chat starts one, and tidies every message: emote names spelled right, no capitals or full stops, no lines that sound like an AI, no repeats of what chat just said. Claude writes less, and even `"haiku"` reads like real chat.

### Will it cost me extra?

**No.** With your subscription (the default), TwoFace only uses the usage that's already included in your plan. The one way a Claude plan can cost more is **usage credits**: an optional setting that lets you keep going past your limits and pay for what you use. Two things stop that from happening:

1. **Keep usage credits off.** They're off unless you turned them on. Check at [claude.ai → Settings → Usage](https://claude.ai/settings/usage). With them off, hitting a limit just means Claude says "not right now" until it resets. Nothing is charged. This is the only switch that makes extra charges impossible, and the control panel warns you if it's on.
2. **TwoFace's spending guard** (always on):
   - It only runs if Claude Code is signed in with your Claude subscription. If Claude Code would bill an API key, a Console account, or a cloud provider instead, TwoFace refuses to start Claude chat and tells you why.
   - It checks your plan usage (5-hour and weekly limits) when it starts and every few minutes after that, more often as you get close. These checks don't use any of your allowance.
   - When any limit reaches **95%** (`claude.stop_at_percent`), it stops sending anything to Claude. It also stops right away if Claude Code reports that a limit is reached or that usage credits have started being used.
   - While stopped, chat shows free canned lines (or nothing, with `chat.when_stopped = "silent"`). When the limit resets, TwoFace checks your usage again and switches Claude back on by itself.

The control panel shows your plan usage ("5-hour limit 42% · weekly limit 18%") and, while stopped, why and roughly when it resets.

### Making your plan last longer

TwoFace's usage comes out of the same allowance as your Claude chats and Claude Code. How far that goes depends on your plan and the model; Max and Ultra go much further than Pro. To make it last longer:

The defaults already keep usage low. If you want to stretch it further:

- `claude.model = "sonnet"` uses noticeably less of your limit than Opus, with slightly plainer reactions. `"haiku"` uses far less, but its reactions are simpler.
- Raise `chat.ambient_interval` to `60` and `chat.talk_gap` to `20`. Chat stays as busy, but reacts more slowly.
- Set `screen.max_size = 768`. Fine for most games; small text gets harder to read.
- Set `chat.only_when_live = true`, so nothing is used while you're setting up and OBS isn't streaming or recording yet.
- Pause chat from the control panel when you're away. Nothing is sent while it's paused.

The control panel shows how many batches chat has written, and what they would have cost at API prices, so you get a feel for how much you're using.

**With an API account** (`connection = "api"`), the default Opus model costs roughly **US$0.50–1.60 per hour** (more the more you talk), Sonnet about half that, and Haiku a few cents. `claude.ambient_model = "claude-haiku-5-5"` uses Haiku for the batches where chat is just watching and keeps your main model for replies to you. The panel shows a running estimate. Your Claude Console usage page has the exact numbers.

## Updates

TwoFace keeps itself up to date. Every time it starts, it asks GitHub whether there's a newer version. If there is, it downloads it, installs it and restarts. That takes a few seconds, or a few minutes when the update needs new packages (on Windows a pop-up tells you then). The control panel's **Messages from TwoFace** says what's new.

- **What it never touches:** your `config.toml`, your `emotes` folder, `access_token.txt`, `twoface.log` and the Python setup in `.venv`. New settings get their default until you add them to `config.toml` (see `config.example.toml`).
- **When it can't update** (you're offline, GitHub is down, or installing a package fails), it starts the version you have and tries again next time. A half-finished update can't happen: new packages are installed before any file is replaced.
- **To update only when you choose:** turn off **Install updates by itself** in **Settings → Updates** (`updates.auto = false` in `config.toml`). TwoFace then only tells you in the control panel when there's an update. To install it, start once with `start.bat --update` (or `./start.sh --update`).
- **To skip the check once,** start with `--no-update`.
- **If you downloaded TwoFace with git** (`git clone`), it never updates itself, so it won't overwrite your work: use `git pull`.

## Tips

- **Chat seeing itself:** if the chat overlay is in the scene chat watches, it can see its own messages. It's told to ignore them, but setting `screen.source` to your game or display capture source is cleaner.
- **Talk to chat.** Chat only answers you when you talk to them: say "chat", "you guys" or "everyone", ask "what do you think?", or greet or thank them ("chat, should I buy this?"). For the next 20 seconds your follow-ups count too ("no? okay", "really?"). Everything else you say, chat treats like viewers watching a video: they react to it, laugh or tease, but don't answer. The control panel tags each line chat took as said to them with **TO CHAT**.
- **Starting soon / BRB screens:** name your OBS scenes clearly ("Starting Soon", "BRB"). Chat sees the scene name and acts like it.
- **Being upfront:** if real viewers start showing up, consider letting them know the chat box is AI, for example with `&header=AI chat`. Real viewers may try to talk to the fake ones, and some platforms have rules about faked engagement.

### Keeping your game smooth

TwoFace is built to stay out of your game's way. By default (`performance.game_first = true`):

- **Speech-to-text never touches your graphics card.** Whisper runs on the CPU, so your game and OBS keep the whole graphics card.
- **TwoFace runs at lower priority**, and so does the Claude Code it starts. When your PC is busy, your game and OBS get the CPU first; chat may answer a moment later.
- **OBS is asked for small screenshots, and rarely**: one picture per batch (every 12–45 seconds), only as big as needed (512 pixels while chat is just watching).

If your game or OBS still stutters, from biggest to smallest win:

1. **Use a smaller speech model:** `voice.whisper_model = "base"` (or `"tiny"`). If you only speak English, `voice.language = "English"` with `"base.en"` is light and still fairly accurate.
2. **Point chat at your game source:** set `screen.source` to your Game Capture or Display Capture. A screenshot of one source is less work for OBS than one of the whole scene (which includes the chat overlay itself).
3. **Minimise the TwoFace window** while you play. A minimised window isn't drawn at all.
4. **In the chat's Browser Source in OBS**, tick **Shutdown source when not visible**, so scenes without chat don't draw it.
5. **Or let the browser do the listening:** `voice.engine = "browser"` moves speech-to-text out of TwoFace into Chrome/Edge's own speech recognition (one language at a time, and the control panel has to stay open in that browser).

### Faster and more accurate speech-to-text with an NVIDIA graphics card

If your graphics card has room to spare (a light game, or a second graphics card), Whisper can run on it, with the most accurate model (`large-v3-turbo`, about 1.6 GB to download). It then competes with your game for the graphics card while it listens, so it's off by default. Set `performance.game_first = false` (or `voice.device = "cuda"` to keep TwoFace's lower priority). It needs NVIDIA's CUDA libraries. On Windows, close TwoFace, open a terminal in the TwoFace folder and run (about 1 GB, once):

```
.venv\Scripts\python.exe -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
```

Start TwoFace again. The control panel shows which model is listening and where ("Whisper large-v3-turbo on the graphics card"). If the graphics card can't be used, TwoFace uses the CPU instead and says why in `twoface.log`.

### More accurate speech-to-text on the CPU

Two newer models make fewer mistakes than Whisper and still run on the CPU, so your graphics card stays with your game and OBS. Both are free: they download once from Hugging Face and then run on your PC, with no account, key or charge.

| | Mistakes (Open ASR Leaderboard, average word error rate) | Download | Languages |
| --- | --- | --- | --- |
| `voice.engine = "cohere"`: Cohere Transcribe 2.0 nano | 5.8% | about 520 MB | 14: English, French, German, Italian, Spanish, Portuguese, Greek, Dutch, Polish, Chinese, Japanese, Korean, Vietnamese, Arabic |
| `voice.engine = "fluid"`: Fluid Speech Pro (a tuned NVIDIA Parakeet) | 6.1% | about 800 MB | 25 European languages, including English, Spanish, French, German, Italian, Portuguese, Dutch, Polish, Russian and Ukrainian |
| For comparison: Whisper large-v3-turbo | 8.8% | | |

Whisper `small`, what TwoFace uses on the CPU, makes more mistakes than large-v3-turbo. In a test on a 4-thread CPU, Cohere took about 0.4 seconds per sentence, Fluid about 1.2 and Whisper `small` about 2.6.

- **`cohere` has the fewest mistakes and is the quickest.** It has to be told your language: set `voice.language` to the one you speak. With `"auto"` it listens for English, and it still writes most other languages down as they're spoken.
- **`fluid` works out which language you speak by itself**, sentence by sentence. It only hears European languages.
- **`voice.words` doesn't apply to either**: they can't be told names to expect. If one keeps getting a name wrong, Whisper (which can) may suit you better.
- `voice.whisper_model` and `voice.device` don't apply to them either.

Try one on your voice and PC with `bench.bat` (see [Which speech-to-text model suits my PC?](#which-speech-to-text-model-suits-my-pc)), then set `voice.engine` in **Settings**.

Thanks to [Cohere Labs](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) for Cohere Transcribe 2.0 nano (Apache 2.0; the sherpa-onnx version TwoFace downloads is [Sporer's](https://huggingface.co/Sporer/sherpa-onnx-cohere-transcribe-2.0-nano-int8)), to [FluidVoice](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro-onnx) for Fluid Speech Pro (CC BY 4.0), built on [NVIDIA's Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), and to [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), which runs them.

### Trying Qwen3-ASR instead of Whisper

`voice.engine = "qwen3"` swaps Whisper for Qwen3-ASR 0.6B (8-bit, run with sherpa-onnx), a newer speech-to-text model that's reported to come close to Whisper's biggest models while running on the CPU. It's a tryout: Whisper stays the default until it's been compared on real streams.

- **Downloads about 880 MB the first time** into the `models/` folder. The control panel shows how far along it is.
- **Always on the CPU**, so your graphics card stays with your game and OBS. `voice.whisper_model` and `voice.device` don't apply to it.
- **About 30 languages** (Whisper hears about 99), including English, Spanish, French, German, Portuguese, Italian, Dutch, Japanese, Korean, Polish, Russian, Turkish and Chinese.
- **It doesn't say which language it heard.** With `voice.language = "auto"`, a short sentence can come out in the wrong language. If you speak one language, set it.
- `voice.words` works the same as with Whisper.

To compare, look at `twoface.log`: each line says how long it took to transcribe ("Heard (…, 1.2s to transcribe)"). If it's often more than about 2 seconds, or it gets your words wrong more than Whisper did, set `voice.engine = "whisper"` again. Or compare them side by side with `bench.bat` (next section).

### Which speech-to-text model suits my PC?

Double-click `bench.bat` (elsewhere: `.venv/bin/python -m twoface.bench`). It compares Whisper `small` (what TwoFace uses on the CPU now), Cohere Transcribe, Fluid Speech Pro, Qwen3-ASR and Phonon-2.5 on your voice and your PC, all on the CPU (Phonon-2.5 only once it's installed, see [Trying Phonon-2.5](#trying-phonon-25-instead-of-whisper); until then it's left out and the comparison says how to add it):

1. **The first time, it records you for a minute.** Talk like you do on stream: quick reactions, longer sentences, the names of your games and friends. It's saved as `bench-recording.wav`, and every later run reuses it, so each model hears exactly the same words.
2. **Run it again while your game and OBS are running.** That's the result that counts: it's what your stream would be like.

For each model it says how long a sentence takes, how long until chat would have your words, and how often it would fall behind (do the quicker, less accurate way, or skip sentences), the same as on stream. Then it lists what each model heard, sentence by sentence, so you can see which gets your words right. Results are also added to `bench-results.txt`. The models download the first time (Cohere about 520 MB, Fluid about 800 MB, Qwen3-ASR about 880 MB, Phonon-2.5 about 160 MB).

`bench.bat --record` records a new minute; `bench.bat --models small,cohere` compares only those (any Whisper model name, `cohere`, `fluid`, `qwen3` and `phonon`).

### Trying Phonon-2.5 instead of Whisper

`voice.engine = "phonon"` swaps Whisper for [Phonon-2.5](https://github.com/fermionresearch/phonon) from Fermion Research, a small, quick speech-to-text model: a compressed version of NVIDIA's Parakeet, about 15 times smaller than the original. Like Qwen3-ASR, it's a tryout until it's been compared on real streams.

- **25 languages, mostly European**: English, Spanish, French, German, Portuguese, Italian, Dutch, Polish, Russian, Ukrainian, Swedish, Danish, Finnish, Greek, Czech, Slovak, Hungarian, Romanian, Bulgarian, Croatian, Slovenian, Estonian, Latvian, Lithuanian and Maltese. (Fermion Research doesn't list them: these are the languages of the NVIDIA model it's made from.) **Not** Japanese, Korean, Chinese or Turkish: keep Whisper for those.
- **It works out the language of each sentence by itself**, even when `voice.language` names one: it can't be told which to listen for. If `voice.language` is a language it doesn't know, the control panel says so.
- **It needs a one-time install**, because it runs on PyTorch, a big download most people don't need. Close TwoFace, open a terminal in the TwoFace folder and run:

  Windows:
  ```
  .venv\Scripts\python.exe -m pip install fermion-research
  ```
  Mac with Apple silicon (M1 or newer):
  ```
  .venv/bin/python -m pip install "fermion-research[mlx]"
  ```
  Intel Mac (only with Python 3.11 or 3.12):
  ```
  .venv/bin/python -m pip install fermion-research
  ```
  Linux (the CPU build of PyTorch first, so pip doesn't fetch the much bigger graphics card one):
  ```
  .venv/bin/python -m pip install --no-deps torch --index-url https://download.pytorch.org/whl/cpu
  .venv/bin/python -m pip install fermion-research
  ```
  If you forget, the control panel shows the command for your PC. On a fresh Windows PC, if it then says `WinError 126`, install Microsoft's Visual C++ Redistributable (`vc_redist.x64.exe`).
- **Downloads about 160 MB the first time** into the `models/` folder.
- **On the CPU**, using at most 4 cores while `performance.game_first` is on, so your game and OBS keep the rest and the graphics card. (On a Mac with Apple silicon it runs on the Mac's graphics chip instead.) `voice.whisper_model` and `voice.device` don't apply to it.
- **Punctuation and capitals**, and `voice.words` works like with Whisper (Phonon-2.5 uses the first 25).

Compare it in `twoface.log` the same way as Qwen3-ASR, or side by side with Whisper using [`bench.bat`](#which-speech-to-text-model-suits-my-pc). The Phonon-2.5 model is © Fermion Research, released under [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) and based on NVIDIA's parakeet-tdt-0.6b-v3.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Panel says "can't reach OBS" | OBS must be open, with Tools → WebSocket Server Settings → Enable ticked, and the port and password in **Settings → OBS** must match. Fix them there, then click **Save & restart**. |
| Panel says "Claude Code isn't installed" | Do [step 2](#2-connect-it-to-your-claude-subscription), then open a **new** terminal (or restart your PC) and start TwoFace again. If it still can't find it, put the full path to `claude.exe` in **Settings → Advanced → Claude Code location** (`claude.cli_path`). |
| Panel says "isn't signed in" | Run `claude` in a terminal, sign in (or type `/login`), then restart TwoFace. Chat runs in demo mode until then. |
| Panel says "Stopped to protect your plan" | A plan limit is at 95% or more. Nothing is sent to Claude until it resets, and then chat switches back on by itself. Next time, use a lighter model or slow chat down. |
| Panel says Claude Code "is using an API key" or a cloud provider | Claude Code would bill that instead of your plan, so TwoFace won't use it. Run `claude`, type `/login`, choose your Claude subscription account, and remove any `ANTHROPIC_API_KEY` or `apiKeyHelper` you set up for Claude Code. |
| Panel warns "Usage credits are ON" | Turn them off at claude.ai → Settings → Usage if you want extra charges to be impossible. |
| Panel says your plan can't use a model | In **Settings → Claude**, pick `claude-sonnet-5-5` as the model, then click **Save & restart**. |
| (API account) "No Claude credentials found" or "credit balance is too low" | Sign in with `ant auth login` or set `api_key`, and add credits in the Claude Console under Billing. |
| Chat doesn't hear me | Check the level meter in the panel while you talk. Pick the right mic with `voice.mic`, or raise `voice.sensitivity` (try `1.5`–`2`). |
| Chat reacts to my keyboard or game sound | Lower `voice.sensitivity` (try `0.7`) and use headphones. |
| The overlay is blank in OBS | Is TwoFace still running? Right-click the Browser Source → Refresh. |
| The desktop icon does nothing | Wait a few seconds: the window opens once TwoFace has started. If it still doesn't, look in `twoface.log` in the TwoFace folder, or run `start.bat --console` to see what's wrong. |
| The desktop icon stopped working after moving the folder | Double-click `start.bat` in the new place; it updates the icon. |
| Port 8765 is already in use | Start with `--port 8790` and use that port in the URLs. |
| My game or OBS lags while TwoFace runs | See [Keeping your game smooth](#keeping-your-game-smooth). Check the control panel says Whisper is "on the CPU". |
| Chat gets my words wrong | Try `voice.engine = "cohere"` or `"fluid"`: they make fewer mistakes than Whisper (see [More accurate speech-to-text on the CPU](#more-accurate-speech-to-text-on-the-cpu)). With Whisper, check `voice.whisper_model` is `"auto"` (or `"small"` or bigger). Add names and game words to `voice.words`. If it cuts you off mid-sentence, raise `voice.pause_seconds` to `1.0`. With an NVIDIA graphics card to spare, [let Whisper use it](#faster-and-more-accurate-speech-to-text-with-an-nvidia-graphics-card): the most accurate model then runs quickly. |
| My words show up late, or some get skipped | Whisper is behind because the PC or graphics card is busy. It catches up by itself: it switches to a quicker, slightly less accurate way, and skips anything over 12 seconds late, so chat never answers something you said minutes ago. `twoface.log` says how late each line was ("Heard (… after you said it"). If it happens a lot, see the next row. |
| Whisper is slow | Use `voice.whisper_model = "base"` (or `"tiny"`), or let it use an NVIDIA graphics card (see above). If you only speak English, `voice.language = "English"` with `"base.en"` is fast and fairly accurate. |
| Chat hears the wrong language | Short sentences are hard to tell apart: set `voice.language` to the language you speak, or use a bigger `voice.whisper_model` (`small`). |

## For the curious

```
twoface/
  __main__.py    starts everything
  desktop.py     the desktop app: its own window, the desktop icon, no terminal
  director.py    decides when chat talks and spaces messages out like real typing
  brain.py       the Claude prompt, the API connection, and the demo-mode lines
  moods.py       chat moods and glazing: what Claude is told, and the free lines for each
  categories.py  what you're streaming: the game list and what chat is told about each
  emotes.py      emote pictures: downloads from Twitch, BTTV and 7TV, and your own uploads (kept in emotes/)
  updater.py     updates TwoFace from GitHub when it starts
  subscription.py  the subscription connection (runs Claude Code)
  viewers.py     generates the viewers (names, colours, badges, personalities)
  screen.py      screenshots from OBS or a monitor
  voice.py       mic → sentences → text with faster-whisper
  qwen3.py       the same with Qwen3-ASR (voice.engine = "qwen3")
  phonon.py      the same with Phonon-2.5 (voice.engine = "phonon")
  engines.py     the same with Cohere Transcribe and Fluid Speech Pro (voice.engine = "cohere", "fluid")
  bench.py       compares speech-to-text models on your voice and PC (bench.bat)
  server.py      the local web server for the overlay and the control panel
  static/        overlay.html, panel.html, dock.html (the chat dock inside OBS) and polls.html (the Polls dock)
macrodeck/        the Macro Deck 3 plugin: the TwoFace chat and controls widgets, and the control action (C#)
```

Command-line options: `--demo`, `--list-mics`, `--port N`, `--config path`, `--update`, `--no-update`, `--verbose`.
