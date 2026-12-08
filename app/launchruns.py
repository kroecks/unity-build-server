"""
Launch plans and launch runs — the UI's Launch tab.

A LAUNCH PLAN is a named, saved "manifest": a set of devices, each with the
project + build to put on it and the launch settings to start it with, plus
run settings (auto-stop timeout, log capture, reinstall or launch-only).

A LAUNCH RUN executes a plan (saved or not) once:

  1. every device is deployed to in parallel: build.sh's install-only path
     (the same installer and error handling the Install button uses), run
     under app/runner.py, so a deploy outlives a server restart;
  2. the app is launched with that device's launch settings (Android: args
     via `am start -e unity`, keep-awake; iOS: `devicectl process launch`
     with the args as the app's command line);
  3. while it runs, each device's log is tailed into a file in the run's
     directory (Android: `adb logcat`, Unity + crash tags; iOS: the app's
     console via `devicectl process launch --console`). The tails are
     detached processes writing straight to files, so they also survive a
     server restart;
  4. the run ends when its timeout passes, when Stop is tapped, or when every
     app has exited. Ending stops the log tails and (by default) the apps.

Simulators and emulators (app/virtual.py) take part like any device: before
its deploy the entry boots it (waiting for a free slot when the cap is reached),
and when the run ends the ones it booted are shut down again (setting
shutdown_virtual). iOS Simulators skip build.sh: the app is installed and
launched with `simctl` (console via `simctl launch --console-pty`). Android
emulators go through build.sh's adb path like any Android device.

SCREEN RECORDING (setting record_screens, off by default): the server records
each device's screen from the outside, so the app pays nothing for it and a
crash is on the video (the recorder outlives the app; it keeps going
RECORD_TAIL_S after the entry ends). iOS Simulators use `simctl io
recordVideo`; Android devices and emulators use scrcpy (encoded on the device's
hardware encoder, sized by Ctx.record). Physical iOS devices aren't recorded.
A recorder is stopped with SIGINT so the mp4 is finalized; one that dies while
the app runs (adb over WiFi drops) is restarted as a new segment. Each segment
keeps the wall-clock time its first frame was written, for lining up devices
and logs on a timeline.

WINDOWS CLIENTS (app/winlocal.py): on a Windows build machine the "devices"
win:1 … win:N are client slots on the machine itself. Their entries start the
build's player (nothing to install) with `-logFile devNN-device.log` and the
entry's own args, so several clients of one build (a host and its clients, a
VR client …) run side by side, each with its own log. When the run records,
or has more than one windowed client, each windowed client gets its own tile
of the screen; recording is ffmpeg's gdigrab of that tile. Stopping asks the
window to close (WM_CLOSE) before ending the process.

Everything a run produced stays in <log_dir>/runs/<run id>/ — run.json, each
device's deploy log, device log, (Android) crash buffer and screen recordings
(devNN-screen-MM.mp4) — and the logs download as one zip. Old runs are pruned (keep_launch_runs).

CROSS-MACHINE RUNS: a plan entry with a `node` is a device of a paired machine
(app/peers.py). Starting such a plan (server.py, _start_run) asks each of
those machines to start a normal run of its own entries (origin "peer",
`parent` naming this machine and run), and this machine's run (the
coordinator's) keeps them in run["remote"]: [{node, name, run_id, state,
entries, error, …}]. The coordinator's run polls them (Ctx.remote.poll), stays
active while any of them still runs, and stops them when it is stopped or
times out (Ctx.remote.stop). Each machine's run keeps its own timeout, so
nothing logs forever when the machines lose each other.

Nothing logs indefinitely: a run always has a timeout (max TIMEOUT_MAX_MIN),
each device log is capped (launch_log_max_mb), and a server restart picks the
deadline up again from run.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Callable, Optional

from . import devices as devmod
from . import logtimeline
from . import winlocal
from .hostos import proc as hproc, Sig, build_command
from .devices import VIRTUAL_KINDS

TIMEOUT_MAX_MIN = 12 * 60
NODE_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Cross-machine runs: how often the coordinator asks each peer how its part goes.
REMOTE_POLL_S = 4.0
REMOTE_STOP_WAIT_S = 60.0   # after stopping them, how long to wait for their final state
TIMEOUT_DEFAULT_MIN = 30
NAME_MAX = 80

# Same filter as the device-log buttons: Unity's Debug.Log, Java + native crashes.
LOGCAT_FILTER = ["Unity:V", "AndroidRuntime:E", "DEBUG:V", "libc:E", "CRASH:V",
                 "ActivityManager:W", "*:S"]

ACTIVE_ENTRY = ("pending", "deploying", "running")
FINAL_RUN = ("done",)

# How often the monitor loop wakes, and how often it asks Android whether the
# app is still running (pidof is an adb round trip per device).
TICK_S = 2.0
EXIT_POLL_S = 10.0
TAIL_RESTARTS_MAX = 20
# end_on_disconnect: how long an Android device may stay unreachable before
# its entry ends as "device disconnected" (adb over WiFi blips are shorter).
DISCONNECT_GRACE_S = 90.0
# Screen recording: keep recording this long after an entry ends (the crash /
# app closing / home screen), give up restarting a dead recorder after this
# many tries, and wait this long between tries.
RECORD_TAIL_S = 5.0
REC_RESTARTS_MAX = 10
REC_RETRY_S = 10.0
REC_STOP_WAIT_S = 20.0


class PlanError(ValueError):
    """Bad plan / run request; the API turns it into a 400."""


class Conflict(PlanError):
    """A device is already busy in another active run (409)."""


# --------------------------------------------------------------------------- #
# Plans
# --------------------------------------------------------------------------- #

def _int(v, default: int, lo: int, hi: int, what: str) -> int:
    if v is None or v == "":
        return default
    try:
        n = int(str(v).strip())
    except ValueError:
        raise PlanError(f"{what} must be a whole number")
    if not lo <= n <= hi:
        raise PlanError(f"{what} must be {lo} to {hi}")
    return n


def clean_entry(x) -> dict:
    """One device of a plan: which device, what goes on it, how it launches.
      device               device id (the inventory's stable id)
      project_id           project whose build is installed
      build                "" = the project's latest successful build when the
                           run starts; else a specific build id
      profile              shared launch profile name ("" = custom / plain)
      args                 custom args (used when profile is "")
      keep_awake_minutes   None = the profile's; else an override (Android)
      install              None = the run's setting; True/False overrides it for
                           this entry (a build's deploy run installs onto
                           simulators / emulators but not onto the real devices
                           build.sh already installed to)
      node                 "" = a device of this machine; else a paired
                           machine's node id, and device / project_id / build
                           are that machine's (see CROSS-MACHINE RUNS)"""
    if not isinstance(x, dict):
        raise PlanError("each plan entry must be an object")
    dev = str(x.get("device") or "").strip()
    pid = str(x.get("project_id") or "").strip()
    if not dev:
        raise PlanError("each plan entry needs a device")
    if not pid:
        raise PlanError("each plan entry needs a project")
    args = " ".join(str(x.get("args") or "").split())
    if len(args) > 4000:
        raise PlanError("launch args longer than 4000 characters")
    e = {"device": dev, "project_id": pid,
         "build": str(x.get("build") or "").strip()[:40],
         "profile": str(x.get("profile") or "").strip()[:NAME_MAX],
         "args": args,
         "keep_awake_minutes": None}
    if x.get("keep_awake_minutes") is not None and x.get("keep_awake_minutes") != "":
        e["keep_awake_minutes"] = _int(x["keep_awake_minutes"], 0, 0, 240, "keep_awake_minutes")
    if isinstance(x.get("install"), bool):
        e["install"] = x["install"]
    node = str(x.get("node") or "").strip()
    if node:
        if not NODE_RE.fullmatch(node):
            raise PlanError("bad machine id in a plan entry")
        e["node"] = node
    return e


def clean_settings(x: dict) -> dict:
    return {
        "timeout_minutes": _int(x.get("timeout_minutes"), TIMEOUT_DEFAULT_MIN, 1,
                                TIMEOUT_MAX_MIN, "timeout_minutes"),
        "stop_apps": bool(x.get("stop_apps", True)),
        "capture_logs": bool(x.get("capture_logs", True)),
        "install": bool(x.get("install", True)),
        # End a device's entry once it's gone (unplugged / off the network),
        # instead of waiting for it to come back. Deploy-log runs set this.
        "end_on_disconnect": bool(x.get("end_on_disconnect", False)),
        # Shut down the simulators / emulators this run booted when it ends.
        "shutdown_virtual": bool(x.get("shutdown_virtual", True)),
        # Record each device's screen (simulators, Android; not physical iOS).
        "record_screens": bool(x.get("record_screens", False)),
    }


def clean_plan(body) -> dict:
    """Structural validation of a plan from the UI (no lookups here; the
    server checks devices / projects / profiles exist and fit)."""
    if not isinstance(body, dict):
        raise PlanError("plan must be an object")
    name = " ".join(str(body.get("name") or "").split())[:NAME_MAX]
    entries = body.get("entries")
    if not isinstance(entries, list):
        raise PlanError("entries must be a list")
    clean = [clean_entry(x) for x in entries]
    seen = set()
    for e in clean:
        key = (e.get("node", ""), e["device"])
        if key in seen:
            raise PlanError("a device can only be in a plan once")
        seen.add(key)
    return {"name": name, "entries": clean, **clean_settings(body)}


class PlanStore:
    """Saved launch plans: one JSON file (id -> plan) next to projects.json."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self.path)

    def all(self) -> list:
        plans = list(self._read().values())
        plans.sort(key=lambda p: (p.get("name") or "").lower())
        return plans

    def get(self, plan_id: str) -> Optional[dict]:
        return self._read().get(plan_id)

    def save(self, plan: dict, plan_id: str = "") -> dict:
        if not plan.get("name"):
            raise PlanError("a saved plan needs a name")
        with self._lock:
            data = self._read()
            for other in data.values():
                if other.get("name", "").lower() == plan["name"].lower() and other.get("id") != plan_id:
                    raise PlanError(f"there's already a plan named {plan['name']!r}")
            now = time.time()
            if plan_id:
                if plan_id not in data:
                    raise KeyError(plan_id)
                rec = {**data[plan_id], **plan, "id": plan_id, "updated_at": now}
            else:
                plan_id = uuid.uuid4().hex[:12]
                rec = {**plan, "id": plan_id, "created_at": now, "updated_at": now}
            data[plan_id] = rec
            self._write(data)
        return rec

    def touch_run(self, plan_id: str, run_id: str) -> None:
        with self._lock:
            data = self._read()
            if plan_id in data:
                data[plan_id]["last_run"] = {"id": run_id, "at": time.time()}
                self._write(data)

    def delete(self, plan_id: str) -> bool:
        with self._lock:
            data = self._read()
            if plan_id not in data:
                return False
            del data[plan_id]
            self._write(data)
        return True

    def drop_device(self, dev_id: str) -> None:
        """A device was forgotten: take it out of every plan."""
        with self._lock:
            data = self._read()
            changed = False
            for p in data.values():
                n = len(p.get("entries") or [])
                p["entries"] = [e for e in p.get("entries") or []
                                if e.get("device") != dev_id or e.get("node")]
                changed |= len(p["entries"]) != n
            if changed:
                self._write(data)


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #

async def ios_lock_state(udid: str) -> str:
    """"locked" / "unlocked" / "unknown" from `devicectl device info lockState`
    (passcodeRequired is true while the device is locked). "unknown" — an old
    Xcode, an unreachable device, a format we don't recognise — never blocks."""
    fd, tmp = tempfile.mkstemp(suffix=".json", prefix="devicectl-lock-")
    os.close(fd)
    try:
        await devmod._run(["xcrun", "devicectl", "device", "info", "lockState", "--device", udid,
                           "--json-output", tmp], timeout=20)
        try:
            data = json.loads(Path(tmp).read_text() or "null")
        except (OSError, ValueError):
            return "unknown"
    finally:
        Path(tmp).unlink(missing_ok=True)

    def find(x):
        if isinstance(x, dict):
            if isinstance(x.get("passcodeRequired"), bool):
                return x["passcodeRequired"]
            for v in x.values():
                r = find(v)
                if r is not None:
                    return r
        elif isinstance(x, list):
            for v in x:
                r = find(v)
                if r is not None:
                    return r
        return None
    r = find(data.get("result", data) if isinstance(data, dict) else data)
    return "unknown" if r is None else ("locked" if r else "unlocked")


# devicectl's refusal to launch on a locked device: SpringBoard's "Locked"
# (BSErrorCodeDescription = Locked; "…the device was not, or could not be,
# unlocked"). Also matched by build.sh (IOS_LOCKED_RE there): keep them alike.
IOS_LOCKED_RE = re.compile(r"could not be,? unlocked|BSErrorCodeDescription\s*=\s*Locked|"
                           r"reason:\s*Locked|device (?:is|was) locked|make sure (?:that )?the device is unlocked",
                           re.I)


def read_waits(path: Path) -> list:
    """The runner's <id>.waits.json (what build.sh is waiting on a person for)."""
    try:
        w = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return [x for x in w if isinstance(x, dict)] if isinstance(w, list) else []


class Ctx:
    """What the run engine needs from the server (set in server.py)."""
    adb: Callable[[], str]
    held_awake: Callable[[], list]          # adb serials held awake from the device panel
    transport: Callable[[str], str]         # device id -> current adb serial / UDID ("" = unknown)
    build_script: str                       # scripts/build.sh (snapshotted per run)
    runner: str                             # app/runner.py
    virtual = None                          # app/virtual.VirtualDevices (or None)
    # (run, entry, text): progress of an entry worth reporting elsewhere (the
    # build log of a deploy run). Optional.
    on_progress = None
    log_max_bytes: int = 100 * 1024 * 1024
    keep_runs: int = 30
    parallel: int = 4
    # Screen recording: scrcpy's path ("" = not installed) and the Android
    # encoding settings; a recording segment is stopped past record_max_bytes.
    scrcpy: Callable[[], str] = staticmethod(lambda: "")
    record: dict = {"max_size": 1280, "max_fps": 15, "bit_rate": "2M"}
    record_max_bytes: int = 2000 * 1024 * 1024
    # iOS launches wait this long for a locked device to be unlocked (0 = don't
    # wait) — shown in the UI as a countdown banner (see waits()).
    unlock_wait_s: int = 120
    # Windows clients: ffmpeg for recording them ("" = not installed), and how
    # long a client may take to show its window before the run stops waiting.
    ffmpeg: Callable[[], str] = staticmethod(lambda: "")
    win_window_wait_s: float = 60.0
    # Cross-machine runs: an object with `async poll(run)` (refresh each
    # run["remote"] item from its machine) and `async stop(run, reason)`.
    remote = None


def _now() -> float:
    return time.time()


def remote_live(run: dict) -> bool:
    """Is another machine's part of this run (still) going, as last heard?"""
    return any(r.get("run_id") and r.get("state") != "done" for r in run.get("remote") or [])


def _iso(t: Optional[float]) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else ""


def _pid_alive(pid: int, needle: str = "") -> bool:
    """Is pid running (and, if needle is given, is it still the process we
    started — checked against its command line, for pid reuse after a reboot)?"""
    if not hproc.pid_alive(pid):
        return False
    if not needle:
        return True
    out = hproc.cmdline(pid)
    if out is None:
        return True
    return needle in out


def _killpg(pid: int, sig: Sig = Sig.TERMINATE) -> None:
    """Signal the process group a helper (started with group_kwargs) leads."""
    hproc.signal_group(pid, sig)


def _append(path: Path, text: str) -> None:
    try:
        with open(path, "a") as f:
            f.write(text)
    except OSError:
        pass


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def ios_app_name(artifact: str) -> str:
    """The .app bundle name inside a build artifact (.app / .ipa / .xcarchive /
    a build's output dir), used to find the app's process on the device when
    stopping it. Bounded walk: an output dir also holds the whole Xcode project."""
    if not artifact:
        return ""
    p = Path(artifact)
    if p.suffix == ".app":
        return p.name
    root = p if p.is_dir() else p.parent
    best = ""
    base_depth = len(root.parts)
    for cur, dirs, _files in os.walk(root):
        if len(Path(cur).parts) - base_depth >= 6:
            dirs[:] = []
            continue
        apps = [d for d in dirs if d.endswith(".app")]
        for a in apps:
            if "Release-iphoneos" in cur or "Applications" in cur:
                return a
            best = best or a
        dirs[:] = [d for d in dirs if not d.endswith(".app")]
    return best


def _find_sim_app(artifact: str) -> str:
    """The Simulator .app of a build (its output dir's simulator/*.app)."""
    p = Path(artifact)
    root = p if p.is_dir() else p.parent
    for cand in sorted(root.glob("simulator/*.app")) + sorted(root.glob("**/*-iphonesimulator/*.app")):
        return str(cand)
    return ""


class LaunchRuns:
    def __init__(self, runs_dir: Path, ctx: Ctx):
        self.dir = Path(runs_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ctx = ctx
        self.active: dict[str, dict] = {}            # run id -> run (while not done)
        self._procs: dict[tuple, subprocess.Popen] = {}   # (run, idx, kind) -> proc we own
        self._tasks: dict[str, asyncio.Task] = {}
        self._wake: dict[str, asyncio.Event] = {}
        self._sem: Optional[asyncio.Semaphore] = None
        self._rpoll: dict[str, float] = {}           # run id -> when its remote parts were last polled

    # ---- files ------------------------------------------------------------ #
    def run_dir(self, run_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", run_id or ""):
            raise KeyError(run_id)
        return self.dir / run_id

    def log_path(self, run_id: str, idx: int, kind: str) -> Path:
        names = {"deploy": f"dev{idx:02d}-deploy.log", "device": f"dev{idx:02d}-device.log",
                 "crash": f"dev{idx:02d}-crash.txt", "record": f"dev{idx:02d}-record.log",
                 "clock": f"dev{idx:02d}-device.clock"}
        if kind not in names:
            raise KeyError(kind)
        return self.run_dir(run_id) / names[kind]

    def _save(self, run: dict) -> None:
        d = self.run_dir(run["id"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "run.json.tmp"
        tmp.write_text(json.dumps(run, indent=2))
        os.replace(tmp, d / "run.json")

    def _load(self, run_id: str) -> Optional[dict]:
        try:
            return json.loads((self.run_dir(run_id) / "run.json").read_text())
        except (OSError, ValueError, KeyError):
            return None

    # ---- views ------------------------------------------------------------ #
    def get(self, run_id: str) -> Optional[dict]:
        return self.active.get(run_id) or self._load(run_id)

    def public(self, run: dict) -> dict:
        d = json.loads(json.dumps(run))
        now = _now()
        d["started_iso"] = _iso(run.get("started_at"))
        d["finished_iso"] = _iso(run.get("finished_at"))
        d["remaining_s"] = (max(0, round(run["deadline"] - now))
                            if run.get("state") != "done" and run.get("deadline") else None)
        for e in d["entries"]:
            e["recording"] = bool(e.get("rec_pid")) and run.get("state") != "done"
            for k in ("deploy_pid", "tail_pid", "exit_misses", "tail_restarts", "next_exit_poll",
                      "unreachable_since", "booted_by_run", "rec_pid", "rec_restarts", "next_rec_try",
                      "app_pid", "hwnd"):
                e.pop(k, None)
            for kind in ("deploy", "device", "crash", "record"):
                e[f"{kind}_bytes"] = _size(self.log_path(run["id"], e["idx"], kind))
            for seg in e.get("recordings") or []:
                seg.pop("pid", None)
                seg["bytes"] = _size(self.run_dir(run["id"]) / seg["file"])
        return d

    def list(self, limit: int = 30) -> dict:
        active = sorted(self.active.values(), key=lambda r: -r["started_at"])
        recent = []
        try:
            dirs = [p for p in self.dir.iterdir() if p.is_dir() and p.name not in self.active]
        except OSError:
            dirs = []
        for p in dirs:
            r = self._load(p.name)
            if r:
                recent.append(r)
        recent.sort(key=lambda r: -(r.get("started_at") or 0))
        return {"active": [self.public(r) for r in active],
                "recent": [self.public(r) for r in recent[:limit]]}

    def latest_by_project(self) -> dict:
        """project id -> the newest run that put that project on a device
        (deploy-log runs after a build, and Launch-tab runs), for the project
        cards' "Last deploy log" link. Entries that were skipped don't count."""
        runs = list(self.active.values())
        try:
            for p in self.dir.iterdir():
                if p.is_dir() and p.name not in self.active:
                    r = self._load(p.name)
                    if r:
                        runs.append(r)
        except OSError:
            pass
        runs.sort(key=lambda r: -(r.get("started_at") or 0))
        out: dict = {}
        for r in runs:
            for pid in {e.get("project_id") for e in r.get("entries", [])} - set(out):
                ents = [e for e in r["entries"] if e.get("project_id") == pid
                        and e.get("state") != "skipped"]
                if not ents:
                    continue
                out[pid] = {
                    "run_id": r["id"], "name": r.get("name") or "", "build_id": r.get("build_id") or "",
                    "origin": r.get("origin") or "launch", "live": r.get("state") != "done",
                    "started_at": r.get("started_at"), "finished_at": r.get("finished_at"),
                    "stop_reason": r.get("stop_reason") or "",
                    "entries": [{"idx": e["idx"], "device_name": e.get("device_name") or e.get("device"),
                                 "state": e.get("state"), "note": e.get("note") or "",
                                 "device_bytes": _size(self.log_path(r["id"], e["idx"], "device"))}
                                for e in ents],
                }
        return out

    def busy_devices(self, exclude_origin: str = "") -> dict:
        """device id -> run name, for devices in an active run that's still
        holding them (deploying or running)."""
        out = {}
        for r in self.active.values():
            if exclude_origin and r.get("origin") == exclude_origin:
                continue
            for e in r["entries"]:
                if e["state"] in ACTIVE_ENTRY:
                    out[e["device"]] = r.get("name") or r["id"]
        return out

    # ---- start ------------------------------------------------------------ #
    def start(self, name: str, plan_id: str, settings: dict, entries: list,
              extra: Optional[dict] = None) -> dict:
        """entries are resolved by the server (device / project / build looked
        up, launch profile settings copied in). Entries already in a final
        state ("skipped") are recorded but not deployed."""
        busy = self.busy_devices()
        clash = [f"{e['device_name']} (in {busy[e['device']]})" for e in entries
                 if e["device"] in busy and e["state"] == "pending"]
        if clash:
            raise Conflict("already running in another launch: " + ", ".join(clash))
        remote = (extra or {}).get("remote") or []
        if not any(e["state"] == "pending" for e in entries) and not any(r.get("run_id") for r in remote):
            why = [f"{e['device_name']}: {e.get('note') or e['state']}" for e in entries]
            why += [f"{r.get('name') or r.get('node')}: {r.get('note') or 'not started'}" for r in remote]
            raise PlanError("nothing to launch: " + "; ".join(why) if why else "the plan has no devices")
        now = _now()
        run = {"id": uuid.uuid4().hex[:12], "plan_id": plan_id or "", "name": name or "Launch",
               "state": "running", "started_at": now,
               "deadline": now + settings["timeout_minutes"] * 60,
               "finished_at": None, "stop_reason": "", "settings": settings,
               "entries": [], **(extra or {})}
        for i, e in enumerate(entries):
            run["entries"].append({**e, "idx": i, "deploy_pid": 0, "tail_pid": 0,
                                   "launched_at": None, "ended_at": None, "deploy_rc": None,
                                   "exit_misses": 0, "tail_restarts": 0})
        d = self.run_dir(run["id"])
        d.mkdir(parents=True, exist_ok=True)
        try:   # scripts snapshot, like builds: editing build.sh mid-run is harmless
            shutil.copytree(Path(self.ctx.build_script).parent, d / ".ubs-scripts", dirs_exist_ok=True)
        except Exception:
            pass
        self._write_manifest(run)
        self.active[run["id"]] = run
        self._save(run)
        self._spawn(run)
        return run

    def _write_manifest(self, run: dict) -> None:
        lines = [f"Launch run {run['id']} — {run['name']}",
                 f"started: {_iso(run['started_at'])}",
                 f"auto-stop after {run['settings']['timeout_minutes']} min"
                 f" · {'stop apps' if run['settings']['stop_apps'] else 'leave apps running'} at the end"
                 f" · logs {'captured' if run['settings']['capture_logs'] else 'not captured'}"
                 f" · {'install + launch' if run['settings']['install'] else 'launch only'}"
                 + (" · screens recorded (devNN-screen-MM.mp4, not in the zip)"
                    if run['settings'].get('record_screens') else "")]
        lines += [f"took over: {n}" for n in run.get("took_over") or []] + [""]
        for e in run["entries"]:
            launch = e.get("profile") or ("custom" if e.get("args") else "plain launch")
            bits = [b for b in (e.get("args"), f"keep awake {e['keep_awake_minutes']} min"
                                if e.get("keep_awake_minutes") else "") if b]
            lines.append(f"dev{e['idx']:02d}  {e['device_name']} ({e.get('kind_label') or e.get('kind')}, {e['device']})")
            lines.append(f"      {e['project_name']} · {e.get('version_label') or e.get('build_id') or 'installed build'}"
                         f" · launch: {launch}" + (f" → {' · '.join(bits)}" if bits else ""))
            if e.get("note"):
                lines.append(f"      note: {e['note']}")
        (self.run_dir(run["id"]) / "manifest.txt").write_text("\n".join(lines) + "\n")

    def _spawn(self, run: dict) -> None:
        if self._sem is None:
            self._sem = asyncio.Semaphore(max(1, int(self.ctx.parallel or 4)))
        self._wake[run["id"]] = asyncio.Event()
        t = asyncio.get_running_loop().create_task(self._drive(run))
        self._tasks[run["id"]] = t
        asyncio.get_running_loop().create_task(self._log_clock(run))

    async def _log_clock(self, run: dict) -> None:
        """While the run is active, note every SAMPLE_S when each device log
        grew ("time size" lines in devNN-device.clock), so any line of it can
        be put on the same clock as the screen recordings, iOS console logs
        included (they carry no timestamps)."""
        rid = run["id"]
        last: dict = {}
        if not run["settings"].get("capture_logs"):
            return
        for e in run["entries"]:              # resuming: carry on from the file
            pts = logtimeline.read_clock(self.log_path(rid, e["idx"], "clock"))
            if pts:
                last[e["idx"]] = pts[-1][1]
        while rid in self.active:
            now = _now()
            for e in run["entries"]:
                n = _size(self.log_path(rid, e["idx"], "device"))
                if n and n != last.get(e["idx"]):
                    last[e["idx"]] = n
                    _append(self.log_path(rid, e["idx"], "clock"), f"{now:.3f} {n}\n")
            await asyncio.sleep(logtimeline.SAMPLE_S)
        now = _now()                          # the last lines, written as it ended
        for e in run["entries"]:
            n = _size(self.log_path(rid, e["idx"], "device"))
            if n and n != last.get(e["idx"]):
                _append(self.log_path(rid, e["idx"], "clock"), f"{now:.3f} {n}\n")

    # ---- control ---------------------------------------------------------- #
    def request_stop(self, run_id: str, reason: str = "stopped") -> dict:
        run = self.active.get(run_id)
        if not run:
            raise KeyError(run_id)
        run["stop_requested"] = reason or "stopped"
        self._save(run)
        ev = self._wake.get(run_id)
        if ev:
            ev.set()
        return run

    async def release_devices(self, dev_ids, reason: str, wait_s: float = 90) -> list:
        """Free these devices from whatever active runs hold them, so a new
        launch can take them over (a launch is a synchronized fresh load, so it
        always wins over an earlier session). A run whose every live entry is
        on these devices is stopped outright; otherwise only the overlapping
        entries are ended (app stopped, log closed) and the rest keep going.
        Returns a note per run touched. Waits until the devices are free."""
        want = set(dev_ids)
        notes, waits = [], []
        for run in list(self.active.values()):
            live = [e for e in run["entries"] if e["state"] in ACTIVE_ENTRY]
            mine = [e for e in live if e["device"] in want]
            if not mine:
                continue
            name = run.get("name") or run["id"]
            # Deploys mid-flight are only safely ended by stopping the run
            # (their runner is killed as a process group in _finish).
            if len(mine) == len(live) or any(e["state"] != "running" for e in mine):
                try:
                    self.request_stop(run["id"], reason)
                except KeyError:
                    continue
                t = self._tasks.get(run["id"])
                if t:
                    waits.append(t)
                notes.append(f"stopped earlier run “{name}”")
            else:
                for e in mine:
                    # Out of ACTIVE_ENTRY first so _monitor leaves it alone and
                    # busy_devices() frees it while the app is being stopped.
                    e["state"] = "releasing"
                for e in mine:
                    try:
                        await self._finish_entry(run, e, reason)
                    except Exception as ex:
                        self._end_entry(run, e, "stopped", f"{reason} ({ex!r})"[:200])
                ev = self._wake.get(run["id"])
                if ev:
                    ev.set()
                notes.append(f"took {', '.join(e['device_name'] for e in mine)} from run “{name}”")
        if waits:
            await asyncio.wait([asyncio.shield(t) for t in waits], timeout=wait_s)
        deadline = _now() + 5
        while want & set(self.busy_devices()) and _now() < deadline:
            await asyncio.sleep(0.25)
        return notes

    def extend(self, run_id: str, minutes: int) -> dict:
        run = self.active.get(run_id)
        if not run:
            raise KeyError(run_id)
        minutes = _int(minutes, 15, 1, TIMEOUT_MAX_MIN, "minutes")
        cap = run["started_at"] + TIMEOUT_MAX_MIN * 60
        run["deadline"] = min(cap, max(run["deadline"], _now()) + minutes * 60)
        self._save(run)
        return run

    def delete(self, run_id: str) -> bool:
        if run_id in self.active:
            raise Conflict("stop the run first")
        d = self.run_dir(run_id)
        if not d.exists():
            return False
        shutil.rmtree(d, ignore_errors=True)
        return True

    def clear(self, keep: set = frozenset()) -> int:
        """Delete every finished run's directory except the ids in keep.
        Active runs are never touched. Returns how many were removed."""
        dirs = self.clear_begin(keep)
        for p in dirs:
            shutil.rmtree(p, ignore_errors=True)
        return len(dirs)

    def clear_begin(self, keep: set = frozenset()) -> list:
        """The quick half of clear(), on the event loop: pick the finished runs
        to delete and drop their run.json so they leave every list at once.
        Returns their directories for the caller to remove (in a thread)."""
        try:
            dirs = [p for p in self.dir.iterdir() if p.is_dir()]
        except OSError:
            return []
        out = []
        for p in dirs:
            if p.name in self.active or p.name in keep:
                continue
            try:
                (p / "run.json").unlink()
            except OSError:
                pass
            out.append(p)
        return out

    # ---- the per-run driver ----------------------------------------------- #
    async def _drive(self, run: dict) -> None:
        rid = run["id"]
        deploys = [asyncio.create_task(self._deploy(run, e))
                   for e in run["entries"] if e["state"] in ("pending", "deploying")]
        try:
            while True:
                reason = run.get("stop_requested") or ""
                if not reason and _now() >= run["deadline"]:
                    reason = "timeout"
                if reason:
                    await self._finish(run, reason, deploys)
                    return
                await self._monitor(run)
                await self._poll_remote(run)
                await self._reap_recorders(run)
                # A simulator / emulator whose entry is over frees its boot
                # slot now, so entries still waiting for one can start.
                await self._shutdown_virtual(run, only_ended=True)
                if not any(e["state"] in ACTIVE_ENTRY for e in run["entries"]) and not remote_live(run):
                    ran = any(e.get("launched_at") for e in run["entries"]) or any(
                        x.get("run_id") for x in run.get("remote") or [])
                    await self._finish(run, "all apps exited" if ran else "nothing launched", deploys)
                    return
                ev = self._wake[rid]
                try:
                    await asyncio.wait_for(ev.wait(), timeout=TICK_S)
                except asyncio.TimeoutError:
                    pass
                ev.clear()
        except Exception as e:                       # never leave a run dangling
            print(f"[launch] run {rid} crashed: {e!r}", flush=True)
            try:
                await self._finish(run, f"error: {e!r}"[:200], deploys)
            except Exception:
                pass

    # ---- deploy + launch one device ----------------------------------------- #
    @staticmethod
    def _installs(run: dict, e: dict) -> bool:
        v = e.get("install")
        return run["settings"]["install"] if v is None else bool(v)

    def _sim_set(self) -> str:
        v = self.ctx.virtual
        return str(v.cfg.sim_set) if v else ""

    def _env(self, run: dict, e: dict, transport: str, plan_file: str) -> dict:
        env = os.environ.copy()
        android = e["platform"] == "android"
        env.update({
            "UBS_BUILD_ID": f"{run['id']}-{e['idx']}",
            "UBS_PROJECT_DIR": e.get("project_dir") or str(self.run_dir(run["id"])),
            "UBS_PLATFORM": e["platform"],
            "UBS_BUILD_TARGET": "Android" if android else "iOS",
            "UBS_ADB": self.ctx.adb() if android else "",
            "UBS_PYTHON": sys.executable,      # for scripts/build.py
            "UBS_BUNDLE_ID": e.get("bundle_id") or "",
            "UBS_DEVICES": transport,
            "UBS_DEVICE_UDID": transport,
            "UBS_OUTPUT_DIR": str(self.run_dir(run["id"])),
            "UBS_INSTALL_ONLY": "1",
            "UBS_INSTALL_ARTIFACT": e.get("artifact") or "",
            "UBS_SKIP_INSTALL": "0" if self._installs(run, e) else "1",
            # iOS: the server launches (console + args). Android: build.sh does
            # (wake, keep-awake, args via am start) — the tail is already running.
            "UBS_SKIP_LAUNCH": "0" if android else "1",
            "UBS_LAUNCH_PLAN": plan_file,
            "UBS_UNLOCK_WAIT_SECS": str(int(self.ctx.unlock_wait_s or 0)),
            "UBS_QUEST_SERIALS": transport if e.get("kind") == "quest" else "",
            "UBS_HELD_AWAKE": " ".join(self.ctx.held_awake()) if android else "",
            # Launch runs put exactly the chosen build on every device: if the
            # installed copy blocks it (newer versionCode that -d can't get past,
            # different signing key / team), uninstall and reinstall. Wipes the
            # app's data. Deploy-log runs keep the project's own setting.
            "UBS_UNINSTALL_ON_CONFLICT": "1" if (run.get("origin", "launch") == "launch"
                                                or e.get("uninstall_on_conflict")) else "0",
        })
        return env

    def _script(self, run: dict) -> str:
        snap = self.run_dir(run["id"]) / ".ubs-scripts" / Path(self.ctx.build_script).name
        return str(snap if snap.exists() else self.ctx.build_script)

    def _transport(self, e: dict) -> str:
        try:
            t = self.ctx.transport(e["device"])
        except Exception:
            t = ""
        if t:
            e["transport"] = t
        return e.get("transport") or e["device"]

    async def _deploy(self, run: dict, e: dict) -> None:
        rid, idx = run["id"], e["idx"]
        dlog = self.log_path(rid, idx, "deploy")
        exit_path = self.run_dir(rid) / f"dev{idx:02d}.exit.json"
        if e["state"] == "deploying" and e.get("deploy_pid"):
            # Reattached after a restart: just wait for the runner we started before.
            rc = await self._wait_runner(run, e, exit_path, None)
        elif e.get("kind") in VIRTUAL_KINDS and not await self._boot_virtual(run, e):
            return
        elif e.get("kind") == winlocal.KIND:
            async with self._sem:
                if run.get("stop_requested") or e["state"] != "pending":
                    return
                if not await self._launch_win(run, e):
                    return
            rc = 0
        elif e.get("kind") == "ios-sim":
            async with self._sem:
                if run.get("stop_requested") or e["state"] != "pending":
                    return
                rc = await self._deploy_sim(run, e)
        else:
            async with self._sem:
                if run.get("stop_requested") or e["state"] != "pending":
                    return
                transport = self._transport(e)
                e["state"] = "deploying"
                e["note"] = "installing" if self._installs(run, e) else "launching"
                self._save(run)
                with open(dlog, "w") as f:
                    f.write(f"=== launch run {rid} · {e['device_name']} · {e['project_name']}"
                            f" {e.get('version_label') or ''} · {time.ctime()} ===\n"
                            f"    target: {transport} ({e.get('kind_label') or e.get('kind')})\n")
                plan_file = ""
                if e["platform"] == "android":
                    awake = int(e.get("keep_awake_minutes") or 0)
                    if e.get("args") or awake:
                        pf = self.run_dir(rid) / f"dev{idx:02d}-launch.tsv"
                        pf.write_text(f"{transport}\t{awake}\t{e.get('args') or ''}\n")
                        plan_file = str(pf)
                    if run["settings"]["capture_logs"]:
                        await self._start_android_tail(run, e, clear=True)
                # Before build.sh, which also launches the app: the video
                # shows the app starting up.
                await self._start_recorder(run, e)
                exit_path.unlink(missing_ok=True)
                try:
                    with open(dlog, "ab") as lf:
                        proc = hproc.popen_detached(
                            [sys.executable, "-I", self.ctx.runner, f"{rid}-{idx}", str(dlog),
                             str(self.run_dir(rid) / f"dev{idx:02d}.phases.jsonl"), str(exit_path),
                             "--", *build_command(self._script(run))],
                            stdin=subprocess.DEVNULL, stdout=lf, stderr=lf,
                            env=self._env(run, e, transport, plan_file),
                            close_fds=True)
                except Exception as ex:
                    _append(dlog, f"\n=== could not start the deploy: {ex!r} ===\n")
                    self._end_entry(run, e, "failed", f"could not start deploy: {ex!r}"[:200])
                    return
                e["deploy_pid"] = proc.pid
                self._procs[(rid, idx, "deploy")] = proc
                self._save(run)
                rc = await self._wait_runner(run, e, exit_path, proc)
        e["deploy_rc"] = rc
        e["deploy_pid"] = 0
        self._procs.pop((rid, idx, "deploy"), None)
        if run.get("stop_requested") or e["state"] != "deploying":
            if e["state"] == "deploying":
                if e.get("kind") == winlocal.KIND:
                    await self._stop_win(run, e)    # it was already started
                self._end_entry(run, e, "stopped", "stopped during deploy")
            return
        if rc != 0:
            why = "deploy failed" if rc is not None else "deploy interrupted"
            _append(dlog, f"\n=== {why} (rc={rc}) ===\n")
            await self._stop_tail(run, e)
            self._end_entry(run, e, "failed", f"{why} — see the deploy log")
            return
        # Launched (Android, by build.sh) / launch now (iOS device / Simulator).
        if e["platform"] == "ios":
            await self._start_recorder(run, e)      # sims; notes the skip on devices
            ok = await (self._launch_sim(run, e) if e.get("kind") == "ios-sim" else self._launch_ios(run, e))
            if not ok:
                return
        e["state"] = "running"
        e["launched_at"] = _now()
        e["note"] = "running" + (" · logging" if run["settings"]["capture_logs"] else "")
        e["next_exit_poll"] = _now() + 15         # give the app time to start
        _append(dlog, f"\n=== launched at {time.ctime()} ===\n")
        self._save(run)
        self._progress(run, e, "installed and launched" if self._installs(run, e) else "launched")

    async def _boot_virtual(self, run: dict, e: dict) -> bool:
        """Boot the entry's simulator / emulator (waiting for a free slot).
        False = the entry ended (failed or stopped)."""
        v = self.ctx.virtual
        if not v:
            self._end_entry(run, e, "failed", "simulators / emulators aren't set up on this server")
            return False
        rid, idx = run["id"], e["idx"]
        dlog = self.log_path(rid, idx, "deploy")

        def note(text: str) -> None:
            if e.get("note") != text:
                e["note"] = text
                _append(dlog, f"[{time.strftime('%H:%M:%S')}] {text}\n")
                self._save(run)
                self._progress(run, e, text)
        try:
            transport, booted = await v.boot(e["device"], f"run:{rid}", wait=True, note=note,
                                             should_stop=lambda: bool(run.get("stop_requested")))
        except Exception as ex:          # VirtualError, or the run was torn down
            if run.get("stop_requested"):
                self._end_entry(run, e, "stopped", f"not launched ({run['stop_requested']})")
            else:
                _append(dlog, f"\n=== couldn't boot: {ex} ===\n")
                self._end_entry(run, e, "failed", f"couldn't boot: {ex}"[:200])
            return False
        # Booted by this run, or taken over from an earlier run that booted
        # it: either way this run shuts it down at the end.
        e["booted_by_run"] = booted or v.owner(e["device"]) == f"run:{rid}"
        e["transport"] = transport
        _append(dlog, f"[{time.strftime('%H:%M:%S')}] {'booted' if booted else 'already running'}"
                      f" → {transport}\n")
        self._progress(run, e, f"{'booted' if booted else 'already running'} → {transport}")
        self._save(run)
        return True

    async def _deploy_sim(self, run: dict, e: dict) -> Optional[int]:
        """iOS Simulator install (no build.sh: simctl does it in seconds)."""
        rid, idx = run["id"], e["idx"]
        dlog = self.log_path(rid, idx, "deploy")
        udid = e.get("transport") or e["device"].split(":", 1)[-1]
        e["state"] = "deploying"
        e["note"] = "installing" if self._installs(run, e) else "launching"
        self._save(run)
        if not self._installs(run, e):
            return 0
        app = e.get("artifact") or ""
        if app and not app.endswith(".app"):
            app = _find_sim_app(app)
        if not app or not Path(app).is_dir():
            _append(dlog, f"\n=== no Simulator .app in {e.get('artifact') or '(no artifact)'} — "
                          "build the project for the Simulator ===\n")
            return 1
        cmd = ["xcrun", "simctl", "--set", self._sim_set(), "install", udid, app]
        _append(dlog, f"$ {' '.join(shlex.quote(c) for c in cmd)}\n")
        rc, out = await devmod._run(cmd, timeout=600)
        _append(dlog, out)
        if rc != 0 and e.get("bundle_id") and "MismatchedApplicationIdentifier" in out:
            await devmod._run(["xcrun", "simctl", "--set", self._sim_set(), "uninstall", udid,
                               e["bundle_id"]], timeout=60)
            rc, out = await devmod._run(cmd, timeout=600)
            _append(dlog, out)
        return rc

    async def _launch_sim(self, run: dict, e: dict) -> bool:
        rid, idx = run["id"], e["idx"]
        udid = e.get("transport") or e["device"].split(":", 1)[-1]
        if not e.get("bundle_id"):
            self._end_entry(run, e, "failed", "project has no bundle id to launch")
            return False
        try:
            args = shlex.split(e.get("args") or "")
        except ValueError:
            args = (e.get("args") or "").split()
        base = ["xcrun", "simctl", "--set", self._sim_set(), "launch", "--terminate-running-process"]
        if run["settings"]["capture_logs"]:
            # --console-pty: the app's stdout/stderr (Debug.Log) until it exits.
            cmd = base + ["--console-pty", udid, e["bundle_id"], *args]
            dev_log = self.log_path(rid, idx, "device")
            _append(dev_log, f"=== {e['device_name']} · {e['bundle_id']} · console from {time.ctime()} ===\n"
                             f"$ {' '.join(shlex.quote(c) for c in cmd)}\n")
            try:
                with open(dev_log, "ab") as lf:
                    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf,
                                         close_fds=True, **hproc.group_kwargs())
            except Exception as ex:
                self._end_entry(run, e, "failed", f"launch failed: {ex!r}"[:200])
                return False
            e["tail_pid"] = p.pid
            self._procs[(rid, idx, "tail")] = p
            return True
        rc, out = await devmod._run(base + [udid, e["bundle_id"], *args], timeout=60)
        _append(self.log_path(rid, idx, "deploy"), f"\n$ simctl launch\n{out}\n")
        if rc != 0:
            self._end_entry(run, e, "failed", "launch failed — see the deploy log")
            return False
        return True

    # ---- Windows clients (app/winlocal.py) ----------------------------------- #
    @staticmethod
    def _win_args(text: str) -> list:
        """Launch args as Windows passes them: quotes group words, backslashes
        stay (paths), and the quotes themselves are dropped."""
        try:
            parts = shlex.split(text or "", posix=False)
        except ValueError:
            parts = (text or "").split()
        return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] == '"' else p for p in parts]

    def _win_tile(self, run: dict, e: dict) -> Optional[tuple]:
        """This client's tile of the screen, or None (not tiled). Windowed
        clients are tiled when the run records or has more than one of them,
        so no two overlap; computed once per run and kept in run.json."""
        if not winlocal.has_desktop() or not winlocal.wants_tile(e.get("args") or ""):
            return None
        tiles = run.get("win_tiles")
        if tiles is None:
            mine = [x["idx"] for x in run["entries"] if x.get("kind") == winlocal.KIND
                    and x["state"] != "skipped" and winlocal.wants_tile(x.get("args") or "")]
            tiles = {}
            if mine and (run["settings"].get("record_screens") or len(mine) > 1):
                winlocal.dpi_aware()
                tiles = {str(i): list(t) for i, t in zip(mine, winlocal.tiles(len(mine), winlocal.work_area()))}
            run["win_tiles"] = tiles
        t = tiles.get(str(e["idx"]))
        return tuple(t) if t else None

    def _win_alive(self, run: dict, e: dict) -> bool:
        p = self._procs.get((run["id"], e["idx"], "app"))
        if p is not None:
            return p.poll() is None
        return _pid_alive(e.get("app_pid", 0), e.get("app_exe") or "")

    def _win_exit_note(self, run: dict, e: dict) -> str:
        p = self._procs.get((run["id"], e["idx"], "app"))
        code = p.returncode if p is not None else None
        if code is None:
            return "app exited"
        # Unity's crash handler ends the player with an NTSTATUS such as
        # 0xC0000005 (access violation): show those in hex.
        return f"app exited (exit code {code:#x})" if code < 0 or code > 0xFFFF else f"app exited (exit code {code})"

    async def _launch_win(self, run: dict, e: dict) -> bool:
        """Start one Windows client: find the build's player, start it with its
        own -logFile and args, then wait for its window to tile, title and
        record it. False = the entry ended."""
        rid, idx = run["id"], e["idx"]
        dlog = self.log_path(rid, idx, "deploy")
        dev_log = self.log_path(rid, idx, "device")
        e["state"] = "deploying"
        e["note"] = "starting"
        self._save(run)
        with open(dlog, "w") as f:
            f.write(f"=== launch run {rid} · {e['device_name']} · {e['project_name']}"
                    f" {e.get('version_label') or ''} · {time.ctime()} ===\n")
        exe, note = await asyncio.to_thread(winlocal.find_player, e.get("artifact") or "")
        _append(dlog, f"{note}\n")
        if not exe:
            self._end_entry(run, e, "failed", note[:200])
            return False
        tile = self._win_tile(run, e)
        # Every client logs to its own file in the run (Unity's default
        # Player.log would be shared — and overwritten — by all of them).
        argv = [str(exe), "-logFile", str(dev_log), *winlocal.window_args(tile),
                *self._win_args(e.get("args") or "")]
        _append(dlog, "$ " + subprocess.list2cmdline(argv) + "\n")
        if not winlocal.has_desktop():
            _append(dlog, "note: the server runs without a desktop (Windows session 0, e.g. "
                          "install-service.ps1 -AtStartup): the client has no visible window and "
                          "can't be recorded. Fine for -batchmode -nographics clients.\n")
        try:
            p = hproc.popen_detached(argv, cwd=str(exe.parent), stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     close_fds=True)
        except Exception as ex:
            _append(dlog, f"\n=== could not start {exe.name}: {ex!r} ===\n")
            self._end_entry(run, e, "failed", f"could not start {exe.name}: {ex!r}"[:200])
            return False
        e["app_pid"] = p.pid
        e["app_exe"] = exe.name
        self._procs[(rid, idx, "app")] = p
        e["note"] = "waiting for its window"
        self._save(run)
        hwnd = None
        windowed = winlocal.has_desktop() and not winlocal.is_headless(e.get("args") or "")
        if windowed:
            deadline = _now() + float(self.ctx.win_window_wait_s or 60)
            while _now() < deadline:
                if p.poll() is not None:
                    _append(dlog, f"\n=== {self._win_exit_note(run, e)} while starting — see the device log ===\n")
                    self._end_entry(run, e, "failed", f"{self._win_exit_note(run, e)} while starting")
                    return False
                if run.get("stop_requested"):
                    await self._stop_win(run, e)
                    self._end_entry(run, e, "stopped", "stopped while starting")
                    return False
                wins = await asyncio.to_thread(winlocal.windows_of, p.pid)
                if wins:
                    hwnd = wins[0]
                    break
                await asyncio.sleep(0.5)
        if hwnd:
            old = await asyncio.to_thread(winlocal.title, hwnd)
            await asyncio.to_thread(winlocal.set_title, hwnd, f"{old or exe.stem} · {e['device_name']}")
            if tile:
                await asyncio.to_thread(winlocal.place, hwnd, tile)
                await asyncio.sleep(1.0)            # let Unity take the new size
            e["hwnd"] = int(hwnd)
            e["rec_rect"] = list(await asyncio.to_thread(winlocal.client_rect, hwnd) or tile or [])
            _append(dlog, f"[{time.strftime('%H:%M:%S')}] window up"
                          + (f" · tiled at {tile[0]},{tile[1]} {tile[2]}×{tile[3]}" if tile else "") + "\n")
        elif windowed:
            _append(dlog, f"[{time.strftime('%H:%M:%S')}] no window after "
                          f"{self.ctx.win_window_wait_s:.0f}s — carrying on without one\n")
        await self._start_recorder(run, e)
        return True

    async def _stop_win(self, run: dict, e: dict) -> str:
        """Close the client like its window's ✕ (Unity flushes its log), then
        end the process if it hasn't quit within a few seconds."""
        pid = e.get("app_pid") or 0
        if not pid or not self._win_alive(run, e):
            return "app not running"
        asked = await asyncio.to_thread(winlocal.close, pid)
        for _ in range(32 if asked else 0):
            if not self._win_alive(run, e):
                return "app closed"
            await asyncio.sleep(0.25)
        _killpg(pid, Sig.KILL)
        p = self._procs.pop((run["id"], e["idx"], "app"), None)
        if p is not None:
            try:
                await asyncio.to_thread(p.wait, 5)
            except Exception:
                pass
        return "app ended" + (" (didn't close within 8 s)" if asked else "")

    async def _wait_runner(self, run, e, exit_path: Path, proc) -> Optional[int]:
        while True:
            try:
                ex = json.loads(exit_path.read_text())
                if proc is not None:
                    await asyncio.to_thread(proc.wait)
                return int(ex.get("rc", -1))
            except (OSError, ValueError):
                pass
            gone = proc.poll() is not None if proc is not None else not _pid_alive(e.get("deploy_pid", 0))
            if gone:
                try:
                    return int(json.loads(exit_path.read_text()).get("rc", -1))
                except (OSError, ValueError):
                    return proc.returncode if proc is not None and proc.returncode else None
            await asyncio.sleep(1.0)

    async def _launch_ios(self, run: dict, e: dict) -> bool:
        rid, idx = run["id"], e["idx"]
        udid = self._transport(e)
        try:
            args = shlex.split(e.get("args") or "")
        except ValueError:
            args = (e.get("args") or "").split()
        base = ["xcrun", "devicectl", "device", "process", "launch", "--terminate-existing",
                "--device", udid]
        if not e.get("bundle_id"):
            self._end_entry(run, e, "failed", "project has no bundle id to launch")
            return False
        # A locked iPhone refuses to launch apps: wait for someone to unlock it.
        if not await self._wait_unlock(run, e, udid, "launch"):
            return False
        # "--" ends devicectl's own options: without it, app arguments such as
        # -APAutoPlayMode are read as devicectl flags (-A -P … -t <seconds>).
        console = bool(run["settings"]["capture_logs"])
        cmd = (base[:5] + ["--console"] + base[5:] if console else base) + ["--", e["bundle_id"], *args]
        dlog = self.log_path(rid, idx, "deploy")
        # lockState only says whether the PASSCODE is needed. A phone on its lock
        # screen inside the "Require passcode after…" grace period reports
        # unlocked but still refuses launches ("Locked"): retry those until
        # it's unlocked, with the same countdown banner.
        secs = int(self.ctx.unlock_wait_s or 0)
        deadline = 0.0
        try:
            while True:
                _append(dlog, f"\n$ {' '.join(shlex.quote(c) for c in cmd)}\n")
                res, why = await (self._launch_ios_console(run, e, cmd) if console
                                  else self._launch_ios_plain(run, e, cmd))
                if res == "ok":
                    if deadline:
                        _append(dlog, f"[{time.strftime('%H:%M:%S')}] unlocked — launched\n")
                    return True
                if res != "locked":
                    self._end_entry(run, e, "failed", why)
                    return False
                if not deadline:
                    if secs <= 0:
                        self._end_entry(run, e, "failed", f"{e['device_name']} is locked — unlock it and launch again")
                        return False
                    deadline = _now() + secs
                    self._set_wait(run, e, udid, "launch", secs)
                    _append(dlog, f"[{time.strftime('%H:%M:%S')}] launch refused: {e['device_name']} is on its "
                                  f"lock screen — retrying for up to {secs}s until it's unlocked\n")
                    self._progress(run, e, f"locked — waiting up to {secs}s for an unlock")
                if _now() >= deadline:
                    _append(dlog, f"\n=== locked out: {e['device_name']} stayed locked for {secs}s ===\n")
                    self._end_entry(run, e, "failed", f"locked out — {e['device_name']} stayed locked for {secs}s")
                    return False
                await asyncio.sleep(3)
                if run.get("stop_requested") or e["state"] != "deploying":
                    if e["state"] == "deploying":
                        self._end_entry(run, e, "stopped", "stopped while waiting for unlock")
                    return False
        finally:
            if deadline:
                e.pop("wait", None)
                self._save(run)

    async def _launch_ios_plain(self, run: dict, e: dict, cmd: list) -> tuple:
        """("ok" | "locked" | "failed", why)."""
        rc, out = await devmod._run(cmd, timeout=60)
        _append(self.log_path(run["id"], e["idx"], "deploy"), f"{out}\n")
        if rc == 0:
            return "ok", ""
        return ("locked" if IOS_LOCKED_RE.search(out) else "failed"), "launch failed — see the deploy log"

    async def _launch_ios_console(self, run: dict, e: dict, cmd: list) -> tuple:
        """Launch with --console (the app's output goes to the device log; the
        process lives as long as the app). Watches the start of the output to
        tell a launch from a refusal. ("ok" | "locked" | "failed", why)."""
        rid, idx = run["id"], e["idx"]
        dev_log = self.log_path(rid, idx, "device")
        _append(dev_log, f"=== {e['device_name']} · {e['bundle_id']} · console from {time.ctime()} ===\n"
                         f"$ {' '.join(shlex.quote(c) for c in cmd)}\n")
        start = _size(dev_log)
        try:
            with open(dev_log, "ab") as lf:
                p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf,
                                     close_fds=True, **hproc.group_kwargs())
        except Exception as ex:
            return "failed", f"launch failed: {ex!r}"[:200]

        def head() -> str:
            try:
                with open(dev_log, "rb") as f:
                    f.seek(start)
                    return f.read(64 * 1024).decode(errors="replace")
            except OSError:
                return ""
        give_up = _now() + 8          # no verdict by then: it's running
        while _now() < give_up:
            await asyncio.sleep(0.25)
            text = head()
            if "Launched application" in text:
                break
            if p.poll() is not None:
                if p.returncode != 0 and IOS_LOCKED_RE.search(text):
                    _append(dev_log, "--- (refused: device locked) ---\n")
                    return "locked", ""
                break                 # exited by itself: the monitor reports it as usual
        e["tail_pid"] = p.pid
        self._procs[(rid, idx, "tail")] = p
        return "ok", ""

    async def _start_android_tail(self, run: dict, e: dict, clear: bool) -> None:
        rid, idx = run["id"], e["idx"]
        serial = self._transport(e)
        adb = self.ctx.adb()
        dev_log = self.log_path(rid, idx, "device")
        if clear:
            await devmod._run([adb, "-s", serial, "logcat", "-c"], timeout=15)
            _append(dev_log, f"=== {e['device_name']} · {e.get('bundle_id')} · logcat from {time.ctime()} ===\n")
            cmd = [adb, "-s", serial, "logcat", "-v", "time", *LOGCAT_FILTER]
        else:
            _append(dev_log, f"\n--- log tail reconnected {time.ctime()} "
                             "(lines while the device was unreachable may be missing) ---\n")
            cmd = [adb, "-s", serial, "logcat", "-v", "time", "-T", "1", *LOGCAT_FILTER]
        try:
            with open(dev_log, "ab") as lf:
                p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf,
                                     close_fds=True, **hproc.group_kwargs())
        except Exception as ex:
            _append(dev_log, f"(could not start logcat: {ex!r})\n")
            return
        e["tail_pid"] = p.pid
        self._procs[(rid, idx, "tail")] = p
        self._save(run)

    def _tail_alive(self, run: dict, e: dict) -> bool:
        p = self._procs.get((run["id"], e["idx"], "tail"))
        if p is not None:
            return p.poll() is None
        return _pid_alive(e.get("tail_pid", 0))

    async def _stop_tail(self, run: dict, e: dict, grace: float = 0) -> None:
        key = (run["id"], e["idx"], "tail")
        pid = e.get("tail_pid") or 0
        if not pid:
            return
        if grace:
            await asyncio.sleep(grace)          # let the last lines (a crash) land
        if self._tail_alive(run, e):
            # devicectl --console forwards SIGINT to the app session like ^C.
            _killpg(pid, Sig.INTERRUPT if e["platform"] == "ios" else Sig.TERMINATE)
            for _ in range(20):
                if not self._tail_alive(run, e):
                    break
                await asyncio.sleep(0.25)
            if self._tail_alive(run, e):
                _killpg(pid, Sig.KILL)
        p = self._procs.pop(key, None)
        if p is not None:
            try:
                p.wait(timeout=2)
            except Exception:
                pass
        e["tail_pid"] = 0

    def _progress(self, run: dict, e: dict, text: str) -> None:
        cb = self.ctx.on_progress
        if cb:
            try:
                cb(run, e, text)
            except Exception:
                pass

    def _set_wait(self, run: dict, e: dict, udid: str, what: str, secs: int) -> None:
        """Mark the entry as waiting for an unlock: waits() reports it and the
        UI shows a countdown banner until the caller pops e["wait"]."""
        now = _now()
        e["wait"] = {"key": f"unlock-{udid}", "device": udid, "reason": f"Unlock to {what}",
                     "started": now, "deadline": now + secs}
        e["note"] = "waiting for unlock"
        self._save(run)

    async def _wait_unlock(self, run: dict, e: dict, udid: str, what: str) -> bool:
        """Wait (up to ctx.unlock_wait_s) for a locked iOS device to be unlocked.
        While waiting, e["wait"] is set: waits() reports it and the UI shows a
        countdown banner. False = the entry ended (locked out, or stopped)."""
        if await ios_lock_state(udid) != "locked":
            return True
        rid, idx = run["id"], e["idx"]
        dlog = self.log_path(rid, idx, "deploy")
        secs = int(self.ctx.unlock_wait_s or 0)
        if secs <= 0:
            _append(dlog, f"\n=== {e['device_name']} is locked (unlock_wait_s = 0: not waiting) ===\n")
            self._end_entry(run, e, "failed", f"{e['device_name']} is locked — unlock it and launch again")
            return False
        start = _now()
        deadline = start + secs
        self._set_wait(run, e, udid, what, secs)
        _append(dlog, f"\n[{time.strftime('%H:%M:%S')}] {e['device_name']} is locked — "
                      f"waiting up to {secs}s for it to be unlocked\n")
        self._progress(run, e, f"locked — waiting up to {secs}s for an unlock")
        try:
            while _now() < deadline:
                await asyncio.sleep(2)
                if run.get("stop_requested") or e["state"] != "deploying":
                    if e["state"] == "deploying":
                        self._end_entry(run, e, "stopped", "stopped while waiting for unlock")
                    return False
                if await ios_lock_state(udid) != "locked":
                    _append(dlog, f"[{time.strftime('%H:%M:%S')}] unlocked after "
                                  f"{_now() - start:.0f}s — launching\n")
                    self._progress(run, e, "unlocked — launching")
                    return True
        finally:
            e.pop("wait", None)
            self._save(run)
        _append(dlog, f"\n=== locked out: {e['device_name']} stayed locked for {secs}s ===\n")
        self._end_entry(run, e, "failed", f"locked out — {e['device_name']} stayed locked for {secs}s")
        return False

    def waits(self) -> list:
        """Everything active runs are waiting on a person for right now: the
        server's own iOS launch waits (e["wait"]) and build.sh's install waits
        (dev<idx>.waits.json from the runner)."""
        out = []
        for run in list(self.active.values()):
            for e in run["entries"]:
                if e["state"] != "deploying":
                    continue
                ws = [e["wait"]] if e.get("wait") else []
                ws += read_waits(self.run_dir(run["id"]) / f"dev{e['idx']:02d}.waits.json")
                for w in ws:
                    out.append({**w, "device_name": e.get("device_name") or w.get("device"),
                                "what": e.get("project_name") or "",
                                "source": "launch", "run_id": run["id"],
                                "link": f"#run={run['id']}"})
        return out

    def _end_entry(self, run: dict, e: dict, state: str, note: str) -> None:
        e.pop("wait", None)
        e["state"] = state
        e["note"] = note
        e["ended_at"] = e.get("ended_at") or _now()
        self._save(run)
        self._progress(run, e, f"{state}: {note}")

    # ---- screen recording ---------------------------------------------------- #
    def _record_problem(self, e: dict) -> str:
        """Why this entry can't be recorded ("" = it can)."""
        if e.get("kind") == "ios-sim":
            return "" if self._sim_set() else "the iOS Simulator isn't set up on this server"
        if e.get("kind") == winlocal.KIND:
            if not winlocal.has_desktop():
                return "the server has no desktop (Windows session 0) to record"
            if not self.ctx.ffmpeg():
                return "ffmpeg isn't installed on the build machine (winget install Gyan.FFmpeg, or set ffmpeg_path)"
            if not e.get("rec_rect"):
                return "the client has no window to record"
            return ""
        if e["platform"] == "android":
            return "" if self.ctx.scrcpy() else ("scrcpy isn't installed on the build machine "
                                                 "(brew install scrcpy, or set scrcpy_path)")
        return "screen recording isn't available for physical iOS devices"

    def _rec_alive(self, run: dict, e: dict) -> bool:
        p = self._procs.get((run["id"], e["idx"], "rec"))
        if p is not None:
            return p.poll() is None
        needle = ("recordVideo" if e.get("kind") == "ios-sim" else
                  "ffmpeg" if e.get("kind") == winlocal.KIND else "scrcpy")
        return _pid_alive(e.get("rec_pid", 0), needle)

    def _rec_cmd(self, run: dict, e: dict, out: Path) -> tuple[list, Optional[dict]]:
        target = self._transport(e)
        if e.get("kind") == "ios-sim":
            udid = e.get("transport") or e["device"].split(":", 1)[-1]
            # h264, not simctl's default HEVC: plays in every browser.
            return (["xcrun", "simctl", "--set", self._sim_set(), "io", udid, "recordVideo",
                     "--codec=h264", "--force", str(out)], None)
        r = {"max_size": 1280, "max_fps": 15, "bit_rate": "2M", **(self.ctx.record or {})}
        if e.get("kind") == winlocal.KIND:
            return winlocal.record_cmd(self.ctx.ffmpeg(), tuple(e["rec_rect"]), out,
                                       fps=int(r["max_fps"]), bit_rate=str(r["bit_rate"])), None
        env = os.environ.copy()
        env["ADB"] = self.ctx.adb()               # the same adb (and server) we use
        cmd = [self.ctx.scrcpy(), "-s", target, "--no-window", "--no-audio", "--no-control",
               f"--max-size={int(r['max_size'])}", f"--max-fps={int(r['max_fps'])}",
               f"--video-bit-rate={r['bit_rate']}", f"--record={out}"]
        return cmd, env

    async def _start_recorder(self, run: dict, e: dict) -> None:
        """Start (or, after it died, restart as a new segment) this entry's
        screen recorder, if the run records screens."""
        if not run["settings"].get("record_screens") or self._rec_alive(run, e):
            return
        rid, idx = run["id"], e["idx"]
        rlog = self.log_path(rid, idx, "record")
        why = self._record_problem(e)
        if why:
            if not e.get("rec_skipped"):
                e["rec_skipped"] = why
                _append(rlog, f"=== {e['device_name']}: not recorded — {why} ===\n")
                self._save(run)
            return
        segs = e.setdefault("recordings", [])
        n = len(segs) + 1
        out = self.run_dir(rid) / f"dev{idx:02d}-screen-{n:02d}.mp4"
        cmd, env = self._rec_cmd(run, e, out)
        _append(rlog, f"\n=== {e['device_name']} · segment {n} · {time.ctime()} ===\n"
                      f"$ {' '.join(shlex.quote(c) for c in cmd)}\n")
        log_pos = _size(rlog)
        try:
            with open(rlog, "ab") as lf:
                p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf, env=env,
                                     close_fds=True, **hproc.group_kwargs())
        except Exception as ex:
            _append(rlog, f"(could not start the recorder: {ex!r})\n")
            e["rec_skipped"] = f"recorder didn't start: {ex!r}"[:200]
            self._save(run)
            return
        seg = {"n": n, "file": out.name, "spawned_at": _now(), "started_at": None,
               "ended_at": None, "pid": p.pid, "complete": None}
        segs.append(seg)
        e["rec_pid"] = p.pid
        e.pop("rec_skipped", None)
        self._procs[(rid, idx, "rec")] = p
        self._save(run)
        asyncio.get_running_loop().create_task(self._watch_rec_start(run, e, seg, out, rlog, log_pos))

    async def _watch_rec_start(self, run: dict, e: dict, seg: dict, out: Path,
                               rlog: Path, log_pos: int) -> None:
        """Pin down when the first frame was written (the video's t=0): the
        recorder's "Recording started" line, or the file starting to grow,
        whichever comes first. Falls back to the spawn time."""
        deadline = _now() + 30
        while _now() < deadline and seg.get("pid") and not seg.get("started_at"):
            try:
                with open(rlog, "rb") as f:
                    f.seek(log_pos)
                    started = b"recording started" in f.read(65536).lower()
            except OSError:
                started = False
            if started or _size(out) > 0:
                seg["started_at"] = _now()
                break
            await asyncio.sleep(0.1)
        if not seg.get("started_at"):
            seg["started_at"] = seg["spawned_at"]
            seg["start_estimated"] = True
        self._save(run)

    def _close_segment(self, run: dict, e: dict, ended_at: float, complete: bool, note: str = "") -> None:
        segs = e.get("recordings") or []
        seg = segs[-1] if segs else None
        if seg and seg.get("pid"):
            seg["pid"] = 0
            seg["ended_at"] = ended_at
            seg["complete"] = complete
            seg["bytes"] = _size(self.run_dir(run["id"]) / seg["file"])
            if not seg.get("started_at"):
                seg["started_at"] = seg["spawned_at"]
                seg["start_estimated"] = True
            _append(self.log_path(run["id"], e["idx"], "record"),
                    f"=== segment {seg['n']} ended {time.ctime(ended_at)}"
                    f" · {seg['bytes'] / 1048576:.1f} MB{' · ' + note if note else ''} ===\n")
        e["rec_pid"] = 0
        self._procs.pop((run["id"], e["idx"], "rec"), None)
        self._save(run)

    async def _stop_recorder(self, run: dict, e: dict, tail: bool = False, note: str = "") -> None:
        """Stop the recorder so it finalizes the mp4 (SIGINT, like ^C), escalating
        if it hangs. tail: first let it run until RECORD_TAIL_S after the entry
        ended, so the video shows what happened as the app closed."""
        pid = e.get("rec_pid") or 0
        if not pid:
            return
        if tail:
            wait = (e.get("ended_at") or _now()) + RECORD_TAIL_S - _now()
            if wait > 0:
                await asyncio.sleep(min(wait, RECORD_TAIL_S))
        if not e.get("rec_pid"):
            return                                  # stopped by someone else meanwhile
        stop_at = _now()
        clean = True
        if self._rec_alive(run, e):
            hproc.signal(pid, Sig.INTERRUPT)
            for sig in (Sig.TERMINATE, Sig.KILL):
                t_end = _now() + (REC_STOP_WAIT_S if sig == Sig.TERMINATE else 3)
                while self._rec_alive(run, e) and _now() < t_end:
                    await asyncio.sleep(0.25)
                if not self._rec_alive(run, e):
                    break
                clean = False
                _killpg(pid, sig)
            p = self._procs.get((run["id"], e["idx"], "rec"))
            if p is not None:
                try:
                    p.wait(timeout=2)
                except Exception:
                    pass
        self._close_segment(run, e, stop_at, clean,
                            note or ("" if clean else "recorder had to be killed — the file may not play"))

    async def _reap_recorders(self, run: dict) -> None:
        """Stop the recorders of entries that are over, once their tail is up."""
        due = [e for e in run["entries"] if e.get("rec_pid") and e["state"] not in ACTIVE_ENTRY
               and e["state"] != "releasing"
               and _now() >= (e.get("ended_at") or 0) + RECORD_TAIL_S]
        if due:
            await asyncio.gather(*[self._stop_recorder(run, e) for e in due], return_exceptions=True)

    async def _check_recorder(self, run: dict, e: dict) -> None:
        """While the app runs: cap a segment's size; restart a recorder that
        died (as a new segment) unless the device is unreachable."""
        if not run["settings"].get("record_screens") or e.get("rec_skipped"):
            return
        segs = e.get("recordings") or []
        if e.get("rec_pid"):
            cap = int(self.ctx.record_max_bytes or 0)
            if cap and segs and _size(self.run_dir(run["id"]) / segs[-1]["file"]) > cap:
                await self._stop_recorder(run, e, note=f"size cap ({cap / 1048576:g} MB) — recording stopped")
                e["rec_skipped"] = "recording stopped at its size cap"
                self._save(run)
                return
            if self._rec_alive(run, e):
                return
            # Died on its own: its file ends wherever the recorder got to.
            out = self.run_dir(run["id"]) / segs[-1]["file"] if segs else None
            try:
                ended = out.stat().st_mtime if out else _now()
            except OSError:
                ended = _now()
            self._close_segment(run, e, ended, False, "recorder exited on its own")
            e["next_rec_try"] = _now() + REC_RETRY_S
            return
        if not segs or e.get("unreachable_since") or _now() < e.get("next_rec_try", 0):
            return
        if e.get("rec_restarts", 0) >= REC_RESTARTS_MAX:
            e["rec_skipped"] = f"recorder kept stopping (gave up after {REC_RESTARTS_MAX} restarts)"
            self._save(run)
            return
        e["rec_restarts"] = e.get("rec_restarts", 0) + 1
        e["next_rec_try"] = _now() + REC_RETRY_S
        await self._start_recorder(run, e)

    # ---- while running ----------------------------------------------------- #
    async def _monitor(self, run: dict) -> None:
        cap = int(self.ctx.log_max_bytes or 0)
        for e in run["entries"]:
            if e["state"] != "running":
                continue
            capture = run["settings"]["capture_logs"]
            dev_log = self.log_path(run["id"], e["idx"], "device")
            if e.get("kind") == winlocal.KIND:
                # The client writes its own log (-logFile): nothing to tail or cap.
                await self._check_recorder(run, e)
                if not self._win_alive(run, e):
                    note = self._win_exit_note(run, e)
                    self._procs.pop((run["id"], e["idx"], "app"), None)
                    _append(self.log_path(run["id"], e["idx"], "deploy"), f"\n=== {note} at {time.ctime()} ===\n")
                    self._end_entry(run, e, "exited", note)
                continue
            if capture and cap and not e.get("log_capped") and _size(dev_log) > cap:
                e["log_capped"] = True
                await self._stop_tail(run, e)
                _append(dev_log, f"\n=== log capped at {cap / 1048576:g} MB — tail stopped "
                                 "(launch_log_max_mb) ===\n")
                e["note"] = "running · log capped"
                self._save(run)
            if e.get("log_capped"):
                capture = False
            await self._check_recorder(run, e)
            if e["platform"] == "ios":
                if capture and e.get("tail_pid") and not self._tail_alive(run, e):
                    # --console returns when the app exits (or devicectl lost it).
                    self._procs.pop((run["id"], e["idx"], "tail"), None)
                    e["tail_pid"] = 0
                    self._end_entry(run, e, "exited", "app exited (console closed)")
                continue
            # Android: is the app still running?
            if _now() >= e.get("next_exit_poll", 0):
                e["next_exit_poll"] = _now() + EXIT_POLL_S
                rc, out = await devmod._run([self.ctx.adb(), "-s", self._transport(e), "shell",
                                             "pidof", e.get("bundle_id") or "-"], timeout=8)
                if rc == 0 and out.strip():
                    e["exit_misses"] = 0
                    e.pop("unreachable_since", None)
                    if e.get("note", "").startswith("device unreachable"):
                        e["note"] = "running" + (" · logging" if capture else "")
                elif rc == 1 and not out.strip():
                    e.pop("unreachable_since", None)
                    e["exit_misses"] = e.get("exit_misses", 0) + 1
                    if e["exit_misses"] >= 2:
                        await self._dump_crash(run, e)
                        await self._stop_tail(run, e, grace=2)
                        self._end_entry(run, e, "exited", "app exited (no process on the device)")
                        continue
                else:
                    since = e.setdefault("unreachable_since", _now())
                    if (run["settings"].get("end_on_disconnect")
                            and _now() - since >= DISCONNECT_GRACE_S):
                        await self._stop_tail(run, e)
                        _append(dev_log, f"\n=== device disconnected at {time.ctime()} — log ended ===\n")
                        self._end_entry(run, e, "exited", "device disconnected")
                        continue
                    e["note"] = ("device unreachable — ending if it doesn't come back"
                                 if run["settings"].get("end_on_disconnect")
                                 else "device unreachable — still waiting")
            # Restart a log tail that died (adb over WiFi drops) while the app runs.
            if capture and not self._tail_alive(run, e):
                if e.get("tail_restarts", 0) < TAIL_RESTARTS_MAX:
                    e["tail_restarts"] = e.get("tail_restarts", 0) + 1
                    self._procs.pop((run["id"], e["idx"], "tail"), None)
                    await self._start_android_tail(run, e, clear=False)

    async def _dump_crash(self, run: dict, e: dict) -> None:
        if e["platform"] != "android" or not run["settings"]["capture_logs"]:
            return
        rc, out = await devmod._run([self.ctx.adb(), "-s", self._transport(e), "logcat", "-d",
                                     "-b", "crash", "-v", "time"], timeout=30)
        if out.strip():
            self.log_path(run["id"], e["idx"], "crash").write_text(out)

    # ---- finishing ---------------------------------------------------------- #
    async def _stop_app(self, run: dict, e: dict) -> str:
        if e.get("kind") == winlocal.KIND:
            return await self._stop_win(run, e)
        if not e.get("bundle_id"):
            return ""
        t = self._transport(e)
        if e["platform"] == "android":
            rc, out = await devmod._run([self.ctx.adb(), "-s", t, "shell", "am", "force-stop",
                                         e["bundle_id"]], timeout=15)
            return "app stopped" if rc == 0 else f"couldn't stop the app ({out.strip()[:80]})"
        if e.get("kind") == "ios-sim":
            rc, out = await devmod._run(["xcrun", "simctl", "--set", self._sim_set(), "terminate",
                                         t, e["bundle_id"]], timeout=30)
            return "app stopped" if rc == 0 else "app not running"
        # iOS: find the app's process by its .app bundle name and terminate it.
        app = e.get("app_name") or ""
        if not app:
            return "app left running (unknown .app name)"
        fd, tmp = tempfile.mkstemp(suffix=".json", prefix="devicectl-ps-")
        os.close(fd)
        try:
            await devmod._run(["xcrun", "devicectl", "device", "info", "processes",
                               "--device", t, "--json-output", tmp], timeout=30)
            try:
                procs = (json.loads(Path(tmp).read_text() or "{}").get("result") or {}).get("runningProcesses") or []
            except ValueError:
                procs = []
        finally:
            try: os.unlink(tmp)
            except OSError: pass
        pids = [p.get("processIdentifier") for p in procs
                if f"/{app}/" in str(p.get("executable") or "") and p.get("processIdentifier")]
        if not pids:
            return "app not running"
        for pid in pids:
            await devmod._run(["xcrun", "devicectl", "device", "process", "terminate",
                               "--device", t, "--pid", str(pid)], timeout=20)
        return "app stopped"

    async def _poll_remote(self, run: dict, force: bool = False) -> None:
        """Refresh the other machines' parts of a cross-machine run."""
        if not run.get("remote") or not self.ctx.remote:
            return
        now = _now()
        if not force and now - self._rpoll.get(run["id"], 0) < REMOTE_POLL_S:
            return
        self._rpoll[run["id"]] = now
        before = json.dumps(run["remote"], sort_keys=True, default=str)
        try:
            await self.ctx.remote.poll(run)
        except Exception as ex:
            print(f"[launch] run {run['id']}: polling the other machines failed: {ex!r}", flush=True)
        if json.dumps(run["remote"], sort_keys=True, default=str) != before:
            self._save(run)

    async def _finish(self, run: dict, reason: str, deploys: list) -> None:
        rid = run["id"]
        run["state"] = "stopping"
        run["stop_reason"] = reason
        run["stop_requested"] = reason          # deploys still going see this and stand down
        self._save(run)
        # The other machines' parts stop alongside this machine's.
        remote_stop = None
        if remote_live(run) and self.ctx.remote:
            remote_stop = asyncio.ensure_future(self.ctx.remote.stop(run, reason))
        # Stop deploys still going (their runner is a session leader).
        for e in run["entries"]:
            if e["state"] == "deploying":
                p = self._procs.get((rid, e["idx"], "deploy"))
                _killpg(e.get("deploy_pid") or (p.pid if p else 0))
        for t in deploys:
            if not t.done():
                try:
                    await asyncio.wait_for(asyncio.shield(t), timeout=15)
                except (asyncio.TimeoutError, Exception):
                    t.cancel()
        tasks = []
        for e in run["entries"]:
            if e["state"] in ("pending", "deploying"):
                self._end_entry(run, e, "stopped", f"not launched ({reason})")
            elif e["state"] == "running":
                tasks.append(self._finish_entry(run, e, reason))
            else:
                await self._stop_tail(run, e)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*[self._stop_recorder(run, e, tail=True) for e in run["entries"]
                               if e.get("rec_pid")], return_exceptions=True)
        await self._shutdown_virtual(run)
        if remote_stop:
            try:
                await asyncio.wait_for(remote_stop, timeout=30)
            except Exception as ex:
                print(f"[launch] run {rid}: stopping the other machines' parts: {ex!r}", flush=True)
        if run.get("remote"):
            # Their final state, for the card: give their stop time to finish
            # (apps stopped, logs closed), but don't hang on a machine that's gone.
            until = _now() + REMOTE_STOP_WAIT_S
            while True:
                await self._poll_remote(run, force=True)
                if not remote_live(run) or _now() >= until:
                    break
                await asyncio.sleep(1.0)
        run["state"] = "done"
        run["finished_at"] = _now()
        run.pop("stop_requested", None)
        self._save(run)
        self.active.pop(rid, None)
        self._tasks.pop(rid, None)
        self._wake.pop(rid, None)
        self._rpoll.pop(rid, None)
        self.prune()

    async def _finish_entry(self, run: dict, e: dict, reason: str) -> None:
        note = ""
        await self._dump_crash(run, e)
        if run["settings"]["stop_apps"]:
            try:
                note = await self._stop_app(run, e)
            except Exception as ex:
                note = f"couldn't stop the app: {ex!r}"[:120]
        await self._stop_tail(run, e, grace=1 if e["platform"] == "android" else 0)
        self._end_entry(run, e, "stopped", ", ".join(b for b in (reason, note) if b))

    async def _shutdown_virtual(self, run: dict, only_ended: bool = False) -> None:
        """Shut down the simulators / emulators this run booted, unless another
        active run has taken one over since. only_ended: just the ones whose
        entry is already over (the run goes on)."""
        v = self.ctx.virtual
        if not v or not run["settings"].get("shutdown_virtual", True):
            return
        if only_ended and not any(e.get("booted_by_run") and e["state"] not in ACTIVE_ENTRY
                                  and e["state"] != "releasing" and not e.get("rec_pid")
                                  for e in run["entries"]):
            return
        others = {d for rid, r in self.active.items() if rid != run["id"]
                  for e in r["entries"] if e["state"] in ACTIVE_ENTRY for d in [e["device"]]}
        for e in run["entries"]:
            if not e.get("booted_by_run") or e["device"] in others:
                continue
            if only_ended and (e["state"] in ACTIVE_ENTRY or e["state"] == "releasing"
                               or e.get("rec_pid")):
                continue                          # still running, or its recorder is
            if v.owner(e["device"]) not in ("", f"run:{run['id']}"):
                continue                          # booted by hand since, or another run owns it
            try:
                await v.shutdown(e["device"])
                e["note"] = (e.get("note") or "") + " · shut down"
            except Exception as ex:
                e["note"] = (e.get("note") or "") + f" · couldn't shut down: {ex}"[:120]
            e["booted_by_run"] = False
        self._save(run)

    def prune(self) -> None:
        keep = int(self.ctx.keep_runs or 0)
        if keep <= 0:
            return
        done = []
        try:
            for p in self.dir.iterdir():
                if p.is_dir() and p.name not in self.active:
                    r = self._load(p.name)
                    done.append(((r or {}).get("started_at") or p.stat().st_mtime, p))
        except OSError:
            return
        done.sort(reverse=True)
        for _t, p in done[keep:]:
            shutil.rmtree(p, ignore_errors=True)

    # ---- restart recovery ---------------------------------------------------- #
    def recover(self) -> list:
        """At startup: pick up runs that were active when the server stopped.
        Deploy runners and log tails are detached, so they may still be going;
        the deadline still applies (an expired run is stopped right away)."""
        notes = []
        try:
            dirs = [p for p in self.dir.iterdir() if p.is_dir()]
        except OSError:
            return notes
        for p in dirs:
            run = self._load(p.name)
            if not run or run.get("state") == "done":
                continue
            for e in run["entries"]:
                if e["state"] == "deploying":
                    exit_path = p / f"dev{e['idx']:02d}.exit.json"
                    if not exit_path.exists() and not _pid_alive(e.get("deploy_pid", 0), "runner.py"):
                        e["state"] = "failed"
                        e["note"] = "deploy interrupted (server restarted and its process was gone)"
                        e["ended_at"] = _now()
                elif e["state"] == "running" and e.get("tail_pid"):
                    needle = ("simctl" if e.get("kind") == "ios-sim" else
                              "devicectl" if e["platform"] == "ios" else "logcat")
                    if not _pid_alive(e["tail_pid"], needle):
                        e["tail_pid"] = 0
                        if e["platform"] == "ios" and run["settings"]["capture_logs"]:
                            e["state"] = "exited"
                            e["note"] = "app exited while the server was down"
                            e["ended_at"] = _now()
            if run.get("state") == "stopping":
                run["stop_requested"] = run.get("stop_reason") or "stopped"
            run["state"] = "running"
            self.active[run["id"]] = run
            self._save(run)
            self._spawn(run)
            notes.append(f"resumed launch run {run['id']} ({run.get('name')})")
        return notes

    # ---- playback ------------------------------------------------------------- #
    def timeline(self, run_id: str) -> dict:
        """Everything the playback view needs for one run: its time span, and
        per device the recording segments, launch / end times, and the device
        log's markers and offset<->time clock (see logtimeline)."""
        run = self.get(run_id)
        if not run:
            raise KeyError(run_id)
        now = _now()
        live = run.get("state") != "done"
        t0 = run.get("started_at") or now
        t1 = now if live else (run.get("finished_at") or now)
        ents = []
        for e in run["entries"]:
            idx = e["idx"]
            segs = []
            for g in e.get("recordings") or []:
                seg_live = bool(g.get("pid")) and live
                segs.append({"n": g["n"], "started_at": g.get("started_at") or g.get("spawned_at"),
                             "ended_at": g.get("ended_at") or (now if seg_live else None),
                             "live": seg_live, "complete": g.get("complete"),
                             "start_estimated": bool(g.get("start_estimated")),
                             "bytes": _size(self.run_dir(run_id) / g["file"])})
                t1 = max(t1, segs[-1]["ended_at"] or 0)
            start = e.get("launched_at") or t0
            end = e.get("ended_at") or t1
            log = logtimeline.analyze(self.log_path(run_id, idx, "device"),
                                      self.log_path(run_id, idx, "clock"),
                                      platform=e.get("platform") or "", start=start, end=end)
            ents.append({"idx": idx, "device": e.get("device"), "kind": e.get("kind") or "",
                         "device_name": e.get("device_name") or e.get("device"),
                         "kind_label": e.get("kind_label") or e.get("kind") or "",
                         "platform": e.get("platform") or "", "state": e.get("state"),
                         "note": e.get("note") or "", "launched_at": e.get("launched_at"),
                         "ended_at": e.get("ended_at"), "recordings": segs,
                         "rec_skipped": e.get("rec_skipped") or "",
                         "crash_bytes": _size(self.log_path(run_id, idx, "crash")), **log})
        return {"id": run_id, "name": run.get("name") or "", "live": live, "now": now,
                "started_at": t0, "finished_at": run.get("finished_at"), "t0": t0, "t1": t1,
                "stop_reason": run.get("stop_reason") or "", "origin": run.get("origin") or "launch",
                "record_screens": bool(run["settings"].get("record_screens")), "entries": ents}

    # ---- artifacts ------------------------------------------------------------ #
    def zip(self, run_id: str) -> Path:
        d = self.run_dir(run_id)
        if not d.exists():
            raise KeyError(run_id)
        run = self.get(run_id) or {}
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(run.get("started_at") or _now()))
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", run.get("name") or "launch").strip("-")[:40] or "launch"
        out = Path(tempfile.gettempdir()) / f"launch-{safe}-{stamp}-{run_id}.zip"
        names = {e["idx"]: re.sub(r"[^A-Za-z0-9._-]+", "-", e.get("device_name") or "")[:40]
                 for e in run.get("entries", [])}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(d.iterdir()):
                if not f.is_file() or f.name.endswith((".tmp", ".exit.json", ".phases.jsonl", ".mp4",
                                                       ".timeline.json")) \
                        or f.name == "installed.txt":
                    continue
                arc = f.name
                m = re.match(r"dev(\d+)-(.*)", f.name)
                if m and int(m.group(1)) in names:
                    arc = f"dev{m.group(1)}-{names[int(m.group(1))]}/{m.group(2)}"
                zf.write(f, arc)
        return out
