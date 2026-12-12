# Call the Bot in with /silahkan: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Discord bot joins only when the streamer types /silahkan, and leaves on /pulang.

**Architecture:** `DiscordCall` switches from `discord.Client` to `discord.Bot` with two slash commands registered
per server. A "called in" channel replaces following: `_sync` keeps the bot in that channel while the streamer
is in it. `__main__` passes a `remember_me` callback that saves the first caller's ID.

**Tech Stack:** py-cord (pinned master), pytest with the fake py-cord in `tests/test_discord_call.py`.

**Spec:** `docs/superpowers/specs/2026-12-13-discord-silahkan-design.md`

## Global Constraints

- Reply copy exactly as in the spec. Status when ready: `Discord: ready: type /silahkan in Discord`.
- `discord.Bot(intents=discord.Intents.default(), loop=..., auto_sync_commands=False)`.
- Every reply ephemeral; `ctx.defer(ephemeral=True)` before anything slow.

## Review Focus

1. /silahkan from a friend while the streamer is set: refused, bot doesn't move. Test in Task 1.
2. Streamer leaves the called-in channel: bot leaves and stays out when they join another one. Test in Task 1.
3. Listen switched off then on: the bot does not rejoin until /silahkan again. Test in Task 1.

---

### Task 1: /silahkan and /pulang

**Files:**
- Modify: `twoface/discord_call.py`, `twoface/__main__.py`, `twoface/settings.py` (help text of `discord.me`), `README.md`
- Test: `tests/test_discord_call.py`

**Interfaces:**
- `DiscordCall(cfg, director, get_transcriber, remember_me: Callable[[str], None] | None = None)`.
- `async DiscordCall.silahkan(ctx) -> None`, `async DiscordCall.pulang(ctx) -> None` (the command bodies;
  the registered commands call them). `ctx.author` (member with `.id`, `.voice.channel`), `ctx.defer`, `ctx.respond`.
- `DiscordCall._called: int | None` (channel ID called into). Cleared on /pulang, listen off, the streamer leaving it.
- Status `READY = "Discord: ready: type /silahkan in Discord"`.

- [ ] **Step 1: Update the fake py-cord** (`Bot` with `slash_command(name=..., description=...)` decorator storing
  callbacks and `register_commands(guild_id=...)` recording IDs) **and the existing follow tests** to call
  `/silahkan` first. Write the new tests:

```python
async def test_ready_until_called(cfg, world):            # you in A, listen on -> no connect; status READY; commands registered for guild 1
async def test_silahkan_joins_your_channel(cfg, world):   # ctx.author = you in A -> connect(A); reply "Listening in 🔮 Public Jaccuzi."
async def test_silahkan_not_in_voice(cfg, world):         # reply "Join a voice channel first, then type /silahkan."; no connect
async def test_silahkan_from_a_friend(cfg, world):        # reply "Only Jeki can call me in."; no connect
async def test_first_caller_becomes_you(cfg, world):      # me "" -> /silahkan by ME: remember_me(str(ME)) called, cfg.discord.me set, joined
async def test_listen_off_says_so(cfg, world):            # listen off -> reply "Listen on Discord is off in TwoFace."
async def test_pulang_leaves(cfg, world):                 # after /silahkan, /pulang -> disconnected, reply "Bye!", status READY
async def test_leaves_when_you_leave_and_stays_out(cfg, world):  # you move A -> B: bot leaves, no connect to B, status READY
async def test_switch_off_on_needs_silahkan_again(cfg, world):
```

- [ ] **Step 2: Run** `pytest tests/test_discord_call.py -v`, expect the new tests FAIL.
- [ ] **Step 3: Implement.** Remove the following-you logic from `_follow` (rename `_stay`), add the commands,
  `remember_me` wiring in `__main__` (sets `cfg.discord.me` and queues it on `hub.saver`), help text for
  `discord.me` ("Set by typing /silahkan in Discord the first time…"), README steps.
- [ ] **Step 4: Run** `pytest -q`, expect all PASS. Smoke-test against real py-cord (Bot builds, commands register
  on the object, bad token path).
- [ ] **Step 5: Commit** `git commit -m "Discord: the bot joins only when you type /silahkan"`
