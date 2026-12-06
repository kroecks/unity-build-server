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

Each piece is a class with one implementation per OS, picked once at import
from sys.platform. Tests (and, later, a second machine's description) can
build the others directly: PosixProcessControl(), WindowsLayout(), ...

macOS stays the reference implementation: on a Mac every function here does
exactly what the code it replaced did.
"""

from __future__ import annotations

import os
import sys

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
    "tool_path", "host_info",
]
