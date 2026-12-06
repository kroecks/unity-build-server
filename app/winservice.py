#!/usr/bin/env python3
"""
Supervisor for the build server on Windows: what launchd's KeepAlive does on
the Mac.

    python app\\winservice.py [--host 0.0.0.0] [--port 8712]
                              [--config C:\\...\\config.json] [--log dev\\server.log]

The scheduled task that dev\\windows\\install-service.ps1 creates runs this
with pythonw.exe (no console window) when the user logs on, the way the Mac's
LaunchAgent runs at login. dev\\windows\\start.ps1 runs it by hand.

It runs the server (uvicorn app.server:app) as a child and starts it again
when it exits:

  * at once when the server asks to be restarted (exit status
    RESTART_EXIT_CODE, from Settings → Restart: Windows has no exec, so the
    server can't replace itself in place like it does on the Mac),
  * after THROTTLE_S if it crashed within THROTTLE_S of starting (launchd's
    ThrottleInterval), else after a couple of seconds.

The server's output goes to the log file (rotated at LOG_MAX_BYTES), its pid
to dev\\server.pid and the supervisor's own to dev\\supervisor.pid.

Stopping the scheduled task ends this process without warning (Windows has
no SIGTERM for it), so the server child watches for that itself: it is
started as `winservice.py --child <supervisor pid> ...`, which runs uvicorn
in-process with a thread that ends the server once the supervisor is gone.
Builds aren't affected by any of this: they run under their own detached
runner (app/runner.py) and the next server picks them up.

Runs on any OS (the tests run it on Linux), but only Windows needs it.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"

RESTART_EXIT_CODE = 75           # keep in step with app/server.py
THROTTLE_S = 30.0
QUICK_RESTART_S = 2.0
LOG_MAX_BYTES = 20 * 1024 * 1024
WATCH_PARENT_S = 2.0
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil
    except ImportError:                       # tests without the venv
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _cmdline(pid: int) -> str:
    try:
        import psutil
        return " ".join(psutil.Process(pid).cmdline())
    except Exception:
        return ""


def _read_pid(path: Path) -> int:
    try:
        return int(path.read_text().strip() or 0)
    except (OSError, ValueError):
        return 0


def _say(log_path: Path, msg: str) -> None:
    line = f"[supervisor {time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
    if sys.stdout is not None:                # None under pythonw
        try:
            sys.stdout.write(line)
            sys.stdout.flush()
        except (OSError, ValueError):
            pass


def _rotate(log_path: Path) -> None:
    try:
        if log_path.stat().st_size > LOG_MAX_BYTES:
            os.replace(log_path, log_path.with_name(log_path.name + ".1"))
    except OSError:
        pass


def console_python(exe: str = "") -> str:
    """python.exe next to pythonw.exe: the task runs the supervisor windowless
    (pythonw), but the server should be a normal console program (no window
    either: CREATE_NO_WINDOW) so its output and its children's pipes work."""
    exe = exe or sys.executable
    p = Path(exe)
    if p.name.lower() == "pythonw.exe" and p.with_name("python.exe").exists():
        return str(p.with_name("python.exe"))
    return exe


def child_argv(args, supervisor_pid: int) -> list:
    return [console_python(), "-X", "utf8", str(Path(__file__).resolve()), "--child",
            str(supervisor_pid), "--host", args.host, "--port", str(args.port)]


def child_env(args) -> dict:
    env = os.environ.copy()
    env.update({
        "UBS_SUPERVISED": "1",
        "PYTHONUTF8": "1",                    # the server's own open()s: UTF-8, not cp1252
        "PYTHONUNBUFFERED": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GCM_INTERACTIVE": "never",           # Git Credential Manager: never a dialog
    })
    if args.config:
        env["UBS_CONFIG"] = str(Path(args.config).expanduser().resolve())
    return env


def supervise(args) -> int:
    log_path = Path(args.log).resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    sup_pid_file = Path(args.pid_dir) / "supervisor.pid"
    srv_pid_file = Path(args.pid_dir) / "server.pid"

    other = _read_pid(sup_pid_file)
    if other and other != os.getpid() and _pid_alive(other) and "winservice" in _cmdline(other):
        _say(log_path, f"another supervisor is already running (pid {other}); not starting a second")
        return 0
    sup_pid_file.write_text(str(os.getpid()))

    flags = CREATE_NO_WINDOW if os.name == "nt" else 0
    restarts = 0
    while True:
        _rotate(log_path)
        started = time.time()
        _say(log_path, f"starting the server on {args.host}:{args.port}"
                       + (f" (restart #{restarts})" if restarts else ""))
        with open(log_path, "ab") as lf:
            try:
                p = subprocess.Popen(child_argv(args, os.getpid()), cwd=str(ROOT),
                                     env=child_env(args), stdin=subprocess.DEVNULL,
                                     stdout=lf, stderr=lf, creationflags=flags)
            except OSError as e:
                _say(log_path, f"could not start the server: {e!r}")
                time.sleep(THROTTLE_S)
                continue
        srv_pid_file.write_text(str(p.pid))
        try:
            rc = p.wait()
        except KeyboardInterrupt:             # Ctrl-C in start.ps1's window
            _say(log_path, "stopping (Ctrl-C)")
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
            return 0
        ran = time.time() - started
        if args.once:
            return rc
        restarts += 1
        if rc == RESTART_EXIT_CODE:
            _say(log_path, "server asked to be restarted")
            delay = 0.5
        elif ran < THROTTLE_S:
            delay = THROTTLE_S
            _say(log_path, f"server exited with status {rc} after {ran:.0f}s; "
                           f"starting it again in {delay:.0f}s (see the lines above)")
        else:
            delay = QUICK_RESTART_S
            _say(log_path, f"server exited with status {rc}; starting it again")
        try:
            time.sleep(delay)
        except KeyboardInterrupt:
            return 0


def _watch_parent(parent_pid: int) -> None:
    while True:
        time.sleep(WATCH_PARENT_S)
        if not _pid_alive(parent_pid):
            print("[supervisor gone: stopping the server]", flush=True)
            os._exit(0)


def run_child(args) -> int:
    """The server process: uvicorn in-process, ended when the supervisor is."""
    threading.Thread(target=_watch_parent, args=(args.child,), daemon=True).start()
    # Running as a script put app\ first on sys.path; its modules (settings,
    # server, registry, ...) must only be importable as app.<name>.
    here = Path(__file__).resolve().parent
    sys.path[:] = [x for x in sys.path if not x or Path(x).resolve() != here]
    sys.path.insert(0, str(ROOT))
    os.chdir(str(ROOT))
    import uvicorn
    uvicorn.run("app.server:app", host=args.host, port=args.port)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run the build server and keep it running.")
    ap.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8712")))
    ap.add_argument("--config", default=os.environ.get("UBS_CONFIG", ""))
    ap.add_argument("--log", default=str(DEV / "server.log"))
    ap.add_argument("--pid-dir", default=str(DEV))
    ap.add_argument("--once", action="store_true", help="don't restart (tests)")
    ap.add_argument("--child", type=int, default=0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.child:
        return run_child(args)
    return supervise(args)


if __name__ == "__main__":
    sys.exit(main())
