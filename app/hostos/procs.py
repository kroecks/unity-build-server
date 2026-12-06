"""
Process control, one implementation per host OS.

The server starts long-lived helpers (the build runner, log tails, screen
recorders, emulators, git) in their own process group, so stopping one also
stops everything it spawned (Unity, xcodebuild, git-remote-https, ...).
That used to be written straight against POSIX (start_new_session, killpg,
os.kill(pid, 0), `ps`). This module is the one place that knows how; callers
use the `proc` instance from app.hostos:

    p = subprocess.Popen(cmd, ..., **proc.group_kwargs())
    proc.signal_group(p.pid, Sig.TERMINATE)      # the whole group
    proc.signal(pid, Sig.INTERRUPT)              # that one process (^C)
    proc.pid_alive(pid)  /  proc.cmdline(pid)

Signals are named for what they ask, not by POSIX number:

    INTERRUPT  ^C — let it wind down (devicectl --console passes it to the app)
    TERMINATE  please stop (SIGTERM)
    KILL       stop now (SIGKILL)

PosixProcessControl (macOS, Linux) is exactly what the code did before.
WindowsProcessControl has no graceful signal for console programs in another
process group (GenerateConsoleCtrlEvent only reaches processes on the
caller's console), so INTERRUPT and TERMINATE stop the process tree just like
KILL does. Callers that wait and then escalate still work; they just never
need to escalate.
"""

from __future__ import annotations

import enum
import os
import signal as _signal
import subprocess
from typing import Optional

import psutil


class Sig(enum.Enum):
    INTERRUPT = "interrupt"
    TERMINATE = "terminate"
    KILL = "kill"


class ProcessControl:
    """Interface. All methods are safe to call with a pid of 0 or a pid that
    has already exited; none of them raise for that."""

    name = "abstract"

    def group_kwargs(self) -> dict:
        """Extra kwargs for subprocess.Popen / subprocess.run /
        asyncio.create_subprocess_exec that start the child as the leader of
        its own process group (so signal_group(child.pid) reaches its helpers,
        and the server's own signals don't reach it)."""
        raise NotImplementedError

    def detach_kwargs(self) -> dict:
        """group_kwargs() for a helper that must outlive the server (the
        build runner): see popen_detached()."""
        return self.group_kwargs()

    def popen_detached(self, cmd, **kw) -> subprocess.Popen:
        """subprocess.Popen(cmd, **kw, **detach_kwargs())."""
        return subprocess.Popen(cmd, **kw, **self.detach_kwargs())

    def pid_alive(self, pid: int, *, foreign_alive: bool = False) -> bool:
        """Is a process with this pid running? foreign_alive: what to answer
        when it exists but belongs to someone else (we may not signal it)."""
        raise NotImplementedError

    def cmdline(self, pid: int) -> Optional[str]:
        """The process's command line; "" if there's no such process, None if
        it can't be told (callers then assume it's still theirs)."""
        raise NotImplementedError

    def signal(self, pid: int, sig: Sig) -> bool:
        """Send sig to that one process. True if it was delivered."""
        raise NotImplementedError

    def signal_group(self, pid: int, sig: Sig) -> bool:
        """Send sig to the process group `pid` leads (a child started with
        group_kwargs()). True if it was delivered."""
        raise NotImplementedError


class PosixProcessControl(ProcessControl):
    name = "posix"

    _SIGNALS = {Sig.INTERRUPT: _signal.SIGINT, Sig.TERMINATE: _signal.SIGTERM}

    def _num(self, sig: Sig) -> int:
        return self._SIGNALS.get(sig) or getattr(_signal, "SIGKILL")

    def group_kwargs(self) -> dict:
        return {"start_new_session": True}

    def pid_alive(self, pid: int, *, foreign_alive: bool = False) -> bool:
        if not pid or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return foreign_alive
        except OSError:
            return False

    def cmdline(self, pid: int) -> Optional[str]:
        if not pid or pid <= 0:
            return ""
        try:
            return subprocess.run(["ps", "-o", "command=", "-p", str(pid)],
                                  capture_output=True, text=True, timeout=5).stdout
        except Exception:
            return None

    def signal(self, pid: int, sig: Sig) -> bool:
        if not pid or pid <= 0:
            return False
        try:
            os.kill(pid, self._num(sig))
            return True
        except OSError:
            return False

    def signal_group(self, pid: int, sig: Sig) -> bool:
        # A child started with start_new_session=True is a session leader, so
        # its pid is its process group id (the old killpg(getpgid(pid)) and
        # killpg(pid) calls were the same thing).
        if not pid or pid <= 0:
            return False
        try:
            os.killpg(pid, self._num(sig))
            return True
        except OSError:
            return False


class WindowsProcessControl(ProcessControl):
    name = "windows"

    # Numeric fallbacks so this class imports (and can be tested) off Windows.
    CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    def group_kwargs(self) -> dict:
        # Own process group, and no console window flashing up when the server
        # runs as a service. Children aren't killed when their parent exits on
        # Windows, so a build runner already outlives a server restart. (A
        # service wrapper that puts the server in a kill-on-close job object
        # is the Windows-service step's problem, not this one's.)
        return {"creationflags": self.CREATE_NEW_PROCESS_GROUP | self.CREATE_NO_WINDOW}

    CREATE_BREAKAWAY_FROM_JOB = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)

    def detach_kwargs(self) -> dict:
        # Task Scheduler runs the server inside a job object. Stopping the
        # task (dev\windows\service.ps1 stop, an upgrade) can end every
        # process in that job, builds included, so a runner leaves the job
        # where the job allows it. popen_detached() falls back to staying in
        # the job where it doesn't.
        kw = self.group_kwargs()
        kw["creationflags"] |= self.CREATE_BREAKAWAY_FROM_JOB
        return kw

    def popen_detached(self, cmd, **kw) -> subprocess.Popen:
        try:
            return subprocess.Popen(cmd, **kw, **self.detach_kwargs())
        except PermissionError:
            # ERROR_ACCESS_DENIED: the job doesn't allow breakaway. The build
            # still survives a server restart (the supervisor only restarts
            # the server process), just not a stop of the whole task.
            return subprocess.Popen(cmd, **kw, **self.group_kwargs())

    def pid_alive(self, pid: int, *, foreign_alive: bool = False) -> bool:
        if not pid or pid <= 0:
            return False
        try:
            p = psutil.Process(pid)
            return p.status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False
        except psutil.AccessDenied:
            return foreign_alive

    def cmdline(self, pid: int) -> Optional[str]:
        if not pid or pid <= 0:
            return ""
        try:
            return " ".join(psutil.Process(pid).cmdline())
        except psutil.NoSuchProcess:
            return ""
        except (psutil.AccessDenied, OSError):
            return None

    @staticmethod
    def _stop(procs: list) -> bool:
        hit = False
        for p in procs:
            try:
                p.kill()              # TerminateProcess: the only stop console programs get
                hit = True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return hit

    def signal(self, pid: int, sig: Sig) -> bool:
        if not pid or pid <= 0:
            return False
        try:
            return self._stop([psutil.Process(pid)])
        except psutil.NoSuchProcess:
            return False

    def signal_group(self, pid: int, sig: Sig) -> bool:
        # Windows has no process groups to signal; the "group" is the leader's
        # process tree. Children first, so the leader can't respawn them.
        if not pid or pid <= 0:
            return False
        try:
            leader = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return False
        try:
            kids = leader.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            kids = []
        return self._stop(kids + [leader])
