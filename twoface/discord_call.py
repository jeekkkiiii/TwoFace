"""Your friends in a Discord voice channel: a bot you made joins your voice channel when you type /silahkan in
Discord (and leaves on /pulang), hears each person separately (Discord says whose audio it is), and hands each
friend's lines to the speech-to-text engine, after yours.

Uses py-cord, installed the first time you turn Listen on Discord on (see install_pycord)."""

from __future__ import annotations

import asyncio
import importlib.metadata
import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from functools import partial
from typing import Callable

log = logging.getLogger("twoface.discord")

RATE = 48000  # Discord's audio decodes to 48 kHz, 2 channels, 16-bit
BYTES_PER_SECOND = RATE * 2 * 2
SHORTEST = 0.4  # seconds: shorter lines (a cough, a click) are dropped
LONGEST = 15.0  # someone talking non-stop is cut into lines this long


def to_16k_mono(pcm: bytes):
    """Discord audio (48 kHz stereo int16) as the engines want it: 16 kHz mono float32."""
    import numpy as np

    usable = len(pcm) // 4 * 4
    samples = np.frombuffer(pcm[:usable], dtype=np.int16).reshape(-1, 2)
    mono = samples.mean(axis=1) / 32768.0
    mono = mono[: len(mono) // 3 * 3].reshape(-1, 3).mean(axis=1)  # each 3 samples averaged: 48 kHz -> 16 kHz
    return mono.astype(np.float32)


@dataclass
class CallLine:
    user_id: int
    name: str
    audio: object  # 16 kHz mono float32 (numpy)
    ended: float


class _Open:
    __slots__ = ("name", "pcm", "last")

    def __init__(self, name: str, now: float):
        self.name = name
        self.pcm = bytearray()
        self.last = now


class LineCutter:
    """Cuts each person's call audio into lines. Discord sends nothing while someone is quiet, so a line ends when
    their audio stops for `pause` seconds. `ignore`: account IDs never heard (you, the bot); can be replaced."""

    def __init__(self, pause: float, ignore: set[int]):
        self.pause = max(0.2, float(pause))
        self.ignore = set(ignore)
        self._open: dict[int, _Open] = {}

    def feed(self, user_id: int, name: str, pcm: bytes, now: float) -> list[CallLine]:
        """20 ms of someone's audio. Returns a line when they've talked non-stop for LONGEST seconds."""
        if user_id in self.ignore or not pcm:
            return []
        line = self._open.get(user_id)
        if line is None:
            line = self._open[user_id] = _Open(name, now)
        line.name, line.last = name, now
        line.pcm += pcm
        if len(line.pcm) >= LONGEST * BYTES_PER_SECOND:
            return self._finish(self._open.pop(user_id), user_id)
        return []

    def due(self, now: float) -> list[CallLine]:
        """Lines of people who stopped talking `pause` seconds ago."""
        out: list[CallLine] = []
        for user_id in [u for u, line in self._open.items() if now - line.last >= self.pause]:
            out += self._finish(self._open.pop(user_id), user_id)
        return out

    def flush(self) -> list[CallLine]:
        out: list[CallLine] = []
        for user_id in list(self._open):
            out += self._finish(self._open.pop(user_id), user_id)
        return out

    def _finish(self, line: _Open, user_id: int) -> list[CallLine]:
        if user_id in self.ignore or len(line.pcm) < SHORTEST * BYTES_PER_SECOND:
            return []
        return [CallLine(user_id, line.name, to_16k_mono(bytes(line.pcm)), line.last)]


# ---- installing py-cord ------------------------------------------------------------------------------------------

# py-cord's voice receive works with Discord's encrypted calls only since a fix merged on 7 December 2026 that isn't
# in a release yet, so TwoFace installs that exact commit. When a release has it, this becomes a normal requirement.
PYCORD_COMMIT = "f13dcd017ec5c8773145e396536bd958c410ef3b"
PYCORD_VERSION = "2.9.0.dev0"  # the version it's installed under (a download from GitHub has none of its own)
PYCORD_URL = f"https://github.com/Pycord-Development/pycord/archive/{PYCORD_COMMIT}.zip"
PYCORD_EXTRAS = ["PyNaCl>=1.6.2,<1.7", "davey>=0.1.4,<0.2"]


def pycord_ready() -> bool:
    try:
        return importlib.metadata.version("py-cord") == PYCORD_VERSION
    except importlib.metadata.PackageNotFoundError:
        return False


def install_pycord() -> None:
    """Installs py-cord and its voice parts (blocking: run it on a thread). --no-deps, so pip never touches a
    package TwoFace has already loaded (aiohttp is new enough through requirements.txt)."""
    python = sys.executable
    if python.lower().endswith("pythonw.exe"):  # the desktop window runs without a console
        python = python[:-len("pythonw.exe")] + "python.exe"
    env = dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION=PYCORD_VERSION)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for args in ([*PYCORD_EXTRAS], ["--no-deps", f"py-cord @ {PYCORD_URL}"]):
        done = subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", *args],
                              env=env, capture_output=True, text=True, creationflags=flags)
        if done.returncode != 0:
            last = (done.stderr or done.stdout or "").strip().splitlines()
            raise RuntimeError("couldn't install Discord support: " + (last[-1] if last else "pip failed"))
    importlib.invalidate_caches()


# ---- the call ----------------------------------------------------------------------------------------------------

OFF = "Discord: off"
NO_TOKEN = "Discord: not set up: add a bot token in Settings → Discord"
INSTALLING = "Discord: installing Discord support (once)..."
READY = "Discord: ready: type /silahkan in Discord"
NO_COMMANDS = ("Discord: online, but Discord refused /silahkan: add the bot to your server again with "
               "\"applications.commands\" ticked (see the README)")
BAD_TOKEN = "Discord: Discord didn't accept the bot token"
CONNECTING = "Discord: connecting..."
RETRY = (5, 15, 60)  # seconds before logging in again after losing Discord


class DiscordCall:
    """The bot: logs in with your token and waits. /silahkan from you (discord.me; whoever types it first becomes
    you) brings it into your voice channel, where it hands each friend's lines to the speech-to-text engine. It
    leaves on /pulang, when you leave that channel or when Listen on Discord goes off, and only comes back on
    /silahkan. Everything that goes wrong becomes `status`; chat carries on.

    `remember_me(id)`: saves the first /silahkan caller as discord.me in config.toml."""

    def __init__(self, cfg, director, get_transcriber: Callable, remember_me: Callable[[str], None] | None = None):
        self.cfg = cfg
        self.director = director
        self.get_transcriber = get_transcriber
        self.remember_me = remember_me
        self.status = OFF
        self._called: int | None = None  # the voice channel /silahkan called the bot into
        self._commands_refused = False  # Discord wouldn't take /silahkan (bot added without applications.commands)
        self._client = None
        self._client_task: asyncio.Task | None = None
        self._token = ""  # the token the client logged in with
        self._ready: asyncio.Event | None = None
        self._bad_token = ""  # a token Discord refused: not tried again until it changes
        self._vc = None
        self._names: dict[int, str] = {}
        self._lock = threading.Lock()  # the cutter is fed from py-cord's thread
        self._cutter = LineCutter(float(cfg.voice.pause_seconds), set())
        self._pump: asyncio.Task | None = None
        self._busy = False
        self._again = False
        self._failures = 0
        self._retry: asyncio.TimerHandle | None = None
        self._stopping = False

    # ---- what TwoFace calls ----------------------------------------------------------------------------------

    def settings_changed(self) -> None:
        """Listen, token or "you" changed (or someone moved in Discord): catch up, in the background."""
        try:
            asyncio.get_running_loop().create_task(self.settings_changed_async())
        except RuntimeError:  # no running loop (TwoFace is stopping)
            pass

    async def settings_changed_async(self) -> None:
        if self._busy:
            self._again = True  # one more round once the current one is done
            return
        self._busy = True
        try:
            while True:
                self._again = False
                try:
                    await self._sync()
                except Exception as e:  # noqa: BLE001  (anything from py-cord: chat must carry on)
                    log.exception("Discord")
                    self.status = f"Discord: stopped: {e}"
                if not self._again or self._stopping:
                    break
        finally:
            self._busy = False

    async def people(self) -> list[dict]:
        """Everyone (but bots) in the voice channels the bot can see, for picking yourself in Settings."""
        token = str(self.cfg.discord.token or "").strip()
        if not token or token == self._bad_token or not pycord_ready():
            return []
        try:
            if not await self._login(token):
                return []
        except Exception:  # noqa: BLE001
            log.exception("Discord: listing who's in voice")
            return []
        out = []
        for channel in self._voice_channels():
            for m in channel.members:
                if not getattr(m, "bot", False):
                    out.append({"id": str(m.id), "name": _name(m), "channel": str(channel.name)})
        return out

    async def silahkan(self, ctx) -> None:
        """Someone typed /silahkan: join their voice channel if they're you."""
        await ctx.defer(ephemeral=True)
        author = ctx.author
        if not self.cfg.discord.listen:
            await ctx.respond("Listen on Discord is off in TwoFace.", ephemeral=True)
            return
        me = str(self.cfg.discord.me or "").strip()
        if me and str(author.id) != me:
            await ctx.respond(f"Only {self._name_of(int(me), ctx)} can call me in.", ephemeral=True)
            return
        channel = getattr(getattr(author, "voice", None), "channel", None)
        if channel is None:
            await ctx.respond("Join a voice channel first, then type /silahkan.", ephemeral=True)
            return
        if not me:
            self.cfg.discord.me = str(author.id)
            if self.remember_me is not None:
                self.remember_me(str(author.id))
        self._called = channel.id
        await self._catch_up()
        vc = self._vc
        if vc is not None and vc.is_connected() and vc.channel.id == channel.id:
            await ctx.respond(f"Listening in {channel.name}.", ephemeral=True)
        else:
            await ctx.respond("Couldn't join: " + self.status.removeprefix("Discord: "), ephemeral=True)

    async def pulang(self, ctx) -> None:
        """Someone typed /pulang: leave the call if they're you."""
        await ctx.defer(ephemeral=True)
        me = str(self.cfg.discord.me or "").strip()
        if me and str(ctx.author.id) != me:
            await ctx.respond(f"Only {self._name_of(int(me), ctx)} can send me away.", ephemeral=True)
            return
        self._called = None
        await self._catch_up()
        await ctx.respond("Bye!", ephemeral=True)

    async def _catch_up(self) -> None:
        """settings_changed_async, waiting for a round already running to finish too."""
        await self.settings_changed_async()
        for _ in range(300):
            if not self._busy:
                return
            await asyncio.sleep(0.05)

    async def stop(self) -> None:
        self._stopping = True
        if self._retry is not None:
            self._retry.cancel()
        await self._logout()

    # ---- keeping up with settings and Discord ---------------------------------------------------------------

    async def _sync(self) -> None:
        d = self.cfg.discord
        if self._stopping:
            return
        if not d.listen:
            self._called = None  # back on, it waits for /silahkan again
            await self._leave()
            self.status = OFF
            return
        token = str(d.token or "").strip()
        if not token:
            await self._logout()
            self.status = NO_TOKEN
            return
        if token == self._bad_token:
            self.status = BAD_TOKEN
            return
        if not pycord_ready():
            self.status = INSTALLING
            await asyncio.to_thread(install_pycord)
            if not pycord_ready():
                raise RuntimeError("Discord support didn't install: restart TwoFace and try again")
        if not await self._login(token):
            return
        await self._stay()

    async def _login(self, token: str) -> bool:
        """Logged in with this token (logging in now if needed). False, with `status` set, if Discord said no."""
        if self._client is not None and self._token == token and self._client_task and not self._client_task.done():
            if self._ready is not None and not self._ready.is_set():
                await asyncio.wait_for(self._ready.wait(), 30)
            return True
        await self._logout()
        import discord

        self.status = CONNECTING
        client = discord.Bot(intents=discord.Intents.default(), loop=asyncio.get_running_loop(),
                             auto_sync_commands=False)
        ready = asyncio.Event()

        async def silahkan(ctx):
            await self.silahkan(ctx)

        async def pulang(ctx):
            await self.pulang(ctx)

        client.slash_command(name="silahkan", description="TwoFace joins your voice channel and hears your friends")(
            silahkan)
        client.slash_command(name="pulang", description="TwoFace leaves the voice channel")(pulang)

        async def add_commands():
            # Registered on each server the bot is on, so they show up straight away (global ones take an hour).
            try:
                await client.sync_commands(guild_ids=[g.id for g in client.guilds])
                self._commands_refused = False
            except Exception as e:  # noqa: BLE001  (Forbidden: added without applications.commands)
                log.warning("Discord didn't take /silahkan: %s", e)
                self._commands_refused = True
            self.settings_changed()

        @client.event
        async def on_ready():
            ready.set()
            await add_commands()

        @client.event
        async def on_guild_join(guild):
            await add_commands()

        @client.event
        async def on_voice_state_update(member, before, after):
            if not getattr(member, "bot", False) or member.id == getattr(client.user, "id", None):
                self.settings_changed()

        self._client, self._token, self._ready = client, token, ready
        task = asyncio.create_task(self._run_client(client, token))
        self._client_task = task
        waiter = asyncio.create_task(ready.wait())
        try:
            done, _ = await asyncio.wait({task, waiter}, timeout=30, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiter.cancel()
        if task in done:
            return False  # _run_client set the status
        if not ready.is_set():
            raise RuntimeError("Discord didn't answer in 30 seconds")
        self._failures = 0
        if self._pump is None or self._pump.done():
            self._pump = asyncio.create_task(self._pump_lines())
        return True

    async def _run_client(self, client, token: str) -> None:
        import discord

        try:
            await client.start(token)
        except discord.LoginFailure:
            self._bad_token = token
            self.status = BAD_TOKEN
            log.warning("Discord didn't accept the bot token.")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("Lost Discord: %s", e)
            if self._client is client and not self._stopping:
                delay = RETRY[min(self._failures, len(RETRY) - 1)]
                self._failures += 1
                self.status = f"Discord: lost the connection ({e}); trying again in {delay} s"
                self._retry = asyncio.get_running_loop().call_later(delay, self.settings_changed)
        finally:
            if self._client is client:
                self._client, self._token, self._vc = None, "", None
            if not client.is_closed():
                try:
                    await client.close()
                except Exception:  # noqa: BLE001
                    pass

    def _voice_channels(self) -> list:
        client = self._client
        if client is None:
            return []
        return [c for g in list(getattr(client, "guilds", []) or []) for c in list(g.voice_channels)]

    async def _stay(self) -> None:
        """In the channel /silahkan called the bot into while you're in it; otherwise out, waiting."""
        me = str(self.cfg.discord.me or "").strip()
        mine = None
        if self._called is not None and me:
            mine = next((c for c in self._voice_channels() if c.id == self._called), None)
            if mine is not None and not any(m.id == int(me) for m in mine.members):
                mine = None  # you left it: the bot goes too, until the next /silahkan
        if mine is None:
            self._called = None
            await self._leave()
            self.status = NO_COMMANDS if self._commands_refused else READY
            return
        me = int(me)
        bot_id = getattr(self._client.user, "id", None)
        with self._lock:
            self._cutter.ignore = {me} | ({bot_id} if bot_id is not None else set())
        vc = self._vc
        if vc is not None and vc.is_connected() and vc.channel.id != mine.id:
            await self._leave()  # called into another channel (maybe on another server): leave, then join
            vc = None
        if vc is None or not vc.is_connected():
            # Dropped by Discord, or py-cord still holds an old connection on this server: close it first.
            for old in (vc, getattr(getattr(mine, "guild", None), "voice_client", None)):
                if old is not None:
                    try:
                        await old.disconnect(force=True)
                    except Exception:  # noqa: BLE001
                        pass
            try:
                self._vc = vc = await mine.connect()
            except Exception:
                self._called = None  # not tried again until the next /silahkan
                raise
            vc.start_recording(self._make_sink())
        others = [_name(m) for m in mine.members if m.id != me and not getattr(m, "bot", False)]
        self._names = {m.id: _name(m) for m in mine.members}
        self.status = f"Discord: in {mine.name} · " + (f"hearing {', '.join(others)}" if others
                                                       else "nobody else here yet")

    def _name_of(self, user_id: int, ctx) -> str:
        """Your name on Discord, for "Only Jeki can call me in"."""
        guild = getattr(ctx, "guild", None)
        member = guild.get_member(user_id) if guild is not None and hasattr(guild, "get_member") else None
        if member is None:
            member = next((m for c in self._voice_channels() for m in c.members if m.id == user_id), None)
        return _name(member) if member is not None else "the streamer"

    async def _leave(self) -> None:
        vc, self._vc = self._vc, None
        with self._lock:
            self._cutter.flush()  # what was being said is dropped, not sent on
        if vc is None:
            return
        try:
            if vc.is_recording():
                vc.stop_recording()
        except Exception:  # noqa: BLE001
            pass
        try:
            await vc.disconnect(force=True)
        except Exception:  # noqa: BLE001
            log.debug("Discord: leaving the call", exc_info=True)

    async def _logout(self) -> None:
        await self._leave()
        client, task = self._client, self._client_task
        self._client, self._client_task, self._token, self._ready = None, None, "", None
        if client is not None:
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass
        if task is not None and not task.done():
            task.cancel()
        if self._pump is not None:
            self._pump.cancel()
            self._pump = None

    # ---- audio -----------------------------------------------------------------------------------------------

    def _make_sink(self):
        import discord.sinks

        call = self

        class Sink(discord.sinks.Sink):
            """Hands each 20 ms of audio to the call instead of keeping it (nothing is saved)."""

            def write(self, data, user):
                call._audio(data, user)

            def cleanup(self):
                self.finished = True

        return Sink()

    def _audio(self, data, user) -> None:
        """py-cord's thread: someone's audio. Unknown speakers are dropped rather than mislabelled."""
        if user is None:
            return
        pcm = getattr(data, "pcm", data)
        if not isinstance(pcm, (bytes, bytearray)) or not pcm:
            return
        with self._lock:
            lines = self._cutter.feed(user.id, _name(user), bytes(pcm), time.time())
        if lines:
            try:
                loop = self._client.loop if self._client is not None else None
            except Exception:  # noqa: BLE001
                loop = None
            if loop is not None:
                loop.call_soon_threadsafe(self._hand_over, lines)

    async def _pump_lines(self) -> None:
        while True:
            await asyncio.sleep(0.1)
            with self._lock:
                lines = self._cutter.due(time.time())
            if lines:
                self._hand_over(lines)

    def _hand_over(self, lines: list[CallLine]) -> None:
        try:
            transcriber = self.get_transcriber()
        except Exception:  # noqa: BLE001
            log.exception("Discord: no speech-to-text")
            return
        if transcriber is None:
            return
        from .voice import FRIEND

        transcriber.start()
        hints = ", ".join(n for n in self._names.values())[:200]
        for line in lines:
            transcriber.put(line.audio, line.ended, partial(self.director.on_friend_speech, line.name), FRIEND,
                            hints=hints)


def _name(member) -> str:
    return str(getattr(member, "display_name", None) or getattr(member, "name", "") or "someone")
