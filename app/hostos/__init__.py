"""
app.hostos — everything that differs between the OSes the server runs on.

The rest of the server asks this package instead of assuming macOS:

    from .hostos import proc, Sig, unity_layout, tool_path, host_info

    proc            ProcessControl for this OS (procs.py): process groups,
                    signals, "is it alive", command lines.
    unity_layout    EditorLayout for this OS (unity.py): Hub editor folders,
                    the editor executable, PlaybackEngines, Unity Hub.
    tool_path()     PATH to search for command-line tools (adb, scrcpy).
    host_info()     what this machine is and which platforms it can build.
    build_command() the command that runs a build script (bash, or build.py
                    where there's no bash).
    disk_usage()    total / free bytes of the volume holding a path.
    load_average()  1/5/15-minute load, or None (Windows has none).

Each piece is a class with one implementation per OS, picked once at import
from sys.platform. Tests (and, later, a second machine's description) can
build the others directly: PosixProcessControl(), WindowsLayout(), ...

macOS stays the reference implementation: on a Mac every function here does
exactly what the code it replaced did.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional

from .procs import PosixProcessControl, ProcessControl, Sig, WindowsProcessControl
from .unity import EditorLayout, LinuxLayout, MacLayout, WindowsLayout

IS_MAC = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")

OS_NAME = "macos" if IS_MAC else "windows" if IS_WINDOWS else "linux" if IS_LINUX else sys.platform

proc: ProcessControl = WindowsProcessControl() if IS_WINDOWS else PosixProcessControl()
unity_layout: EditorLayout = (MacLayout() if IS_MAC else WindowsLayout() if IS_WINDOWS
                              else LinuxLayout())

# Which build targets an OS can produce, per Unity's rules: IL2CPP players are
# only built on their own OS (Linux being the exception, via Unity's toolchain
# packages), and iOS needs Xcode. "android" covers Quest. Whether a given
# editor also has the module installed is checked per build, not here.
_BUILDABLE = {
    "macos": ["ios", "android", "macos"],
    "windows": ["android", "windows"],
    "linux": ["android", "linux"],
}


def tool_path() -> str:
    """PATH for finding adb / scrcpy. launchd's PATH has no Homebrew, so on
    a Mac its two prefixes are searched first (as before)."""
    path = os.environ.get("PATH", "")
    if IS_MAC:
        return "/opt/homebrew/bin:/usr/local/bin:" + path
    return path


def python_argv() -> list:
    """This interpreter for a stdlib-only helper script: isolated (-I: the
    venv and cwd don't matter) and in UTF-8 mode, so the log's em dashes and
    arrows are written as UTF-8 whatever Windows' code page is."""
    return [sys.executable, "-X", "utf8", "-I"]


def build_command(script: str, windows: Optional[bool] = None) -> list:
    """argv that runs a build (or a deploy) with the build script `script`:

        build.sh   /bin/bash build.sh                  (macOS, Linux)
        build.sh   python build.py run (next to it)    (Windows: no bash)
        build.py   python build.py run                 (anywhere)

    build.py's `run` is build.sh for every platform except iOS."""
    win = IS_WINDOWS if windows is None else windows
    p = Path(script)
    if p.suffix.lower() == ".py":
        return python_argv() + [str(p), "run"]
    if win:
        return python_argv() + [str(p.with_name("build.py")), "run"]
    return ["/bin/bash", str(p)]


def default_build_script(root: Path) -> Path:
    return root / "scripts" / ("build.py" if IS_WINDOWS else "build.sh")


def disk_usage(path) -> Optional[dict]:
    """{"total", "free", "used"} in bytes for the volume holding path (its
    nearest existing parent), or None. os.statvfs isn't on Windows."""
    p = Path(path).expanduser()
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        u = shutil.disk_usage(str(p))
    except OSError:
        return None
    return {"total": u.total, "free": u.free, "used": u.total - u.free}


def load_average() -> Optional[list]:
    try:
        return [round(x, 2) for x in os.getloadavg()]
    except (AttributeError, OSError):      # AttributeError: Windows
        return None


def host_info() -> dict:
    return {
        "os": OS_NAME,
        "process_control": proc.name,
        "build_platforms": list(_BUILDABLE.get(OS_NAME, [])),
    }


__all__ = [
    "IS_MAC", "IS_WINDOWS", "IS_LINUX", "OS_NAME",
    "proc", "Sig", "ProcessControl", "PosixProcessControl", "WindowsProcessControl",
    "unity_layout", "EditorLayout", "MacLayout", "WindowsLayout", "LinuxLayout",
    "tool_path", "host_info", "python_argv", "build_command", "default_build_script",
    "disk_usage", "load_average",
]
