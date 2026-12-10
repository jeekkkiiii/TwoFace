# TwoFace Plus: design

Date: 2026-12-10
Status: waiting for the owner's approval

## Why

TwoFace (v1) writes its fake stream chat only with Claude. TwoFace Plus is a second version for streamers who
pay for a different AI, or for none. On first launch they pick which AI writes their chat: their own Claude,
ChatGPT, Grok or Gemini account, or a free local model on their own graphics card. They sign in once, and it
remembers. Other streamers download it and use it with **their own** accounts.

v1 stays exactly as it is, in its own repo.

## Goals

- A **sign-in screen** before the app, with six choices: Claude, ChatGPT, Grok, Gemini, Local, and
  "Try it without an account" (v1's demo mode).
- Claude, ChatGPT, Grok and Gemini: the streamer signs in to their own account through **that company's own
  sign-in**. TwoFace then writes chat with that service.
- Local: a **setup wizard** that installs Ollama and a Qwen vision model, sized to the streamer's graphics card.
  It runs only when Local isn't set up already.
- **Remembered**: on the next launch, TwoFace skips the sign-in screen and goes straight to chat.
- A **Log out** button in the control panel. It forgets the choice and goes back to the sign-in screen.
- A **model picker** for every service, e.g. Claude: Opus / Sonnet / Haiku.
- Everything else works as in v1: screen capture, voice, viewers, moods, emotes, overlay, dock, updates.

## Non-goals

- Pay-per-use API keys for any service. (v1 has them for Claude. TwoFace Plus is about subscriptions and local.)
- Switching to a different AI automatically when one fails mid-stream.
- Any change to v1.

## Anti-goals (would make it a failure even if it works)

- **A surprise bill.** TwoFace Plus only uses what a plan already includes. If a service's app is set up to
  bill an API key or pay-per-use account, TwoFace refuses to use it and says how to fix it.
- **TwoFace handling passwords or tokens.** Sign-in always happens in the company's own app or web page.
  TwoFace never reads, stores or sends a login.
- **Pretending to be another company's app.** TwoFace runs each company's official command-line app,
  unmodified, the way v1 runs Claude Code. It never reuses their sign-in to call the service itself.
- **A local model quietly wrecking the stream.** The game and the AI share the graphics card. The wizard
  says so plainly and picks a model size that leaves room.

## Constraints

- Each consumer subscription can only be used from another app through the company's own command-line app:
  - Claude: Claude Code (`claude`), as v1 does today.
  - ChatGPT (Plus, Pro, Business): OpenAI's Codex CLI (`codex`), signed in "with ChatGPT".
  - Gemini: Google's Gemini CLI (`gemini`), signed in with a Google account. This works with a **free** Google
    account, with daily limits.
  - Grok (SuperGrok, X Premium+): xAI's Grok Build CLI (`grok`). It's the newest and least documented, so it's
    labelled **experimental**. xAI checks the subscription per request, and has reportedly answered
    "no active subscription" right after a sign-in that worked.
- **Usage limits:** only Claude Code reports how close a plan is to its limits. Claude keeps v1's guard: it
  stops at 95% and starts again after the reset. The others are only known to be at a limit when a request
  fails. TwoFace then pauses that service, uses `chat.when_stopped` (canned lines or silence), and tries again
  at the reset time if the service gives one, otherwise every 15 minutes.
- **Screenshots:** chat reacts to the screen, so each service needs image input from its command-line app.
  Codex documents `-i <image>`. For Gemini CLI and Grok Build it wasn't confirmed. The builder verifies this.
  If a service can't take an image, it runs in voice-and-chat-only mode, and the sign-in tile and panel say
  "can't see your screen".
- **Speed:** chat replies to the streamer within a few seconds. v1 keeps the next Claude Code started and
  waiting. Do the same for any app that can take its message on standard input after starting. Otherwise,
  start it per batch and accept the extra second or two.
- **Updates:** TwoFace Plus updates itself from `jeekkkiiii/TwoFace-Plus`, not from v1's repo.
- **Running both at once:** TwoFace Plus uses its own default port (**8766**), so a streamer can have v1 and
  Plus installed side by side. Otherwise "already running" would open the wrong app's window.
- **The first release is Windows only.** The README says "Windows only for now". The code keeps v1's Mac and
  Linux paths where they already exist (e.g. `start.sh`), but the installers, sign-in terminals and graphics
  card check are built and tested for Windows. Mac and Linux are a later release.

## Approaches considered

1. **Run each company's own command-line app (chosen).** This is the only supported way to use a consumer
   subscription from another app, and v1 already does it for Claude. Local talks to Ollama directly.
2. **TwoFace signs in to each service itself**, reusing the official apps' sign-in. Rejected: it impersonates
   their apps, breaks their terms, and breaks whenever they change their sign-in.
3. **API keys for every service.** Rejected: billed per use, which is exactly what the streamer asked to avoid.

## Decided with the streamer (the repo owner)

- Name: **TwoFace Plus**. Repo: **`jeekkkiiii/TwoFace-Plus`**, public. The owner creates it empty. The builder
  attaches it to the session, pushes v1's full history to it, and does all the work there. v1 fixes are merged
  in later by adding v1 as a second remote. Nothing is pushed to v1's repo.
- Audience: other streamers download it and use their own accounts.
- The six choices above. Demo mode stays as the sixth choice.
- **Log out** returns to the sign-in screen and forgets the choice. It does **not** sign out of the company's
  own app, because streamers may use Claude Code or Codex for other things. Each service's tile shows
  "Signed in as …" with a **Use a different account** link, which signs out of that app and signs in again.
- Local uses **Qwen3-VL**: 8B on cards with enough free memory, 4B otherwise.
- **Model picker** for every service.
- **Extra paid usage (ChatGPT, Gemini, Grok):** some plans can keep going past a limit and charge for it, and
  TwoFace can't see that. The first time a streamer picks one of these, a **one-time warning** says: "If your
  plan lets you buy extra usage, turn that off, or TwoFace could use it". It links to that service's setting,
  and continuing needs **I understand**. That's saved in `account.json`, per service. Where an app does report
  paid usage, TwoFace stops automatically, as v1 does for Claude.
- **Windows first**: see Constraints.

## The design

### Package layout

Keep the Python package name `twoface` to keep the diff from v1 small. All user-facing text says
"TwoFace Plus". v1's `ClaudeBrain` (API key) and `SubscriptionBrain` become a set of **providers** with one
shape. A provider is what the director already calls a brain: `generate()`, `status`, `usage`, `name`,
`billing`, `streams`, `cooling_down`, `auth_failed`, `close()`.

```
twoface/providers/
  base.py      shared: the system prompt, the reply parser (LineFeed), limit pauses, refusing API-key setups
  claude.py    v1's SubscriptionBrain, moved here
  chatgpt.py   runs `codex exec`
  gemini.py    runs `gemini -p`
  grok.py      runs `grok` (experimental)
  local.py     talks to Ollama over HTTP
  demo.py      v1's DemoBrain
  setup.py     per provider: is the app installed, the install step, sign-in and status checks, model list
```

v1's API-key path (`connection = "api"`) is removed.

### Startup

1. The web server starts as in v1, with no chat writer chosen yet.
2. If `account.json` names a provider and it still checks out (installed and signed in, or Ollama running
   with the model), chat starts. The window opens on the control panel.
3. Otherwise the window opens on **`/welcome`**, the sign-in screen. The overlay stays quiet until a choice
   is made.

The director already swaps its brain at runtime (v1 falls back to demo mode). That becomes a proper
`set_provider()`, used by sign-in, Log out and the model picker.

### Sign-in screen (`/welcome`)

```
┌──────────────────────────────────────────────────────┐
│          How do you want to run TwoFace Plus?        │
│                                                      │
│  [ Claude ]   Pro, Max or Ultra plan                 │
│  [ ChatGPT ]  Plus, Pro or Business plan             │
│  [ Gemini ]   Free with a Google account, or AI Pro  │
│  [ Grok ]     SuperGrok or X Premium+ · experimental │
│  [ Local ]    Free · runs on your graphics card      │
│                                                      │
│  Try it without an account (demo)                    │
└──────────────────────────────────────────────────────┘
```

When a tile is clicked:

1. **Not installed:** "TwoFace Plus needs <app> to use your <service> plan."
   - An **Install** button runs the company's official installer in a visible terminal window, so the
     streamer sees what runs.
   - The install command is shown with a copy button.
   - **Check again** re-runs the check.
   - If the app needs Node.js and it's missing, that's the first step.
2. **Not signed in:** a **Sign in** button runs the app's own sign-in, which opens the company's page in the
   browser. If that sign-in only works interactively, it opens in a visible terminal window. The screen then
   checks every few seconds until it sees the streamer is signed in, with a Cancel button.
3. **Signed in the wrong way** (an API key or pay-per-use account): explain, and give the fix, e.g. "Run
   `codex logout`, then sign in with ChatGPT". This is the same rule as v1's Claude check.
4. **Signed in:** show "Signed in as …" if the app reports it, save the choice, and go to the control panel.

### Each service

The builder verifies the exact commands and flags against the current version of each app, and records the
versions tested in the README.

| | Claude | ChatGPT | Gemini | Grok | Local |
|---|---|---|---|---|---|
| App | `claude` | `codex` | `gemini` | `grok` | Ollama |
| Sign in | `claude` then `/login` (v1) | `codex login` | first run of `gemini`, "Login with Google" | `grok login` | none |
| Check | v1's account check | `codex login status` | cached Google credential present | `grok` auth status | `GET /api/tags` |
| Refuse if | API key or Console (v1) | signed in with an API key | `GEMINI_API_KEY` / Vertex in use | `XAI_API_KEY` set | none |
| Remove from the app's environment | `ANTHROPIC_API_KEY`… (v1) | `OPENAI_API_KEY` | `GEMINI_API_KEY`, `GOOGLE_API_KEY` | `XAI_API_KEY` | none |
| Limits | v1 guard (95%) | pause when hit | pause when hit | pause when hit | none |

For every service's app:

- Run it in an empty temp folder, as v1 does.
- Give it no tools, no file access and no saved history, where the app allows it.
- Give it the same system prompt and per-batch text as v1.
- Pass the screenshot as a temp JPEG file, or inline where the app takes that.
- Read the reply as it streams (`name: message` lines) where the app can stream.

### Model picker

The picker is in the control panel's settings, under the active service. The choice is saved per service in
`account.json` and used from the next batch, with no restart.

- **Claude:** Opus, Sonnet, Haiku (`claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`). Default Opus,
  as v1.
- **ChatGPT, Gemini, Grok:** the list comes from the app itself where it can list its models. Otherwise it's
  a short built-in list kept in `setup.py`, plus **Other…** for typing any model name. Each defaults to that
  service's main model, with a one-line hint on which ones use less of the plan.
- **Local:** the vision models installed in Ollama, plus **Download another** (Qwen3-VL 4B / 8B, Gemma 3,
  shown with sizes).

If the service rejects a model ("unknown model", "not on your plan"), the panel says so and suggests the
default.

### Local setup wizard

It opens when Local is chosen and isn't set up yet. "Set up" means Ollama answers and the chosen model is
installed. Steps:

1. **Your graphics card.** Read the name and memory (`nvidia-smi` on NVIDIA).
   - 10 GB free or more: recommend `qwen3-vl:8b` (about 6 GB).
   - Less: recommend `qwen3-vl:4b` (about 3.5 GB).
   - No NVIDIA card: warn that it will be slow on the CPU, and allow it anyway.
   - Always say plainly: "Your game, OBS and the AI share this card. Heavy games may stutter. Best for light
     games or a second PC."
2. **Install Ollama.** Skip this if it's already installed. Otherwise use the official installer, run
   visibly after the streamer clicks Install.
3. **Start Ollama.** Start it if it isn't running, then wait for it to answer.
4. **Download the model**, with a progress bar (Ollama's pull progress). It can be cancelled and resumed.
5. **Test.** Send one sample screenshot and show three chat lines with how long they took. The streamer can
   go back and pick the smaller model.
6. **Done.** Save the choice and go to the control panel.

Ollama address: `http://localhost:11434` by default, settable for a second PC.

### Saved choice: `account.json`

```json
{ "provider": "chatgpt",
  "models": { "claude": "claude-opus-5-5", "chatgpt": "…", "local": "qwen3-vl:8b" },
  "ollama_url": "http://localhost:11434",
  "extra_usage_warning_ok": ["chatgpt"] }
```

- Next to `config.toml`, and added to the updater's keep-list.
- It holds **no** logins. Each company's app keeps its own.

### Log out

The control panel header shows "Chat by ChatGPT · <model> · **Log out**". Log out:

- stops chat writing and clears `provider` from `account.json`,
- keeps the per-service model choices,
- sends the window to `/welcome`.

The OBS overlay stays connected and goes quiet until a new choice is made.

### Panel changes

- The header shows the service and model, with Log out.
- The usage area shows plan limits for Claude (as v1). For the others it shows "paused: limit reached,
  trying again at …" when paused.
- v1's Claude-specific wording ("Claude Code isn't installed" and so on) becomes per service.

### README and updates

- New README for TwoFace Plus: what it is, the six choices, the steps for each service, the Local wizard,
  the limits behaviour, troubleshooting per service.
- It says each streamer must use their own account, and links each company's terms.
- `updates.repo = "jeekkkiiii/TwoFace-Plus"`, `server.port = 8766`.
- The desktop shortcut and window title say "TwoFace Plus".

## Calls made by the designer (not discussed with the owner)

- **Image input through a file tool.** If an app can only see an image by reading a file (e.g. Gemini's
  `@file`), allow that one read-only file tool, limited to the empty temp folder that holds only the
  screenshot. Every other tool stays off. If even that isn't possible, that service runs voice-only.
- **A service that turns out unusable** (no non-interactive mode, needs an API key, its terms forbid it):
  its tile stays on the sign-in screen, greyed out, with a one-line reason ("Grok can't be used this way
  yet"). The release goes ahead with the other services.
- **Sign-in lost mid-stream** (expired login, or Grok's "no active subscription"): retry once after 30
  seconds, because Grok's error is reportedly sometimes temporary. If it still fails, use `chat.when_stopped`
  (canned lines or silence, as for limits) and show "Sign in again" in the panel, which opens that service's
  sign-in. Never jump to `/welcome` on its own during a stream.

## Left to the builder

- Exact command-line flags for each app, verified against current versions.
- Whether each app can stay started and waiting (as v1 does with Claude Code).
- The built-in model lists for ChatGPT, Gemini and Grok.
- Tests: v1 has none. Add tests for the reply parsing, `account.json`, the sign-in state machine, and each
  provider against a fake command-line app (a small script that prints canned output). No real accounts in
  tests.
