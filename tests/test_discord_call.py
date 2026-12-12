"""The Discord call: each friend's audio cut into lines, and the bot that follows you (with a fake py-cord)."""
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
import time  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402

from twoface import discord_call  # noqa: E402
from twoface.discord_call import DiscordCall  # noqa: E402
from twoface.voice import FRIEND  # noqa: E402

ME, BOT, SAM = 111111111111111111, 999999999999999999, 222222222222222222


class Member:
    def __init__(self, id, name, bot=False):
        self.id, self.display_name, self.name, self.bot = id, name, name, bot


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
        self.id, self.name, self.members, self.world = id, name, members, world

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
        self.guild = types.SimpleNamespace(name="Jeki's Jacuzzi", voice_channels=[self.a, self.b])


def fake_discord(world):
    mod = types.ModuleType("discord")

    class LoginFailure(Exception):
        pass

    class Intents:
        @staticmethod
        def default():
            return "default"

    class Client:
        def __init__(self, **kw):
            self.kw, self.handlers, self.closed = kw, {}, False
            self.user = Member(BOT, "TwoFace", bot=True)
            self.guilds = [world.guild]
            world.clients.append(self)

        def event(self, fn):
            self.handlers[fn.__name__] = fn
            return fn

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
    mod.LoginFailure, mod.Intents, mod.Client, mod.sinks = LoginFailure, Intents, Client, sinks
    return mod, sinks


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
    return DiscordCall(cfg, d, lambda: t), t, d


async def settle(call):
    await call.settings_changed_async()
    await asyncio.sleep(0.05)


async def test_off_until_listen(cfg, world):
    call, _, _ = make_call(cfg, listen=False)
    await settle(call)
    assert call.status == "Discord: off" and world.clients == []


async def test_not_set_up_without_token(cfg, world):
    call, _, _ = make_call(cfg, token="")
    await settle(call)
    assert "add a bot token" in call.status and world.clients == []


async def test_waits_until_you_are_picked(cfg, world):
    world.a.members = [Member(ME, "Jeki"), Member(SAM, "Sam")]
    call, _, _ = make_call(cfg, me="")
    await settle(call)
    assert world.connects == [] and "pick yourself" in call.status
    await call.stop()


async def test_follows_you_and_leaves(cfg, world):
    world.a.members = [Member(ME, "Jeki"), Member(SAM, "Sam")]
    call, _, _ = make_call(cfg)
    await settle(call)
    assert world.connects == [world.a]
    assert call.status == "Discord: in 🔮 Public Jaccuzi · hearing Sam"
    world.a.members, world.b.members = [Member(SAM, "Sam")], [Member(ME, "Jeki")]
    await settle(call)
    assert world.vcs[0].moves == [world.b] and len(world.connects) == 1
    world.b.members = []
    await settle(call)
    assert not world.vcs[0].connected and "waiting for you to join" in call.status
    await call.stop()


async def test_not_on_your_server(cfg, world):
    world.a.members = [Member(SAM, "Sam")]
    call, _, _ = make_call(cfg)
    await settle(call)
    assert world.connects == [] and "waiting for you to join" in call.status
    await call.stop()


async def test_toggle_off_on_quickly(cfg, world):
    world.a.members = [Member(ME, "Jeki")]
    call, _, _ = make_call(cfg)
    call.settings_changed()
    cfg.discord.listen = False
    call.settings_changed()
    cfg.discord.listen = True
    call.settings_changed()
    for _ in range(50):
        await asyncio.sleep(0.02)
    live = [vc for vc in world.vcs if vc.connected]
    assert len(live) == 1 and call.status.startswith("Discord: in")
    await call.stop()


async def test_your_audio_and_the_bots_are_ignored(cfg, world):
    world.a.members = [Member(ME, "Jeki"), Member(SAM, "Sam")]
    call, t, _ = make_call(cfg)
    await settle(call)
    sink = world.vcs[0].sink
    for who in (Member(ME, "Jeki"), Member(BOT, "TwoFace", bot=True), None):
        for pcm in frames(50):
            sink.write(types.SimpleNamespace(pcm=pcm), who)
    await asyncio.sleep(1.2)
    assert t.lines == []
    await call.stop()


async def test_friend_line_reaches_the_transcriber(cfg, world):
    world.a.members = [Member(ME, "Jeki"), Member(SAM, "Sam")]
    call, t, d = make_call(cfg)
    await settle(call)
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
    world.a.members = [Member(ME, "Jeki")]
    world.connect_error = RuntimeError("boom")
    call, _, _ = make_call(cfg)
    await settle(call)
    assert call.status.startswith("Discord: stopped:") and "boom" in call.status
    await call.stop()


async def test_installs_once_when_missing(cfg, world, monkeypatch):
    world.a.members = [Member(ME, "Jeki")]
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
    assert installed == [1] and call.status.startswith("Discord: in")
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


async def test_follows_you_to_another_server(cfg, world):
    other = types.SimpleNamespace(id=2, name="Friend's server")
    world.guild.id = 1
    world.a.guild = world.b.guild = world.guild
    c = Channel(3, "Lobby", [], world)
    c.guild = other
    other.voice_channels = [c]
    world.a.members = [Member(ME, "Jeki")]
    call, _, _ = make_call(cfg)
    await settle(call)
    world.clients[0].guilds.append(other)
    world.a.members, c.members = [], [Member(ME, "Jeki"), Member(SAM, "Sam")]
    await settle(call)
    assert world.vcs[0].moves == [] and not world.vcs[0].connected
    assert world.connects == [world.a, c] and world.vcs[1].connected
    assert call.status == "Discord: in Lobby · hearing Sam"
    await call.stop()
