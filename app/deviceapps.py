"""
What a device is doing right now, and the server's own apps on it.

For the device panel: the foreground app (Android / Quest), which tracked apps
are running, the version of each tracked app that's installed, and open /
close / uninstall for those apps. "Tracked" = the bundle id / package name of
a project that may deploy to the device; the server never touches other apps.

    Android / Quest / Emulator   adb: dumpsys activity (foreground), pidof,
                                 dumpsys package (versionName / versionCode /
                                 install times), monkey (open), am force-stop,
                                 adb uninstall
    iPhone / iPad                devicectl: device info apps (version / build /
                                 .app path), device info processes (running),
                                 process launch / terminate, uninstall app
    iOS Simulator                simctl: get_app_container + Info.plist,
                                 launchctl list (running), launch / terminate /
                                 uninstall

Every call is best effort: an unreachable device or an older Xcode gives
empty fields and a note, never an exception, so the panel still renders.
"""

from __future__ import annotations

import asyncio
import json
import os
import plistlib
import re
import tempfile
import time
from pathlib import Path
from typing import Optional

from . import devices as devmod

# Android package names / iOS bundle ids. Checked before anything reaches a
# device shell, so a bundle id can never smuggle shell syntax into `adb shell`.
BUNDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,200}$")

# ActivityRecord{1a2b3c u0 com.foo.bar/com.unity3d.player.UnityPlayerActivity t42}
# Window{1a2b3c u0 com.foo.bar/com.foo.bar.MainActivity}
_COMPONENT = re.compile(r"\bu\d+\s+([A-Za-z0-9._]+)/([A-Za-z0-9._$]+)")
_VERSION_NAME = re.compile(r"\bversionName=(\S+)")
_VERSION_CODE = re.compile(r"\bversionCode=(\d+)")
_FIRST_INSTALL = re.compile(r"\bfirstInstallTime=([0-9\- :]+)")
_LAST_UPDATE = re.compile(r"\blastUpdateTime=([0-9\- :]+)")


def valid_bundle(b: str) -> bool:
    return bool(b and BUNDLE_RE.match(b))


def _parse_android_time(s: str) -> Optional[float]:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return time.mktime(time.strptime(s, fmt))
        except ValueError:
            pass
    return None


async def _json_cmd(cmd: list[str], timeout: float = 30) -> tuple[int, str, dict]:
    """Run a devicectl command with --json-output; (rc, text output, json)."""
    fd, tmp = tempfile.mkstemp(suffix=".json", prefix="devicectl-apps-")
    os.close(fd)
    try:
        rc, out = await devmod._run(cmd + ["--json-output", tmp], timeout=timeout)
        try:
            data = json.loads(Path(tmp).read_text() or "{}")
        except (OSError, ValueError):
            data = {}
    finally:
        Path(tmp).unlink(missing_ok=True)
    return rc, out, data if isinstance(data, dict) else {}


# --------------------------------------------------------------------------- #
# Android (phones, Quest, emulators)
# --------------------------------------------------------------------------- #

class Android:
    def __init__(self, adb: str, transport: str):
        self.adb, self.t = adb, transport

    async def sh(self, script: str, timeout: float = 15) -> tuple[int, str]:
        return await devmod._run([self.adb, "-s", self.t, "shell", script], timeout=timeout)

    async def foreground(self) -> dict:
        """{"package", "activity"} of the resumed activity, or {} if unknown."""
        rc, out = await self.sh("dumpsys activity activities | grep -E "
                                "'mResumedActivity|topResumedActivity|ResumedActivity:'", timeout=12)
        m = _COMPONENT.search(out) if rc == 0 else None
        if not m:
            rc, out = await self.sh("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'", timeout=12)
            m = _COMPONENT.search(out) if rc == 0 else None
        if not m:
            return {}
        pkg, act = m.group(1), m.group(2)
        if act.startswith("."):
            act = pkg + act
        return {"package": pkg, "activity": act}

    async def running(self, pkgs: list[str]) -> dict:
        """package -> [pids] for each package that has a process."""
        pkgs = [p for p in pkgs if valid_bundle(p)]
        if not pkgs:
            return {}
        script = "; ".join(f"echo \"{p} $(pidof {p})\"" for p in pkgs)
        rc, out = await self.sh(script, timeout=12)
        res = {}
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in pkgs:
                res[parts[0]] = [int(x) for x in parts[1:] if x.isdigit()]
        return res

    async def installed(self, pkg: str) -> dict:
        """{"installed": bool, "version", "build", "installed_at", "updated_at"}."""
        rc, out = await self.sh(f"dumpsys package {pkg}", timeout=15)
        if rc != 0:
            return {"installed": None, "error": out.strip()[:160] or "device didn't answer"}
        if f"Package [{pkg}]" not in out:
            return {"installed": False}
        codes = [int(c) for c in _VERSION_CODE.findall(out)]
        vn = _VERSION_NAME.search(out)
        fi, lu = _FIRST_INSTALL.search(out), _LAST_UPDATE.search(out)
        return {"installed": True,
                "version": vn.group(1) if vn else "",
                "build": str(max(codes)) if codes else "",
                "installed_at": _parse_android_time(fi.group(1)) if fi else None,
                "updated_at": _parse_android_time(lu.group(1)) if lu else None}

    async def open(self, pkg: str) -> str:
        # monkey starts the launcher activity whatever it's called
        # (UnityPlayerActivity, UnityPlayerGameActivity, a custom one).
        rc, out = await devmod._run([self.adb, "-s", self.t, "shell", "monkey", "-p", pkg,
                                     "-c", "android.intent.category.LAUNCHER", "1"], timeout=20)
        if rc != 0 or "No activities found" in out or "aborted" in out.lower():
            raise RuntimeError(out.strip()[-200:] or "couldn't start it")
        return "opened"

    async def close(self, pkg: str) -> str:
        rc, out = await devmod._run([self.adb, "-s", self.t, "shell", "am", "force-stop", pkg], timeout=15)
        if rc != 0:
            raise RuntimeError(out.strip()[:200] or "force-stop failed")
        return "closed"

    async def uninstall(self, pkg: str) -> str:
        rc, out = await devmod._run([self.adb, "-s", self.t, "uninstall", pkg], timeout=60)
        if rc != 0 or "Success" not in out:
            raise RuntimeError(out.strip()[:200] or "uninstall failed")
        return "uninstalled"


# --------------------------------------------------------------------------- #
# iPhone / iPad (devicectl)
# --------------------------------------------------------------------------- #

def _app_path(url: str) -> str:
    """file:///private/var/containers/Bundle/Application/<UUID>/Game.app/ ->
    /private/var/…/Game.app (process executables live under it)."""
    p = re.sub(r"^file://", "", url or "").rstrip("/")
    return p


class IOSDevice:
    def __init__(self, udid: str):
        self.udid = udid
        self._apps: Optional[list] = None
        self._err = ""

    async def apps(self) -> list:
        """Installed apps (devicectl, asked once per instance)."""
        if self._apps is None:
            rc, out, data = await _json_cmd(["xcrun", "devicectl", "device", "info", "apps",
                                             "--device", self.udid], timeout=40)
            self._apps = (data.get("result") or {}).get("apps") or []
            if rc != 0 and not self._apps:
                self._err = out.strip()[-200:] or "devicectl couldn't list apps"
        if self._err:
            raise RuntimeError(self._err)
        return self._apps

    async def processes(self) -> list:
        rc, out, data = await _json_cmd(["xcrun", "devicectl", "device", "info", "processes",
                                         "--device", self.udid], timeout=30)
        return (data.get("result") or {}).get("runningProcesses") or []

    async def app(self, bundle: str) -> Optional[dict]:
        return next((a for a in await self.apps() if a.get("bundleIdentifier") == bundle), None)

    async def installed(self, bundle: str) -> dict:
        try:
            a = await self.app(bundle)
        except RuntimeError as e:
            return {"installed": None, "error": str(e)}
        if not a:
            return {"installed": False}
        return {"installed": True, "version": str(a.get("version") or ""),
                "build": str(a.get("bundleVersion") or ""), "name": a.get("name") or "",
                "app_path": _app_path(a.get("url") or "")}

    @staticmethod
    def user_apps(procs: list) -> list[dict]:
        """Running processes that are installed apps (not system daemons)."""
        seen, res = set(), []
        for p in procs:
            exe = _app_path(str(p.get("executable") or ""))
            m = re.search(r"/Bundle/Application/[^/]+/([^/]+)\.app/", exe + "/")
            if m and exe not in seen:
                seen.add(exe)
                res.append({"name": m.group(1), "pid": p.get("processIdentifier"), "executable": exe})
        return res

    async def pids_for(self, bundle: str, procs: Optional[list] = None) -> list[int]:
        a = await self.app(bundle)
        if not a or not a.get("url"):
            return []
        root = _app_path(a["url"]) + "/"
        procs = procs if procs is not None else await self.processes()
        return [p["processIdentifier"] for p in procs
                if p.get("processIdentifier") and _app_path(str(p.get("executable") or "")).startswith(root)]

    async def open(self, bundle: str) -> str:
        rc, out = await devmod._run(["xcrun", "devicectl", "device", "process", "launch",
                                     "--terminate-existing", "--device", self.udid, "--", bundle], timeout=60)
        if rc != 0:
            from .launchruns import IOS_LOCKED_RE
            if IOS_LOCKED_RE.search(out):
                raise RuntimeError("the device is locked — unlock it and try again")
            raise RuntimeError(out.strip()[-200:] or "launch failed")
        return "opened"

    async def close(self, bundle: str) -> str:
        pids = await self.pids_for(bundle)
        if not pids:
            return "wasn't running"
        for pid in pids:
            await devmod._run(["xcrun", "devicectl", "device", "process", "terminate",
                               "--device", self.udid, "--pid", str(pid)], timeout=20)
        return "closed"

    async def uninstall(self, bundle: str) -> str:
        rc, out = await devmod._run(["xcrun", "devicectl", "device", "uninstall", "app",
                                     "--device", self.udid, bundle], timeout=90)
        if rc != 0:
            raise RuntimeError(out.strip()[-200:] or "uninstall failed")
        return "uninstalled"


# --------------------------------------------------------------------------- #
# iOS Simulator (simctl, in the server's own device set)
# --------------------------------------------------------------------------- #

_LAUNCHCTL_APP = re.compile(r"^\s*(\d+|-)\s+\S+\s+UIKitApplication:([A-Za-z0-9._\-]+)\[")


class IOSSim:
    def __init__(self, sim_set: str, udid: str):
        self.base = ["xcrun", "simctl"] + (["--set", sim_set] if sim_set else [])
        self.udid = udid

    async def running(self) -> dict:
        """bundle id -> [pid] for apps running in the booted simulator."""
        rc, out = await devmod._run(self.base + ["spawn", self.udid, "launchctl", "list"], timeout=20)
        res: dict = {}
        for line in out.splitlines():
            m = _LAUNCHCTL_APP.match(line)
            if m and m.group(1) != "-":
                res.setdefault(m.group(2), []).append(int(m.group(1)))
        return res

    async def installed(self, bundle: str) -> dict:
        rc, out = await devmod._run(self.base + ["get_app_container", self.udid, bundle, "app"], timeout=20)
        path = out.strip().splitlines()[-1] if rc == 0 and out.strip() else ""
        if not path or not Path(path).exists():
            return {"installed": False}
        info: dict = {}
        try:
            with open(Path(path) / "Info.plist", "rb") as f:
                info = plistlib.load(f)
        except Exception:
            pass
        try:
            mtime = Path(path).stat().st_mtime
        except OSError:
            mtime = None
        return {"installed": True, "version": str(info.get("CFBundleShortVersionString") or ""),
                "build": str(info.get("CFBundleVersion") or ""), "updated_at": mtime}

    async def open(self, bundle: str) -> str:
        rc, out = await devmod._run(self.base + ["launch", "--terminate-running-process",
                                                 self.udid, bundle], timeout=60)
        if rc != 0:
            raise RuntimeError(out.strip()[-200:] or "launch failed")
        return "opened"

    async def close(self, bundle: str) -> str:
        rc, _ = await devmod._run(self.base + ["terminate", self.udid, bundle], timeout=30)
        return "closed" if rc == 0 else "wasn't running"

    async def uninstall(self, bundle: str) -> str:
        rc, out = await devmod._run(self.base + ["uninstall", self.udid, bundle], timeout=60)
        if rc != 0:
            raise RuntimeError(out.strip()[-200:] or "uninstall failed")
        return "uninstalled"


# --------------------------------------------------------------------------- #
# One entry point for the server
# --------------------------------------------------------------------------- #

def driver(d: dict, transport: str, adb: str, sim_set: str):
    """The right backend for a device record, or None if it can't be asked."""
    if not transport:
        return None
    if d.get("platform") == "android":
        return Android(adb, transport)
    if d.get("kind") == "ios-sim":
        return IOSSim(sim_set, transport)
    if d.get("platform") == "ios":
        return IOSDevice(transport)
    return None


async def snapshot(d: dict, transport: str, adb: str, sim_set: str, bundles: list[str]) -> dict:
    """{"foreground", "running_apps", "apps": {bundle: {installed…, running}},
    "notes"} — everything the device panel's Activity / Apps sections show."""
    drv = driver(d, transport, adb, sim_set)
    bundles = [b for b in dict.fromkeys(bundles) if valid_bundle(b)]
    out: dict = {"foreground": None, "running_apps": [], "apps": {}, "notes": [],
                 "can_foreground": isinstance(drv, Android)}
    if drv is None:
        out["notes"].append("device is offline" if not transport else "unsupported device")
        return out

    if isinstance(drv, Android):
        fg, run, inst = await asyncio.gather(
            drv.foreground(), drv.running(bundles),
            asyncio.gather(*[drv.installed(b) for b in bundles]))
        out["foreground"] = fg or None
        for b, i in zip(bundles, inst):
            out["apps"][b] = {**i, "running": bool(run.get(b)), "pids": run.get(b) or [],
                              "foreground": bool(fg and fg.get("package") == b)}
        if fg and fg.get("package") not in out["apps"]:
            out["running_apps"].append({"name": fg["package"], "foreground": True})
        return out

    if isinstance(drv, IOSSim):
        run, inst = await asyncio.gather(drv.running(),
                                         asyncio.gather(*[drv.installed(b) for b in bundles]))
        for b, i in zip(bundles, inst):
            out["apps"][b] = {**i, "running": b in run, "pids": run.get(b) or []}
        out["running_apps"] = [{"name": b, "pid": (p or [None])[0]} for b, p in run.items()
                               if b not in out["apps"] and not b.startswith("com.apple.")]
        out["notes"].append("simulators don't report which app is in front")
        return out

    # Physical iPhone / iPad
    try:
        await drv.apps()
    except RuntimeError as e:
        out["notes"].append(f"couldn't list apps: {e}")
    procs: list = []
    try:
        procs = await drv.processes()
    except Exception as e:      # pragma: no cover - devicectl oddities
        out["notes"].append(f"couldn't list processes: {e!r}"[:200])
    for b in bundles:
        i = await drv.installed(b)
        pids = []
        if i.get("app_path"):
            root = i["app_path"] + "/"
            pids = [p.get("processIdentifier") for p in procs
                    if _app_path(str(p.get("executable") or "")).startswith(root)]
        out["apps"][b] = {**i, "running": bool(pids), "pids": pids}
    tracked_paths = {a.get("app_path") for a in out["apps"].values() if a.get("app_path")}
    out["running_apps"] = [a for a in IOSDevice.user_apps(procs)
                           if not any(a["executable"].startswith(p + "/") for p in tracked_paths)]
    for a in out["running_apps"]:
        a.pop("executable", None)
    out["notes"].append("iOS doesn't report which app is in front — this lists running apps")
    return out


async def action(d: dict, transport: str, adb: str, sim_set: str, bundle: str, what: str) -> str:
    if not valid_bundle(bundle):
        raise ValueError("bad bundle id")
    drv = driver(d, transport, adb, sim_set)
    if drv is None:
        raise RuntimeError("device is offline")
    if what == "open":
        return await drv.open(bundle)
    if what == "close":
        return await drv.close(bundle)
    if what == "uninstall":
        return await drv.uninstall(bundle)
    raise ValueError("action must be open, close or uninstall")
