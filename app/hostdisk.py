"""
Where the build machine's disk space goes, and getting it back.

The load bar only says how full each volume is. This module answers *what* is
filling it, with the build machine's own disk (the one macOS lives on) as the
main concern: clones and build output can sit on a roomy USB drive, but Unity
editors, Xcode, simulator runtimes, caches and logs all land on the internal
disk no matter what.

A scan builds a report of items, each with:
  - group     toolchains | caches | logs | projects
  - bytes     measured size (du; cached for big, slow-to-measure installs)
  - used_by   projects (or devices) that need it — empty means nothing here does
  - action    how to reclaim it (clear / uninstall / delete), if it can be

Nothing is ever deleted from a path the client sends: the client names item
ids from the last report, and every action runs on the path the server
discovered itself. Toolchain removals refuse while a build is running, and
refuse items still in use unless forced.

Also estimates capacity: how many more projects like the current ones fit on
each volume, and how many more Unity editor versions fit on the host.
"""

import json
import os
import plistlib
import re
import shutil
import tempfile
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .hostos import unity_layout as _LAYOUT
from . import outputdirs

HOME = Path.home()
GB = 1_000_000_000

# Installs that rarely change: reuse a cached size when the top folder's mtime
# hasn't moved, instead of walking hundreds of thousands of files every scan.
STATIC_KINDS = {"unity_editor", "unity_module", "xcode", "app"}
STATIC_MAX_AGE = 7 * 86400

# Free space to keep in reserve before counting room for more work. macOS
# needs slack for swap and updates; a Unity/Xcode build writes temp files too.
HOST_RESERVE = (20 * GB, 0.10)     # max(20 GB, 10% of the volume)
DATA_RESERVE = (10 * GB, 0.05)     # other volumes (USB): max(10 GB, 5%)
EDITOR_GUESS = 9 * GB              # an editor + one platform module, if none measured

# Unity build-support modules (dirs under PlaybackEngines) -> label, platform.
MODULES = {
    "iOSSupport": ("iOS Build Support", "ios"),
    "AndroidPlayer": ("Android Build Support (SDK, NDK, OpenJDK)", "android"),
    "MacStandaloneSupport": ("Mac Build Support", "mac"),
    "WindowsStandaloneSupport": ("Windows Build Support", "windows"),
    "LinuxStandaloneSupport": ("Linux Build Support", "linux"),
    "WebGLSupport": ("WebGL Build Support", "webgl"),
    "AppleTVSupport": ("tvOS Build Support", "tvos"),
    "VisionOSPlayer": ("visionOS Build Support", "visionos"),
    "VisionOSSupport": ("visionOS Build Support", "visionos"),
}

SIM_PLATFORMS = {
    "com.apple.platform.iphonesimulator": "iOS",
    "com.apple.platform.appletvsimulator": "tvOS",
    "com.apple.platform.watchsimulator": "watchOS",
    "com.apple.platform.xrsimulator": "visionOS",
}

_BUILD_FILE = re.compile(r"^([0-9a-f]{8,40})\.(log|phases\.jsonl|exit\.json)$")


@dataclass
class Context:
    """What the server tells us about itself."""
    log_dir: Path
    output_root: Path
    builds_root: Path
    cache_path: Path
    server_logs: list                      # extra server stdout/err log files
    projects: Callable[[], list]           # -> [{id, name, platform, unity_version, local_path, ready}]
    devices: Callable[[], list]            # -> device dicts (devices.DeviceStore.list())
    busy: Callable[[], bool]               # a build is running
    log_keep: Callable[[], set]            # build ids whose logs must stay
    history_ids: Callable[[], set]         # build ids still in history
    launch_dir: Optional[Path] = None      # Launch tab runs: <log_dir>/runs/<run id>/
    launch_active: Callable[[], set] = lambda: set()
    launch_delete: Callable[[str], bool] = lambda rid: False
    # Simulators / emulators the server manages (virtual.VirtualDevices.usage):
    # which runtimes / system images they use, and where they're stored.
    virtual_usage: Callable[[], dict] = lambda: {}


CTX: Optional[Context] = None
_lock = threading.Lock()
_state = {"state": "idle", "started": None, "finished": None, "again": False,
          "progress": {"done": 0, "total": 0, "current": ""}, "error": ""}
_report: Optional[dict] = None
_items: dict = {}                          # id -> item (with private "_act")


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

def _run(cmd: list, timeout: float = 30) -> tuple:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except Exception as e:
        return 127, "", repr(e)


def _dev(p: Path) -> Optional[int]:
    try:
        return os.stat(p).st_dev
    except OSError:
        return None


def _mtime(p: Path) -> float:
    try:
        return os.stat(p).st_mtime
    except OSError:
        return 0.0


def _alloc(st: os.stat_result) -> int:
    """Bytes allocated on disk; Windows has no st_blocks, so its file size."""
    blocks = getattr(st, "st_blocks", None)
    return blocks * 512 if blocks is not None else st.st_size


def _walk_bytes(path: Path) -> int:
    """Allocated bytes of a tree, without following symlinks or leaving the volume."""
    total = 0
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if not os.path.isdir(path):
        return _alloc(st)
    dev = st.st_dev
    for root, dirs, files in os.walk(path, followlinks=False):
        keep = []
        for d in dirs:
            try:
                if os.lstat(os.path.join(root, d)).st_dev == dev:
                    keep.append(d)
            except OSError:
                pass
        dirs[:] = keep
        for f in files:
            try:
                total += _alloc(os.lstat(os.path.join(root, f)))
            except OSError:
                pass
    return total


def du_bytes(path: Path) -> Optional[int]:
    """Size on disk. `du` is much faster than Python on big trees (Xcode is
    ~400k files) and counts APFS allocation the way Finder does."""
    if not os.path.lexists(path):
        return None
    if os.name != "nt" and shutil.which("du"):
        rc, out, _ = _run(["du", "-skx", str(path)], timeout=1200)
        lines = out.strip().splitlines()
        # du exits 1 on unreadable subfolders but still prints the total.
        if lines:
            try:
                return int(lines[-1].split()[0]) * 1024
            except (ValueError, IndexError):
                pass
    return _walk_bytes(path)


def _volume(path: Path) -> dict:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        u = shutil.disk_usage(p)          # os.statvfs isn't on Windows
    except OSError:
        return {}
    total, free = u.total, u.free
    return {"path": str(p), "dev": _dev(p), "total": total, "free": free, "used": total - free}


def _load_cache() -> dict:
    try:
        return json.loads(CTX.cache_path.read_text())
    except Exception:
        return {}


def _save_cache(data: dict) -> None:
    try:
        tmp = CTX.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, CTX.cache_path)
    except OSError:
        pass


def _project_unity_version(p: dict) -> str:
    """The version on disk wins over the registry: a branch can bump it."""
    lp = p.get("local_path") or ""
    if lp:
        try:
            m = re.search(r"m_EditorVersion:\s*(\S+)",
                          (Path(lp) / "ProjectSettings" / "ProjectVersion.txt").read_text())
            if m:
                return m.group(1)
        except OSError:
            pass
    return p.get("unity_version") or ""


def _ref(p: dict, why: str = "") -> dict:
    return {"id": p["id"], "name": p["name"], "platform": p.get("platform", ""), "why": why}


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #

def _item(id_, group, kind, label, path=None, **kw) -> dict:
    it = {"id": id_, "group": group, "kind": kind, "label": label,
          "path": str(path) if path else "", "bytes": None, "detail": "",
          "used_by": [], "status": "", "action": None, "children": []}
    it.update(kw)
    return it


def _act(kind: str, label: str, risk: str, note: str, **private) -> dict:
    """risk: regenerates (rebuilt / re-downloaded on demand), careful (may hold
    something you want), reinstall (a later build installs it again)."""
    return {"kind": kind, "label": label, "risk": risk, "note": note, "_": private}


def _unity_editors() -> dict:
    """version -> editor dir (<Hub root>/<version>; holds Unity.app on a Mac)."""
    found = {}
    cli = shutil.which("unity")
    if cli:
        rc, out, _ = _run([cli, "editors", "-i", "--json"], timeout=45)
        try:
            data = json.loads(out)
            items = data if isinstance(data, list) else (
                data.get("items") or (data.get("data") or {}).get("items") or [])
            for e in items:
                loc = e.get("location") or e.get("path") or ""
                if e.get("version") and loc:
                    found[e["version"]] = _LAYOUT.editor_dir_from_location(loc)
        except Exception:
            pass
    for root in _LAYOUT.roots():
        try:
            for d in root.iterdir():
                if _LAYOUT.is_editor_dir(d):
                    found.setdefault(d.name, d)
        except OSError:
            pass
    return found


def _discover_unity(projects: list, items: list) -> None:
    need = {}                                   # version -> [project]
    for p in projects:
        v = _project_unity_version(p)
        if v:
            need.setdefault(v, []).append(p)
    editors = _unity_editors()
    for ver, edir in sorted(editors.items()):
        users = need.get(ver, [])
        it = _item(f"unity:{ver}", "toolchains", "unity_editor", f"Unity {ver}", edir,
                   used_by=[_ref(p, f"{p.get('platform', 'ios')} project") for p in users],
                   status="required" if users else "unused")
        it["action"] = _act(
            "unity_uninstall", "Uninstall", "reinstall",
            "A project that needs this version later reinstalls it on its next build "
            "(several GB download, adds 10–30 min to that build).",
            version=ver, path=str(edir))
        mods_json = _modules_json(edir)
        for pe, removable in _LAYOUT.playback_engines(edir):
            try:
                subs = sorted(x for x in pe.iterdir() if x.is_dir())
            except OSError:
                continue
            for m in subs:
                label, plat = MODULES.get(m.name, (m.name, ""))
                musers = [p for p in users if p.get("platform", "ios") == plat]
                mid = f"unitymod:{ver}:{m.name}"
                child = _item(mid, "toolchains", "unity_module", label, m,
                              used_by=[_ref(p) for p in musers],
                              status="required" if musers else ("built-in" if not removable else "unused"))
                if not removable:
                    child["detail"] = "Part of the editor itself; goes away only with the editor."
                elif _module_entries(mods_json, m, edir):
                    child["action"] = _act(
                        "unity_module_remove", "Remove module", "reinstall",
                        "A build for this platform reinstalls the module automatically.",
                        path=str(m), editor=str(edir), version=ver)
                else:
                    child["detail"] = "Not listed in the editor's modules.json; remove it from Unity Hub."
                it["children"].append(child)
        doc = edir / "Documentation"
        if doc.is_dir():
            child = _item(f"unitymod:{ver}:Documentation", "toolchains", "unity_module",
                          "Offline documentation", doc, status="unused")
            if _module_entries(mods_json, doc, edir):
                child["action"] = _act("unity_module_remove", "Remove", "reinstall",
                                       "Builds never need the offline docs.",
                                       path=str(doc), editor=str(edir), version=ver)
            it["children"].append(child)
        items.append(it)
    # Versions projects ask for that aren't installed: a build will download them.
    for ver, users in sorted(need.items()):
        if ver not in editors:
            items.append(_item(f"unity-missing:{ver}", "toolchains", "unity_missing",
                               f"Unity {ver} (not installed)", None, bytes=0,
                               used_by=[_ref(p) for p in users], status="missing",
                               detail="The next build of these projects installs it — "
                                      "budget ~5–12 GB on this disk."))
    hub = _LAYOUT.hub_app()
    if hub and hub.exists():
        items.append(_item("app:unityhub", "toolchains", "app", "Unity Hub", hub,
                           status="required" if projects else "unused",
                           detail="Installs and manages the editors."))


def _modules_json(edir: Path) -> list:
    try:
        data = json.loads((edir / "modules.json").read_text())
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _module_entries(mods: list, mdir: Path, edir: Path) -> list:
    """Hub's modules.json entries installed under this module folder."""
    out, target = [], str(mdir).rstrip("/")
    edir = str(edir).rstrip("/")
    for e in mods:
        dest = str(e.get("destination") or "").replace("{UNITY_PATH}", edir).rstrip("/")
        if dest and (dest == target or dest.startswith(target + "/")):
            out.append(e)
    return out


def _discover_xcode(projects: list, items: list) -> None:
    rc, out, _ = _run(["xcode-select", "-p"], timeout=10)
    selected = ""
    m = re.match(r"(.*?\.app)/", out.strip() + "/")
    if rc == 0 and m:
        selected = m.group(1)
    ios = [p for p in projects if p.get("platform", "ios") == "ios"]
    apps = []
    for root in (Path("/Applications"), HOME / "Applications"):
        try:
            apps += sorted(root.glob("Xcode*.app"))
        except OSError:
            pass
    for app in apps:
        ver = ""
        try:
            with open(app / "Contents/version.plist", "rb") as f:
                ver = plistlib.load(f).get("CFBundleShortVersionString", "")
        except Exception:
            pass
        is_sel = str(app) == selected
        users = ios if is_sel else []
        it = _item(f"xcode:{app}", "toolchains", "xcode", f"Xcode {ver}".strip(), app,
                   used_by=[_ref(p, "iOS project") for p in users],
                   status="required" if users else ("selected" if is_sel else "unused"),
                   detail="Active (xcode-select)" if is_sel else
                          "Not the active Xcode — builds don't use it.")
        if not is_sel:
            it["action"] = _act("rmtree", "Delete", "careful",
                                "Deletes the app. Fails if it was installed by another "
                                "user (App Store installs): drag it to the Trash instead.",
                                path=str(app))
        items.append(it)
    if shutil.which("xcrun"):
        _discover_sim_runtimes(projects, items)


def _vkey(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def _discover_sim_runtimes(projects: list, items: list) -> None:
    """Simulator runtimes, marked needed when the server's simulators use them.
    One runtime per iOS version is what CoreSimulator actually uses (the one
    `simctl list runtimes` reports); older downloads of the same version are
    leftovers. The newest iOS runtime is kept while there's an iOS project, so
    Simulator builds always have one to run on, simulators made or not."""
    rc, out, _ = _run(["xcrun", "simctl", "runtime", "list", "-j"], timeout=60)
    try:
        data = json.loads(out) if rc == 0 else {}
    except Exception:
        data = {}
    rc, out, _ = _run(["xcrun", "simctl", "list", "runtimes", "-j"], timeout=60)
    # Every usable runtime build, with the models it supports. Two builds of
    # one iOS version can both be in use: Apple ships device-specific builds
    # for new hardware (e.g. one that runs only the newest model).
    active: dict = {}                               # (identifier, build) -> [model names]
    listed = False
    try:
        for r in (json.loads(out) if rc == 0 else {}).get("runtimes") or []:
            listed = True
            if r.get("isAvailable", True):
                active[(r.get("identifier", ""), r.get("buildversion", ""))] = [
                    x.get("name") or x.get("identifier", "") for x in r.get("supportedDeviceTypes") or []]
    except Exception:
        pass
    try:
        usage = CTX.virtual_usage() or {}
    except Exception:
        usage = {}
    in_use = usage.get("runtimes") or {}
    ios_projects = [p for p in projects if p.get("platform", "ios") == "ios"]
    # Kept for Simulator builds: of the newest iOS version, the build that runs
    # the most iPhone models (the general one, not a device-specific build).
    ios_builds = [(k, v) for k, v in active.items() if ".SimRuntime.iOS-" in k[0]]
    keep_key = max(ios_builds, key=lambda kv: (_vkey(kv[0][0].rsplit(".", 1)[-1]),
                                               sum(1 for n in kv[1] if "iPhone" in n)), default=(None, []))[0]
    for uuid, r in sorted(data.items(), key=lambda kv: (kv[1].get("platformIdentifier", ""),
                                                          _vkey(kv[1].get("version", "")))):
        plat = SIM_PLATFORMS.get(r.get("platformIdentifier", ""), "Simulator")
        ident = r.get("runtimeIdentifier") or ""
        build = r.get("build") or ""
        last = r.get("lastUsedAt") or ""
        # Usable = simctl lists this build (unknown: assume usable rather
        # than call something in use a leftover).
        models = active.get((ident, build))
        is_active = (not listed) or not ident or not build or models is not None
        users = []
        if is_active:
            users = [{"id": n, "name": n, "why": "server simulator"} for n in in_use.get(ident, [])]
            if not users and keep_key == (ident, build) and ios_projects:
                users = [{"id": "sim-builds", "name": "Simulator builds",
                          "why": "newest general iOS runtime (kept so Simulator builds can run)"}]
        runs = ""
        if models is not None:
            phones = [n for n in models if "iPhone" in n]
            runs = (f" Runs {len(models)} model(s)" + (f": {', '.join(models[:3])}" if len(models) <= 3 else "")
                    + ("" if phones or not models else " (no iPhones)") + ".")
        if users:
            detail = runs.strip()
        elif not is_active:
            detail = (f"{plat} {r.get('version', '')} build {build} isn't usable by Xcode (not in "
                      f"`simctl list runtimes`).")
        else:
            detail = ("No simulator of the server's uses it." + runs
                      + (f" Last used {last[:10]}." if last else ""))
        it = _item(f"simrt:{uuid}", "toolchains", "sim_runtime",
                   f"{plat} {r.get('version', '')} Simulator runtime" + (f" ({build})" if build else ""),
                   r.get("path") or r.get("runtimeBundlePath") or "",
                   bytes=r.get("sizeBytes"), status="required" if users else "unused",
                   used_by=users, detail=detail)
        if r.get("deletable", True):
            it["action"] = _act("simctl_runtime_delete", "Delete", "regenerates",
                                "Re-download it from Xcode → Settings → Components if you "
                                "ever need it.", uuid=uuid)
        items.append(it)


def _discover_virtual(items: list) -> None:
    """The server's own simulators and the Android emulator SDK (normally on
    the USB drive), with the system images no emulator uses."""
    try:
        u = CTX.virtual_usage() or {}
    except Exception:
        return
    sset = Path(u.get("sim_set") or "")
    if u.get("sim_set") and sset.is_dir():
        items.append(_item("virtual:sims", "toolchains", "virtual", "Server's iOS Simulators", sset,
                           status="required" if u.get("sims") else "info",
                           used_by=[{"id": "sims", "name": f"{u.get('sims')} simulator(s)", "why": ""}]
                           if u.get("sims") else [],
                           detail="Simulator devices and their data (manage them in Devices: "
                                  "erase or delete each one)."))
    sdk = Path(u.get("sdk") or "")
    if not u.get("sdk") or not sdk.is_dir():
        return
    imgs = u.get("images") or {}
    it = _item("virtual:sdk", "toolchains", "app", "Android emulator SDK", sdk,
               status="required" if u.get("avds") else "info",
               used_by=[{"id": "avds", "name": f"{u.get('avds')} emulator(s)", "why": ""}] if u.get("avds") else [],
               detail="Emulator, system images and AVDs (dev/setup-android-emulator.sh).")
    base = sdk / "system-images"
    try:
        dirs = sorted(base.glob("*/*/*"))
    except OSError:
        dirs = []
    for d in dirs:
        if not d.is_dir():
            continue
        rel = "system-images/" + "/".join(d.relative_to(base).parts)
        users = [{"id": n, "name": n, "why": "emulator"} for n in imgs.get(rel, [])]
        child = _item(f"sysimg:{rel}", "toolchains", "system_image",
                      "System image " + " · ".join(d.relative_to(base).parts), d,
                      used_by=users, status="required" if users else "unused",
                      detail="" if users else "No emulator uses it.")
        child["action"] = _act("rmtree", "Delete", "regenerates",
                               "Re-install with sdkmanager (dev/setup-android-emulator.sh) if needed.",
                               path=str(d))
        it["children"].append(child)
    items.append(it)


def _discover_device_support(devices: list, items: list) -> None:
    ios = [d for d in devices if d.get("platform") == "ios" and not d.get("virtual")]
    for base, osname in ((HOME / "Library/Developer/Xcode/iOS DeviceSupport", "iOS"),
                         (HOME / "Library/Developer/Xcode/watchOS DeviceSupport", "watchOS"),
                         (HOME / "Library/Developer/Xcode/tvOS DeviceSupport", "tvOS")):
        try:
            dirs = sorted(x for x in base.iterdir() if x.is_dir())
        except OSError:
            continue
        for d in dirs:
            users = []
            if osname == "iOS":
                for dev in ios:
                    b, v = dev.get("os_build") or "", dev.get("os_version") or ""
                    if (b and f"({b})" in d.name) or (v and re.search(
                            rf"(^|\s){re.escape(v)}(\s|$)", d.name)):
                        users.append({"id": dev["id"], "name": dev.get("name", dev["id"]),
                                      "why": "device on this iOS"})
            it = _item(f"devsupport:{osname}:{d.name}", "caches", "device_support",
                       f"{osname} {d.name} device symbols", d,
                       used_by=users, status="required" if users else "unused",
                       detail="Debug symbols Xcode copies from a device the first time it "
                              "connects. Rebuilt automatically (a few minutes) on reconnect.")
            it["action"] = _act("rmtree", "Delete", "regenerates",
                                "Xcode copies them again when a device on this OS connects.",
                                path=str(d))
            items.append(it)


def _discover_caches(items: list) -> None:
    L = HOME / "Library"
    caches = [
        ("cache:deriveddata", "Xcode DerivedData", L / "Developer/Xcode/DerivedData",
         "Xcode build intermediates. The server's builds keep theirs in the output "
         "folder, so this is from manual Xcode use.", "regenerates"),
        ("cache:simcaches", "Simulator caches", L / "Developer/CoreSimulator/Caches",
         "dyld caches for simulators; rebuilt when a simulator boots.", "regenerates"),
        ("cache:gradle", "Gradle caches (Android builds)", HOME / ".gradle/caches",
         "Downloaded Android dependencies and build caches. The next Android build "
         "re-downloads what it needs (slower once).", "regenerates"),
        ("cache:gradle-wrapper", "Gradle distributions", HOME / ".gradle/wrapper/dists",
         "Gradle versions downloaded by wrappers; re-downloaded on demand.", "regenerates"),
        ("cache:upm", "Unity package cache", L / "Unity/cache",
         "Global cache of downloaded Unity packages; projects re-download on next open.",
         "regenerates"),
        ("cache:unity-caches", "Unity caches", L / "Caches/com.unity3d.UnityEditor",
         "Editor caches; rebuilt on demand.", "regenerates"),
        ("cache:unityhub-dl", "Unity Hub downloads", L / "Application Support/UnityHub/downloads",
         "Leftover installer downloads.", "regenerates"),
        ("cache:homebrew", "Homebrew downloads", L / "Caches/Homebrew",
         "Downloaded bottles and installers; safe to clear.", "regenerates"),
        ("cache:pip", "pip cache", L / "Caches/pip", "Python package downloads.", "regenerates"),
    ]
    for id_, label, path, detail, risk in caches:
        if path.is_dir():
            it = _item(id_, "caches", "cache", label, path, detail=detail, status="cache")
            it["action"] = _act("clear_dir", "Clear", risk, detail, path=str(path),
                                needs_idle=True)
            items.append(it)
    arch = L / "Developer/Xcode/Archives"
    if arch.is_dir():
        it = _item("cache:archives", "caches", "cache", "Xcode Archives (manual)", arch,
                   status="keep?", detail="Archives made from Xcode by hand. They hold the "
                   "dSYMs for symbolicating crashes of builds you shipped — keep the ones "
                   "you released. The server's own archives live with each build's output.")
        it["action"] = _act("clear_dir", "Clear all", "careful",
                            "Removes every archive, including dSYMs for shipped versions.",
                            path=str(arch), needs_idle=True)
        items.append(it)
    sims = L / "Developer/CoreSimulator/Devices"
    if sims.is_dir() and shutil.which("xcrun"):
        it = _item("cache:simdevices", "caches", "cache", "Xcode's simulator devices", sims,
                   status="unused", detail="Simulators made by Xcode (its default set). The server's "
                   "own simulators are kept separately and aren't touched by this.")
        it["action"] = _act("simctl_delete", "Delete all", "regenerates",
                            "Deletes every simulator device and its data; Xcode recreates "
                            "the defaults when needed.", needs_idle=True)
        items.append(it)
    tmp = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    if tmp.is_dir():
        items.append(_item("info:tmp", "caches", "cache", "Temporary files ($TMPDIR)", tmp,
                           status="info", detail="Cleared by macOS on restart. Not touched "
                           "from here: running builds use it."))


def _classify_build_logs() -> dict:
    keep, hist = CTX.log_keep(), CTX.history_ids()
    files = {"kept": [], "deletable": [], "orphan": [], "onboard": []}
    try:
        entries = list(os.scandir(CTX.log_dir))
    except OSError:
        return files
    for e in entries:
        if not e.is_file(follow_symlinks=False):
            continue
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        rec = (e.path, st.st_blocks * 512, st.st_mtime)
        m = _BUILD_FILE.match(e.name)
        if m:
            bid = m.group(1)
            if bid in keep:
                files["kept"].append(rec)
            elif bid in hist:
                files["deletable"].append(rec)
            else:
                files["orphan"].append(rec)
        elif e.name.startswith("onboard-") and e.name.endswith(".log"):
            files["onboard"].append(rec)
    return files


def _launch_runs() -> tuple:
    """(kept, deletable) run dirs, each [(path, started_at)]. Kept: active runs
    and the newest finished one (so the Launch tab still shows its logs)."""
    d = CTX.launch_dir
    if not d or not d.is_dir():
        return [], []
    active = CTX.launch_active()
    done, kept = [], []
    for p in d.iterdir():
        if not p.is_dir():
            continue
        try:
            t = json.loads((p / "run.json").read_text()).get("started_at") or p.stat().st_mtime
        except Exception:
            t = _mtime(p)
        (kept if p.name in active else done).append((p, t))
    done.sort(key=lambda x: -x[1])
    return kept + done[:1], done[1:]


def _discover_logs(items: list) -> None:
    kept_runs, old_runs = _launch_runs()
    if kept_runs or old_runs:
        it = _item("logs:launch", "logs", "logs", "Launch run logs (device logs)", CTX.launch_dir,
                   status="logs",
                   detail=f"{len(old_runs)} finished run(s) can be cleared. Kept: running "
                          f"runs and the newest finished one.")
        it["_runs"] = (kept_runs, old_runs)
        it["action"] = _act("launch_runs", "Clear", "regenerates",
                            "Removes finished runs and their logs from the Launch tab.")
        items.append(it)
    f = _classify_build_logs()
    kept = sum(r[1] for r in f["kept"])
    dele = sum(r[1] for r in f["deletable"]) + sum(r[1] for r in f["orphan"])
    nb = len({Path(r[0]).name.split(".")[0] for r in f["deletable"] + f["orphan"]})
    it = _item("logs:builds", "logs", "logs", "Build logs (this server)", CTX.log_dir,
               bytes=kept + dele, reclaimable=dele, status="logs",
               detail=f"{nb} build(s) can be cleared. Kept: the newest build of each "
                      f"project and anything running or queued.")
    it["action"] = _act("build_logs", "Clear", "regenerates",
                        "Old builds stay in history but their log viewer will be empty.")
    items.append(it)
    if f["onboard"]:
        b = sum(r[1] for r in f["onboard"])
        it = _item("logs:onboard", "logs", "logs", "Onboarding (clone) logs", CTX.log_dir,
                   bytes=b, reclaimable=b, status="logs")
        it["action"] = _act("onboard_logs", "Clear", "regenerates",
                            "Only logs of finished onboardings are removed.")
        items.append(it)
    srv = [Path(p) for p in CTX.server_logs if Path(p).is_file()]
    try:
        srv += [x for x in CTX.log_dir.iterdir()
                if x.is_file() and re.search(r"\.(out|err)\.log$|^server.*\.log$", x.name)
                and x not in srv]
    except OSError:
        pass
    if srv:
        b = sum(_walk_bytes(x) for x in srv)
        it = _item("logs:server", "logs", "logs", "Server output log", srv[0],
                   bytes=b, reclaimable=b, status="logs",
                   detail="The service's own stdout/stderr. Emptied in place (the running "
                          "server keeps writing to it).")
        it["action"] = _act("truncate", "Empty", "regenerates", "",
                            paths=[str(x) for x in srv])
        items.append(it)
    L = HOME / "Library"
    others = [
        ("logs:unity", "Unity editor logs", L / "Logs/Unity", "Editor.log, Upm.log, licensing logs."),
        ("logs:unityhub", "Unity Hub logs", L / "Application Support/UnityHub/logs", ""),
        ("logs:diag", "Crash & diagnostic reports", L / "Logs/DiagnosticReports",
         "macOS crash reports for apps run as you (Unity crashes land here)."),
        ("logs:coresim", "Simulator logs", L / "Logs/CoreSimulator", ""),
        ("logs:gradle-daemon", "Gradle daemon logs", HOME / ".gradle/daemon",
         "Only *.log files are removed."),
    ]
    for id_, label, path, detail in others:
        if path.is_dir():
            it = _item(id_, "logs", "logs", label, path, status="logs", detail=detail)
            it["action"] = _act("clear_dir", "Clear", "regenerates", "",
                                path=str(path), skip_recent_s=300,
                                only_suffix=".log" if id_ == "logs:gradle-daemon" else "")
            items.append(it)


def _discover_projects(projects: list, items: list) -> None:
    clones: dict = {}                 # one item per folder: an iOS and an Android
    for p in projects:                # project can share a clone
        if p.get("local_path"):
            clones.setdefault(str(Path(p["local_path"]).expanduser()), []).append(p)
    for path, ps in clones.items():
        items.append(_item(f"proj:clone:{ps[0]['id']}", "projects", "clone",
                           " + ".join(p["name"] for p in ps) + " — clone + Library", path,
                           project_id=ps[0]["id"], status="project",
                           used_by=[_ref(p) for p in ps]))
    for p in projects:
        out = outputdirs.find_project_dir(CTX.output_root, p["id"])
        if out:
            items.append(_item(f"proj:out:{p['id']}", "projects", "output",
                               f"{p['name']} — build output", out,
                               project_id=p["id"], status="project", used_by=[_ref(p)],
                               detail="Delete builds from the All builds list below."))


def _discover_other_tools(items: list) -> None:
    for id_, label, path, detail in (
        ("app:android-sdk", "Android SDK (standalone)", HOME / "Library/Android/sdk",
         "Unity builds use the SDK inside each editor's Android module; this one is "
         "only needed for Android Studio (and maybe adb)."),
        ("app:homebrew", "Homebrew", Path("/opt/homebrew"), "Command-line tools (unity CLI, adb, python…)."),
    ):
        if path.is_dir():
            items.append(_item(id_, "toolchains", "app", label, path, detail=detail,
                               status="info"))


# --------------------------------------------------------------------------- #
# Scan
# --------------------------------------------------------------------------- #

def _flat(items: list):
    for it in items:
        yield it
        yield from it.get("children") or []


def _scan(force: bool) -> None:
    global _report, _items
    projects = [p for p in CTX.projects() if p.get("ready", True)]
    try:
        devices = CTX.devices()
    except Exception:
        devices = []
    items: list = []
    _set_progress(0, 0, "finding installs")
    _discover_unity(projects, items)
    _discover_xcode(projects, items)
    _discover_other_tools(items)
    _discover_virtual(items)
    _discover_device_support(devices, items)
    _discover_caches(items)
    _discover_logs(items)
    _discover_projects(projects, items)

    cache = _load_cache()
    todo = [it for it in _flat(items) if it["bytes"] is None and it["path"]]
    for i, it in enumerate(todo):
        _set_progress(i, len(todo), it["label"])
        path = Path(it["path"])
        c = cache.get(it["path"])
        mt = _mtime(path)
        if (not force and c and it["kind"] in STATIC_KINDS and c.get("mtime") == mt
                and time.time() - c.get("at", 0) < STATIC_MAX_AGE):
            it["bytes"] = c["bytes"]
            continue
        it["bytes"] = du_bytes(path)
        if it["bytes"] is not None:
            cache[it["path"]] = {"bytes": it["bytes"], "mtime": mt, "at": time.time()}
    _save_cache(cache)

    host_dev = _dev(HOME)
    for it in _flat(items):
        d = _dev(Path(it["path"])) if it["path"] else host_dev
        # Simulator runtimes report their mount point (a disk image), but the
        # image itself is stored on the system's data volume.
        it["on_host"] = d is None or d == host_dev or it["kind"] == "sim_runtime"
        if it["id"] == "logs:launch":
            it["reclaimable"] = sum(du_bytes(p) or 0 for p, _t in it["_runs"][1])
        if "reclaimable" not in it:
            it["reclaimable"] = it["bytes"] if it["action"] else 0

    report = _summarise(items, projects, host_dev)
    with _lock:
        _items = {it["id"]: it for it in _flat(items)}
        _report = report


def _set_progress(done, total, current):
    with _lock:
        _state["progress"] = {"done": done, "total": total, "current": current}


def _summarise(items: list, projects: list, host_dev) -> dict:
    host = _volume(HOME)
    groups = {}
    for it in items:                    # top level only: children are inside parents
        if not it["on_host"] or it["kind"] in ("unity_missing",):
            continue
        g = groups.setdefault(it["group"], {"bytes": 0, "reclaimable": 0, "unused": 0})
        g["bytes"] += it["bytes"] or 0
        g["reclaimable"] += it["reclaimable"] or 0
        if it["status"] == "unused":
            g["unused"] += it["bytes"] or 0
            continue                    # its modules are inside that number
        for ch in it.get("children") or []:
            if ch["status"] == "unused" and ch.get("action"):
                g["unused"] += ch["bytes"] or 0
    known = sum(g["bytes"] for g in groups.values())
    host["known"] = known
    host["other"] = max(0, host.get("used", 0) - known)

    # Capacity, per volume a project uses (clone, output) plus the host.
    vols: dict = {}
    def vol_for(path) -> dict:
        v = _volume(Path(path))
        key = v.get("dev")
        if key not in vols:
            on_host = key == host_dev
            r = HOST_RESERVE if on_host else DATA_RESERVE
            v.update({"on_host": on_host, "reserve": int(max(r[0], r[1] * v.get("total", 0))),
                      "per_project": {}})
            vols[key] = v
        return vols[key]
    vol_for(HOME)
    for it in items:
        if it["group"] == "projects" and it["bytes"]:
            v = vol_for(it["path"])
            v["per_project"][it["project_id"]] = v["per_project"].get(it["project_id"], 0) + it["bytes"]
    for p in (CTX.output_root, CTX.builds_root):
        vol_for(p)
    editors = [it["bytes"] for it in items if it["kind"] == "unity_editor" and it["bytes"]]
    editor_avg = int(sum(editors) / len(editors)) if editors else EDITOR_GUESS
    missing = [it for it in items if it["kind"] == "unity_missing"]
    cap = []
    for v in vols.values():
        pp = list(v.pop("per_project").values())
        avg = int(sum(pp) / len(pp)) if pp else 0
        spare = v.get("free", 0) - v["reserve"]
        if v["on_host"]:
            spare -= editor_avg * len(missing)      # versions a build will install anyway
        row = {"path": v["path"], "on_host": v["on_host"], "total": v.get("total", 0),
               "free": v.get("free", 0), "reserve": v["reserve"], "spare": spare,
               "per_project": avg, "projects_measured": len(pp),
               "projects_fit": (max(0, spare) // avg) if avg > GB // 10 else None}
        if v["on_host"]:
            row["editor_avg"] = editor_avg
            row["editors_fit"] = max(0, spare) // editor_avg if editor_avg else None
            row["pending_editors"] = len(missing)
        cap.append(row)
    cap.sort(key=lambda r: not r["on_host"])
    return {"measured_at": time.time(), "host": host, "groups": groups,
            "capacity": cap, "items": [_public(it) for it in items],
            "busy": CTX.busy()}


def _public(it: dict) -> dict:
    d = {k: v for k, v in it.items() if k not in ("children", "action") and not k.startswith("_")}
    if it.get("action"):
        d["action"] = {k: v for k, v in it["action"].items() if k != "_"}
    d["children"] = [_public(c) for c in it.get("children") or []]
    return d


def start_scan(force: bool = False) -> bool:
    """Kick off a background scan. False if one is already running."""
    with _lock:
        if _state["state"] == "scanning":
            # Something changed mid-scan (e.g. a cleanup): measure again after.
            _state["again"] = True
            return False
        _state.update(state="scanning", started=time.time(), error="", again=False,
                      progress={"done": 0, "total": 0, "current": "starting"})

    def run():
        f = force
        while True:
            try:
                _scan(f)
                err = ""
            except Exception as e:     # never take the server down
                err = repr(e)
                print(f"[ubs] host disk scan failed: {err}", flush=True)
            with _lock:
                if _state.get("again") and not err:
                    _state["again"] = False
                    f = False
                    continue
                _state.update(state="idle", finished=time.time(), error=err)
                if _report is not None:
                    _persist_report()
                return
    threading.Thread(target=run, name="hostdisk-scan", daemon=True).start()
    return True


def _persist_report() -> None:
    try:
        p = CTX.cache_path.with_name("hostdisk_report.json")
        p.write_text(json.dumps({"report": _report,
                                 "items": {k: v.get("action") for k, v in _items.items()}}))
    except OSError:
        pass


def load_persisted() -> None:
    """Show the last report straight after a restart (actions need a fresh scan)."""
    global _report
    try:
        p = CTX.cache_path.with_name("hostdisk_report.json")
        _report = json.loads(p.read_text())["report"]
        _report["stale"] = True
    except Exception:
        pass


def status() -> dict:
    with _lock:
        out = dict(_state)
        out["report"] = _report
    if out["report"] is not None:
        out["report"] = dict(out["report"], busy=CTX.busy())
    return out


# --------------------------------------------------------------------------- #
# Reclaiming
# --------------------------------------------------------------------------- #

class CleanError(Exception):
    pass


def _clear_dir(path: Path, skip_recent_s: float = 0, only_suffix: str = "") -> None:
    now = time.time()
    errors = 0
    for e in list(os.scandir(path)):
        try:
            if only_suffix:
                if e.is_file(follow_symlinks=False) and e.name.endswith(only_suffix):
                    if not skip_recent_s or now - e.stat(follow_symlinks=False).st_mtime > skip_recent_s:
                        os.unlink(e.path)
                elif e.is_dir(follow_symlinks=False):
                    _clear_dir(Path(e.path), skip_recent_s, only_suffix)
                continue
            if skip_recent_s and now - e.stat(follow_symlinks=False).st_mtime < skip_recent_s:
                continue                     # probably still being written
            if e.is_dir(follow_symlinks=False):
                shutil.rmtree(e.path)
            else:
                os.unlink(e.path)
        except OSError:
            errors += 1
    if errors:
        raise CleanError(f"{errors} entr{'y' if errors == 1 else 'ies'} couldn't be removed "
                         f"(permissions or in use); the rest was cleared")


def _delete_build_logs(older_than_days: float) -> int:
    f = _classify_build_logs()
    cutoff = time.time() - older_than_days * 86400 if older_than_days else None
    n = 0
    for path, _b, mt in f["deletable"] + f["orphan"]:
        if cutoff and mt > cutoff:
            continue
        try:
            os.unlink(path); n += 1
        except OSError:
            pass
    return n


def _unity_uninstall(version: str, edir: Path) -> str:
    cli = shutil.which("unity")
    if cli:
        rc, out, err = _run([cli, "uninstall", "-e", version], timeout=600)
        if not edir.exists():
            return "uninstalled with the unity CLI"
    # CLI missing or it left the folder: remove it ourselves, but only a real
    # Hub editor folder (…/Hub/Editor/<version>, holding the editor).
    if edir.parent.name == "Editor" and _LAYOUT.is_editor_dir(edir):
        shutil.rmtree(edir)
        return "editor folder deleted (Unity Hub will notice on its next refresh)"
    raise CleanError("Couldn't uninstall: the unity CLI failed and the folder isn't a Hub editor folder")


def _remove_module(mdir: Path, edir: Path) -> None:
    mj = edir / "modules.json"
    mods = _modules_json(edir)
    hit = _module_entries(mods, mdir, edir)
    if not hit:
        raise CleanError("module isn't listed in modules.json; remove it from Unity Hub")
    shutil.rmtree(mdir)
    # Keep Hub / the unity CLI in step, or they'd think it's still installed
    # and skip reinstalling it when a build needs it.
    for e in hit:
        e["selected"] = False
    tmp = mj.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(mods, indent=2))
    os.replace(tmp, mj)


def clean(ids: list, force: bool = False, older_than_days: float = 0) -> list:
    """Run each item's action. Returns [{id, ok, freed, message}]."""
    results = []
    busy = CTX.busy()
    for id_ in ids:
        with _lock:
            it = _items.get(id_)
        if not it or not it.get("action"):
            results.append({"id": id_, "ok": False, "freed": 0,
                            "message": "unknown item, or nothing to reclaim — rescan first"})
            continue
        act, priv = it["action"], it["action"]["_"]
        kind = act["kind"]
        if busy and (it["group"] == "toolchains" or priv.get("needs_idle")):
            results.append({"id": id_, "ok": False, "freed": 0,
                            "message": "a build is running; try again when it's done"})
            continue
        if it["used_by"] and not force and it["status"] == "required":
            results.append({"id": id_, "ok": False, "freed": 0,
                            "message": "still required by " + ", ".join(u["name"] for u in it["used_by"])})
            continue
        before = _volume(Path(it["path"]) if it["path"] else HOME).get("free", 0)
        msg = ""
        try:
            if kind == "clear_dir":
                skip = priv.get("skip_recent_s", 0)
                if it["group"] == "logs" and older_than_days:
                    skip = max(skip, older_than_days * 86400)
                _clear_dir(Path(priv["path"]), skip, priv.get("only_suffix", ""))
            elif kind == "rmtree":
                shutil.rmtree(priv["path"])
            elif kind == "truncate" and older_than_days:
                msg = "left as is (it's one file; empty it on its own)"
            elif kind == "truncate":
                for p in priv["paths"]:
                    with open(p, "r+") as fh:
                        fh.truncate(0)
            elif kind == "build_logs":
                msg = f"removed {_delete_build_logs(older_than_days)} file(s)"
            elif kind == "launch_runs":
                _k, old = _launch_runs()             # fresh: runs may have started/ended
                cutoff = time.time() - older_than_days * 86400 if older_than_days else None
                n = sum(1 for p, t in old if (not cutoff or t < cutoff) and CTX.launch_delete(p.name))
                msg = f"removed {n} run(s)"
            elif kind == "onboard_logs":
                ready = {p["id"] for p in CTX.projects() if p.get("ready", True)}
                known = {p["id"] for p in CTX.projects()}
                for e in os.scandir(CTX.log_dir):
                    m = re.match(r"^onboard-(.+)\.log$", e.name)
                    if m and (m.group(1) in ready or m.group(1) not in known):
                        os.unlink(e.path)
            elif kind == "simctl_runtime_delete":
                rc, out, err = _run(["xcrun", "simctl", "runtime", "delete", priv["uuid"]], timeout=600)
                if rc != 0:
                    raise CleanError((err or out).strip()[:300] or f"simctl exited {rc}")
            elif kind == "simctl_delete":
                rc, out, err = _run(["xcrun", "simctl", "delete", "all"], timeout=600)
                if rc != 0:
                    raise CleanError((err or out).strip()[:300] or f"simctl exited {rc}")
            elif kind == "unity_uninstall":
                msg = _unity_uninstall(priv["version"], Path(priv["path"]))
            elif kind == "unity_module_remove":
                _remove_module(Path(priv["path"]), Path(priv["editor"]))
            else:
                raise CleanError(f"unknown action {kind}")
            ok = True
        except CleanError as e:
            ok, msg = False, str(e)
        except PermissionError as e:
            ok, msg = False, f"permission denied: {e.filename or e}"
        except OSError as e:
            ok, msg = False, f"{e.strerror or e}: {e.filename or ''}".strip(": ")
        after = _volume(Path(it["path"]) if it["path"] else HOME).get("free", 0)
        if ok and kind == "simctl_runtime_delete" and after - before < (it["bytes"] or 0) // 2:
            msg = msg or "macOS frees the runtime's disk image in the background"
        # freed: measured change in free space (other writes can blur it);
        # estimate: what the item measured at its last scan.
        results.append({"id": id_, "ok": ok, "freed": max(0, after - before),
                        "estimate": (it.get("reclaimable") or 0) if ok else 0,
                        "message": msg, "label": it["label"]})
    return results


def clear_logs(older_than_days: float = 0) -> list:
    """The "Clear logs" button: every log item, found fresh (no full scan needed)."""
    found: list = []
    _discover_logs(found)
    for it in found:
        if it["bytes"] is None and it["path"]:
            it["bytes"] = du_bytes(Path(it["path"]))
        it.setdefault("reclaimable", it["bytes"] or 0)
    with _lock:
        for it in found:
            _items[it["id"]] = it
    return clean([it["id"] for it in found if it.get("action")],
                 older_than_days=older_than_days)
