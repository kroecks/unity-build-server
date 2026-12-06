"""
Unity stage: make sure the project's editor version and this platform's
build-support module are installed (via the `unity` CLI), find the editor
executable, and run batchmode methods with their log streamed live.

Ported from build.sh step 2 / 2a and run_unity_method. Where the editor lives
differs per OS (mirrors app/hostos/unity.py, which the server uses; the
build scripts can't import the server):

  macOS    <Hub>/<ver>/Unity.app/Contents/MacOS/Unity
           modules: <ver>/PlaybackEngines (or inside Unity.app)
  Windows  <Hub>\\<ver>\\Editor\\Unity.exe
           modules: <ver>\\Editor\\Data\\PlaybackEngines
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple

from .common import env, err, log, out
from .procs import Exit, call, capture

# Which editor layout to expect. UBS_TEST_HOST_OS lets the tests check the
# macOS / Windows layouts from any machine; nothing else sets it.
_HOST = os.environ.get("UBS_TEST_HOST_OS") or sys.platform
IS_MAC = _HOST == "darwin"
IS_WINDOWS = _HOST == "win32"


# --- Project ---------------------------------------------------------------- #

def target_version(project_dir: str) -> str:
    """m_EditorVersion from ProjectSettings/ProjectVersion.txt."""
    path = Path(project_dir) / "ProjectSettings" / "ProjectVersion.txt"
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        err(f"awk: cannot open {path} (No such file or directory)")
        raise Exit(2)
    for ln in lines:
        if "m_EditorVersion:" in ln:
            parts = ln.split(": ")
            return "".join((parts[1] if len(parts) > 1 else "").split())
    return ""


# --- The unity CLI ---------------------------------------------------------- #

def unity_cli() -> str:
    return shutil.which("unity") or "unity"


def parse_editors(raw: str) -> Tuple[List[dict], bool]:
    """Normalize `unity editors -i --json` into [{version, path}] (same rules
    as scripts/parse_editors.py). ok=False if it isn't the expected shape."""
    try:
        data = json.loads(raw.strip())
    except ValueError:
        return [], False
    items = None
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        if isinstance(data.get("items"), list):
            items = data["items"]
        elif isinstance(data.get("data"), dict) and isinstance(data["data"].get("items"), list):
            items = data["data"]["items"]
    if items is None:
        return [], False
    found = []
    for e in items:
        if isinstance(e, dict) and e.get("version"):
            found.append({"version": e["version"], "path": e.get("location") or e.get("path") or ""})
    return found, True


def list_editors() -> Tuple[List[dict], bool, str]:
    rc, raw = capture([unity_cli(), "editors", "-i", "--json"])
    eds, ok = parse_editors(raw)
    return eds, ok, raw


def modules_for(platform: str) -> List[str]:
    """Build-support modules to install. Android needs the SDK/NDK and
    OpenJDK child modules too, or the Gradle step fails."""
    if env("UBS_UNITY_MODULES"):
        return env("UBS_UNITY_MODULES").split()
    if platform == "android":
        return ["android", "android-sdk-ndk-tools", "android-open-jdk"]
    if platform == "windows":
        return ["windows-il2cpp"]
    return ["ios"]


# --- Where the editor is ---------------------------------------------------- #

def executable_from_cli_path(p: str) -> str:
    """The CLI gives the editor's bundle / folder / exe; -> its executable."""
    if IS_WINDOWS:
        if p.lower().endswith(".exe"):
            return p
        if os.path.basename(p.rstrip("\\/")).lower() == "editor":
            return os.path.join(p, "Unity.exe")
        return os.path.join(p, "Editor", "Unity.exe")
    if IS_MAC:
        return f"{p}/Contents/MacOS/Unity"
    return p if os.path.basename(p) == "Unity" else os.path.join(p, "Editor", "Unity")


def fallback_executable(version: str) -> str:
    if IS_WINDOWS:
        pf = env("ProgramFiles", r"C:\Program Files")
        return os.path.join(pf, "Unity", "Hub", "Editor", version, "Editor", "Unity.exe")
    if IS_MAC:
        return f"{Path.home()}/Applications/Unity/Hub/Editor/{version}/Unity.app/Contents/MacOS/Unity"
    return str(Path.home() / "Unity" / "Hub" / "Editor" / version / "Editor" / "Unity")


def editor_root(unity_exec: str) -> str:
    """The Hub editor folder (<Hub>/<version>) for an executable."""
    # macOS: <root>/Unity.app/Contents/MacOS/Unity; others: <root>/Editor/Unity[.exe]
    up = ("..", "..", "..") if IS_MAC else ("..",)
    return os.path.normpath(os.path.join(os.path.dirname(unity_exec), *up))


def playback_engine_dirs(root: str) -> List[str]:
    if IS_MAC:
        return [f"{root}/PlaybackEngines", f"{root}/Unity.app/Contents/PlaybackEngines"]
    return [os.path.join(root, "Editor", "Data", "PlaybackEngines")]


def _executable(p: str) -> bool:
    return os.path.isfile(p) and os.access(p, os.X_OK)


def module_missing(root: str, platform: str) -> str:
    """"" if this platform's build support is installed, else what's missing.
    Module presence = its PlaybackEngines folder."""
    for pe in playback_engine_dirs(root):
        if platform == "android":
            ap = os.path.join(pe, "AndroidPlayer")
            if all(os.path.isdir(os.path.join(ap, x)) for x in ("", "SDK", "NDK", "OpenJDK")):
                return ""
        elif platform == "windows":
            # Windows Build Support ships with a Windows editor; IL2CPP is the
            # extra module, seen as its player variations.
            if _has_il2cpp_variation(os.path.join(pe, "WindowsStandaloneSupport", "Variations")):
                return ""
        elif os.path.isdir(os.path.join(pe, "iOSSupport")):
            return ""
    if platform == "android":
        return "Android Build Support (+ Android SDK & NDK Tools + OpenJDK)"
    if platform == "windows":
        return "Windows Build Support (IL2CPP)"
    return "iOS Build Support"


def _has_il2cpp_variation(variations: str) -> bool:
    try:
        return any("il2cpp" in name.lower() for name in os.listdir(variations))
    except OSError:
        return False


def msvc_problem() -> str:
    """IL2CPP on Windows compiles the generated C++ with Visual Studio's C++
    tools. "" when they're installed (or this isn't really Windows); else
    what's missing, so the build fails up front instead of deep in IL2CPP."""
    if os.name != "nt":
        return ""
    pf86 = env("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = os.path.join(pf86, "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not os.path.isfile(vswhere):
        return "Visual Studio (or its Build Tools) isn't installed"
    rc, out = capture([vswhere, "-latest", "-products", "*", "-requires",
                       "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"])
    if rc != 0 or not out.strip():
        return "Visual Studio is installed without the C++ build tools (\"Desktop development with C++\")"
    return ""


def ensure_editor(version: str, platform: str, build_target: str) -> str:
    """Step 2 / 2a: install the editor version and this platform's module if
    needed (fast path: already there = do nothing). The executable's path."""
    # An unauthenticated CLI returns an error string, not JSON; check first.
    if call([unity_cli(), "auth", "status"], quiet_stdout=True, quiet_stderr=True) != 0:
        log("ERROR: Unity CLI is not signed in.")
        err("  'unity auth status' failed. For unattended builds set a service account:")
        err("    export UNITY_SERVICE_ACCOUNT_ID=...    export UNITY_SERVICE_ACCOUNT_SECRET=...")
        err("  (these live in the launchd plist; a hand-run shell won't have them unless you export them)")
        err("  Or sign in interactively once with: unity auth login")
        raise Exit(1)
    editors, list_ok, raw = list_editors()
    if not list_ok:
        # Never run uninstalls against a list we couldn't read.
        log("WARNING: could not parse 'unity editors -i --json' output.")
        err("  Raw output was:")
        err(f"  {raw}")
        err(f"  Skipping version management and attempting install of {version} directly.")
        editors = []
    mods = modules_for(platform)
    if any(e["version"] == version for e in editors):
        log(f"Unity {version} already installed — fast path")
    else:
        log(f"Unity {version} not installed")
        if env("UBS_RECLAIM_DISK", "1") == "1" and list_ok:
            log("Reclaiming disk: removing other editor versions")
            for e in editors:
                if e["version"] != version:
                    out(f"uninstalling {e['version']}")
                    call([unity_cli(), "uninstall", "-e", e["version"]])
        log(f"Installing Unity {version} with modules: {' '.join(mods)}")
        rc = call([unity_cli(), "install", version, "-m", *mods])
        if rc != 0:
            raise Exit(rc)
        editors, ok, _ = list_editors()   # re-read so the path resolves below
        if not ok:
            editors = []
    path = next((e.get("path", "") for e in editors if e["version"] == version), "")
    unity_exec = executable_from_cli_path(path)
    if not _executable(unity_exec):
        unity_exec = fallback_executable(version)
    if not _executable(unity_exec):
        log(f"ERROR: could not locate the Unity executable for {version}")
        err(f"  Looked at: {unity_exec}")
        raise Exit(1)
    log(f"Unity executable: {unity_exec}")

    # 2a: an editor can be installed (fast path) yet lack this platform's
    # module, e.g. installed earlier for iOS only.
    root = editor_root(unity_exec)
    missing = module_missing(root, platform)
    if missing:
        log(f"Unity {version} is missing: {missing} — installing module(s) {' '.join(mods)}")
        call([unity_cli(), "install", version, "-m", *mods])
        missing = module_missing(root, platform)
        if missing:
            log(f"ERROR: {missing} is still not installed for Unity {version}.")
            err(f"  Looked under: {playback_engine_dirs(root)[0]}")
            err(f"  Add it in Unity Hub → Installs → {version} → Add modules, then rebuild.")
            raise Exit(1)
    log(f"{build_target} build support present")
    return unity_exec


# --- Running Unity ---------------------------------------------------------- #

def _tail(path: Path, stop: threading.Event) -> None:
    """Follow Unity's log file into our stdout. The file is reopened for each
    read, so Unity (which wants to own its log) never finds it held open."""
    pos = 0
    out_b = sys.stdout.buffer
    while True:
        done = stop.is_set()
        try:
            with open(path, "rb") as f:
                f.seek(pos)
                chunk = f.read()
        except OSError:
            chunk = b""
        if chunk:
            pos += len(chunk)
            try:
                out_b.write(chunk)
                out_b.flush()
            except (OSError, ValueError):
                pass
            continue
        if done:
            return
        stop.wait(0.25)


def run_unity(unity_exec: str, project_dir: str, build_target: str, method: str,
              log_file: Path, extra: Optional[List[str]] = None) -> int:
    """Run a Unity batchmode -executeMethod call, streaming its log live.
    Unity on macOS can't log to /dev/stdout ("Unable to open log file"), so it
    logs to a file that is followed into the build log. Unity's exit status."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_file.write_bytes(b"")
    sys.stdout.flush()
    stop = threading.Event()
    t = threading.Thread(target=_tail, args=(log_file, stop), daemon=True)
    t.start()
    try:
        rc = call([unity_exec, "-batchmode", "-nographics", "-quit",
                   "-projectPath", project_dir, "-executeMethod", method,
                   "-buildTarget", build_target, "-logFile", str(log_file), *(extra or [])])
    finally:
        time.sleep(1)            # let the last lines land
        stop.set()
        t.join(timeout=10)
    return rc


def tail_lines(path: Path, n: int = 40) -> None:
    """`tail -n 40 file 2>/dev/null || true` into the build log."""
    try:
        data = path.read_bytes()
    except OSError:
        return
    lines = data.split(b"\n")
    if data.endswith(b"\n"):
        lines = lines[:-1]
    tail = b"\n".join(lines[-n:]) + (b"\n" if data.endswith(b"\n") else b"")
    sys.stdout.flush()
    sys.stdout.buffer.write(tail)
    sys.stdout.buffer.flush()
