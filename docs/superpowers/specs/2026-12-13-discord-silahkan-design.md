# Call the bot in with /silahkan: design

Date: 2026-12-13. Amends `2026-12-12-discord-friends-design.md` (everything there stands unless changed here).

## Why

The bot joined the streamer's voice channel automatically whenever they were in one. The streamer wants it to
come in only when they call it, so it isn't in every call they join.

## What changes

- **/silahkan** (a Discord slash command, typed in any text channel of a server the bot is on): the bot joins
  the voice channel of whoever typed it, if that's the streamer. Replies privately (ephemeral):
  "Listening in <channel>."
  - Not in a voice channel: "Join a voice channel first, then type /silahkan."
  - Listen on Discord is off in TwoFace: "Listen on Discord is off in TwoFace."
  - Someone else typed it: "Only <streamer's name> can call me in."
  - `discord.me` not set yet: whoever types /silahkan first becomes "you"; it's saved to `config.toml` like a
    quick setting. (The Settings picker still works, and "Not picked" resets it.)
- **/pulang**: the bot leaves the call (only the streamer). Reply: "Bye!"
- **No following.** The bot stays in the channel it was called to. It leaves by itself when the streamer leaves
  that channel, when Listen on Discord is switched off, or on /pulang. It doesn't come back until /silahkan again.
- **Status line:** with Listen on and the bot online but not called in:
  "Discord: ready: type /silahkan in Discord". (Replaces "waiting for you to join" and "pick yourself".)
- **Registering:** the commands are registered for each server the bot is on when it connects (and when it's
  added to a new one), so they show up straight away rather than after Discord's global delay.
- **README:** the bot must be added with both **bot** and **applications.commands** ticked; re-adding it to the
  server with both is harmless. Steps use /silahkan and /pulang.

## Approaches

- **Slash commands (picked).** Discord shows them in its command menu, says who typed them, and lets the bot
  answer privately. Needs the applications.commands permission.
- A text message the bot reads ("!silahkan"): needs the privileged Message Content intent turned on in the
  Developer Portal, and the bot would see every message in the server. Not picked.

## Constraints

- py-cord `discord.Bot(auto_sync_commands=False)`; commands registered per server with
  `register_commands(guild_id=...)` on ready and on guild join.
- Replies within Discord's 3 s: `ctx.defer(ephemeral=True)` first, then `ctx.respond(..., ephemeral=True)`.
- Everything else from the original design stands: streamer's audio ignored, friends' lines after the
  streamer's, errors become the status line.
