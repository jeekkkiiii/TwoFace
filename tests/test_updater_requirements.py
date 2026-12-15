"""A git copy started from the desktop icon skips start.bat: TwoFace installs new packages itself."""

import subprocess
import sys
from types import SimpleNamespace

from twoface import updater


def setup(tmp_path, monkeypatch, marker: bytes | None, reqs: bytes, pip_ok=True):
    root, venv = tmp_path / "root", tmp_path / "venv"
    (root / ".git").mkdir(parents=True)
    (root / "requirements.txt").write_bytes(reqs)
    venv.mkdir()
    if marker is not None:
        (venv / "requirements.txt").write_bytes(marker)
    monkeypatch.setattr(updater, "ROOT", root)
    monkeypatch.setattr(sys, "prefix", str(venv))
    monkeypatch.setattr(updater, "_notice", lambda text: None)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=0 if pip_ok else 1, stdout="", stderr="ERROR: no network")

    monkeypatch.setattr(subprocess, "run", run)
    cfg = SimpleNamespace(updates=SimpleNamespace(auto=True, repo="x/y", branch="main"))
    return cfg, venv, calls


def test_git_copy_installs_changed_requirements(tmp_path, monkeypatch):
    cfg, venv, calls = setup(tmp_path, monkeypatch, b"old\n", b"new\npystray\n")
    assert updater.update(cfg) is False
    assert len(calls) == 1 and calls[0][1:4] == ["-m", "pip", "install"]
    assert (venv / "requirements.txt").read_bytes() == b"new\npystray\n"


def test_git_copy_unchanged_requirements_installs_nothing(tmp_path, monkeypatch):
    cfg, _, calls = setup(tmp_path, monkeypatch, b"same\n", b"same\n")
    updater.update(cfg)
    assert calls == []


def test_git_copy_not_set_up_by_start_bat_installs_nothing(tmp_path, monkeypatch):
    cfg, _, calls = setup(tmp_path, monkeypatch, None, b"new\n")
    updater.update(cfg)
    assert calls == []


def test_failed_install_still_starts(tmp_path, monkeypatch, caplog):
    cfg, venv, _ = setup(tmp_path, monkeypatch, b"old\n", b"new\n", pip_ok=False)
    assert updater.update(cfg) is False
    assert "Run start.bat once" in caplog.text
    assert (venv / "requirements.txt").read_bytes() == b"old\n"  # tried again next time
