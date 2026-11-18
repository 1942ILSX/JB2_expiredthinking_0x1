"""The launcher must reach its backend before opening Codex."""
import os
from pathlib import Path
import pty
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest

from scripts import ensure_backend as launcher


def test_cold_and_warm_launch_share_one_backend(tmp_path, monkeypatch):
    ready = {"status": "ok", "bridge": False, "service": launcher.SERVICE}
    # Port initially closed, then the spawned backend becomes ready.
    probes = Mock(side_effect=[None, None, ready, ready])
    start = Mock()
    start.return_value.poll.return_value = None
    monkeypatch.setattr(launcher, "WORK", tmp_path)
    monkeypatch.setattr(launcher, "backend_health", probes)
    monkeypatch.setattr(launcher.subprocess, "Popen", start)

    assert launcher.ensure_backend() == ready
    assert launcher.ensure_backend() == ready
    start.assert_called_once()


def test_other_service_is_never_reused_or_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "WORK", tmp_path)
    monkeypatch.setattr(launcher, "get_json", lambda path: {"status": "ok", "service": "other"})
    start = Mock()
    monkeypatch.setattr(launcher.subprocess, "Popen", start)

    with pytest.raises(RuntimeError, match="Another service"):
        launcher.ensure_backend()
    start.assert_not_called()


def test_startup_failure_reports_error_and_does_not_launch_chat(tmp_path):
    # Exercise the real chat script's failure path without a network listener.
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(launcher.ROOT / "scripts/chat.sh", scripts / "chat.sh")
    (scripts / "ensure_backend.py").write_text('raise SystemExit("backend readiness check failed")\n')
    bin_dir = tmp_path / ".venv/bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "python").symlink_to(Path(sys.executable))
    sentinel = tmp_path / "codex-started"
    codex = bin_dir / "codex"
    codex.write_text('#!/bin/sh\ntouch "$CODEX_TEST_SENTINEL"\n')
    codex.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "CODEX_TEST_SENTINEL": str(sentinel)}

    run = subprocess.run([scripts / "chat.sh"], env=env, text=True, capture_output=True)
    assert run.returncode != 0
    assert "backend readiness check failed" in run.stderr
    assert not sentinel.exists()


@pytest.mark.parametrize(("args", "answer", "expected"), [
    ([], "\n", "codex"), ([], "2\n", "claude"),
    (["claude"], None, "claude"), (["codex"], None, "codex"),
])
def test_client_selection_from_terminal_and_shortcuts(tmp_path, args, answer, expected):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(launcher.ROOT / "scripts/chat.sh", scripts / "chat.sh")
    (scripts / "ensure_backend.py").write_text("print('backend ready')\n")
    bin_dir = tmp_path / ".venv/bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "python").symlink_to(sys.executable)
    for name in ("codex", "claude"):
        executable = bin_dir / name
        executable.write_text('#!/bin/sh\nprintf "%s\\n" "${0##*/}" "$@"\n')
        executable.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}

    master, slave = pty.openpty()
    try:
        if answer is not None:
            os.write(master, answer.encode())
        run = subprocess.run([scripts / "chat.sh", *args], stdin=slave, capture_output=True,
                             text=True, timeout=5, env=env, check=True)
    finally:
        os.close(master)
        os.close(slave)
    output = run.stdout.splitlines()
    assert output[:2] == ["backend ready", expected]
    assert ("Choose a chat client" in run.stderr) == (answer is not None)
    if expected == "claude":
        assert output[2:-1] == ["--mcp-config", str(tmp_path / "mcp-config.json"), "--"]
    else:
        assert "mcp_servers.jbrowse_demo" in run.stdout
    assert "get_context" in output[-1]
