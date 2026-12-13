"""Writes chat with your Claude subscription, by running Claude Code (`claude -p`) in the background.

TwoFace never sees or stores your login: you sign in to Claude Code yourself, through Anthropic's own
sign-in, and TwoFace runs the unmodified `claude` program for each batch of messages. Usage counts
against your plan's limits, the same as your chats and Claude Code sessions.

Spending guard: TwoFace only runs when Claude Code is signed in with a Claude subscription (never an
API key or pay-per-use account), watches your plan's usage, and stops asking Claude before a limit is
reached, so it never runs on paid usage credits. It starts again by itself once the limit has reset.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from .brain import Batch, Context, LineFeed, Usage, build_system_prompt, looks_declined, user_content
from .viewers import Viewer

log = logging.getLogger("twoface.subscription")

INSTALL_HINT = (
    "Claude Code isn't installed. Install it (Windows PowerShell: irm https://claude.ai/install.ps1 | iex, "
    "Mac/Linux: curl -fsSL https://claude.ai/install.sh | bash), open a new terminal, run `claude` once "
    "and sign in with your Claude account, then restart TwoFace."
)
LOGIN_HINT = (
    "Claude Code isn't signed in to your Claude subscription. Open a terminal, run `claude`, type /login and "
    "choose your Claude account (not a Console/API account), then restart TwoFace."
)
# A Claude Code started ahead of time is replaced once it has waited this long (seconds), so it never
# sits on an old login.
SPARE_MAX_AGE = 600

WINDOW_NAMES = {
    "five_hour": "5-hour limit",
    "seven_day": "weekly limit",
    "seven_day_oauth_apps": "weekly limit",
    "seven_day_opus": "weekly Opus limit",
    "seven_day_sonnet": "weekly Sonnet limit",
}


def find_claude(custom: str = "") -> str | None:
    if custom.strip():
        return custom.strip() if Path(custom.strip()).exists() else None
    found = shutil.which("claude")
    if found:
        return found
    # The native installer puts it here; a terminal opened before installing may not have it on PATH yet.
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    for candidate in (Path.home() / ".local" / "bin" / exe, Path.home() / ".claude" / "local" / exe):
        if candidate.exists():
            return str(candidate)
    return None


def _clock(epoch: float | None) -> str:
    if not epoch:
        return "when it resets"
    return datetime.fromtimestamp(epoch).strftime("%a %H:%M") if epoch - time.time() > 86400 \
        else datetime.fromtimestamp(epoch).strftime("%H:%M")


def _epoch(value) -> float | None:
    """resets_at comes as an ISO string from the usage report and as epoch seconds in rate-limit events."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class SubscriptionBrain:
    name = "claude"
    billing = "subscription"
    streams = True  # hands messages over while Claude is still writing

    def __init__(self, cfg, roster: list[Viewer], emotes: list[str] | tuple = ()):
        self.cfg = cfg
        self.names = {v.name for v in roster}
        self.model = str(cfg.claude.model)
        self.stop_at = min(100.0, max(10.0, float(getattr(cfg.claude, "stop_at_percent", 95))))
        self.usage = Usage()
        self.auth_failed = False
        self.exe = find_claude(str(getattr(cfg.claude, "cli_path", "") or ""))
        self.status = f"ready (your Claude plan, {self.model})" if self.exe else INSTALL_HINT
        self.partial = True  # ask Claude Code for the reply as it's written (older versions can't)
        # The next batch's Claude Code, started ahead of time: (process, its arguments, when it started).
        # It's loaded and waiting, and does nothing until it gets a message.
        self._spare = None
        self._closed = False
        self._checking: asyncio.Task | None = None  # a plan-usage check running between batches
        self._background: set[asyncio.Task] = set()  # keeps background tasks alive until they finish

        # Spending guard state.
        self.account_ok = False
        self.stop_reason: str | None = None   # set while TwoFace has stopped asking Claude
        self.stop_until: float | None = None  # when the limit resets, if known
        self.next_check = 0.0                 # next plan-usage check
        self.plan_usage = ""                  # e.g. "5-hour limit 42% · weekly limit 18%"
        self.plan_warning = ""                # e.g. usage credits are switched on

        # An empty folder to run in, so Claude Code doesn't pick up project files, and the prompt as a file.
        self.workdir = Path(tempfile.mkdtemp(prefix="twoface-"))
        self.prompt_file = self.workdir / "chat-prompt.txt"
        self.ask_file = self.workdir / "mods-prompt.txt"  # the mods' instructions, for ask()
        self._ask_system = ""
        self._ask_spare = None  # the next mod request's Claude Code, started ahead of time: (process, when, prompt)
        self._asking: set = set()  # mod requests' Claude Codes that are working right now
        self.emotes = list(emotes)  # the emote names in the system prompt
        self.roster = roster
        self.prompt_file.write_text(build_system_prompt(cfg, roster, self.emotes), encoding="utf-8")

        # Make sure the subscription login is what gets used: an API key in the environment would win over it.
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE")}

    # ---- the director reads this: True while Claude is stopped to protect your plan -----------------

    @property
    def cooling_down(self) -> bool:
        return self.stop_reason is not None

    # ---- running Claude Code -----------------------------------------------------------------------

    def _base_args(self) -> list[str]:
        return [
            "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose",
            "--model", self.model,
            "--tools", "",                # chat only talks: no file, shell or web tools
            "--strict-mcp-config",        # don't start your MCP servers
            "--setting-sources", "",      # skip your hooks, CLAUDE.md and project settings
            "--no-session-persistence",   # keep these out of your Claude Code session history
        ]

    async def _spawn(self, extra: list[str]):
        return await asyncio.create_subprocess_exec(
            self.exe, *self._base_args(), *extra,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            cwd=self.workdir, env=self.env, limit=1 << 22,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    async def _control(self) -> tuple[dict | None, dict | None]:
        """Asks Claude Code who is signed in and how much of the plan is used. Uses no model time."""
        proc = await self._spawn([])
        assert proc.stdin and proc.stdout
        for rid, req in (("init", {"subtype": "initialize"}),
                         ("usage", {"subtype": "get_usage", "skip_behaviors": True})):
            proc.stdin.write((json.dumps({"type": "control_request", "request_id": rid, "request": req}) + "\n").encode())
        await proc.stdin.drain()
        answers: dict[str, dict | None] = {}
        try:
            async def read():
                while len(answers) < 2:
                    raw = await proc.stdout.readline()
                    if not raw:
                        return
                    try:
                        event = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") == "control_response":
                        r = event.get("response") or {}
                        answers[r.get("request_id")] = r.get("response") if r.get("subtype") == "success" else None
            await asyncio.wait_for(read(), timeout=30)
        except asyncio.TimeoutError:
            pass
        finally:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), timeout=10)
            except asyncio.TimeoutError:
                proc.kill()
        return answers.get("init"), answers.get("usage")

    # ---- the spending guard ------------------------------------------------------------------------

    def _check_account(self, init: dict | None) -> bool:
        """Only a Claude subscription login is allowed: anything else would be billed per use."""
        acct = (init or {}).get("account") or {}
        provider = acct.get("apiProvider") or "firstParty"
        if init is None:
            self._auth_problem("Couldn't ask Claude Code which account it's signed in with. "
                               "Update it with `claude update`, then restart TwoFace.")
        elif provider != "firstParty":
            self._auth_problem(f"Claude Code is set up to use {provider}, which is billed separately from "
                               "your Claude plan. TwoFace won't run on it.")
        elif acct.get("apiKeySource"):
            self._auth_problem(f"Claude Code is using an API key ({acct['apiKeySource']}), which is billed per use, "
                               "so TwoFace won't run on it. Open a terminal, run `claude`, type /login and choose "
                               "your Claude subscription account, then restart TwoFace.")
        elif not acct.get("subscriptionType"):
            self._auth_problem(LOGIN_HINT)
        else:
            self.account_ok = True
            log.info("Claude Code is signed in with a Claude %s plan.", acct["subscriptionType"])
        return self.account_ok

    def _windows(self, report: dict) -> list[tuple[str, float, float | None]]:
        """(name, percent used, resets at) for every plan limit that applies to the chosen model."""
        limits = report.get("rate_limits") or {}
        model = self.model.lower()
        rows = []
        for key, label in WINDOW_NAMES.items():
            if (key == "seven_day_opus" and "opus" not in model) or (key == "seven_day_sonnet" and "sonnet" not in model):
                continue
            w = limits.get(key)
            if isinstance(w, dict) and w.get("utilization") is not None:
                rows.append((label, float(w["utilization"]), _epoch(w.get("resets_at"))))
        for w in limits.get("model_scoped") or []:
            name = str(w.get("display_name") or "")
            if name and name.lower() in model and w.get("utilization") is not None:
                rows.append((f"weekly {name} limit", float(w["utilization"]), _epoch(w.get("resets_at"))))
        return rows

    async def _check_usage(self) -> None:
        """Reads the plan's usage and stops (or resumes) chat. Costs nothing: no model is called."""
        init, report = await self._control()
        if not self.account_ok and not self._check_account(init):
            return
        if not report or not report.get("rate_limits"):
            # Couldn't read the limits this time; the per-request signals still protect you. Try again soon.
            self.plan_usage = "plan usage unavailable right now"
            self.next_check = time.time() + 120
            return

        credits = (report["rate_limits"].get("extra_usage") or {})
        if credits.get("is_enabled") and not self.plan_warning:
            log.warning("Usage credits are switched on in your Claude account (claude.ai > Settings > Usage).")
        self.plan_warning = (
            "Usage credits are ON in your Claude account. TwoFace still stops before your limit, but to make "
            "extra charges impossible, turn them off at claude.ai → Settings → Usage."
            if credits.get("is_enabled") else "")

        rows = self._windows(report)
        self.plan_usage = " · ".join(f"{n} {p:.0f}%" for n, p, _ in rows) or "no plan limits reported"
        worst = max(rows, key=lambda r: r[1], default=None)
        if worst and worst[1] >= self.stop_at:
            self._stop(f"your {worst[0]} is {worst[1]:.0f}% used (TwoFace stops at {self.stop_at:.0f}%)", worst[2])
        elif self.stop_reason:
            log.info("Plan usage is back under the limit; Claude chat resumes.")
            self.stop_reason, self.stop_until = None, None
        # Check more often as you get close to a limit.
        top = worst[1] if worst else 0.0
        self.next_check = time.time() + (60 if top >= self.stop_at - 15 else 300)

    def _apply_rate_limit(self, info: dict) -> None:
        """Signals Claude Code reports with each answer."""
        resets = _epoch(info.get("resetsAt"))
        if info.get("isUsingOverage") or info.get("overageInUse") or info.get("rateLimitType") == "overage":
            self._stop("your plan's limit ran out and Claude started using usage credits", resets or _epoch(info.get("overageResetsAt")))
        elif info.get("errorCode") == "credits_required" or info.get("status") == "rejected":
            self._stop("your plan's usage limit is reached", resets)
        if info.get("utilization") is not None:
            self.plan_usage = f"current limit {float(info['utilization']) * 100:.0f}% used"
        if self.stop_reason:
            return
        if info.get("utilization") is not None and float(info["utilization"]) * 100 >= self.stop_at:
            self._stop(f"your plan's limit is {float(info['utilization']) * 100:.0f}% used "
                       f"(TwoFace stops at {self.stop_at:.0f}%)", resets)
        elif info.get("status") == "allowed_warning":
            self.next_check = min(self.next_check, time.time() + 30)  # getting close: look again soon

    def refresh_prompt(self, cfg) -> None:
        """Rewrite chat's instructions: your name, stream description, language or webcam changed. A Claude Code
        waiting for the next batch already read the old ones, so it's closed and the next batch starts a new one."""
        self.prompt_file.write_text(build_system_prompt(cfg, self.roster, self.emotes), encoding="utf-8")
        if self._spare is not None:
            self._discard(self._spare[0])
            self._spare = None

    def _stop(self, reason: str, resets_at: float | None) -> None:
        if self._spare is not None:
            self._discard(self._spare[0])
            self._spare = None
        self._drop_ask_spare()
        if self.stop_reason is None:
            log.warning("Stopped asking Claude: %s.", reason)
        self.stop_reason = reason
        self.stop_until = resets_at
        # Look again after the reset, or every 10 minutes when the reset time isn't known.
        self.next_check = (resets_at + 30) if resets_at else time.time() + 600

    def _stopped_status(self) -> str:
        filler = "free canned lines" if str(self.cfg.chat.when_stopped).lower() != "silent" else "nothing"
        when = (f"until it resets at about {_clock(self.stop_until)}" if self.stop_until
                else "until it resets (TwoFace checks every 10 minutes)")
        return (f"Stopped to protect your plan: {self.stop_reason}. Nothing is sent to Claude {when}; "
                f"chat shows {filler} meanwhile.")

    # ---- writing chat ------------------------------------------------------------------------------

    async def generate(self, ctx: Context, on_message=None) -> Batch | None:
        if self.exe is None:
            self._auth_problem(INSTALL_HINT)
            return None
        try:
            if self._checking is not None:  # started after the last batch: its answer counts for this one
                await self._checking
                self._checking = None
            if not self.account_ok or time.time() >= self.next_check:
                await self._check_usage()
        except FileNotFoundError:
            self.exe = None
            self._auth_problem(INSTALL_HINT)
            return None
        if self.auth_failed:
            return None
        if self.stop_reason:
            self.status = self._stopped_status()
            return None
        try:
            return await self._write_chat(ctx, on_message)
        finally:
            self._between_batches()

    def _between_batches(self) -> None:
        """Right after a batch, get the next one ready: a plan-usage check that's due soon runs now instead
        of in front of the next batch, and the next Claude Code is started so it's loaded and waiting."""
        if self.exe is None or self.auth_failed or self.stop_reason:
            return
        if time.time() >= self.next_check - 60:
            self._checking = self._in_background(self._check_soon())
        self._in_background(self._prepare())

    def _in_background(self, coro) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    async def _check_soon(self) -> None:
        try:
            await self._check_usage()
        except FileNotFoundError:
            self.exe = None
            self._auth_problem(INSTALL_HINT)
        except Exception:
            log.exception("Plan usage check failed")
            self.next_check = 0.0  # check again before the next batch

    async def _write_chat(self, ctx: Context, on_message) -> Batch | None:
        line = json.dumps({"type": "user", "message": {"role": "user", "content": user_content(self.cfg, ctx)}})
        while True:
            feed = LineFeed(self.names, int(self.cfg.chat.max_message_chars), on_message)
            t0 = time.time()
            got = await self._run(line, feed)
            if got is None:
                return None
            result, stderr, code = got
            if result is None and self.partial and "include-partial-messages" in stderr:
                # This Claude Code is too old to send the reply as it's written: ask again without it.
                log.info("Claude Code can't stream replies; showing each batch once it's complete. "
                         "`claude update` makes chat quicker.")
                self.partial = False
                continue
            break

        if result is None:
            self._failed(stderr or f"Claude Code exited with code {code}")
            return None
        self._count(result, time.time() - t0)
        self.usage.first_latency = (feed.first_at - t0) if feed.first_at else self.usage.last_latency
        if result.get("is_error") or result.get("subtype") != "success":
            self._failed(str(result.get("result") or result.get("subtype") or stderr))
            return None
        if result.get("stop_reason") == "refusal":
            self.status = "Claude skipped one batch (declined)."
            return None

        batch = feed.batch(str(result.get("result") or ""))
        if batch is None:
            self.usage.errors += 1
            text = feed.text or str(result.get("result") or "")
            if looks_declined(text):
                self.status = "Claude skipped one batch (declined). A bigger model declines less often."
                log.info("Claude declined one batch: %r", text[:300])
                return None
            self.status = "Couldn't read Claude's reply; skipping one batch."
            log.warning("Couldn't read Claude's reply (no 'name: message' lines): %r",
                        (feed.text or str(result.get("result") or ""))[:500])
            return None
        # This answer was already paid for by your plan, so show it even if the guard just stopped.
        self.status = (self._stopped_status() if self.stop_reason else
                       f"live on your Claude plan ({self.model}, first message in {self.usage.first_latency:.1f}s)")
        return batch

    async def _run(self, line: str, feed: LineFeed) -> tuple[dict | None, str, int | None] | None:
        """Runs Claude Code for one batch, passing the reply to `feed` as it's written.
        Returns (result event or None, stderr, exit code), or None when it took too long."""
        proc = await self._take()
        assert proc.stdin and proc.stdout and proc.stderr
        errors = asyncio.create_task(proc.stderr.read())
        result = None

        async def read():
            nonlocal result
            try:
                proc.stdin.write((line + "\n").encode("utf-8"))
                await proc.stdin.drain()
                proc.stdin.close()
            except (BrokenPipeError, ConnectionResetError):
                pass  # it exited straight away (say, an option it doesn't know): stderr says why
            while raw := await proc.stdout.readline():
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                kind = event.get("type")
                if kind == "stream_event":
                    e = event.get("event") or {}
                    delta = e.get("delta") or {}
                    if e.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                        feed.add(str(delta.get("text") or ""))
                elif kind == "rate_limit_event":
                    self._apply_rate_limit(event.get("rate_limit_info") or {})
                elif kind == "result":
                    result = event
            await proc.wait()

        try:
            await asyncio.wait_for(read(), timeout=120)
        except asyncio.TimeoutError:
            proc.kill()
            errors.cancel()
            self.usage.errors += 1
            self.status = "Claude Code took too long to answer; skipping one batch."
            return None
        stderr = (await errors).decode("utf-8", "replace").strip()
        return result, stderr, proc.returncode

    # ---- a Claude Code started ahead of time ---------------------------------------------------------

    def _chat_args(self) -> list[str]:
        extra = ["--effort", str(self.cfg.claude.effort),
                 "--system-prompt-file", str(self.prompt_file), "--max-turns", "1"]
        if self.partial:
            extra.append("--include-partial-messages")
        return extra

    async def _prepare(self) -> None:
        """Starts the next batch's Claude Code now. Until it gets a message it only waits: no model call,
        nothing used from your plan."""
        if self._spare is not None or self.exe is None or self._closed:
            return
        args = self._chat_args()
        try:
            proc = await self._spawn(args)
        except Exception as e:
            log.debug("Couldn't start Claude Code ahead of time: %s", e)
            return
        if self._closed:
            proc.kill()
        elif self._spare is not None or self.auth_failed or self.stop_reason:
            self._discard(proc)
        else:
            self._spare = (proc, args, time.time())

    async def _take(self):
        """The Claude Code for this batch: the one started ahead of time if it's still good, else a new one."""
        args = self._chat_args()
        spare, self._spare = self._spare, None
        if spare is not None:
            proc, spare_args, started = spare
            if proc.returncode is None and spare_args == args and time.time() - started < SPARE_MAX_AGE:
                return proc
            self._discard(proc)
        return await self._spawn(args)

    def _discard(self, proc) -> None:
        """Closes a waiting Claude Code. With no message it simply exits."""
        if proc.returncode is not None:
            return
        try:
            proc.stdin.close()
        except Exception:
            pass

        async def reap():
            try:
                await asyncio.wait_for(proc.wait(), timeout=10)
            except asyncio.TimeoutError:
                proc.kill()
        try:
            self._in_background(reap())
        except RuntimeError:  # no event loop any more (shutting down)
            proc.kill()

    # ---- one-off requests: a mod reading your command -----------------------------------------------------

    def _ask_args(self) -> list[str]:
        return ["--effort", "low", "--system-prompt-file", str(self.ask_file), "--max-turns", "1"]

    async def _prepare_ask(self) -> None:
        """Starts the next mod request's Claude Code now, so a mod answers quickly. Waiting uses nothing."""
        if (self._ask_spare is not None or self.exe is None or self._closed or self.auth_failed or self.stop_reason
                or not self.ask_file.exists()):
            return
        system = self._ask_system  # what the file says as this one starts and reads it
        try:
            proc = await self._spawn(self._ask_args())
        except Exception as e:
            log.debug("Couldn't start the mods' Claude Code ahead of time: %s", e)
            return
        if self._closed:
            proc.kill()
        elif (self._ask_spare is not None or self.auth_failed or self.stop_reason
              or system != self._ask_system):  # the instructions changed while it started
            self._discard(proc)
        else:
            self._ask_spare = (proc, time.time(), system)

    def _drop_ask_spare(self) -> None:
        spare, self._ask_spare = self._ask_spare, None
        if spare is not None:
            self._discard(spare[0])

    async def ask(self, system: str, content: list[dict], timeout: float = 20) -> str | None:
        """A one-off request (a mod reading your command): the reply's text, or None if it failed."""
        if self.exe is None or self.auth_failed or self.stop_reason or self._closed:
            return None
        if self._ask_system != system:  # the mods or their instructions changed: a waiting process is stale
            self.ask_file.write_text(system, encoding="utf-8")
            self._ask_system = system
            spare, self._ask_spare = self._ask_spare, None
            if spare is not None:
                self._discard(spare[0])
        spare, self._ask_spare = self._ask_spare, None
        if (spare is not None and spare[0].returncode is None and time.time() - spare[1] < SPARE_MAX_AGE
                and spare[2] == system):
            proc = spare[0]
        else:
            if spare is not None:
                self._discard(spare[0])
            try:
                proc = await self._spawn(self._ask_args())
            except Exception as e:
                log.warning("A mod couldn't start Claude Code (%s); using the fixed phrases.", e)
                return None
        if self._closed:  # TwoFace stopped while it started
            proc.kill()
            return None
        line = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
        t0 = time.time()
        result = None
        self._asking.add(proc)

        async def run():
            nonlocal result
            proc.stdin.write((line + "\n").encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()
            while raw := await proc.stdout.readline():
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "rate_limit_event":
                    self._apply_rate_limit(event.get("rate_limit_info") or {})
                elif event.get("type") == "result":
                    result = event
            await proc.wait()

        try:
            await asyncio.wait_for(run(), timeout=timeout)
        except (asyncio.TimeoutError, BrokenPipeError, ConnectionResetError):
            log.info("A mod took too long to read that; using the fixed phrases.")
            return None
        finally:
            self._asking.discard(proc)
            if proc.returncode is None:  # timed out, or the request was cancelled
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            if not self._closed:
                self._in_background(self._prepare_ask())
        if not result:
            return None
        self._count(result, time.time() - t0)
        if result.get("is_error") or result.get("subtype") != "success" or result.get("stop_reason") == "refusal":
            return None
        return str(result.get("result") or "")

    def close(self) -> None:
        """When TwoFace stops."""
        self._closed = True
        ask, self._ask_spare = self._ask_spare, None
        if ask is not None and ask[0].returncode is None:
            ask[0].kill()
        for proc in list(self._asking):  # mod requests still working: nobody will read their answers
            if proc.returncode is None:
                proc.kill()
        self._asking.clear()
        spare, self._spare = self._spare, None
        if spare is not None and spare[0].returncode is None:
            spare[0].kill()

    def _count(self, result: dict, latency: float) -> None:
        u = result.get("usage") or {}
        self.usage.calls += 1
        self.usage.last_latency = latency
        self.usage.input_tokens += int(u.get("input_tokens") or 0)
        self.usage.output_tokens += int(u.get("output_tokens") or 0)
        self.usage.cache_read += int(u.get("cache_read_input_tokens") or 0)
        self.usage.cache_write += int(u.get("cache_creation_input_tokens") or 0)
        # What this would have cost on the API. Nothing is charged: it comes out of your plan's usage.
        self.usage.cost += float(result.get("total_cost_usd") or 0.0)

    def _failed(self, message: str) -> None:
        low = message.lower()
        if any(k in low for k in ("/login", "not logged in", "log in", "login", "invalid api key",
                                  "authentication", "oauth", "unauthorized")):
            self._auth_problem(LOGIN_HINT)
        elif any(k in low for k in ("usage limit", "hit your limit", "limit reached", "limit will reset",
                                    "resets at", "credits")):
            self.usage.errors += 1
            self._stop("your plan's usage limit is reached", None)
            self.status = self._stopped_status()
        elif "model" in low and any(k in low for k in ("not found", "not available", "invalid", "access")):
            self.usage.errors += 1
            self.status = (f"Your plan can't use '{self.model}' in Claude Code. "
                           "Set claude.model to \"sonnet\" or \"haiku\" in config.toml.")
        else:
            self.usage.errors += 1
            self.status = f"Claude Code error: {message.strip()[:200]}"
            log.warning(self.status)

    def _auth_problem(self, message: str) -> None:
        if self._spare is not None:
            self._discard(self._spare[0])
            self._spare = None
        self._drop_ask_spare()
        self.auth_failed = True
        self.status = message
        log.error(message)
