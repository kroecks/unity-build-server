"""
Shared plumbing for the build pipeline: log lines, running commands, the
"waiting for a person" markers, launch plans and the install summary.

Output is what build.sh printed, byte for byte where it matters:
  * log("x")      -> "\\n\\033[1m>>> x\\033[0m"  (the runner turns ">>> " lines
                     into build phases, so these are the phases in the UI)
  * err("x")      -> stderr (the runner merges it into the build log)
  * @@ubs-wait / @@ubs-wait-end lines, which the runner turns into the UI's
    unlock countdown banner (app/runner.py).

Standard library only, Python 3.9+: this runs with whatever interpreter the
server passes in UBS_PYTHON (else python3 on PATH), with -I.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

IS_WINDOWS = os.name == "nt"


def setup_stdio() -> None:
    """UTF-8, line-buffered stdout/stderr. The log has em dashes and arrows,
    which a Windows console code page can't encode, and the runner reads our
    output through a pipe (block-buffered by default)."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass


def log(msg: str) -> None:
    print(f"\n\033[1m>>> {msg}\033[0m", flush=True)


def err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def out(msg: str) -> None:
    print(msg, flush=True)


def indent(text: str, captured: bool = False, to_stderr: bool = False) -> None:
    """build.sh's `| sed 's/^/    /'`. captured=True for text that went
    through "$(...)" first (trailing newlines stripped, then printf '%s\\n'),
    which always prints at least one line; a raw stream that's empty prints
    nothing, and a trailing blank line in it is printed as "    "."""
    if captured:
        text = text.rstrip("\n") + "\n"
    if not text:
        return
    lines = text.split("\n")
    if text.endswith("\n"):
        lines = lines[:-1]
    stream = sys.stderr if to_stderr else sys.stdout
    for ln in lines:
        print("    " + ln, file=stream)
    stream.flush()


def run(cmd: Sequence[str], stderr: bool = True) -> Tuple[int, str]:
    """Run cmd (no shell), return (rc, output). stderr=True merges stderr in
    (`2>&1`); False drops it (`2>/dev/null`). Never raises."""
    try:
        p = subprocess.run(list(cmd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT if stderr else subprocess.DEVNULL)
    except (OSError, ValueError) as e:
        return 127, f"{cmd[0]}: {e}"
    return p.returncode, (p.stdout or b"").decode("utf-8", errors="replace")


def env(name: str, default: str = "") -> str:
    v = os.environ.get(name)
    return v if v else default


def in_list(item: str, space_list: str) -> bool:
    return item in (space_list or "").split()


def devices() -> List[str]:
    return env("UBS_DEVICES", env("UBS_DEVICE_UDID")).split()


def output_dir() -> Path:
    return Path(env("UBS_OUTPUT_DIR", str(Path.home() / "builds" / "output")))


def tmp_dir() -> Path:
    if env("TMPDIR"):
        return Path(env("TMPDIR"))
    if IS_WINDOWS:
        import tempfile
        return Path(tempfile.gettempdir())
    return Path("/tmp")


# --- Waiting for someone to unlock a device -------------------------------- #

def unlock_wait_secs() -> int:
    v = env("UBS_UNLOCK_WAIT_SECS", "120")
    return int(v) if v.isdigit() else 120


def wait_begin(key: str, device: str, reason: str, deadline: int) -> None:
    # Keys / devices / reasons are plain ASCII (UDIDs, serials, our own text).
    out('@@ubs-wait {"key":"%s","device":"%s","reason":"%s","deadline":%s}'
        % (key, device, reason, deadline))


def wait_end(key: str) -> None:
    out('@@ubs-wait-end {"key":"%s"}' % key)


def now() -> int:
    return int(time.time())


# --- Launch plan ------------------------------------------------------------ #

def read_launch_plan(serial: str) -> Tuple[str, str]:
    """(keep-awake minutes, args) for this serial from UBS_LAUNCH_PLAN, a TSV
    of "<serial>\\t<keep-awake min>\\t<args>"; ("0", "") if it has no line."""
    path = env("UBS_LAUNCH_PLAN")
    if not path or not os.path.isfile(path):
        return "0", ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.rstrip("\r\n").strip("\t").split("\t", 2)
                parts += [""] * (3 - len(parts))
                s, m, a = parts
                if s == serial:
                    return (m or "0"), a
    except OSError:
        pass
    return "0", ""


# --- Install summary --------------------------------------------------------- #

def install_summary(installed: List[str], failed: List[str]) -> int:
    """Log the summary and write installed.txt (the server launches the app
    and captures logs on those devices). 0 if every target got the build."""
    log(f"Install summary: {len(installed)} ok, {len(failed)} failed")
    try:
        (output_dir() / "installed.txt").write_text(
            "".join(s + "\n" for s in installed), encoding="utf-8")
    except OSError:
        pass
    for s in installed:
        out(f"    ok:     {s}")
    for s in failed:
        out(f"    FAILED: {s}")
    return 0 if not failed else 1


def spawn_detached(argv: Sequence[str]) -> Optional[int]:
    """Start a helper that outlives this script and holds none of its output
    (so the build finishes right away). Its own session / process group, so a
    cancelled build doesn't take it down with it."""
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL, "close_fds": True}
    if IS_WINDOWS:
        kw["creationflags"] = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
                               | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    else:
        kw["start_new_session"] = True
    try:
        return subprocess.Popen(list(argv), **kw).pid
    except OSError:
        return None
