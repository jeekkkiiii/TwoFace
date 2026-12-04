"""Writes chat with your Claude subscription, by running Claude Code (`claude -p`) in the background.

Fake Chat never sees or stores your login: you sign in to Claude Code yourself, through Anthropic's own
sign-in, and Fake Chat runs the unmodified `claude` program for each batch of messages. Usage counts
against your plan's limits, the same as your chats and Claude Code sessions.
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
from pathlib import Path

from .brain import Batch, Context, Usage, build_system_prompt, parse_reply, user_content
from .viewers import Viewer

log = logging.getLogger("fakechat.subscription")

INSTALL_HINT = (
    "Claude Code isn't installed. Install it (Windows PowerShell: irm https://claude.ai/install.ps1 | iex, "
    "Mac/Linux: curl -fsSL https://claude.ai/install.sh | bash), open a new terminal, run `claude` once "
    "and sign in with your Claude account, then restart Fake Chat."
)
LOGIN_HINT = (
    "Claude Code isn't signed in to your Claude account. Open a terminal, run `claude`, sign in "
    "(or type /login), then restart Fake Chat."
)
LIMIT_COOLDOWN = 10 * 60  # seconds to wait after hitting the plan's usage limit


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


class SubscriptionBrain:
    name = "claude"
    billing = "subscription"

    def __init__(self, cfg, roster: list[Viewer]):
        self.cfg = cfg
        self.names = {v.name for v in roster}
        self.model = str(cfg.claude.model)
        self.usage = Usage()
        self.auth_failed = False
        self.cooldown_until = 0.0
        self.exe = find_claude(str(getattr(cfg.claude, "cli_path", "") or ""))
        self.status = f"ready (your Claude plan, {self.model})" if self.exe else INSTALL_HINT

        # An empty folder to run in, so Claude Code doesn't pick up project files, and the prompt as a file.
        self.workdir = Path(tempfile.mkdtemp(prefix="fakechat-"))
        self.prompt_file = self.workdir / "chat-prompt.txt"
        self.prompt_file.write_text(build_system_prompt(cfg, roster), encoding="utf-8")

        # Make sure the subscription login is what gets used: an API key in the environment would win over it.
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE")}

    @property
    def cooling_down(self) -> bool:
        return time.time() < self.cooldown_until

    def _args(self) -> list[str]:
        return [
            "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose",
            "--model", self.model,
            "--effort", str(self.cfg.claude.effort),
            "--system-prompt-file", str(self.prompt_file),
            "--tools", "",                # chat only talks: no file, shell or web tools
            "--strict-mcp-config",        # don't start your MCP servers
            "--setting-sources", "",      # skip your hooks, CLAUDE.md and project settings
            "--no-session-persistence",   # keep these out of your Claude Code session history
            "--max-turns", "1",
        ]

    async def generate(self, ctx: Context) -> Batch | None:
        if self.exe is None:
            self._auth_problem(INSTALL_HINT)
            return None
        if self.cooling_down:
            return None

        line = json.dumps({"type": "user", "message": {"role": "user", "content": user_content(self.cfg, ctx)}})
        t0 = time.time()
        try:
            proc = await asyncio.create_subprocess_exec(
                self.exe, *self._args(),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=self.workdir, env=self.env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except FileNotFoundError:
            self.exe = None
            self._auth_problem(INSTALL_HINT)
            return None
        try:
            out, err = await asyncio.wait_for(proc.communicate((line + "\n").encode("utf-8")), timeout=120)
        except asyncio.TimeoutError:
            proc.kill()
            self.usage.errors += 1
            self.status = "Claude Code took too long to answer; skipping one batch."
            return None

        result = None
        for raw in out.decode("utf-8", "replace").splitlines():
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "result":
                result = event
        stderr = err.decode("utf-8", "replace").strip()

        if result is None:
            self._failed(stderr or f"Claude Code exited with code {proc.returncode}")
            return None
        self._count(result, time.time() - t0)
        if result.get("is_error") or result.get("subtype") != "success":
            self._failed(str(result.get("result") or result.get("subtype") or stderr))
            return None
        if result.get("stop_reason") == "refusal":
            self.status = "Claude skipped one batch (declined)."
            return None

        batch = parse_reply(str(result.get("result") or ""), self.names, int(self.cfg.chat.max_message_chars))
        if batch is None:
            self.usage.errors += 1
            self.status = "Couldn't read Claude's reply; skipping one batch."
            return None
        self.status = f"live on your Claude plan ({self.model}, {self.usage.last_latency:.1f}s per batch)"
        return batch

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
        elif any(k in low for k in ("usage limit", "hit your limit", "limit reached", "limit will reset", "resets at")):
            self.cooldown_until = time.time() + LIMIT_COOLDOWN
            self.usage.errors += 1
            self.status = (f"Your Claude plan's usage limit is reached ({message.strip()[:120]}). "
                           f"Chat uses canned lines and tries again in {LIMIT_COOLDOWN // 60} min.")
            log.warning(self.status)
        elif "model" in low and any(k in low for k in ("not found", "not available", "invalid", "access")):
            self.usage.errors += 1
            self.status = (f"Your plan can't use '{self.model}' in Claude Code. "
                           "Set claude.model to \"sonnet\" or \"haiku\" in config.toml.")
        else:
            self.usage.errors += 1
            self.status = f"Claude Code error: {message.strip()[:200]}"
            log.warning(self.status)

    def _auth_problem(self, message: str) -> None:
        self.auth_failed = True
        self.status = message
        log.error(message)
