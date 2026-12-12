"""The Discord call: each friend's audio cut into lines, and the bot you call in with /silahkan (with a fake py-cord)."""
import numpy as np

from twoface.discord_call import LineCutter, to_16k_mono

FRAME = 3840  # 20 ms of 48 kHz stereo int16


def frames(n, value=1000):
    return [np.full(FRAME // 2, value, np.int16).tobytes() for _ in range(n)]


def feed(cut, user_id, name, n, start, value=1000):
    out = []
    for i, pcm in enumerate(frames(n, value)):
        out += cut.feed(user_id, name, pcm, start + i * 0.02)
    return out


def test_line_ends_after_pause():
    cut = LineCutter(0.7, set())
    assert feed(cut, 1, "Sam", 50, 100.0) == []
    assert cut.due(100.0 + 0.98 + 0.5) == []
    lines = cut.due(100.0 + 0.98 + 0.8)
    assert len(lines) == 1 and lines[0].name == "Sam" and lines[0].user_id == 1
    assert abs(len(lines[0].audio) / 16000 - 1.0) < 0.01


def test_short_blips_dropped():
    cut = LineCutter(0.7, set())
    feed(cut, 1, "Sam", 10, 100.0)
    assert cut.due(105.0) == []


def test_cut_at_15_seconds():
    cut = LineCutter(0.7, set())
    early = feed(cut, 1, "Sam", 800, 100.0)
    assert len(early) == 1 and abs(len(early[0].audio) / 16000 - 15.0) < 0.01
    rest = cut.flush()
    assert len(rest) == 1 and abs(len(rest[0].audio) / 16000 - 1.0) < 0.01


def test_ignored_ids_dropped():
    cut = LineCutter(0.7, {7})
    feed(cut, 7, "Jeki", 50, 100.0)
    assert cut.due(105.0) == [] and cut.flush() == []
    cut.ignore = set()
    feed(cut, 7, "Jeki", 50, 106.0)
    assert len(cut.due(110.0)) == 1


def test_two_people_two_lines():
    cut = LineCutter(0.7, set())
    feed(cut, 1, "Sam", 50, 100.0)
    feed(cut, 2, "Alex", 50, 100.0)
    assert sorted(line.name for line in cut.due(105.0)) == ["Alex", "Sam"]


def test_resample():
    pcm = np.full(48000 * 2, 16384, np.int16).tobytes() + b"\x01"  # one stray byte is ignored
    out = to_16k_mono(pcm)
    assert out.dtype == np.float32 and len(out) == 16000
    assert np.all(np.abs(out) <= 1.0) and abs(float(out[0]) - 0.5) < 0.001


# ---- the bot, with a fake py-cord -----------------------------------------------------------------------------

import asyncio  # noqa: E402
import sys  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402

from twoface import discord_call  # noqa: E402
from twoface.discord_call import DiscordCall  # noqa: E402
from twoface.voice import FRIEND  # noqa: E402

ME, BOT, SAM = 111111111111111111, 999999999999999999, 222222222222222222
READY = "Discord: ready: type /silahkan in Discord"


class Member:
    def __init__(self, id, name, bot=False):
        self.id, self.display_name, self.name, self.bot = id, name, name, bot
        self.voice = None


class VC:
    def __init__(self, channel):
        self.channel, self.connected, self.sink, self.moves = channel, True, None, []

    def is_connected(self):
        return self.connected

    async def move_to(self, channel):
        self.moves.append(channel)
        self.channel = channel

    async def disconnect(self, force=False):
        self.connected = False

    def start_recording(self, sink, *a):
        self.sink = sink
        sink.init(self)

    def is_recording(self):
        return self.sink is not None

    def stop_recording(self):
        self.sink = None


class Channel:
    def __init__(self, id, name, members, world):
        self.id, self.name, self.world = id, name, world
        self.members = members

    @property
    def members(self):
        return self._members

    @members.setter
    def members(self, members):
        self._members = members
        for m in members:  # what Discord says about each person: the channel they're in
            m.voice = types.SimpleNamespace(channel=self)

    async def connect(self, **kw):
        if self.world.connect_error:
            raise self.world.connect_error
        self.world.connects.append(self)
        await asyncio.sleep(0.01)
        vc = VC(self)
        self.world.vcs.append(vc)
        return vc


class World:
    """What the fake Discord looks like: guilds, channels, who's where."""

    def __init__(self):
        self.connects, self.vcs, self.clients, self.connect_error = [], [], [], None
        self.a = Channel(1, "🔮 Public Jaccuzi", [], self)
        self.b = Channel(2, "Gaming", [], self)
        self.guild = types.SimpleNamespace(id=1, name="Jeki's Jacuzzi", voice_channels=[self.a, self.b])
        self.a.guild = self.b.guild = self.guild


def fake_discord(world):
    mod = types.ModuleType("discord")

    class LoginFailure(Exception):
        pass

    class Intents:
        @staticmethod
        def default():
            return "default"

    class Bot:
        def __init__(self, **kw):
            self.kw, self.handlers, self.commands, self.closed = kw, {}, {}, False
            self.synced = []
            self.user = Member(BOT, "TwoFace", bot=True)
            self.guilds = [world.guild]
            world.clients.append(self)

        def event(self, fn):
            self.handlers[fn.__name__] = fn
            return fn

        def slash_command(self, *, name, description, **kw):
            def add(fn):
                self.commands[name] = fn
                return fn
            return add

        async def sync_commands(self, guild_ids=None, **kw):
            self.synced.append(guild_ids)

        async def start(self, token):
            if token == "bad":
                raise LoginFailure("Improper token")
            await self.handlers["on_ready"]()
            await asyncio.Event().wait()

        async def close(self):
            self.closed = True

        def is_closed(self):
            return self.closed

    class Sink:
        def __init__(self, *, filters=None):
            self.vc = None

        def init(self, vc):
            self.vc = vc

    sinks = types.ModuleType("discord.sinks")
    sinks.Sink = Sink
    mod.LoginFailure, mod.Intents, mod.Bot, mod.sinks = LoginFailure, Intents, Bot, sinks
    return mod, sinks


class Ctx:
    """Someone typing a slash command."""

    def __init__(self, author):
        self.author, self.replies, self.deferred = author, [], False

    async def defer(self, ephemeral=False):
        self.deferred = ephemeral

    async def respond(self, text, ephemeral=False):
        assert ephemeral
        self.replies.append(text)


class FakeTranscriber:
    def __init__(self):
        self.lines, self.started = [], False

    def start(self):
        self.started = True

    def put(self, audio, ended, on_text, priority, hints=""):
        self.lines.append((len(audio), priority, hints, on_text))


class FakeDirector:
    def __init__(self):
        self.heard = []

    async def on_friend_speech(self, name, text):
        self.heard.append((name, text))


@pytest.fixture
def world(monkeypatch):
    w = World()
    mod, sinks = fake_discord(w)
    monkeypatch.setitem(sys.modules, "discord", mod)
    monkeypatch.setitem(sys.modules, "discord.sinks", sinks)
    monkeypatch.setattr(discord_call, "pycord_ready", lambda: True)
    return w


def make_call(cfg, token="tok", me=str(ME), listen=True):
    cfg.discord.listen, cfg.discord.token, cfg.discord.me = listen, token, me
    t = FakeTranscriber()
    d = FakeDirector()
    remembered = []
    call = DiscordCall(cfg, d, lambda: t, remember_me=remembered.append)
    call.remembered = remembered
    return call, t, d


async def settle(call):
    await call.settings_changed_async()
    await asyncio.sleep(0.05)


async def command(world, name, who):
    """`who` types /name in Discord. Returns what the bot said back."""
    ctx = Ctx(who)
    await world.clients[-1].commands[name](ctx)
    await asyncio.sleep(0.05)
    assert ctx.deferred
    return ctx.replies


def me_in(channel, *others):
    me = Member(ME, "Jeki")
    channel.members = [me, *others]
    return me


async def called_in(cfg, world, *others):
    """Listening, with you and `others` in channel A, and the bot called in."""
    me = me_in(world.a, *others)
    call, t, d = make_call(cfg)
    await settle(call)
    assert await command(world, "silahkan", me) == ["Listening in 🔮 Public Jaccuzi."]
    return call, t, d, me


async def test_off_until_listen(cfg, world):
    call, _, _ = make_call(cfg, listen=False)
    await settle(call)
    assert call.status == "Discord: off" and world.clients == []


async def test_not_set_up_without_token(cfg, world):
    call, _, _ = make_call(cfg, token="")
    await settle(call)
    assert "add a bot token" in call.status and world.clients == []


async def test_ready_until_called(cfg, world):
    me_in(world.a, Member(SAM, "Sam"))
    call, _, _ = make_call(cfg)
    await settle(call)
    assert world.connects == [] and call.status == READY
    bot = world.clients[0]
    assert set(bot.commands) == {"silahkan", "pulang"} and bot.synced == [[1]]
    assert bot.kw["auto_sync_commands"] is False
    await call.stop()


async def test_ready_without_you_picked(cfg, world):
    me_in(world.a)
    call, _, _ = make_call(cfg, me="")
    await settle(call)
    assert world.connects == [] and call.status == READY
    await call.stop()


async def test_silahkan_joins_your_channel(cfg, world):
    call, _, _, _ = await called_in(cfg, world, Member(SAM, "Sam"))
    assert world.connects == [world.a]
    assert call.status == "Discord: in 🔮 Public Jaccuzi · hearing Sam"
    await call.stop()


async def test_silahkan_not_in_voice(cfg, world):
    call, _, _ = make_call(cfg)
    await settle(call)
    assert await command(world, "silahkan", Member(ME, "Jeki")) == [
        "Join a voice channel first, then type /silahkan."]
    assert world.connects == [] and call.status == READY
    await call.stop()


async def test_silahkan_from_a_friend(cfg, world):
    sam = Member(SAM, "Sam")
    me_in(world.a, sam)
    call, _, _ = make_call(cfg)
    await settle(call)
    assert await command(world, "silahkan", sam) == ["Only Jeki can call me in."]
    assert world.connects == [] and call.remembered == []
    await call.stop()


async def test_first_caller_becomes_you(cfg, world):
    me = me_in(world.a, Member(SAM, "Sam"))
    call, _, _ = make_call(cfg, me="")
    await settle(call)
    assert await command(world, "silahkan", me) == ["Listening in 🔮 Public Jaccuzi."]
    assert call.remembered == [str(ME)] and cfg.discord.me == str(ME)
    assert world.connects == [world.a] and call.status.endswith("hearing Sam")
    await call.stop()


async def test_listen_off_says_so(cfg, world):
    me = me_in(world.a)
    call, _, _ = make_call(cfg)
    await settle(call)
    cfg.discord.listen = False
    assert await command(world, "silahkan", me) == ["Listen on Discord is off in TwoFace."]
    assert world.connects == []
    await call.stop()


async def test_pulang_leaves(cfg, world):
    call, _, _, me = await called_in(cfg, world)
    assert await command(world, "pulang", me) == ["Bye!"]
    assert not world.vcs[0].connected and call.status == READY
    await settle(call)
    assert len(world.connects) == 1
    await call.stop()


async def test_pulang_from_a_friend(cfg, world):
    sam = Member(SAM, "Sam")
    call, _, _, _ = await called_in(cfg, world, sam)
    assert await command(world, "pulang", sam) == ["Only Jeki can send me away."]
    assert world.vcs[0].connected
    await call.stop()


async def test_leaves_when_you_leave_and_stays_out(cfg, world):
    sam = Member(SAM, "Sam")
    call, _, _, me = await called_in(cfg, world, sam)
    world.a.members, world.b.members = [sam], [me]
    await settle(call)
    assert not world.vcs[0].connected and world.vcs[0].moves == []
    assert world.connects == [world.a] and call.status == READY
    await call.stop()


async def test_stays_while_friends_come_and_go(cfg, world):
    sam = Member(SAM, "Sam")
    call, _, _, me = await called_in(cfg, world)
    world.a.members = [me, sam]
    await settle(call)
    assert world.vcs[0].connected and call.status.endswith("hearing Sam")
    await call.stop()


async def test_switch_off_on_needs_silahkan_again(cfg, world):
    call, _, _, me = await called_in(cfg, world)
    cfg.discord.listen = False
    await settle(call)
    assert not world.vcs[0].connected and call.status == "Discord: off"
    cfg.discord.listen = True
    await settle(call)
    assert len(world.connects) == 1 and call.status == READY
    assert await command(world, "silahkan", me) == ["Listening in 🔮 Public Jaccuzi."]
    assert len(world.connects) == 2
    await call.stop()


async def test_your_audio_and_the_bots_are_ignored(cfg, world):
    call, t, _, _ = await called_in(cfg, world, Member(SAM, "Sam"))
    sink = world.vcs[0].sink
    for who in (Member(ME, "Jeki"), Member(BOT, "TwoFace", bot=True), None):
        for pcm in frames(50):
            sink.write(types.SimpleNamespace(pcm=pcm), who)
    await asyncio.sleep(1.2)
    assert t.lines == []
    await call.stop()


async def test_friend_line_reaches_the_transcriber(cfg, world):
    call, t, d, _ = await called_in(cfg, world, Member(SAM, "Sam"))
    sink = world.vcs[0].sink
    for pcm in frames(50):
        sink.write(types.SimpleNamespace(pcm=pcm), Member(SAM, "Sam"))
    await asyncio.sleep(1.2)
    assert len(t.lines) == 1 and t.started
    n, priority, hints, on_text = t.lines[0]
    assert priority == FRIEND and "Sam" in hints and abs(n - 16000) < 200
    await on_text("push b")
    assert d.heard == [("Sam", "push b")]
    await call.stop()


async def test_bad_token_stops_retrying(cfg, world):
    call, _, _ = make_call(cfg, token="bad")
    await settle(call)
    assert call.status == "Discord: Discord didn't accept the bot token"
    await settle(call)
    assert len(world.clients) == 1


async def test_errors_become_status(cfg, world):
    me = me_in(world.a)
    world.connect_error = RuntimeError("boom")
    call, _, _ = make_call(cfg)
    await settle(call)
    replies = await command(world, "silahkan", me)
    assert replies and "boom" in replies[0]
    assert call.status.startswith("Discord: stopped:") and "boom" in call.status
    await call.stop()


async def test_installs_once_when_missing(cfg, world, monkeypatch):
    installed = []
    state = {"ready": False}
    monkeypatch.setattr(discord_call, "pycord_ready", lambda: state["ready"])

    def install():
        installed.append(1)
        state["ready"] = True

    monkeypatch.setattr(discord_call, "install_pycord", install)
    call, _, _ = make_call(cfg)
    await settle(call)
    await settle(call)
    assert installed == [1] and call.status == READY
    await call.stop()


async def test_people_in_voice(cfg, world):
    world.a.members = [Member(ME, "Jeki"), Member(BOT, "TwoFace", bot=True)]
    world.b.members = [Member(SAM, "Sam")]
    call, _, _ = make_call(cfg, listen=False)
    people = await call.people()
    assert people == [{"id": str(ME), "name": "Jeki", "channel": "🔮 Public Jaccuzi"},
                      {"id": str(SAM), "name": "Sam", "channel": "Gaming"}]
    assert world.connects == []
    await call.stop()


async def test_people_without_token(cfg, world):
    call, _, _ = make_call(cfg, token="", listen=False)
    assert await call.people() == []


async def test_commands_refused(cfg, world):
    async def refuse(self, **kw):
        raise RuntimeError("403 Forbidden: Missing Access")

    sys.modules["discord"].Bot.sync_commands = refuse  # the bot was added without applications.commands
    call, _, _ = make_call(cfg)
    me_in(world.a)
    await settle(call)
    assert "applications.commands" in call.status and world.connects == []
    await call.stop()


async def test_new_server_gets_the_commands(cfg, world):
    call, _, _ = make_call(cfg)
    await settle(call)
    bot = world.clients[0]
    other = types.SimpleNamespace(id=2, name="Friend's server", voice_channels=[])
    bot.guilds.append(other)
    await bot.handlers["on_guild_join"](other)
    assert bot.synced == [[1], [1, 2]]
    await call.stop()


async def test_called_in_on_another_server(cfg, world):
    other = types.SimpleNamespace(id=2, name="Friend's server")
    c = Channel(3, "Lobby", [], world)
    c.guild = other
    other.voice_channels = [c]
    call, _, _, me = await called_in(cfg, world)
    world.clients[0].guilds.append(other)
    world.a.members = []
    c.members = [me, Member(SAM, "Sam")]
    await settle(call)
    assert not world.vcs[0].connected  # you left the channel it was called to
    assert await command(world, "silahkan", me) == ["Listening in Lobby."]
    assert world.connects == [world.a, c] and world.vcs[1].connected
    assert call.status == "Discord: in Lobby · hearing Sam"
    await call.stop()
