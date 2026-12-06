"""
Running the pipeline's commands: inherited output (they write straight into
the build log, like build.sh's commands did), set -e style failures, and
timeouts that stop a whole process group.

The server's app/hostos layer does this for the server; this module is its
stdlib-only counterpart for the build scripts, which run with -I and can't
import the server (or psutil).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from typing import Optional, Sequence, Tuple

IS_WINDOWS = os.name == "nt"


class Exit(Exception):
    """Stop the build with this exit status (bash: `exit rc`, or a failing
    command under `set -e`)."""

    def __init__(self, rc: int):
        super().__init__(rc)
        self.rc = rc


def _flush() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except (OSError, ValueError):
            pass


def _rc(code: int) -> int:
    # A child killed by a signal: report it as bash would (128 + signal).
    return 128 - code if code < 0 else code


def _group_kwargs() -> dict:
    if IS_WINDOWS:
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)}
    return {"start_new_session": True}


def _signal_group(p: subprocess.Popen, force: bool) -> None:
    try:
        if IS_WINDOWS:
            # No process-group signals for console programs: end the tree.
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(p.pid, signal.SIGKILL if force else signal.SIGTERM)
    except OSError:
        pass


def call(cmd: Sequence[str], cwd: Optional[str] = None, quiet_stdout: bool = False,
         quiet_stderr: bool = False, stdout_to_stderr: bool = False) -> int:
    """Run cmd with our stdout/stderr (unless silenced); its exit status.
    A missing program is 127, like the shell."""
    _flush()
    kw: dict = {"cwd": cwd, "stdin": subprocess.DEVNULL}
    if quiet_stdout:
        kw["stdout"] = subprocess.DEVNULL
    elif stdout_to_stderr:
        kw["stdout"] = sys.stderr.fileno()
    if quiet_stderr:
        kw["stderr"] = subprocess.DEVNULL
    try:
        return _rc(subprocess.call(list(cmd), **kw))
    except OSError as e:
        if not quiet_stderr:
            print(f"{cmd[0]}: {e.strerror or e}", file=sys.stderr, flush=True)
        return 127


def check(cmd: Sequence[str], cwd: Optional[str] = None) -> None:
    """call(), and stop the build with its status if it fails (set -e)."""
    rc = call(cmd, cwd=cwd)
    if rc != 0:
        raise Exit(rc)


def capture(cmd: Sequence[str], cwd: Optional[str] = None, stderr: str = "drop") -> Tuple[int, str]:
    """(rc, stdout) — bash "$(cmd)" with trailing newlines stripped.
    stderr: "drop" (2>/dev/null), "pass" (into the log), "merge" (2>&1)."""
    _flush()
    err = {"drop": subprocess.DEVNULL, "pass": None, "merge": subprocess.STDOUT}[stderr]
    try:
        p = subprocess.run(list(cmd), cwd=cwd, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=err)
    except OSError:
        return 127, ""
    return _rc(p.returncode), (p.stdout or b"").decode("utf-8", errors="replace").rstrip("\n")


def with_timeout(secs: int, cmd: Sequence[str], cwd: Optional[str] = None) -> int:
    """Run cmd in its own process group; if it's still running after secs,
    stop the whole group (git AND its git-lfs / credential-helper children,
    which stopping git alone would orphan): TERM, then KILL 5 s later.
    Returns cmd's exit status, or 124 on timeout."""
    _flush()
    try:
        p = subprocess.Popen(list(cmd), cwd=cwd, stdin=subprocess.DEVNULL, **_group_kwargs())
    except OSError as e:
        print(f"{cmd[0]}: {e.strerror or e}", file=sys.stderr, flush=True)
        return 127
    try:
        return _rc(p.wait(timeout=secs))
    except subprocess.TimeoutExpired:
        _signal_group(p, force=False)
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        _signal_group(p, force=True)
        p.wait()
        return 124
