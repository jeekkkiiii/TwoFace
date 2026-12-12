"""Discord call test: can TwoFace hear each of your friends in a Discord voice channel, by name?

A throwaway test, not part of TwoFace yet. It joins your voice channel as a bot, and whenever someone stops
talking it prints who it was, how long they talked and (with Whisper) what they said. It doesn't send anything
to Claude, doesn't save your bot token, and only saves audio if you ask it to (--save-clips).

Before you run it, make a Discord bot (once, free):
  1. Go to https://discord.com/developers/applications and click "New Application". Name it, e.g. TwoFace.
  2. Open "Bot" on the left, click "Reset Token" and copy the token. Keep it secret: it's the bot's password.
     (None of the "Privileged Gateway Intents" switches are needed.)
  3. Open "OAuth2" on the left. Under "OAuth2 URL Generator" tick "bot". Under "Bot Permissions" tick
     "View Channels" and "Connect". Open the URL at the bottom and add the bot to your server.
     (You need the "Manage Server" permission on that server; on a friend's server, they add it.)

Then on Windows double-click discord_test.bat, or run:
  .venv\\Scripts\\python.exe discord_test.py        (Windows)
  .venv/bin/python discord_test.py                (Mac/Linux)
and paste the token when it asks (or set DISCORD_BOT_TOKEN).

Options:
  --channel NAME   join this voice channel (name or ID). Default: the voice channel with the most people in it,
                   or, if nobody is in one yet, the first one somebody joins.
  --no-text        don't run Whisper, just show who talked and for how long.
  --save-clips     also save each line as a .wav file in discord_test_clips/, to listen back.
  --language en    the language for Whisper (default: works it out for each line).
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib.metadata
import os
import queue
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

# py-cord's voice receive works with Discord's encrypted calls only since a fix merged on 7 December 2026, which
# isn't in a release yet (2.8.1 is the latest). So this installs py-cord from that exact commit on GitHub.
PYCORD_COMMIT = "f13dcd017ec5c8773145e396536bd958c410ef3b"
PYCORD_VERSION = "2.9.0.dev0"  # the version number it's installed under (a download has none of its own)
PYCORD_URL = f"https://github.com/Pycord-Development/pycord/archive/{PYCORD_COMMIT}.zip"

PAUSE = 0.8         # seconds of quiet that end someone's line (Discord sends nothing while you're quiet)
SHORTEST = 0.4      # lines shorter than this are skipped (a cough, a click)
LONGEST = 15.0      # someone talking non-stop is cut into lines this long
RATE = 48000        # what Discord's audio decodes to: 48 kHz, 2 channels, 16-bit
BYTES_PER_SECOND = RATE * 2 * 2
CLIPS = Path(__file__).with_name("discord_test_clips")


def install_pycord() -> None:
    """py-cord from the fixed commit, with its voice extras, unless it's already there."""
    try:
        if importlib.metadata.version("py-cord") == PYCORD_VERSION:
            return
    except importlib.metadata.PackageNotFoundError:
        pass
    try:
        importlib.metadata.version("discord.py")
        sys.exit("discord.py is installed in this Python, and it clashes with py-cord. Uninstall it first:\n"
                 f"  {sys.executable} -m pip uninstall discord.py")
    except importlib.metadata.PackageNotFoundError:
        pass
    print("Installing py-cord (the Discord library) from GitHub, once. This takes a minute...")
    env = dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION=PYCORD_VERSION)
    done = subprocess.run([sys.executable, "-m", "pip", "install", f"py-cord[voice] @ {PYCORD_URL}"], env=env)
    if done.returncode != 0:
        sys.exit("Installing py-cord failed: see the messages above.")


class Line:
    """What one person has said since they last paused."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.pcm = bytearray()
        self.started = time.time()
        self.last = time.time()


class Listener:
    """Collects each person's audio and cuts it into lines where they pause.
    py-cord calls write() from its own thread for every 20 ms of someone's audio."""

    def __init__(self, bot_id: int, save: bool, transcribe: "queue.Queue | None") -> None:
        self.bot_id = bot_id
        self.save = save
        self.transcribe = transcribe
        self.lines: dict[object, Line] = {}
        self.lock = threading.Lock()
        self.heard: dict[str, list[float]] = {}  # name -> [lines, seconds]
        self.count = 0
        self.first_audio = 0.0
        self.stop = threading.Event()
        threading.Thread(target=self._cutter, daemon=True).start()

    def write(self, data, user) -> None:
        if user is not None and getattr(user, "id", None) == self.bot_id:
            return
        pcm = getattr(data, "pcm", data)
        if not pcm:
            return
        if user is None:
            key, name = ("ssrc", getattr(getattr(data, "packet", None), "ssrc", "?")), "someone (name not known yet)"
        else:
            key, name = user.id, getattr(user, "display_name", None) or user.name
        with self.lock:
            if not self.first_audio:
                self.first_audio = time.time()
            line = self.lines.get(key)
            if line is None:
                line = self.lines[key] = Line(name)
            line.pcm += pcm
            line.last = time.time()
            if len(line.pcm) >= LONGEST * BYTES_PER_SECOND:
                self._finish(self.lines.pop(key))

    def _cutter(self) -> None:
        while not self.stop.wait(0.1):
            now = time.time()
            with self.lock:
                for key in [k for k, line in self.lines.items() if now - line.last >= PAUSE]:
                    self._finish(self.lines.pop(key))

    def flush(self) -> None:
        with self.lock:
            for key in list(self.lines):
                self._finish(self.lines.pop(key))

    def _finish(self, line: Line) -> None:
        import numpy as np

        seconds = len(line.pcm) / BYTES_PER_SECOND
        if seconds < SHORTEST:
            return
        samples = np.frombuffer(bytes(line.pcm[: len(line.pcm) // 4 * 4]), dtype=np.int16).reshape(-1, 2)
        mono = samples.mean(axis=1) / 32768.0
        level = 20 * np.log10(max(float(np.sqrt(np.mean(mono ** 2))), 1e-6))
        stats = self.heard.setdefault(line.name, [0, 0.0])
        stats[0] += 1
        stats[1] += seconds
        when = time.strftime("%H:%M:%S", time.localtime(line.started))
        clip = ""
        if self.save:
            CLIPS.mkdir(exist_ok=True)
            self.count += 1
            stamp = time.strftime("%H%M%S", time.localtime(line.started))
            path = CLIPS / f"{stamp}-{self.count:03d}-{_safe(line.name)}.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(bytes(line.pcm))
            clip = f"  -> {path.name}"
        print(f"[{when}] {line.name}: talked {seconds:.1f} s, level {level:.0f} dB{clip}", flush=True)
        if self.transcribe is not None:
            # Whisper wants 16 kHz: average each 3 samples of the 48 kHz audio.
            mono = mono[: len(mono) // 3 * 3].reshape(-1, 3).mean(axis=1).astype(np.float32)
            self.transcribe.put((when, line.name, mono))


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:30] or "someone"


def whisper_worker(jobs: "queue.Queue", language: str | None) -> None:
    """Turns each line into text with Whisper 'small' on the CPU, like TwoFace does."""
    try:
        import logging

        from faster_whisper import WhisperModel

        logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
        print("Loading Whisper (the first time, it downloads it)...", flush=True)
        model = WhisperModel("small", device="cpu", compute_type="int8", num_workers=1)
        print("Whisper is ready.", flush=True)
    except Exception as e:
        print(f"Whisper isn't available ({e}), so you'll only see who talked, not what they said.", flush=True)
        while True:
            jobs.get()
    while True:
        when, name, audio = jobs.get()
        try:
            segments, _ = model.transcribe(audio, language=language, beam_size=5, vad_filter=True,
                                           condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
        except Exception as e:
            text = f"(Whisper failed: {e})"
        print(f"[{when}] {name} said: {text or '(nothing Whisper could make out)'}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Test: hear each person in a Discord voice channel, by name.")
    parser.add_argument("--channel", default="", help="voice channel name or ID to join")
    parser.add_argument("--no-text", action="store_true", help="don't run Whisper")
    parser.add_argument("--save-clips", action="store_true", help="save each line as a .wav file")
    parser.add_argument("--language", default=None, help='language for Whisper, e.g. "en" (default: any)')
    args = parser.parse_args()

    install_pycord()
    import discord
    import discord.sinks

    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        token = getpass.getpass("Paste your bot's token (it won't show as you paste) and press Enter: ").strip()
    if not token:
        sys.exit("No token, so there's nothing to log in as.")

    jobs = None
    if not args.no_text:
        jobs = queue.Queue()
        threading.Thread(target=whisper_worker, args=(jobs, args.language), daemon=True).start()

    client = discord.Client(intents=discord.Intents.default())  # includes voice states; nothing privileged
    state: dict = {"vc": None, "listener": None, "joining": False}

    class Sink(discord.sinks.Sink):
        def write(self, data, user):  # instead of keeping everything in memory, hand it to the Listener
            state["listener"].write(data, user)

        def cleanup(self):
            self.finished = True

    def people(channel) -> list:
        return [m for m in channel.members if not m.bot]

    def pick_channel():
        voice = [c for g in client.guilds for c in g.voice_channels]
        if args.channel:
            want = args.channel.strip().lstrip("#").lower()
            found = [c for c in voice if str(c.id) == want or c.name.lower() == want]
            if not found:
                print(f"No voice channel called '{args.channel}'. The bot can see: "
                      + ", ".join(f"{c.name} ({c.guild.name})" for c in voice), flush=True)
            return found[0] if found else None
        busy = sorted((c for c in voice if people(c)), key=lambda c: len(people(c)), reverse=True)
        return busy[0] if busy else None

    async def join(channel) -> None:
        if state["vc"] is not None or state["joining"]:
            return
        state["joining"] = True
        try:
            print(f"Joining '{channel.name}' on {channel.guild.name}. In it now: "
                  + (", ".join(m.display_name for m in people(channel)) or "nobody"), flush=True)
            vc = await channel.connect()
            state["vc"] = vc
            state["listener"] = Listener(client.user.id, args.save_clips, jobs)
            vc.start_recording(Sink())
            encrypted = getattr(getattr(vc, "_connection", None), "dave_session", None) is not None
            print("Listening" + (" (the call is end-to-end encrypted, as Discord calls are now)" if encrypted else "")
                  + ". Talk, and have your friends talk. Press Ctrl+C to stop.\n", flush=True)
            asyncio.create_task(nothing_heard_hint())
        except (discord.Forbidden, asyncio.TimeoutError) as e:
            print(f"Couldn't join the voice channel: {e!r}", flush=True)
            print("Check that the bot has the View Channels and Connect permissions for that channel.", flush=True)
        except Exception:
            import traceback

            print("Couldn't join the voice channel. Send Claude this:", flush=True)
            traceback.print_exc()
        finally:
            state["joining"] = False

    async def nothing_heard_hint() -> None:
        await asyncio.sleep(30)
        listener = state["listener"]
        if listener is not None and not listener.first_audio:
            print("\nNo voice has come through in 30 seconds. If Discord shows people talking (green rings) but "
                  "nothing appears here, receiving audio isn't working. Tell Claude, with any errors above.\n",
                  flush=True)

    @client.event
    async def on_ready():
        print(f"Logged in as {client.user}. Servers the bot is on: "
              + (", ".join(g.name for g in client.guilds) or "none yet (add it with the OAuth2 URL)"), flush=True)
        channel = pick_channel()
        if channel is not None:
            await join(channel)
        elif not args.channel:
            print("Nobody's in a voice channel yet. Join one and the bot follows.", flush=True)

    @client.event
    async def on_voice_state_update(member, before, after):
        if member.bot:
            return
        vc = state["vc"]
        if vc is None:
            if after.channel is not None and not args.channel:
                await join(after.channel)
            return
        if after.channel == vc.channel and before.channel != vc.channel:
            print(f"-- {member.display_name} joined the channel", flush=True)
        elif before.channel == vc.channel and after.channel != vc.channel:
            print(f"-- {member.display_name} left the channel", flush=True)

    async def shut_down() -> None:
        vc, listener = state["vc"], state["listener"]
        if vc is not None:
            try:
                if vc.is_recording():
                    vc.stop_recording()
                await vc.disconnect(force=True)
            except Exception:
                pass
        if not client.is_closed():
            await client.close()
        if listener is not None:
            listener.stop.set()
            listener.flush()

    # Everything runs on the client's own event loop: py-cord picks one when the Client is made and starts its
    # voice connection there, so running it with asyncio.run() (a new loop) breaks joining a voice channel.
    loop = client.loop
    bad_token = False
    try:
        loop.run_until_complete(client.start(token))
    except KeyboardInterrupt:
        pass
    except discord.LoginFailure:
        bad_token = True
    finally:
        try:
            loop.run_until_complete(shut_down())
        except KeyboardInterrupt:
            pass
    if bad_token:
        sys.exit("Discord didn't accept that token. Copy it again from the Bot page (Reset Token).")
    listener = state["listener"]
    if jobs is not None:
        deadline = time.time() + 20
        while not jobs.empty() and time.time() < deadline:  # let Whisper finish the last lines
            time.sleep(0.2)
        time.sleep(1)
    print("\nSummary:")
    if listener is None or not listener.heard:
        print("  Nothing was heard.")
    else:
        for name, (lines, seconds) in listener.heard.items():
            print(f"  {name}: {int(lines)} lines, {seconds:.0f} s of talking")


if __name__ == "__main__":
    main()
