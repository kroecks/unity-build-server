#!/usr/bin/env python3
"""
Unity build server — multi-project edition.

The service owns a project registry and all per-project config. You onboard
projects through the web UI (clone from Gitea, or browse the mini's filesystem
for an already-cloned project); the service detects the Unity version, installs
the build entry point, and stores everything. Builds are triggered per project,
from the phone or from a Gitea push webhook that routes to the right project.

Endpoints
  GET  /                      phone + config UI
  GET  /api/projects          list projects
  POST /api/projects/clone    onboard by cloning a repo URL (registers at once,
                              downloads in the background; resumes on restart)
  POST /api/projects/{id}/retry-onboard   resume a failed clone
  GET  /api/projects/{id}/onboard-log     clone progress log
  POST /api/projects/adopt    onboard a project already on disk (path)
  PATCH /api/projects/{id}    edit Apple/behaviour fields
  DELETE /api/projects/{id}   remove (optionally delete the clone)
  POST /api/projects/{id}/verify   re-run detection + reinstall build script
  GET  /api/browse?path=...   list directories under the configured root
  POST /build/{id}            enqueue a build (token-gated)
  POST /webhook/gitea         enqueue by matching repo URL (HMAC-verified)
  GET  /status                queue + running + history
  POST /api/session           sign a browser in (token → session cookie)
  GET  /api/jobs              background deletions (trim, delete, disk clean)
  GET  /logs/{build_id}       SSE live log (resumes via Last-Event-ID)
  GET  /api/host              CPU / memory / disk of the build machine
  GET  /logs/{build_id}/raw   full log text
  GET  /api/groups            groups (one per repo), inheritable settings
  PATCH /api/groups/{id}      group name / shared settings / device list
  POST /api/groups/{id}/projects   add a branch to a group (own clone or shared folder)
  GET/POST/PUT/DELETE /api/launch-plans[/{id}]   saved launch plans (Launch tab)
  POST /api/launch-plans/resolve      what a plan would launch right now
  POST /api/launch-plans/{id}/run     run a saved plan
  POST /api/launch-runs               run a plan (saved or not)
  GET  /api/launch-runs[/{id}]        active + recent runs
  POST /api/launch-runs/{id}/stop | /extend
  GET  /api/launch-runs/{id}/logs/{n}[/raw]?kind=device|deploy|crash|record
  GET  /api/launch-runs/{id}/zip      every log of a run, zipped (no videos)
  GET  /api/launch-runs/{id}/recordings/{n}/{seg}   one screen recording (mp4)
  GET  /api/launch-runs/{id}/timeline  recordings + log markers per device (playback)
  GET  /api/peers/{node}/launch-runs[/{id}[/timeline|/zip|/logs/{n}[/raw]|/recordings/{n}/{seg}]]
  GET  /api/peers/{node}/devices/{id}/screenshot
                              a paired machine's runs, read through this server
                              (logs stream, videos keep their byte ranges)
  GET  /api/peers/{node}/launch-plans   its saved plans
  POST /api/peers/{node}/launch-plans/{id}/run | launch-runs/{id}/stop | /extend
       | /entries/{n}/stop    run / control them there (token)
  GET  /api/hostdisk          what fills the disks: toolchains, caches, logs,
                              projects; who needs each; capacity estimate
  POST /api/hostdisk/scan     re-measure (?force=1 re-walks big installs too)
  POST /api/hostdisk/clean    reclaim items by id (token)
  POST /api/hostdisk/clear-logs   clear every log item (token)
  GET  /api/virtual           simulators / emulators: what can be created, slots
  POST /api/virtual           create iOS Simulators / Android Emulators (token)
  POST /api/devices/{id}/virtual   {action: boot | shutdown | erase} (token)
  DELETE /api/virtual/{id}    delete a simulator / emulator and its data (token)
  GET  /api/devices/{id}/screenshot   PNG of a booted simulator / emulator

Security: bind to the LAN IP, the token on every request (header, or the
session cookie for reads; see _AuthGate), HMAC on
the webhook, no request input is ever passed through a shell string.
"""

import asyncio
import hashlib
import html
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import uuid
from collections import deque
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, HTTPException, Header, Query
from fastapi.responses import (HTMLResponse, JSONResponse, StreamingResponse,
                               PlainTextResponse, FileResponse)

from .registry import (Registry, Project, RegistryWriteError, LaunchProfiles, clean_profile, clean_profile_source,
                       GroupStore, INHERITABLE, INHERITABLE_KEYS, norm_repo_url, repo_display_name,
                       migrate_per_target, split_defines, CHANNELS)
from . import onboarding
from . import devices as devmod
from . import devicepower
from . import repostatus
from . import hoststats
from . import launchruns
from . import deviceapps
from . import hostdisk
from . import virtual as virtmod
from . import settings as settingsmod
from . import configfiles
from . import hostos
from . import peers as peersmod
from . import outputdirs
from . import steamcheck
from . import shipping
from . import winlocal
from . import notify as notifymod
from . import mergeresolve
from . import symbols as symbolsmod
from . import jobs as jobsmod
from .hostos import proc as hproc, Sig
from .ui import INDEX_HTML, LOGIN_HTML

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

CONFIG_PATH = Path(os.environ.get("UBS_CONFIG", Path(__file__).parent.parent / "config" / "config.json"))
# The file's values over the defaults (app/settings.py). No file is fine: a
# fresh clone starts with defaults and the Settings page writes config.json.
CFG = settingsmod.load(CONFIG_PATH)
STARTUP_CFG = json.loads(json.dumps(CFG))      # what this process started with

BUILD_SCRIPT = str(Path(CFG["build_script"]).expanduser())
LOG_DIR = Path(CFG["log_dir"]).expanduser()
LOG_DIR.mkdir(parents=True, exist_ok=True)
BUILDS_ROOT = Path(CFG["builds_root"]).expanduser()      # where clones live
BROWSE_ROOT = Path(CFG.get("browse_root", str(Path.home()))).expanduser()  # dir-picker sandbox
REGISTRY_PATH = Path(CFG["registry_path"]).expanduser()
# Per-build output dirs (Xcode project, archive, .ipa) live here — point this at
# the USB if you like. Each build gets <OUTPUT_ROOT>/<target>--<project-id>/
# <date>_b<number>_<branch>--<build-id>/ (app/outputdirs.py).
OUTPUT_ROOT = Path(CFG.get("output_root", str(BUILDS_ROOT / "output"))).expanduser()
OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
# Retention: keep at most this many build output dirs per project (0 = keep all).
KEEP_BUILDS_PER_PROJECT = int(CFG.get("keep_builds_per_project", 10))
# Deploy logs: after a build / Install puts the app on devices, the server
# launches it itself (as a Launch-tab run) so each device's log is saved until
# the app exits or the device disconnects — at most deploy_log_minutes.
DEPLOY_CAPTURE_LOGS = bool(CFG.get("deploy_capture_logs", True))
DEPLOY_LOG_MINUTES = max(1, min(12 * 60, int(CFG.get("deploy_log_minutes", 120))))
# ...and records their screens too (simulators / Android; off by default: a
# deploy run can last deploy_log_minutes).
DEPLOY_RECORD_SCREENS = bool(CFG.get("deploy_record_screens", False))
# After a successful build + deploy, Install to the targets it missed (asleep at
# build start, or the install failed) that are online by then.
DEPLOY_RETRY_MISSED = bool(CFG.get("deploy_retry_missed", True))
# How long an install / launch waits for someone to unlock a locked device
# before giving up (0 = don't wait). The UI shows a countdown banner meanwhile.
UNLOCK_WAIT_S = max(0, min(30 * 60, int(CFG.get("unlock_wait_s", 120))))

BUILD_TOKEN = CFG.get("build_token", "")
GITEA_WEBHOOK_SECRET = CFG.get("gitea_webhook_secret", "").encode()

# App Store Connect API key for TestFlight uploads (shared across projects).
# MUST be a TEAM key (ASC → Users and Access → Integrations → Team Keys), not an
# Individual key — altool/xcodebuild reject individual keys with "-26000 Failure
# to authenticate". Point asc_key_path at the AuthKey_<KEYID>.p8 file.
ASC_KEY_ID = CFG.get("asc_key_id", "")
ASC_ISSUER_ID = CFG.get("asc_issuer_id", "")
ASC_KEY_PATH = str(Path(CFG["asc_key_path"]).expanduser()) if CFG.get("asc_key_path") else ""

# Steamworks Web API publisher key (optional): reads which build is live on each
# branch and the recent builds, for the target cards and the ship guard.
STEAM_WEBAPI_KEY = CFG.get("steam_webapi_key", "")
STEAM_STATUS_TTL = float(CFG.get("steam_status_ttl_s", 300))

# Android keystore PASSWORDS (host-level secrets, like the ASC key — never in the
# registry or the UI). Keyed by keystore path as entered on the project; a
# "default" entry applies to any keystore without its own entry:
#   "android_keystores": {
#     "~/keys/voxelmage.keystore": {"store_pass": "...", "key_pass": "..."},
#     "default":                   {"store_pass": "...", "key_pass": "..."}
#   }
# key_pass defaults to store_pass if omitted (common for single-key keystores).
ANDROID_KEYSTORES = CFG.get("android_keystores", {}) or {}

# adb: explicit config path, else PATH (brew android-platform-tools), else the
# SDK bundled with any Hub-installed editor's Android module.
ADB_CFG = str(Path(CFG["adb_path"]).expanduser()) if CFG.get("adb_path") else ""

# Upper bound for a launch's "keep awake" time, so a typo can't leave a
# headset's display on for days.
KEEP_AWAKE_MAX_MINUTES = 240

PLATFORMS = {
    # platform -> (Unity -buildTarget, BuildScript entry point)
    "ios": ("iOS", "BuildScript.PerformiOSBuild"),
    "android": ("Android", "BuildScript.PerformAndroidBuild"),
    # Windows IL2CPP player, zipped. Unity builds it only on Windows (it needs
    # Microsoft's C++ compiler), so a Mac keeps such targets but won't build them.
    "windows": ("Win64", "BuildScript.PerformWindowsBuild"),
}
PLATFORM_LABELS = {"ios": "iOS", "android": "Android / Quest", "windows": "Windows"}
# Platforms whose builds install onto devices (the rest are downloads).
DEVICE_PLATFORMS = ("ios", "android")
# What the Launch tab can start: device platforms + Windows clients on this PC.
LAUNCH_PLATFORMS = DEVICE_PLATFORMS + ("windows",)


def _keystore_passwords(keystore_path: str) -> tuple[str, str]:
    """(store_pass, key_pass) for a keystore from host config. Matches on the
    path as typed or expanded; falls back to the "default" entry."""
    if not keystore_path:
        return "", ""
    exp = str(Path(keystore_path).expanduser())
    ent = None
    for k, v in ANDROID_KEYSTORES.items():
        if k == "default":
            continue
        if k == keystore_path or str(Path(k).expanduser()) == exp:
            ent = v; break
    if ent is None:
        ent = ANDROID_KEYSTORES.get("default") or {}
    store = str(ent.get("store_pass", "") or "")
    key = str(ent.get("key_pass", "") or store)
    return store, key


def _adb_path() -> str:
    if ADB_CFG and Path(ADB_CFG).exists():
        return ADB_CFG
    w = shutil.which("adb", path=hostos.tool_path())
    if w:
        return w
    lay = hostos.unity_layout
    for hit in lay.bundled_android("SDK", "platform-tools", lay.exe("adb"), user_first=True):
        return str(hit)
    return "adb"   # let it fail with a clear "command not found"

def _scrcpy_path() -> str:
    """scrcpy for recording Android screens ("" = not installed). launchd's
    PATH has no Homebrew, so look there explicitly."""
    if CFG.get("scrcpy_path"):
        p = str(Path(CFG["scrcpy_path"]).expanduser())
        return p if Path(p).exists() else ""
    return shutil.which("scrcpy", path=hostos.tool_path()) or ""


def _java_home() -> str:
    """JDK for avdmanager: config java_home, else the OpenJDK bundled with a
    Hub editor's Android module (no separate Java install needed)."""
    if CFG.get("java_home"):
        return str(Path(CFG["java_home"]).expanduser())
    lay = hostos.unity_layout
    for h in lay.bundled_android("OpenJDK"):
        if (h / "bin" / lay.exe("java")).exists():
            return str(h)
    return os.environ.get("JAVA_HOME", "")


# Simulators / emulators (app/virtual.py). Their data lives next to the build
# output (the USB drive), not on the internal disk.
_SDK_CFG = CFG.get("android_emulator_sdk")
if _SDK_CFG:
    EMU_SDK: Optional[Path] = Path(_SDK_CFG).expanduser()
elif (OUTPUT_ROOT.parent / "android-sdk").is_dir():
    EMU_SDK = OUTPUT_ROOT.parent / "android-sdk"     # dev/setup-android-emulator.sh's default
else:
    EMU_SDK = None
EMU_AVD_HOME = (Path(CFG["android_avd_home"]).expanduser() if CFG.get("android_avd_home")
                else (EMU_SDK / "avd" if EMU_SDK else None))
SIM_DEVICE_SET = Path(CFG.get("ios_sim_device_set") or (OUTPUT_ROOT.parent / "ubs-simulators")).expanduser()

# Groups (one per repo): shared settings + device list — see registry.GroupStore.
GROUPS = GroupStore(Path(CFG.get("groups_path", str(REGISTRY_PATH.parent / "groups.json"))).expanduser())
reg = Registry(REGISTRY_PATH, groups=GROUPS)
# Shared launch-profile library (named argument sets every project can use).
LAUNCH_PROFILES = LaunchProfiles(Path(CFG.get(
    "launch_profiles_path", str(REGISTRY_PATH.parent / "launch_profiles.json"))).expanduser())
# Device inventory (phones / tablets / headsets) — see app/devices.py.
DEVICES_PATH = Path(CFG.get("devices_path", str(REGISTRY_PATH.parent / "devices.json"))).expanduser()
VIRTUAL = virtmod.VirtualDevices(virtmod.Config(
    sim_set=SIM_DEVICE_SET, sdk=EMU_SDK, avd_home=EMU_AVD_HOME,
    state_path=DEVICES_PATH.parent / "virtual_state.json",
    adb=_adb_path,
    build_running=lambda: bool(CURRENT and CURRENT.state == "running"),
    busy=lambda: set(LAUNCH_RUNS.busy_devices()),
    max_running=int(CFG.get("virtual_max_running", 2)),
    slots_during_build=int(CFG.get("virtual_slots_during_build", 1)),
    min_free_bytes=int(float(CFG.get("virtual_min_free_gb", 2.5)) * virtmod.GB),
    idle_minutes=int(CFG.get("virtual_idle_minutes", 30)),
    boot_timeout_s=int(CFG.get("virtual_boot_timeout_s", 300)),
    emulator_args=[str(a) for a in CFG.get("android_emulator_args", ["-gpu", "auto"])],
    java_home=_java_home,
))
# Windows client slots (win:1 … win:N) on a Windows build machine: launch
# targets for this machine's own Windows builds (app/winlocal.py).
# Created / removed from Devices → + Sim / Emu; the first time, seeded with
# windows_local_clients slots so existing plans' win:1 … keep working.
WIN_CLIENTS = winlocal.ClientStore(
    Path(CFG.get("win_clients_path", str(DEVICES_PATH.parent / "win_clients.json"))).expanduser(),
    seed=max(0, min(16, int(CFG.get("windows_local_clients", winlocal.DEFAULT_SLOTS)))))


def _win_host_name() -> str:
    return CFG.get("node_name") or os.environ.get("COMPUTERNAME") or "This PC"


async def _virtual_and_local() -> list:
    return (await VIRTUAL.list()) + winlocal.devices(WIN_CLIENTS.list(), _win_host_name())


DEVICES = devmod.DeviceStore(DEVICES_PATH, _adb_path, virtual=_virtual_and_local)
# Timed "stay awake" holds from the device panel (Android / Quest).
POWER = devicepower.PowerHolds(Path(CFG.get("device_power_path", str(DEVICES_PATH.parent / "device_power.json"))).expanduser(),
                               _adb_path, DEVICES)
app = FastAPI(title="Unity Build Server")


@app.exception_handler(RegistryWriteError)
async def _registry_write_error(request, exc):
    # Disk full / unwritable registry → a clean 507 with a readable message,
    # instead of a 500 stack trace. The UI surfaces exc's text to the user.
    return JSONResponse(status_code=507, content={"detail": str(exc)})


# --------------------------------------------------------------------------- #
# Build queue (one at a time, across all projects — never two Unity builds at once)
# --------------------------------------------------------------------------- #


_NAMES_CACHE = {"t": 0.0, "names": {}}


def _target_names() -> dict:
    """{target id: current name}, cached for 2 s (build lists call this per row)."""
    if time.time() - _NAMES_CACHE["t"] > 2:
        try:
            _NAMES_CACHE["names"] = {r["id"]: r.get("name", "") for r in reg.list_raw()}
        except Exception:
            pass
        _NAMES_CACHE["t"] = time.time()
    return _NAMES_CACHE["names"]


@dataclass
class Build:
    id: str
    project_id: str
    project_name: str
    source: str
    deploy: bool
    state: str = "queued"
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None    # when it began running
    finished_at: Optional[float] = None   # when it reached a terminal state
    returncode: Optional[int] = None
    output_dir: str = ""
    artifact: str = ""          # path to the final .ipa/.app/archive, if produced
    symbols: str = ""           # <output>/symbols/*-symbols.zip (dSYMs / Android symbols / PDBs), if any
    version: str = ""           # Unity bundleVersion, e.g. "1.4.2"
    build_number: str = ""      # the (auto-incremented) build number, e.g. "57"
    commit_sha: str = ""        # the git commit this build came from (short)
    # Branch built (the project's branch when the build ran) and the auto-sync
    # parent merged into it first, if any. Recorded so old builds can say what
    # they were built from even after the target's branch is changed.
    branch: str = ""
    merge_from: str = ""
    # With merge_from: origin/<merge_from>'s head as the build merged it, and
    # origin/<branch>'s own tip before the merge (build.sh's merge-from.txt).
    merge_from_sha: str = ""
    branch_base_sha: str = ""
    # The commit's subject / author / time, looked up lazily from the local
    # clone by /api/builds/{id}/details and cached here.
    commit_subject: str = ""
    commit_author: str = ""
    commit_time: int = 0
    label: str = ""             # user-assigned name/tag for this build
    locked: bool = False        # protected from rule-based cleanup (trim / prune)
    platform: str = "ios"       # project platform at enqueue time (UI hides iOS-only actions)
    # Timing breakdown: one entry per ">>> " phase header build.sh prints, with
    # its start offset (seconds since started_at). Durations are derived.
    phases: list = field(default_factory=list)
    # Device ids picked for this run (empty = the project's default targets,
    # resolved when the build actually runs). deployed_to records what was
    # online and handed to the build script.
    devices: list = field(default_factory=list)
    deployed_to: list = field(default_factory=list)
    # Launch plan: what to start after install, one entry per launch:
    #   {"target": <device id>, "profile": <shared profile name or "">,
    #    "args": "...", "keep_awake_minutes": N}
    # i.e. a launch profile's settings (registry.clean_profile) bound to one
    # target. profile "" = custom settings; no args + 0 min = plain launch. None = not
    # chosen (Build button, git push): resolved from the project's defaults when
    # the build runs. After it runs this holds what was actually launched.
    # A target is a device id today. The same list is meant to grow other target
    # kinds (an iOS simulator, a local macOS process) and several entries per
    # target kind (e.g. 4 local clients for a multiplayer run), so keep entries
    # self-describing and never assume one entry per build.
    launches: Optional[list] = None
    # pid of the detached runner (app/runner.py) executing this build. It's a
    # session leader, so it is also the process group to signal on cancel.
    runner_pid: int = 0
    # Deploy log capture: build.sh installs but doesn't launch (UBS_SKIP_LAUNCH);
    # after the build the server launches the app as a launch run (log_run)
    # that saves each device's log. deploy_transports pairs with deployed_to.
    capture_logs: bool = False
    deploy_transports: list = field(default_factory=list)
    log_run: str = ""
    # iOS: built with the Simulator SDK (runs only on simulators; device builds
    # never do). Decided at enqueue from the targets — see sim_build_for().
    sim: bool = False
    # Simulators / emulators among the targets: not handed to build.sh; after
    # a successful build the server boots them, installs and launches (a
    # deploy run, like the device log capture).
    virtual_targets: list = field(default_factory=list)
    # Install runs: the build whose artifact is being installed.
    from_build: str = ""
    # Steam: the BuildID Steam gave the upload (on the steam run, and copied
    # onto the build it uploaded so its card can say it's on Steam).
    steam_build_id: str = ""

    def duration(self) -> Optional[float]:
        if self.started_at is None:
            return None
        end = self.finished_at if self.finished_at is not None else time.time()
        return max(0.0, end - self.started_at)

    @property
    def log_path(self) -> Path:
        return LOG_DIR / f"{self.id}.log"

    def public(self) -> dict:
        d = asdict(self)
        # The name as it is now (a renamed target renames its history); the
        # name at build time stays in the log header. Builds are keyed by id.
        cur = _target_names().get(self.project_id)
        if cur:
            d["project_name"] = cur
        d["log_url"] = f"/logs/{self.id}"
        d["created_iso"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.created_at))
        started = self.started_at if self.started_at is not None else self.created_at
        d["started_iso"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started))
        d["elapsed"] = self.duration()                      # seconds, live if running
        d["has_artifact"] = bool(self.artifact and Path(self.artifact).exists())
        # Install / distribute runs point at their source build's artifact; they
        # can't themselves be installed or distributed (the UI hides those).
        d["derived"] = is_derived(self)
        d["kind"] = build_kind(self)
        d["kind_label"] = build_kind_label(self)
        d["artifact_url"] = f"/artifact/{self.id}" if d["has_artifact"] else ""
        d["has_symbols"] = bool(d["has_artifact"] and self.symbols and Path(self.symbols).exists())
        d["symbols_url"] = f"/artifact/{self.id}/symbols" if d["has_symbols"] else ""
        # The download with the symbols zipped in alongside the app.
        d["bundle_url"] = f"/artifact/{self.id}/bundle" if d["has_symbols"] else ""
        # Human-friendly version label, e.g. "1.4.2 (57)". Empty if unknown.
        if self.version and self.build_number:
            d["version_label"] = f"{self.version} ({self.build_number})"
        elif self.version:
            d["version_label"] = self.version
        elif self.build_number:
            d["version_label"] = f"build {self.build_number}"
        else:
            d["version_label"] = ""
        d["commit_short"] = (self.commit_sha or "")[:8]
        d["merge_from_short"] = (self.merge_from_sha or "")[:8]
        d.pop("phases", None)
        d.pop("runner_pid", None)
        d.pop("deploy_transports", None)
        d["log_run_url"] = f"#run={self.log_run}" if self.log_run else ""
        d["timing"] = self.timing()
        d["device_names"] = [_device_name(x) for x in (self.deployed_to or self.devices)]
        return d

    def timing(self) -> list:
        """Phases with durations: each runs until the next starts (the last one
        until the build finished, or now if it's still running)."""
        if self.started_at is None or not self.phases:
            return []
        end = (self.finished_at if self.finished_at is not None else time.time()) - self.started_at
        out = []
        for i, ph in enumerate(self.phases):
            nxt = self.phases[i + 1]["start"] if i + 1 < len(self.phases) else end
            out.append({"name": ph["name"], "start": round(ph["start"], 1),
                        "duration": round(max(0.0, nxt - ph["start"]), 1)})
        return out


QUEUE: "deque[Build]" = deque()
HISTORY: "deque[Build]" = deque(maxlen=500)   # keep plenty; UI pages through them
CURRENT: Optional[Build] = None
_wakeup = asyncio.Event()
# A build that was running when the server last stopped and whose runner is
# still alive (or finished while we were down). The worker adopts it before
# starting anything new. Set by load_active() at startup.
_REATTACH: Optional[Build] = None

# Persist finished builds so history survives a server restart.
HISTORY_PATH = LOG_DIR / "history.json"
# The running build + the queue, so both survive a restart too.
ACTIVE_PATH = LOG_DIR / "active.json"
RUNNER = Path(__file__).with_name("runner.py")
# Exit status that asks app/winservice.py (the Windows supervisor) to start
# the server again right away. Keep in step with winservice.RESTART_EXIT_CODE.
RESTART_EXIT_CODE = 75
_BUILD_FIELDS = set(Build.__dataclass_fields__)


def _build_from_rec(rec: dict) -> Build:
    return Build(**{k: v for k, v in rec.items() if k in _BUILD_FIELDS})


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def save_history() -> None:
    try:
        _write_json(HISTORY_PATH, [asdict(b) for b in list(HISTORY)])
    except Exception:
        pass  # history is a convenience; never let it break a build


def load_history() -> None:
    if not HISTORY_PATH.exists():
        return
    try:
        for rec in json.loads(HISTORY_PATH.read_text()):
            # Old servers could leave these in history; they didn't finish.
            if rec.get("state") in ("running", "queued"):
                rec["state"] = "interrupted"
            HISTORY.append(_build_from_rec(rec))
    except Exception:
        pass


def save_active() -> None:
    """Snapshot the running build and the queue. Called on every change, so a
    restart (or crash) at any point picks up exactly where things were."""
    try:
        _write_json(ACTIVE_PATH, {"current": asdict(CURRENT) if CURRENT else None,
                                  "queue": [asdict(b) for b in QUEUE]})
    except Exception as e:
        print(f"[ubs] could not save {ACTIVE_PATH}: {e!r}", flush=True)


def _phases_path(b: Build) -> Path:
    return LOG_DIR / f"{b.id}.phases.jsonl"


def _exit_path(b: Build) -> Path:
    return LOG_DIR / f"{b.id}.exit.json"


def _waits_path(b: Build) -> Path:
    """What the build is waiting on a person for right now (app/runner.py)."""
    return LOG_DIR / f"{b.id}.waits.json"


def _build_waits(b: Build) -> list:
    """The running build's waits, with device names for the UI banner."""
    out = []
    for w in launchruns.read_waits(_waits_path(b)):
        dev = w.get("device", "")
        name = next((_device_name(i) for i in (b.deployed_to or b.devices)
                     if dev and dev in (_live_transport(i), (DEVICES.get(i) or {}).get("udid"))), dev)
        out.append({**w, "device_name": name, "what": b.project_name, "source": "build",
                    "build_id": b.id, "link": f"#build={b.id}"})
    return out


def _read_exit(b: Build) -> Optional[dict]:
    try:
        return json.loads(_exit_path(b).read_text())
    except (OSError, ValueError):
        return None


def _runner_alive(pid: int, build_id: str, verify_cmdline: bool = False) -> bool:
    """Is `pid` still the runner for this build? verify_cmdline guards against
    pid reuse after a reboot or a long outage (checked once, on reattach)."""
    # Someone else's process (PermissionError) counts as gone: the pid was reused.
    if not hproc.pid_alive(pid):
        return False
    if not verify_cmdline:
        return True
    out = hproc.cmdline(pid)
    if out is None:
        return True           # can't tell; assume it's ours rather than orphan it
    return "runner.py" in out and build_id in out


def load_active() -> None:
    """Restore the queue and figure out what happened to the build that was
    running when the server stopped: still running (adopt it), finished while
    we were down (adopt it; it'll be finalized right away), or gone (e.g. the
    Mac rebooted) → interrupted."""
    global _REATTACH
    if not ACTIVE_PATH.exists():
        return
    try:
        data = json.loads(ACTIVE_PATH.read_text())
    except Exception as e:
        print(f"[ubs] ignoring unreadable {ACTIVE_PATH}: {e!r}", flush=True)
        return
    known = {b.id for b in HISTORY}
    for rec in data.get("queue") or []:
        if rec.get("id") not in known:
            b = _build_from_rec(rec); b.state = "queued"
            QUEUE.append(b)
    cur = data.get("current")
    if cur and cur.get("id") not in known:
        b = _build_from_rec(cur)
        if not b.runner_pid and _read_exit(b) is None:
            # Stopped before its runner started (e.g. during the device scan):
            # nothing ran, so just run it again first.
            b.state = "queued"; b.started_at = None
            QUEUE.appendleft(b)
        elif _read_exit(b) is not None or _runner_alive(b.runner_pid, b.id, verify_cmdline=True):
            _REATTACH = b
            print(f"[ubs] reattaching to build {b.id} ({b.project_name}), "
                  f"runner pid {b.runner_pid}", flush=True)
        else:
            b.state = "interrupted"
            b.finished_at = b.finished_at or time.time()
            _load_phases(b)
            try:
                with open(b.log_path, "a") as lf:
                    lf.write("\n=== interrupted: the build process was gone when the "
                             "server restarted (host reboot?) ===\n")
            except OSError:
                pass
            HISTORY.appendleft(b); save_history()
    if _REATTACH or QUEUE:
        _wakeup.set()


def _load_phases(b: Build) -> None:
    """Phase timings come from the runner's phases file (absolute timestamps),
    turned into offsets from started_at."""
    try:
        lines = _phases_path(b).read_text().splitlines()
    except OSError:
        return
    base = b.started_at or 0
    out = []
    for ln in lines:
        try:
            r = json.loads(ln)
            out.append({"name": r["name"], "start": max(0.0, r["t"] - base)})
        except (ValueError, KeyError, TypeError):
            continue
    if out or not b.phases:
        b.phases = out


def find_build(build_id: str) -> Optional[Build]:
    if CURRENT and CURRENT.id == build_id:
        return CURRENT
    if _REATTACH and _REATTACH.id == build_id:
        return _REATTACH
    for b in list(QUEUE) + list(HISTORY):
        if b.id == build_id:
            return b
    return None


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _phase_header(line: str) -> str:
    """build.sh's log() prints '>>> <title>' in bold; return the title or ''."""
    ln = _ANSI_RE.sub("", line).strip()
    return ln[4:].strip()[:160] if ln.startswith(">>> ") else ""


# Unity prints an "Asset Pipeline Refresh" summary with top-level categories on
# single-tab lines ("\tImportOutOfDateAssets: 2260517.905ms"); children have
# two or more tabs and are already included in their parent's figure.
_UNITY_CAT_RE = re.compile(r"^\t([A-Za-z][A-Za-z0-9]+): ([0-9.]+)ms")


def unity_breakdown(log_path: Path) -> list:
    """Sum Unity's top-level asset-pipeline timings across the whole build log.
    Works on old logs too (no live timestamps needed). Stops at build.sh's
    failure dump, which re-prints the tail of the Unity log and would double count."""
    totals: dict = {}
    try:
        with open(log_path, errors="replace") as f:
            for line in f:
                if "Last lines of the Unity log" in line:
                    break
                m = _UNITY_CAT_RE.match(line)
                if m:
                    totals[m.group(1)] = totals.get(m.group(1), 0.0) + float(m.group(2)) / 1000.0
    except OSError:
        return []
    rows = [{"name": k, "seconds": round(v, 1)} for k, v in totals.items() if v >= 0.5]
    return sorted(rows, key=lambda r: -r["seconds"])
# --------------------------------------------------------------------------- #
# Device targeting — which devices a project may / does deploy to
# --------------------------------------------------------------------------- #


def _device_name(dev_id: str) -> str:
    d = DEVICES.get(dev_id)
    return (d.get("name") or dev_id) if d else dev_id


def _kind_of(dev_id: str) -> str:
    return (DEVICES.get(dev_id) or {}).get("kind", "")


def is_virtual(dev_id: str) -> bool:
    return _kind_of(dev_id) in devmod.VIRTUAL_KINDS


def sim_build_for(p: Project, ids: list) -> bool:
    """iOS builds are for the Simulator or for devices, never both: a build is a
    Simulator build when every target it deploys to is a simulator."""
    if (p.platform or "ios") != "ios" or not ids:
        return False
    return all(_kind_of(x) == "ios-sim" for x in ids)


def check_sim_mix(p: Project, ids: list, sim: Optional[bool] = None) -> None:
    """400 when an iOS run mixes simulators and real devices, or targets the
    wrong kind for an existing build (sim = that build's sim flag)."""
    if (p.platform or "ios") != "ios" or not ids:
        return
    sims = [x for x in ids if _kind_of(x) == "ios-sim"]
    if sim is None:
        if sims and len(sims) != len(ids):
            raise HTTPException(status_code=400, detail=(
                "An iOS build runs either on simulators or on real devices (different SDKs) — "
                "pick only simulators or only devices, and build twice for both."))
    elif sim and len(sims) != len(ids):
        raise HTTPException(status_code=400, detail="This is a Simulator build — it only installs on simulators.")
    elif not sim and sims:
        raise HTTPException(status_code=400, detail=(
            "This is a device build — simulators need a Simulator build (Build to… a simulator)."))


def allowed_kinds(p: Project) -> list[str]:
    """Device kinds this project may deploy to. A Quest project with
    target_kinds ["quest"] never installs onto an Android phone, and vice versa."""
    plat = p.platform if p.platform in devmod.PLATFORM_KINDS else "ios"
    every = devmod.PLATFORM_KINDS[plat]
    ks = [k for k in (p.target_kinds or []) if k in every]
    return ks or list(every)


def is_compatible(p: Project, d: dict) -> bool:
    plat = p.platform if p.platform in devmod.PLATFORM_KINDS else "ios"
    return d.get("platform") == plat and d.get("kind") in allowed_kinds(p)


def default_device_ids(p: Project) -> list[str]:
    """The project's default targets. Falls back to the legacy single
    device_udid (mapped to an inventory id when the device is known)."""
    if p.deploy_devices:
        return list(p.deploy_devices)
    if p.device_udid:
        d = DEVICES.find(p.device_udid)
        return [d["id"] if d else p.device_udid]
    return []


def validate_device_ids(p: Project, ids) -> list[str]:
    """Explicitly picked devices must exist and match the project's kinds."""
    if ids is None:
        return []
    if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
        raise HTTPException(status_code=400, detail="devices must be a list of device ids")
    out = []
    for x in ids:
        d = DEVICES.get(x)
        if not d:
            raise HTTPException(status_code=400, detail=f"unknown device {x!r} — scan devices first")
        if not is_compatible(p, d):
            want = "/".join(devmod.KIND_LABEL.get(k, k) for k in allowed_kinds(p))
            raise HTTPException(status_code=400, detail=(
                f"{d.get('name')} is {'an' if str(d.get('kind_label','')).lower()[:1] in 'aeiou' else 'a'} "
                f"{d.get('kind_label')}; {p.name} deploys to {want} only"))
        if x not in out:
            out.append(x)
    return out


async def resolve_deploy_targets(build: "Build", project: Project) -> tuple[list[str], list[str], list[str]]:
    """At run time: (device ids, adb serials / UDIDs to hand the build script,
    log notes). Offline or incompatible devices are skipped with a note, so one
    headset being asleep never blocks the install to the others."""
    ids = build.devices or default_device_ids(project)
    notes: list[str] = []
    if not ids:
        return [], [], ["no deploy targets: pick devices on Install / Build to…, "
                        "or set default targets in the project's settings"]
    await DEVICES.scan(max_age=0)        # fresh: reconnects WiFi headsets too
    ok_ids, transports = [], []
    build.virtual_targets = []
    ios = (project.platform or "ios") == "ios"
    for x in ids:
        d = DEVICES.get(x)
        if d is None:
            # Legacy raw serial / host:port the inventory hasn't identified yet:
            # pass it through as before rather than silently dropping it.
            if x == project.device_udid:
                ok_ids.append(x); transports.append(x)
                notes.append(f"{x}: not in the device inventory — trying it as given")
            else:
                notes.append(f"{x}: unknown device, skipped")
            continue
        label = f"{d.get('name')} ({d.get('kind_label')})"
        if not is_compatible(project, d):
            notes.append(f"{label}: not a target for this project, skipped")
        elif ios and (d.get("kind") == "ios-sim") != bool(build.sim):
            notes.append(f"{label}: skipped — this is a {'Simulator' if build.sim else 'device'} build")
        elif d.get("kind") in devmod.VIRTUAL_KINDS:
            if not d.get("online"):
                notes.append(f"{label}: {d.get('state')} — skipped")
            elif build.source == "distribute":
                pass
            else:
                build.virtual_targets.append(x)
                notes.append(f"{label}: {'running' if d.get('booted') else 'shut down'} — booted if "
                             f"needed, installed and launched after the build")
        elif not d.get("online"):
            notes.append(f"{label}: {d.get('state') or 'offline'} — skipped (Install it later)")
        else:
            ok_ids.append(x); transports.append(d.get("transport") or d.get("udid") or x)
            notes.append(f"{label}: online via {d.get('connection') or '?'} → {transports[-1]}")
    return ok_ids, transports, notes


_VERSION_CODE = re.compile(r"\bversionCode[=:](\d+)")


async def installed_version_code(serial: str, package: str) -> Optional[int]:
    """The versionCode of `package` installed on an adb device, or None if it
    isn't installed / the device can't be asked. Several users or a pending
    update can list more than one; the highest is the one that blocks installs."""
    rc, out = await devmod._run([_adb_path(), "-s", serial, "shell",
                                 "dumpsys", "package", package], timeout=15)
    if rc != 0:
        return None
    codes = [int(m) for m in _VERSION_CODE.findall(out)]
    return max(codes) if codes else None


async def android_version_floor(project: Project, serials: list[str]) -> tuple[int, list[str]]:
    """(lowest build number that installs on every target, log notes). 0 when
    nothing relevant is installed. Unreachable devices are noted, not fatal."""
    codes = await asyncio.gather(*[installed_version_code(s, project.bundle_id) for s in serials])
    notes, highest = [], 0
    for serial, code in zip(serials, codes):
        if code is None:
            notes.append(f"{serial}: {project.bundle_id} not installed (or unreadable) — no version constraint")
        else:
            notes.append(f"{serial}: has {project.bundle_id} versionCode {code}")
            highest = max(highest, code)
    return (highest + 1 if highest else 0), notes


async def run_build(build: Build, project: Project) -> None:
    global CURRENT
    CURRENT = build
    build.state = "running"
    build.started_at = time.time()
    env = os.environ.copy()
    if build.source not in DERIVED_SOURCES:
        # What is actually built (the branch may have changed while queued).
        build.branch = project.branch or ""
        build.merge_from = (project.merge_from if project.merge_from != project.branch else "") or ""
    # Only the enabled pre-build steps, in order, as JSON for the build script.
    steps = [s for s in project.pre_build_steps if s.get("enabled", True)]
    # Claim a monotonic build number for a REAL build (not install/distribute,
    # which reuse an existing artifact's number). The build script injects this
    # into PlayerSettings (iOS buildNumber / Android bundleVersionCode) before
    # the player build, so stores never see a duplicate.
    is_real_build = build.source not in DERIVED_SOURCES
    platform = project.platform if project.platform in PLATFORMS else "ios"
    build_target, build_method = PLATFORMS[platform]
    store_pass, key_pass = (_keystore_passwords(project.keystore_path)
                            if platform == "android" else ("", ""))
    # Deploy targets (install runs always deploy). Resolved now, not at enqueue,
    # so a headset that woke up while the build was queued is still included.
    # Resolved BEFORE claiming the build number so the number can be raised past
    # whatever versionCode the targets already have installed.
    target_notes: list[str] = []
    transports: list[str] = []
    user_launches = build.launches          # picked in the UI (None = project defaults)
    if build.deploy and build.source != "distribute":
        build.deployed_to, transports, target_notes = await resolve_deploy_targets(build, project)
    if is_real_build:
        floor = 0
        if (platform == "android" and transports and project.bundle_id
                and project.bump_version_from_devices):
            floor, notes = await android_version_floor(project, transports)
            target_notes.extend(notes)
        bn = reg.claim_build_number(project.id, at_least=floor)
        build.build_number = str(bn) if bn else ""
        if floor and bn == floor:
            target_notes.append(f"build number bumped to {bn} so it installs over the device's build")
    # Per-build output directory (on the USB if OUTPUT_ROOT points there), with
    # a readable name: <target>--<id>/<date>_b<number>_<branch>--<build id>.
    out_dir = build_output_dir(build, project)
    out_dir.mkdir(parents=True, exist_ok=True)
    build.output_dir = str(out_dir)
    # Deploy log capture: hand the launch to a launch run (after the build) so
    # each device's log is saved. Not if a target is already held by another
    # run — that run owns its log; this build then launches the old way.
    if DEPLOY_CAPTURE_LOGS and build.deploy and transports and project.bundle_id \
            and build.source != "distribute":
        # A previous deploy's log run on the same device doesn't count: the new
        # install ends that app session, and start_deploy_log retires it.
        busy = LAUNCH_RUNS.busy_devices(exclude_origin="deploy")
        clash = [f"{_device_name(t)} (in {busy[t]})" for t in build.deployed_to if t in busy]
        if clash:
            target_notes.append("device log not captured — already in a launch run: " + ", ".join(clash))
        else:
            build.capture_logs = True
            build.deploy_transports = list(transports)
            if build.launches is None or platform != "android":
                build.launches = resolve_launch_plan(build, project, build.deployed_to)
            target_notes.append(f"device log: after install the server launches the app and saves its "
                                f"log until it exits or the device disconnects (max {DEPLOY_LOG_MINUTES} min)")
    launch_plan_file = ""
    # build.sh launches Android always, and iOS when the server doesn't (no log
    # capture): it reads each target's args (and Android keep-awake) from here.
    if build.deploy and transports and (platform == "android" or not build.capture_logs):
        build.launches = resolve_launch_plan(build, project, build.deployed_to)
        save_active()
        target_notes.extend(launch_plan_notes(build.launches))
        launch_plan_file = write_launch_plan(out_dir, build.launches, build.deployed_to, transports)
    if build.virtual_targets:
        # Launch settings for the simulators / emulators too (the deploy run
        # applies them); the real devices' entries stay as resolved above.
        mine = build.launches or []
        build.launches = user_launches
        extra = resolve_launch_plan(build, project, build.virtual_targets)
        build.launches = [e for e in mine if e["target"] not in build.virtual_targets] + extra
        target_notes.extend(launch_plan_notes(extra))
    if build.sim:
        target_notes.append("iOS Simulator build (Simulator SDK, unsigned) — runs on simulators only")
    # Per-project parameters passed via env, never shell interpolation.
    env.update({
        "UBS_BUILD_ID": build.id,
        "UBS_PROJECT_DIR": project.local_path,
        "UBS_BRANCH": project.branch,
        # Simulators / emulators are deployed by the server after the build,
        # so build.sh only "deploys" when it has real devices (or none at all,
        # which keeps its old "no device online" message).
        "UBS_DEPLOY": "1" if build.deploy and (transports or not build.virtual_targets) else "0",
        "UBS_IOS_SDK": "simulator" if build.sim else "device",
        "UBS_IOS_SIM_ARCH": str(CFG.get("ios_simulator_arch", "arm64")),
        "UBS_SIM_PATCH_FRAMEWORKS": "1" if CFG.get("ios_sim_patch_frameworks", True) else "0",
        # Platform-derived: build.sh passes UBS_BUILD_TARGET to every Unity
        # launch (pre-build steps included) and branches its post-Unity stage on
        # UBS_PLATFORM. CIBuild.SetScriptingDefines also reads UBS_PLATFORM.
        "UBS_PLATFORM": platform,
        "UBS_BUILD_TARGET": build_target,
        "UBS_BUILD_METHOD": build_method,
        # Android signing/output. Passwords come from host config, not the registry.
        "UBS_ANDROID_AAB": "1" if project.android_build_aab else "0",
        # Android native debug symbols: public (Play / Meta upload), debugging, off.
        "UBS_ANDROID_SYMBOLS": "public" if project.debug_symbols else "off",
        "UBS_KEYSTORE_PATH": str(Path(project.keystore_path).expanduser()) if project.keystore_path else "",
        "UBS_KEYSTORE_ALIAS": project.keystore_alias,
        "UBS_KEYSTORE_PASS": store_pass,
        "UBS_KEY_ALIAS_PASS": key_pass,
        "UBS_ADB": _adb_path() if platform == "android" else "",
        # build.sh runs scripts/build.py (the Python half of the pipeline) with this.
        "UBS_PYTHON": sys.executable,
        "UBS_DEVELOPMENT_TEAM": project.development_team,
        "UBS_BUNDLE_ID": project.bundle_id,
        # Every online target (space-separated adb serials / iOS UDIDs); the
        # build script installs to each. UBS_DEVICE_UDID = the first, for
        # single-device code paths.
        "UBS_DEVICES": " ".join(transports),
        # The same targets' stable ids, in the same order: when a transport has
        # gone stale by install time (a WiFi Quest's port changed during the
        # build), the deploy finds the device again by id.
        "UBS_DEVICE_IDS": " ".join(build.deployed_to) if len(build.deployed_to) == len(transports) else "",
        "UBS_DEVICE_UDID": transports[0] if transports else "",
        "UBS_RECLAIM_DISK": "1" if project.reclaim_disk else "0",
        "UBS_UNINSTALL_ON_CONFLICT": "1" if project.uninstall_on_conflict else "0",
        # Launch plan (Android): a TSV of "<adb serial>\t<keep-awake min>\t<args>",
        # one line per target. build.sh looks up each serial when it launches the app.
        "UBS_LAUNCH_PLAN": launch_plan_file,
        # Install only; the server launches afterwards with the log attached.
        "UBS_SKIP_LAUNCH": "1" if build.capture_logs else "0",
        # Wait this long for a locked device to be unlocked (banner in the UI).
        "UBS_UNLOCK_WAIT_SECS": str(UNLOCK_WAIT_S),
        # Android targets that are Quests (keep-awake = proximity override;
        # other Android = "stay awake while charging"), and targets held awake
        # from the device panel — build.sh leaves their keep-awake alone.
        "UBS_QUEST_SERIALS": " ".join(t for i, t in zip(build.deployed_to, transports)
                                      if (DEVICES.get(i) or {}).get("kind") == "quest"),
        "UBS_HELD_AWAKE": " ".join(POWER.held_transports()) if platform == "android" else "",
        "UBS_CLEAN_IGNORED": "1" if project.clean_ignored else "0",
        "UBS_OUTPUT_DIR": str(out_dir),
        "UBS_XCODE_BUILD_DIR": str(out_dir / "xcode"),
        "UBS_PRE_BUILD_STEPS": json.dumps(steps),
        # Per-project CCD/content values, for pre-build steps to reference.
        # The ugs service-account auth itself stays in the shared host env.
        "UBS_CCD_PROJECT_ID": project.ccd_project_id,
        "UBS_CCD_ENVIRONMENT": project.ccd_environment,
        "UBS_CCD_BUCKET": project.ccd_bucket,
        "UBS_ADDRESSABLES_PROFILE": project.addressables_profile,
        "UBS_REMOTE_BUILD_PATH": project.remote_build_path,
        "UBS_SCRIPTING_DEFINES": project.scripting_defines,
        "UBS_MERGE_FROM": project.merge_from,
        "UBS_MERGE_PUSH": "1" if project.push_merge else "0",
        # Conflicts only in these paths are resolved this way (gitsync.merge).
        "UBS_MERGE_RESOLVE": json.dumps(project.merge_auto_resolve or []),
        # Release targets: build.sh fails if any of these ends up in the final
        # scripting defines (the target's own or ones committed to the repo).
        "UBS_FORBIDDEN_DEFINES": ";".join(forbidden_defines(project)),
        "UBS_CHANNEL": project.channel,
        # Build number to stamp into PlayerSettings (empty for install/distribute).
        "UBS_BUILD_NUMBER": build.build_number,
        # Install-only run (from the UI "Install" button): push an existing
        # artifact to the phone without rebuilding.
        "UBS_INSTALL_ONLY": "1" if build.source == "install" else "0",
        "UBS_INSTALL_ARTIFACT": build.artifact or "",
        # Distribute-only run (from the UI "Distribute" button): export an
        # existing archive for App Store and upload to TestFlight.
        "UBS_DISTRIBUTE": "1" if build.source == "distribute" else "0",
        "UBS_DISTRIBUTE_ARCHIVE": build.artifact if build.source == "distribute" else "",
        "UBS_ASC_KEY_ID": ASC_KEY_ID,
        "UBS_ASC_ISSUER_ID": ASC_ISSUER_ID,
        "UBS_ASC_KEY_PATH": ASC_KEY_PATH,
    })
    if build.source == "steam":
        src = find_build(build.from_build)
        env.update({
            "UBS_STEAM_CONTENT_DIR": project.steam_content_dir,
            "UBS_STEAM_SCRIPT": project.steam_upload_script,
            "UBS_STEAM_CLEAN": "1" if project.steam_clean_content else "0",
            "UBS_BUILD_NUMBER": (src.build_number if src else "") or "",
            "UBS_BRANCH": (src.branch if src else "") or project.branch,
            "UBS_COMMIT": (src.commit_sha if src else "") or "",
            # For the batch file: steamcmd +run_app_build -desc "%UBS_STEAM_DESC%" …
            # "<target> b57 v1.4.2 abcd1234": shipping.parse_desc reads the
            # number and version back from Steam's build list.
            "UBS_STEAM_DESC": shipping.make_desc(
                project.name, (src.build_number if src else "") or "",
                (src.version if src else "") or "", (src.commit_sha if src else "") or ""),
        })
    # Unity / UGS service accounts from Settings (else the service's own env).
    for key, var in (("unity_service_account_id", "UNITY_SERVICE_ACCOUNT_ID"),
                     ("unity_service_account_secret", "UNITY_SERVICE_ACCOUNT_SECRET"),
                     ("ugs_cli_service_key_id", "UGS_CLI_SERVICE_KEY_ID"),
                     ("ugs_cli_service_key_secret", "UGS_CLI_SERVICE_KEY_SECRET")):
        if CFG.get(key):
            env[var] = str(CFG[key])
    # Run a snapshot of scripts/, not the live copy: bash reads a script as it
    # goes, so editing/pulling build.sh mid-build could otherwise change (or
    # break) a build that's already running. The snapshot lives with the output.
    script = BUILD_SCRIPT
    try:
        snap = out_dir / ".ubs-scripts"
        shutil.copytree(Path(BUILD_SCRIPT).parent, snap, dirs_exist_ok=True)
        script = str(snap / Path(BUILD_SCRIPT).name)
    except Exception as e:
        target_notes.append(f"(could not snapshot build scripts, running live copy: {e!r})")
    with open(build.log_path, "w") as logf:
        logf.write(f"=== build {build.id} | {project.name} | {time.ctime()} ===\n")
        if target_notes:
            logf.write("=== deploy targets ===\n")
            for n in target_notes:
                logf.write(f"    {n}\n")
    for stale in (_phases_path(build), _exit_path(build), _waits_path(build)):
        stale.unlink(missing_ok=True)
    if build.state == "cancelled":       # cancelled while devices were scanned
        finalize_build(build, project, None)
        return
    if build.source == "install" and not transports and build.virtual_targets:
        # Only simulators / emulators: nothing for build.sh to do — the deploy
        # run after this boots, installs and launches.
        _append_log(build.log_path, "=== install: simulators / emulators only — the server "
                                    "boots, installs and launches them (see the Launch tab) ===\n")
        finalize_build(build, project, 0)
        return
    proc = None
    try:
        # The runner (app/runner.py) owns build.sh's output pipe and records
        # phases + exit code to files, so this server can stop/restart without
        # touching the build. It gets its own session (setsid), so it's also
        # the process group cancel signals — Unity/xcodebuild included.
        # Plain Popen, NOT asyncio: asyncio kills its subprocesses when the
        # event loop closes, which is exactly what we're avoiding.
        # build.sh under bash; build.py where there's no bash (Windows).
        # A Steam upload is build.py's `steam` step on every OS (no Unity, no bash).
        cmd = (hostos.python_argv() + [str(Path(script).with_name("build.py")), "steam"]
               if build.source == "steam" else hostos.build_command(script))
        with open(build.log_path, "ab") as lf:   # runner's own errors, if any
            proc = hproc.popen_detached(
                [sys.executable, "-I", str(RUNNER), build.id, str(build.log_path),
                 str(_phases_path(build)), str(_exit_path(build)),
                 "--", *cmd],
                stdin=subprocess.DEVNULL, stdout=lf, stderr=lf, env=env,
                close_fds=True)
        build.runner_pid = proc.pid
        save_active()
        rc = await supervise(build, proc)
    except Exception as e:
        finalize_build(build, project, -1, error=f"server error starting build: {e!r}")
        return
    finalize_build(build, project, rc)


async def supervise(build: Build, proc: Optional[subprocess.Popen] = None) -> Optional[int]:
    """Follow a build's runner until it ends; return the build's exit code, or
    None if the runner vanished without recording one. `proc` is set when we
    started the runner ourselves (so we can reap it); after a restart we only
    have its pid."""
    phases_mtime = 0.0
    while True:
        try:
            mt = _phases_path(build).stat().st_mtime
            if mt != phases_mtime:
                phases_mtime = mt
                _load_phases(build)
        except OSError:
            pass
        ex = _read_exit(build)
        if ex is not None:
            if proc is not None:
                await asyncio.to_thread(proc.wait)
            _load_phases(build)
            return int(ex.get("rc", -1))
        gone = (proc.poll() is not None) if proc is not None else \
            not _runner_alive(build.runner_pid, build.id)
        if gone:
            ex = _read_exit(build)     # it may have written it just before exiting
            _load_phases(build)
            if ex is not None:
                return int(ex.get("rc", -1))
            return proc.returncode if proc is not None else None
        await asyncio.sleep(1.0)


def finalize_build(build: Build, project: Optional[Project], rc: Optional[int],
                   error: str = "") -> None:
    """Record the outcome of a build (fresh or reattached) and run the
    post-build steps: artifact, version info, history, retention, auto-distribute.
    rc None = the runner vanished without recording an exit code."""
    global CURRENT
    CURRENT = build
    build.returncode = rc
    with open(build.log_path, "a") as logf:
        if build.state == "cancelled":
            logf.write(f"\n=== cancelled by user (rc={rc}) ===\n")
        elif error:
            build.state = "failed"
            logf.write(f"\n=== {error} ===\n")
        elif rc is None:
            build.state = "interrupted"
            logf.write("\n=== interrupted: the build process ended without reporting "
                       "an exit code ===\n")
        else:
            build.state = "success" if rc == 0 else "failed"
            logf.write(f"\n=== finished rc={rc} ({build.state}) ===\n")
    build.finished_at = build.finished_at or time.time()
    ex = _read_exit(build)
    if ex and ex.get("finished_at"):
        build.finished_at = float(ex["finished_at"])   # true end, even if we were down
    dur = build.duration()
    if dur is not None:
        with open(build.log_path, "a") as lf:
            lf.write(f"=== duration: {dur:.0f}s ===\n")
    for f in (_phases_path(build), _exit_path(build), _waits_path(build)):
        f.unlink(missing_ok=True)
    platform = build.platform if build.platform in PLATFORMS else "ios"
    # Find the artifact the build produced (ipa > archive > app on iOS; apk > aab on Android).
    build.artifact = (_find_artifact(Path(build.output_dir), "ios-sim" if build.sim and platform == "ios"
                                     else platform) if build.output_dir else "")
    # Read back version/commit the build script recorded (build-info.json in the
    # output dir). Best-effort: absence just leaves the fields blank.
    if build.output_dir:
        info_path = Path(build.output_dir) / "build-info.json"
        try:
            if info_path.exists():
                info = json.loads(info_path.read_text())
                build.version = str(info.get("version", "") or build.version)
                # The script echoes back the applied build number; trust it over
                # our claimed one if present (they should match).
                build.build_number = str(info.get("build_number", "") or build.build_number)
                build.commit_sha = str(info.get("commit_sha", "") or build.commit_sha)
        except Exception:
            pass
        # Debug symbols (store / crash-report uploads), zipped next to the artifact.
        if build.artifact and build.state == "success":
            build.symbols = symbolsmod.collect(build.output_dir, platform, build.project_name,
                                               build.build_number)
        # build-info.json is only written after Unity succeeds; commit.txt is
        # written right after the git sync, so failed builds still say which
        # commit they attempted.
        if not build.commit_sha:
            try:
                build.commit_sha = (Path(build.output_dir) / "commit.txt").read_text().strip()[:12]
            except OSError:
                pass
        # merge_from: the merged-in branch's head and the target's own tip.
        try:
            mf = (Path(build.output_dir) / "merge-from.txt").read_text().split()
            if len(mf) >= 1:
                build.merge_from_sha = mf[0][:40]
            if len(mf) >= 2:
                build.branch_base_sha = mf[1][:40]
        except OSError:
            pass
    if build.source == "steam" and build.output_dir:
        try:
            build.steam_build_id = str(json.loads(
                (Path(build.output_dir) / "steam.json").read_text()).get("build_id") or "")[:20]
        except (OSError, ValueError):
            pass
        src = find_build(build.from_build) if build.state == "success" else None
        if src:
            src.steam_build_id = build.steam_build_id or "uploaded"
    HISTORY.appendleft(build)
    save_history()
    prune_outputs(build.project_id)
    CURRENT = None
    save_active()
    # The repo status panel compares against the last build; refresh it now.
    schedule_repo_status(build.project_id, force=True)
    if project and build.state != "cancelled" and (
            build.capture_logs or (build.virtual_targets and build.state == "success")):
        try:
            asyncio.get_running_loop().create_task(start_deploy_log(build, project))
        except RuntimeError:
            pass
    if (project and DEPLOY_RETRY_MISSED and build.state == "success" and build.deploy
            and _is_real_build(build) and platform in DEVICE_PLATFORMS and build.artifact):
        try:
            asyncio.get_running_loop().create_task(retry_missed_targets(build, project))
        except RuntimeError:
            pass
    # Auto-distribute: a successful webhook build of a project that opted in gets
    # queued for TestFlight upload (only if ASC is configured). Never auto-distribute
    # install/distribute runs themselves, or manual/failed builds.
    if (project and build.state == "success" and build.source == "gitea" and platform == "ios"
            and not build.sim and project.auto_distribute and ASC_KEY_ID and ASC_ISSUER_ID and ASC_KEY_PATH):
        archive = _find_archive(build)
        why = ship_block(project, build.version, build.build_number) if archive else ""
        if why:
            try:
                with open(build.log_path, "a") as lf:
                    lf.write(f"=== not auto-distributed: {why} ===\n")
            except OSError:
                pass
        elif archive:
            nb = enqueue(project, "distribute", False)
            if nb:
                nb.artifact = archive
                nb.from_build = build.id
                _inherit_source(nb, build)
                save_active()


def missed_targets(build: Build, project: Project) -> list[str]:
    """Real devices this build meant to install to but didn't: offline when it
    started (resolve_deploy_targets skipped them), or build.sh's install to
    them failed (not in installed.txt)."""
    try:
        installed = set((Path(build.output_dir) / "installed.txt").read_text().split())
    except OSError:
        installed = None                # no summary written: can't tell, don't guess
    got = {d for d, t in zip(build.deployed_to, build.deploy_transports or []) if installed and t in installed}
    if installed is None:
        got = set(build.deployed_to)
    elif not build.deploy_transports:
        # No log capture, so transports weren't kept: trust the ids build.sh had.
        got = set(build.deployed_to) if installed else set()
    want = build.devices or default_device_ids(project)
    out = []
    for x in want:
        d = DEVICES.get(x)
        if x in got or x in (build.virtual_targets or []) or not d:
            continue
        if d.get("kind") in devmod.VIRTUAL_KINDS or not is_compatible(project, d):
            continue
        out.append(x)
    return out


async def retry_missed_targets(build: Build, project: Project) -> None:
    """Queue one Install of this build to the targets it missed that are online
    now — what you'd otherwise do by hand with Install after the build."""
    missed = missed_targets(build, project)
    if not missed:
        return
    try:
        await DEVICES.scan(max_age=0)   # fresh: reconnects WiFi headsets too
    except Exception:
        pass
    online = [x for x in missed if (DEVICES.get(x) or {}).get("online")]
    names = ", ".join(_device_name(x) for x in online)
    rest = ", ".join(_device_name(x) for x in missed if x not in online)
    if not online:
        _append_log(build.log_path, f"=== not installed on {rest}: still offline. Install it from this "
                                    f"build when it's back. ===\n")
        return
    nb = enqueue(project, "install", True, devices=online, sim=bool(build.sim))
    if not nb:
        return
    nb.artifact = build.artifact
    nb.from_build = build.id
    _inherit_source(nb, build)
    save_active()
    _append_log(build.log_path, f"=== {names} missed this deploy (asleep when the build started, or the "
                                f"install failed); queued Install {nb.id} to it now that it's online"
                                + (f". Still offline: {rest}" if rest else "") + " ===\n")


async def start_deploy_log(build: Build, project: Project) -> None:
    """After a build / Install with log capture: launch the app on every device
    build.sh installed to, as a launch run (install off, logs on, apps left
    running) that ends when the app exits or the device disconnects, or after
    DEPLOY_LOG_MINUTES. If that can't start, launch plainly so the app still
    comes up the way it did before log capture existed."""
    try:
        installed = set((Path(build.output_dir) / "installed.txt").read_text().split())
    except OSError:
        installed = set()
    pairs = [(d, t) for d, t in zip(build.deployed_to, build.deploy_transports) if t in installed] \
        if build.capture_logs else []
    # Simulators / emulators: boot, install the build and launch (the run's
    # entries install; the real devices' don't — build.sh already did).
    virt = list(build.virtual_targets) if build.state == "success" else []
    if not pairs and not virt:
        return

    def note(text: str) -> None:
        try:
            _append_log(build.log_path, f"=== {text} ===\n")
        except OSError:
            pass

    by_target = {e["target"]: e for e in (build.launches or [])}
    plan = {"name": f"{project.name} · {build.public().get('version_label') or build.id[:8]}"
                    + (" · install" if build.source == "install" else ""),
            "entries": [{"device": d, "project_id": project.id,
                         "build": (build.from_build or build.id) if d in virt else build.id,
                         "install": d in virt,
                         "profile": "" if (by_target.get(d) or {}).get("missing") else (by_target.get(d) or {}).get("profile", ""),
                         "args": (by_target.get(d) or {}).get("args", ""),
                         "keep_awake_minutes": (by_target.get(d) or {}).get("keep_awake_minutes")}
                        for d in [d for d, _t in pairs] + virt],
            "timeout_minutes": DEPLOY_LOG_MINUTES, "install": False, "capture_logs": True,
            "stop_apps": False, "end_on_disconnect": True,
            "record_screens": bool(getattr(project, "record_deploys", False) or DEPLOY_RECORD_SCREENS)}
    try:
        await _retire_deploy_logs([d for d, _t in pairs] + virt, build.id)
        try:
            await DEVICES.scan(max_age=5)
        except Exception:
            pass
        entries = resolve_run_entries(plan, assume_online=dict(pairs))
        run = LAUNCH_RUNS.start(plan["name"], "", launchruns.clean_settings(plan), entries,
                                extra={"build_id": build.id, "origin": "deploy"})
    except Exception as e:
        note(f"couldn't start device log capture ({e}) — launching without it"
             + (" (simulators / emulators not deployed — use Install)" if virt else ""))
        for d, t in pairs:
            if (build.platform or "ios") == "android":
                await devmod._run([_adb_path(), "-s", t, "shell", "monkey", "-p", project.bundle_id,
                                   "-c", "android.intent.category.LAUNCHER", "1"], timeout=30)
            else:
                await devmod._run(["xcrun", "devicectl", "device", "process", "launch",
                                   "--device", t, project.bundle_id], timeout=60)
        return
    build.log_run = run["id"]
    save_history()
    note(f"launched with device log capture — launch run {run['id']} (Launch tab, #run={run['id']})")


async def _retire_deploy_logs(dev_ids: list, build_id: str, wait_s: float = 30) -> None:
    """End earlier deploy-log runs still holding these devices: the new install
    replaced the app they were following (usually they've already seen it exit)."""
    want = set(dev_ids)
    for r in list(LAUNCH_RUNS.active.values()):
        if r.get("origin") == "deploy" and r.get("state") == "running" and any(
                e["device"] in want and e["state"] in launchruns.ACTIVE_ENTRY for e in r["entries"]):
            try:
                LAUNCH_RUNS.request_stop(r["id"], f"replaced by build {build_id[:8]}")
            except KeyError:
                pass
    deadline = time.time() + wait_s
    while time.time() < deadline and want & set(LAUNCH_RUNS.busy_devices()):
        await asyncio.sleep(0.5)


def _append_log(path: Path, text: str) -> None:
    with open(path, "a") as f:
        f.write(text)


_ARTIFACT_PATTERNS = {
    "ios": ("**/*.ipa", "**/*.xcarchive", "**/Release-iphoneos/*.app"),
    # Unity writes the APK/AAB directly — no second toolchain. Only look in the
    # android/ subdir so stray .apk files elsewhere (e.g. inside an embedded SDK
    # cache) can't be mistaken for the build output.
    "android": ("android/*.apk", "android/*.aab"),
    # build.sh copies the Simulator .app here (DerivedData is deleted after).
    "ios-sim": ("simulator/*.app",),
    # build.py zips the player (without IL2CPP's do-not-ship folders).
    "windows": ("windows/*.zip",),
}


def _find_artifact(out_dir: Path, platform: str = "ios") -> str:
    if not out_dir.exists():
        return ""
    for pattern in _ARTIFACT_PATTERNS.get(platform, _ARTIFACT_PATTERNS["ios"]):
        hits = sorted(out_dir.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
        if hits:
            return str(hits[0])
    return ""


def _find_archive(build: "Build") -> str:
    """The .xcarchive for a build, needed for distribution. Prefer the build's
    output dir; fall back to the stored artifact if it's already an archive."""
    if build.output_dir:
        hits = sorted(Path(build.output_dir).glob("**/*.xcarchive"),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        if hits:
            return str(hits[0])
    if build.artifact and build.artifact.endswith(".xcarchive") and Path(build.artifact).exists():
        return build.artifact
    return ""


# Runs that reuse another build's artifact instead of building one: an
# Install (re-deploy) or a Distribute (TestFlight upload). They take a fraction
# of a build's time, have no artifact of their own and can't be installed or
# distributed again themselves.
DERIVED_SOURCES = ("install", "distribute", "steam")


def is_derived(b: "Build") -> bool:
    return b.source in DERIVED_SOURCES


def build_kind(b: "Build") -> str:
    """What kind of run this is, so durations are only compared like for like:
    an install run against install runs, a Simulator build against Simulator
    builds, a build that also deploys against builds that also deploy. Where
    the run came from (UI button, git push) doesn't change the work done."""
    if is_derived(b):
        return b.source
    return ":".join(["build", b.platform or "ios",
                     "sim" if b.sim else "device",
                     "deploy" if b.deploy else "archive"])


def build_kind_label(b: "Build") -> str:
    """Short human name for build_kind(), e.g. "Simulator build + deploy"."""
    if b.source == "install":
        return "install run"
    if b.source == "distribute":
        return "distribute run"
    if b.source == "steam":
        return "Steam upload"
    what = "Simulator build" if b.sim else "build"
    return what + (" + deploy" if b.deploy else "")


def avg_duration_info(build: "Build", n: int = 5) -> dict:
    """ETA for a running build: mean duration of the last up-to-n SUCCESSFUL
    runs of the same target and the same kind (build_kind). Only successful
    runs count — one that failed fast would skew the ETA low.

    If the target has no run of that kind yet, a build falls back to its other
    builds (marked exact=False, so the UI can call it rough). Install and
    distribute runs never feed a build's average, nor builds theirs.

    → {"avg": seconds or None, "n": runs averaged, "exact": bool, "kind": label}"""
    kind, derived = build_kind(build), is_derived(build)
    exact, loose = [], []
    for b in HISTORY:
        if len(exact) >= n:
            break
        if b.id == build.id or b.project_id != build.project_id or b.state != "success":
            continue
        d = b.duration()
        if not d or d <= 0:
            continue
        if build_kind(b) == kind:
            exact.append(d)
        elif not derived and not is_derived(b) and len(loose) < n:
            loose.append(d)
    durs, is_exact = (exact, True) if exact else (loose, False)
    return {"avg": sum(durs) / len(durs) if durs else None, "n": len(durs),
            "exact": is_exact, "kind": build_kind_label(build)}


def avg_duration(build: "Build", n: int = 5) -> Optional[float]:
    """Just the seconds of avg_duration_info()."""
    return avg_duration_info(build, n)["avg"]


def build_output_dir(build: "Build", project: Project) -> Path:
    """<output_root>/<target name>--<project id>/<date>_b<n>_<branch>--<build id>
    (see app/outputdirs.py; a project's older id-only folder keeps being used)."""
    return outputdirs.project_dir(OUTPUT_ROOT, project.id, project.name) / outputdirs.build_dir_name(
        build.id, number=build.build_number or "", branch=build.branch or project.branch or "",
        source=build.source, when=build.started_at)


def prune_outputs(project_id: str) -> None:
    """Keep only the most recent KEEP_BUILDS_PER_PROJECT output dirs for a project.
    Locked builds' output dirs are never pruned and don't count toward the limit."""
    if KEEP_BUILDS_PER_PROJECT <= 0:
        return
    proj_dir = outputdirs.find_project_dir(OUTPUT_ROOT, project_id)
    if not proj_dir:
        return
    try:
        locked = {Path(b.output_dir).resolve() for b in HISTORY
                  if b.locked and b.project_id == project_id and b.output_dir}
        dirs = sorted([d for d in proj_dir.iterdir() if d.is_dir() and d.resolve() not in locked],
                      key=lambda d: d.stat().st_mtime, reverse=True)
        for old in dirs[KEEP_BUILDS_PER_PROJECT:]:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass


async def _adopt(build: Build) -> None:
    """Finish following a build that was running before the server restarted."""
    global CURRENT
    CURRENT = build
    save_active()
    try:
        rc = await supervise(build)
    except Exception as e:
        print(f"[ubs] lost track of reattached build {build.id}: {e!r}", flush=True)
        rc = None
    finalize_build(build, reg.get(build.project_id), rc)


async def worker_loop() -> None:
    global _REATTACH
    if _REATTACH is not None:
        b, _REATTACH = _REATTACH, None
        await _adopt(b)
    while True:
        if not QUEUE:
            _wakeup.clear(); await _wakeup.wait(); continue
        build = QUEUE.popleft()
        project = reg.get(build.project_id)
        if not project or not project.ready:
            build.state = "failed"
            build.log_path.write_text("project no longer exists\n" if not project
                                      else "project is not onboarded yet (clone unfinished)\n")
            HISTORY.appendleft(build); save_history(); save_active(); continue
        try:
            await run_build(build, project)
        except Exception as e:
            # Never let one bad build stop the queue.
            print(f"[ubs] build {build.id} crashed the worker: {e!r}", flush=True)
            if CURRENT is build:
                finalize_build(build, project, -1, error=f"server error: {e!r}")


# --------------------------------------------------------------------------- #
# Clone onboarding (background, survives refreshes and restarts)
# --------------------------------------------------------------------------- #

# project id -> the asyncio task downloading/verifying it. The registry record
# (onboard_state) is the source of truth; this only tracks what's running now.
ONBOARD_TASKS: "dict[str, asyncio.Task]" = {}


def _onboard_log(project_id: str) -> Path:
    return LOG_DIR / f"onboard-{project_id}.log"


def _start_onboarding(project_id: str) -> asyncio.Task:
    t = ONBOARD_TASKS.get(project_id)
    if t and not t.done():
        return t
    t = asyncio.create_task(onboarding.finish_clone_onboarding(
        reg, project_id, _onboard_log(project_id)))
    ONBOARD_TASKS[project_id] = t
    t.add_done_callback(lambda _t, pid=project_id:
                        ONBOARD_TASKS.pop(pid, None) if ONBOARD_TASKS.get(pid) is _t else None)
    return t


def _require_ready(proj: Project) -> None:
    if not proj.ready:
        what = "still being cloned" if proj.onboard_state == "cloning" else "not onboarded yet (failed — Retry it)"
        raise HTTPException(status_code=409, detail=f"{proj.name} is {what}")


def forbidden_defines(proj: Project) -> list:
    """The debug-only defines a release target must not ship (its project's
    list); [] for any other target."""
    if proj.channel != "release":
        return []
    g = GROUPS.get(proj.group) if proj.group else None
    return split_defines((g or {}).get("debug_defines", ""))


def release_block(proj: Project) -> str:
    """Why this target can't build right now ("" = it can): a release target
    whose own scripting defines include a debug-only one. build.sh checks the
    final ProjectSettings too (defines committed to the repo)."""
    bad = [d for d in split_defines(proj.scripting_defines) if d in set(forbidden_defines(proj))]
    if bad:
        return (f"{proj.name} is a release target but its scripting defines include debug-only "
                f"{', '.join(bad)}. Remove them from the target, or untick 'release'.")
    return ""


def host_block(proj: Project) -> str:
    """Why THIS machine can't build the target ("" = it can): Unity builds an
    IL2CPP player only on its own OS, and iOS needs Xcode (app/hostos)."""
    plat = proj.platform or "ios"
    info = hostos.host_info()
    if plat in info["build_platforms"]:
        return ""
    here = {"macos": "a Mac", "windows": "a Windows PC", "linux": "a Linux machine"}.get(info["os"], info["os"])
    why = {"windows": "Unity builds Windows IL2CPP players only on Windows (they need Microsoft's C++ compiler)",
           "ios": "iOS builds need Xcode, which only runs on a Mac"}.get(
        plat, f"this machine can't build {PLATFORM_LABELS.get(plat, plat)}")
    return (f"{proj.name} builds for {PLATFORM_LABELS.get(plat, plat)} and this build machine is {here}: "
            f"{why}. Build it on a machine that can.")


@app.on_event("startup")
async def _startup() -> None:
    try:
        for note in GROUPS.migrate(reg):
            print(f"[groups] {note}", flush=True)
        for note in migrate_per_target(GROUPS, reg):
            print(f"[groups] {note}", flush=True)
    except Exception as e:
        print(f"[groups] migration skipped: {e!r}", flush=True)
    load_history()
    load_active()      # queue + the build that was running before the restart
    try:
        for note in LAUNCH_PROFILES.migrate_from(reg):
            print(f"[launch profiles] {note}", flush=True)
    except Exception as e:
        print(f"[launch profiles] migration skipped: {e!r}", flush=True)
    asyncio.create_task(worker_loop())
    asyncio.create_task(PEERS.start_discovery(_peer_discovery_on()))
    asyncio.create_task(hoststats.sampler(_build_pid))
    asyncio.create_task(POWER.run())
    asyncio.create_task(VIRTUAL.run())      # shuts down idle simulators / emulators
    asyncio.create_task(UNLOCK_NOTIFIER.run())   # push / email when a deploy waits for an unlock
    for note in LAUNCH_RUNS.recover():      # launch runs active before the restart
        print(f"[launch] {note}", flush=True)
    # A clone that was mid-download when the server stopped picks up where it
    # left off (the project dir and record are already there).
    for p in reg.list():
        if p.onboard_state == "cloning":
            _start_onboarding(p.id)


def enqueue(project: Project, source: str, deploy: bool, coalesce: bool = False,
            devices: Optional[list] = None, sim: Optional[bool] = None):
    """Add a build to the queue. With coalesce=True (webhook pushes), if this
    project already has a build WAITING in the queue, don't add another — the
    pending build will fetch the latest origin state when it runs, so a second
    queued build would just be a redundant rebuild of the same commits. Rapid
    pushes thus collapse to 'at most one running + one pending' per project.
    Manual builds (coalesce=False) always queue, since a deliberate re-tap means
    the user wants another run."""
    if coalesce:
        for q in QUEUE:
            if q.project_id == project.id:
                return None   # already a pending build for this project
    if (project.platform or "ios") not in DEVICE_PLATFORMS:
        deploy, devices = False, []      # a download, not an install
    if sim is None:      # from the targets: all simulators -> a Simulator build
        sim = sim_build_for(project, list(devices or []) or default_device_ids(project)) \
            if deploy and source not in DERIVED_SOURCES else False
    b = Build(id=uuid.uuid4().hex[:12], project_id=project.id,
              project_name=project.name, source=source, deploy=deploy,
              platform=project.platform or "ios", devices=list(devices or []), sim=bool(sim),
              branch=project.branch or "",
              merge_from=(project.merge_from if project.merge_from != project.branch else "") or "")
    QUEUE.append(b); _wakeup.set()
    save_active()
    return b


LAUNCH_ARGS_MAX = 4000


def _clean_launch_args(v) -> str:
    """One line of launch args: newlines from the textarea become spaces."""
    if v is None:
        return ""
    if not isinstance(v, str):
        raise HTTPException(status_code=400, detail="launch args must be a string")
    s = " ".join(v.split())
    if len(s) > LAUNCH_ARGS_MAX:
        raise HTTPException(status_code=400, detail=f"launch args longer than {LAUNCH_ARGS_MAX} characters")
    return s


def _clean_awake(v, default=0) -> int:
    if v is None or v == "":
        return default
    try:
        mins = int(str(v).strip())
    except ValueError:
        raise HTTPException(status_code=400, detail="keep_awake_minutes must be a whole number of minutes")
    if not 0 <= mins <= KEEP_AWAKE_MAX_MINUTES:
        raise HTTPException(status_code=400,
                            detail=f"keep_awake_minutes must be 0 (off) to {KEEP_AWAKE_MAX_MINUTES}")
    return mins


def _clean_profiles(lps) -> list:
    """Validate a full shared profile list from the UI."""
    if not isinstance(lps, list) or not all(isinstance(x, dict) for x in lps):
        raise HTTPException(status_code=400, detail="profiles must be a list of launch profiles")
    clean, seen = [], set()
    for x in lps:
        name = str(x.get("name") or "").strip()[:80]
        if not name:
            raise HTTPException(status_code=400, detail="every launch profile needs a name")
        if name in seen:
            raise HTTPException(status_code=400, detail=f"duplicate launch profile name: {name}")
        seen.add(name)
        clean.append(clean_profile({"name": name, "args": _clean_launch_args(x.get("args")),
                                    "keep_awake_minutes": _clean_awake(x.get("keep_awake_minutes")),
                                    "source": x.get("source")}))
    return clean


def _clean_launch_entry(x) -> dict:
    """A plan entry from the UI. keep_awake_minutes absent = the profile's."""
    if not isinstance(x, dict) or not x.get("target"):
        raise HTTPException(status_code=400, detail="each launch needs a target")
    e = {"target": str(x["target"]), "profile": str(x.get("profile") or "")[:80],
         "args": _clean_launch_args(x.get("args"))}
    if x.get("keep_awake_minutes") is not None:
        e["keep_awake_minutes"] = _clean_awake(x["keep_awake_minutes"])
    return e


def apply_launch_choice(build: "Build", body: dict) -> None:
    """Install / Build to… send {"launches": [{"target", "profile", "args",
    "keep_awake_minutes"}, ...]}. Absent = the project's defaults at run time."""
    if "launches" not in body:
        return
    if not isinstance(body["launches"], list):
        raise HTTPException(status_code=400, detail="launches must be a list")
    build.launches = [_clean_launch_entry(x) for x in body["launches"]]


def _entry_for(profile: str, target: str, custom_args: str = "",
               awake: Optional[int] = None) -> dict:
    """A launch entry with the profile's settings copied in NOW, so the build
    history shows exactly what ran even if the profile is edited later.
    awake (if given) overrides the profile's keep-awake time."""
    lp = LAUNCH_PROFILES.get(profile) if profile else None
    if lp:
        e = {"target": target, "profile": profile, "args": lp["args"],
             "keep_awake_minutes": lp["keep_awake_minutes"]}
    else:
        e = {"target": target, "profile": profile, "args": custom_args, "keep_awake_minutes": 0}
        if profile:
            e["missing"] = True           # profile deleted since it was picked
    if awake is not None:
        e["keep_awake_minutes"] = awake
    return e


def resolve_launch_plan(build: "Build", project: Project, target_ids: list) -> list:
    """The launches for the targets that are actually online. A plan picked in
    the UI wins (targets it leaves out launch plainly); otherwise each target
    gets its per-target default, else the project's default profile."""
    if build.launches is not None:
        picked = {}
        for e in build.launches:
            picked.setdefault(e["target"], e)
        return [_entry_for(picked[t]["profile"], t, picked[t]["args"],
                           picked[t].get("keep_awake_minutes")) if t in picked
                else _entry_for("", t) for t in target_ids]
    per_target = project.default_launches or {}
    return [_entry_for(per_target.get(t, project.default_launch_profile), t) for t in target_ids]


def launch_plan_notes(plan: list) -> list:
    out = []
    for e in plan:
        who = _device_name(e["target"])
        awake = e.get("keep_awake_minutes") or 0
        bits = ([e["args"]] if e["args"] else []) + ([f"keep awake {awake} min"] if awake else [])
        if e.get("missing"):
            out.append(f"launch {who}: profile '{e['profile']}' no longer exists — plain launch"
                       + (f", keep awake {awake} min" if awake else ""))
        elif bits:
            out.append(f"launch {who}: {e['profile'] or 'custom'} → {' · '.join(bits)}")
    return out


def write_launch_plan(out_dir: Path, plan: list, target_ids: list, transports: list) -> str:
    """TSV for build.sh: transport<TAB>keep-awake minutes<TAB>args. Args never
    hold tabs/newlines (_clean_launch_args collapses whitespace)."""
    by_target = {e["target"]: e for e in plan}
    lines = []
    for tid, tr in zip(target_ids, transports):
        e = by_target.get(tid)
        if not e:
            continue
        args = "" if e.get("missing") else e["args"]
        awake = int(e.get("keep_awake_minutes") or 0)
        if args or awake:
            lines.append(f"{tr}\t{awake}\t{args}")
    if not lines:
        return ""
    path = out_dir / "launch-plan.tsv"
    path.write_text("\n".join(lines) + "\n")
    return str(path)


async def _json_body(request: Request) -> dict:
    """Optional JSON body: {} when absent/empty (keeps old clients working)."""
    raw = await request.body()
    if not raw.strip():
        return {}
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid json body")
    return body if isinstance(body, dict) else {}


def _check_token(token: str) -> None:
    if not BUILD_TOKEN or not hmac.compare_digest(token, BUILD_TOKEN):
        raise HTTPException(status_code=401, detail="bad or missing build token")


# --------------------------------------------------------------------------- #
# Read access. Every request needs the token now, reads included: either the
# x-build-token header (API callers, paired machines, the page's own api()
# calls) or the session cookie a browser gets once it has shown the token.
# The cookie is what lets <img>, <video>, EventSource, download links and the
# page's plain fetch() calls through without each one carrying a header.
# Writes still check the header themselves (_check_token), so the cookie alone
# can never start, change or delete anything.
# --------------------------------------------------------------------------- #

SESSION_COOKIE = "ubs_session"
SESSION_MAX_AGE = 365 * 86400
# Answer without a token: the sign-in page, the first-run check, who this
# machine is (pairing), signing in itself, and the signed Gitea webhook.
_PUBLIC_PATHS = {"/", "/api/server/status", "/api/node/info", "/api/session", "/webhook/gitea",
                 "/favicon.ico"}
# With no token chosen yet (first run), the setup screen may also save settings.
_SETUP_PATHS = {"/api/settings"}


def _session_value() -> str:
    """The cookie's value: derived from the token, so changing the token signs
    every browser out, and the cookie never holds the token itself."""
    return hmac.new(BUILD_TOKEN.encode(), b"ubs-session-v1", hashlib.sha256).hexdigest() if BUILD_TOKEN else ""


def _header_ok(token: str) -> bool:
    return bool(BUILD_TOKEN) and bool(token) and hmac.compare_digest(token, BUILD_TOKEN)


def _session_ok(cookie: str) -> bool:
    want = _session_value()
    return bool(want) and bool(cookie) and hmac.compare_digest(cookie, want)


def _cookie_header(value: str, max_age: int) -> str:
    return f"{SESSION_COOKIE}={value}; Max-Age={max_age}; Path=/; HttpOnly; SameSite=Lax"


def request_authed(request: Request) -> bool:
    return (_header_ok(request.headers.get("x-build-token", ""))
            or _session_ok(request.cookies.get(SESSION_COOKIE, "")))


class _AuthGate:
    """Pure ASGI (not BaseHTTPMiddleware) so SSE log streams and large file
    downloads pass straight through once allowed."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        from starlette.requests import HTTPConnection
        conn = HTTPConnection(scope)
        path = scope.get("path", "")
        header_ok = _header_ok(conn.headers.get("x-build-token", ""))
        cookie = conn.cookies.get(SESSION_COOKIE, "")
        allowed = (header_ok or _session_ok(cookie) or path in _PUBLIC_PATHS
                   or (not BUILD_TOKEN and path in _SETUP_PATHS))
        if not allowed:
            setup = not BUILD_TOKEN
            resp = JSONResponse(
                status_code=401,
                content={"detail": "this server has no access token yet; set one first" if setup
                         else "sign in with this server's access token"},
                # Tells the page this was the read gate (sign in again), not a
                # write refused for a wrong token in this browser.
                headers={"X-UBS-Auth": "setup" if setup else "session"})
            return await resp(scope, receive, send)
        if header_ok and cookie != _session_value():
            # A browser that just showed the token (or a new one) gets the cookie.
            fresh = _cookie_header(_session_value(), SESSION_MAX_AGE)

            async def send_with_cookie(message):
                if message["type"] == "http.response.start":
                    from starlette.datastructures import MutableHeaders
                    MutableHeaders(scope=message).append("set-cookie", fresh)
                await send(message)
            return await self.inner(scope, receive, send_with_cookie)
        return await self.inner(scope, receive, send)


app.add_middleware(_AuthGate)


@app.post("/api/session")
async def api_session_start(x_build_token: str = Header(default="")):
    """Sign this browser in: checks the token and sets the session cookie."""
    _check_token(x_build_token)
    resp = JSONResponse({"ok": True})
    resp.headers.append("set-cookie", _cookie_header(_session_value(), SESSION_MAX_AGE))
    return resp


@app.get("/api/session")
async def api_session_get(request: Request):
    """Is this browser signed in? (No token needed to ask.)"""
    return {"authed": request_authed(request), "needs_setup": not BUILD_TOKEN}


@app.delete("/api/session")
async def api_session_end():
    """Sign this browser out (drops the cookie; the page forgets its token itself)."""
    resp = JSONResponse({"ok": True})
    resp.headers.append("set-cookie", _cookie_header("", 0))
    return resp


# --------------------------------------------------------------------------- #
# Launch plans & runs (the Launch tab) — see app/launchruns.py
# --------------------------------------------------------------------------- #

LAUNCH_PLANS = launchruns.PlanStore(Path(CFG.get(
    "launch_plans_path", str(REGISTRY_PATH.parent / "launch_plans.json"))).expanduser())


def _live_transport(dev_id: str) -> str:
    if dev_id.startswith((virtmod.SIM_PREFIX, virtmod.AVD_PREFIX)):
        return VIRTUAL.transport(dev_id)
    d = DEVICES.get(dev_id) or {}
    return (d.get("transport") or d.get("udid") or "") if d.get("online") else ""


_lctx = launchruns.Ctx()
_lctx.adb = _adb_path
_lctx.held_awake = lambda: POWER.held_transports()
_lctx.transport = _live_transport
_lctx.build_script = BUILD_SCRIPT
_lctx.runner = str(RUNNER)
_lctx.log_max_bytes = int(float(CFG.get("launch_log_max_mb", 100)) * 1024 * 1024)
_lctx.keep_runs = int(CFG.get("keep_launch_runs", 30))
_lctx.parallel = int(CFG.get("launch_parallel_deploys", 4))
_lctx.unlock_wait_s = UNLOCK_WAIT_S
_lctx.virtual = VIRTUAL
_lctx.scrcpy = _scrcpy_path
_lctx.record = {"max_size": max(240, min(4096, int(CFG.get("record_max_size", 1280)))),
                "max_fps": max(1, min(60, int(CFG.get("record_max_fps", 15)))),
                "bit_rate": str(CFG.get("record_bit_rate", "2M"))}
_lctx.record_max_bytes = int(float(CFG.get("record_max_mb", 2000)) * 1024 * 1024)
_lctx.ffmpeg = lambda: winlocal.ffmpeg_path(str(CFG.get("ffmpeg_path") or ""))


def _deploy_progress(run: dict, e: dict, text: str) -> None:
    """A build's deploy run reports each device's progress into the build's
    log, so "success" there isn't the last word on the simulators / emulators."""
    bid = run.get("build_id")
    if not bid or run.get("origin") != "deploy":
        return
    b = find_build(bid)
    if b:
        try:
            _append_log(b.log_path, f"=== [{time.strftime('%H:%M:%S')}] {e.get('device_name') or e['device']}: {text} ===\n")
        except OSError:
            pass


_lctx.on_progress = _deploy_progress
LAUNCH_RUNS = launchruns.LaunchRuns(LOG_DIR / "runs", _lctx)


def _is_installable(b: Build, platform: str, sim: Optional[bool] = None) -> bool:
    """sim (iOS): True = must be a Simulator build, False = a device build,
    None = either. Windows: its zip (launched on this machine's client slots)."""
    return (b.state == "success" and _is_real_build(b) and bool(b.artifact)
            and platform in LAUNCH_PLATFORMS and Path(b.artifact).exists()
            and not (platform == "android" and b.artifact.endswith(".aab"))
            and not (platform == "windows" and not b.artifact.lower().endswith(".zip"))
            and (sim is None or platform != "ios" or bool(b.sim) == sim))


def latest_installable_build(p: Project, sim: bool = False) -> Optional[Build]:
    plat = p.platform or "ios"
    return next((b for b in HISTORY if b.project_id == p.id and _is_installable(b, plat, sim)), None)


def _plan_entry_problem(e: dict) -> str:
    """Why a plan entry can't be saved ("" = fine). Offline is fine here; it's
    only a problem when the plan runs."""
    d = DEVICES.get(e["device"])
    if not d:
        return f"unknown device {e['device']!r} — scan devices first"
    p = reg.get(e["project_id"])
    if not p:
        return f"{d.get('name')}: the project no longer exists"
    if not is_compatible(p, d):
        want = "/".join(devmod.KIND_LABEL.get(k, k) for k in allowed_kinds(p))
        return f"{d.get('name')} is a {d.get('kind_label')}; {p.name} deploys to {want} only"
    if e["profile"] and not LAUNCH_PROFILES.get(e["profile"]):
        return f"no launch profile named {e['profile']!r}"
    if e["build"]:
        b = find_build(e["build"])
        if not b or b.project_id != p.id:
            return f"{d.get('name')}: build {e['build']} isn't a build of {p.name}"
    return ""


def _clean_plan_or_400(body) -> dict:
    try:
        plan = launchruns.clean_plan(body)
    except launchruns.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _norm_nodes(plan)
    for e in plan["entries"]:
        if e.get("node"):
            # Another machine's device: that machine checks it when the plan runs.
            if e["node"] not in PEERS.peers:
                raise HTTPException(status_code=400, detail=f"{e['device']} is on a machine that isn't paired "
                                                            f"with this one ({e['node']})")
            continue
        why = _plan_entry_problem(e)
        if why:
            raise HTTPException(status_code=400, detail=why)
    return plan


def resolve_run_entries(plan: dict, assume_online: Optional[dict] = None) -> list:
    """What each plan entry launches right now: device (and whether it's
    online), project, the actual build ("" = latest successful), and the
    launch profile's settings copied in, so the run records exactly what ran.
    Problems don't raise: the entry is "skipped" with a note and the rest run.
    assume_online: device id -> transport for devices known to be reachable
    right now (build.sh just installed to them) even if the last scan missed them."""
    out = []
    for e in plan["entries"]:
        install = plan.get("install", True) if e.get("install") is None else bool(e["install"])
        d = DEVICES.get(e["device"]) or {}
        p = reg.get(e["project_id"])
        want_sim = d.get("kind") == "ios-sim"
        r = {"device": e["device"], "device_name": d.get("name") or e["device"],
             "kind": d.get("kind", ""), "kind_label": d.get("kind_label", ""),
             "platform": d.get("platform") or (p.platform if p else ""),
             "transport": d.get("transport") or d.get("udid") or "",
             "online": bool(d.get("online")),
             "project_id": e["project_id"], "project_name": p.name if p else "(deleted project)",
             "project_dir": p.local_path if p else "", "bundle_id": p.bundle_id if p else "",
             "uninstall_on_conflict": bool(p and p.uninstall_on_conflict),
             "build": e["build"], "build_id": "", "version_label": "", "commit_short": "",
             "artifact": "", "app_name": "", "install": e.get("install"),
             "profile": e["profile"], "args": e["args"], "keep_awake_minutes": 0,
             "state": "pending", "note": ""}
        why = ""
        if not d:
            why = "device not in the inventory"
        elif not p:
            why = "project was deleted"
        elif not p.ready:
            why = f"{p.name} isn't onboarded yet"
        elif not is_compatible(p, d):
            why = f"{p.name} doesn't deploy to {d.get('kind_label')}"
        b = None
        if p and not why:
            if e["build"]:
                b = find_build(e["build"])
                if not b or b.project_id != p.id:
                    b = None
                    if install:
                        why = f"build {e['build']} no longer exists"
                elif install and (p.platform or "ios") == "ios" and bool(b.sim) != want_sim:
                    why = ("that's a Simulator build — real devices need a device build" if b.sim else
                           "that's a device build — simulators need a Simulator build")
                elif install and not _is_installable(b, p.platform or "ios"):
                    why = "that build has no installable artifact any more"
            else:
                b = latest_installable_build(p, sim=want_sim)
                if not b and install:
                    why = ("no Simulator build to install — Build to… a simulator first" if want_sim
                           else "no successful build to install — build the project first")
        if b:
            r.update(build_id=b.id, version_label=b.public().get("version_label", ""),
                     commit_short=(b.commit_sha or "")[:8], artifact=b.artifact)
            if r["platform"] == "ios" and not want_sim:
                r["app_name"] = launchruns.ios_app_name(b.artifact)
        lp = LAUNCH_PROFILES.get(e["profile"]) if e["profile"] else None
        if lp:
            r["args"] = lp["args"]
            r["keep_awake_minutes"] = lp["keep_awake_minutes"]
        elif e["profile"]:
            r["note"] = f"launch profile '{e['profile']}' no longer exists — plain launch"
            r["args"] = ""
        if e.get("keep_awake_minutes") is not None:
            r["keep_awake_minutes"] = e["keep_awake_minutes"]
        if r["platform"] != "android":
            r["keep_awake_minutes"] = 0          # no host-side keep-awake on iOS
        if not why and d and not d.get("online"):
            if assume_online and assume_online.get(e["device"]):
                r["transport"] = assume_online[e["device"]]
                r["online"] = True
            else:
                why = f"{d.get('state') or 'offline'}"
        if why:
            r["state"] = "skipped"
            r["note"] = why
        out.append(r)
    return out


def _plan_body(body: dict) -> dict:
    """{plan_id} (saved) or {plan: {...}} (the manifest as shown, saved or not)."""
    if isinstance(body.get("plan"), dict):
        plan = _clean_plan_or_400(body["plan"])
        plan["id"] = str(body.get("plan_id") or "")
        return plan
    pid = str(body.get("plan_id") or "")
    plan = LAUNCH_PLANS.get(pid) if pid else None
    if not plan:
        raise HTTPException(status_code=404, detail="no such launch plan")
    return {**_norm_nodes(launchruns.clean_plan(plan)), "id": pid}


async def _start_run(plan: dict, extra: Optional[dict] = None) -> dict:
    """Start a plan. Entries on other machines (node) are started there, as
    those machines' own runs, at the same time as this machine's."""
    _norm_nodes(plan)
    local, by_node = _split_plan(plan)
    if by_node and (extra or {}).get("parent"):
        raise HTTPException(status_code=400, detail="a run started by another machine can only use this "
                                                    "machine's devices")
    name = plan.get("name") or "Launch"
    run_id = uuid.uuid4().hex[:12]

    async def local_part():
        if not local:
            return [], []
        await DEVICES.scan(max_age=0)        # fresh: reconnects WiFi headsets too
        entries = resolve_run_entries({**plan, "entries": local})
        # A launch is a synchronized fresh load: it takes its devices over from any
        # earlier run still holding them (usually the previous launch of this plan)
        # instead of skipping them.
        took = await LAUNCH_RUNS.release_devices(
            [e["device"] for e in entries if e["state"] == "pending"], f"replaced by launch “{name}”")
        return entries, took

    (entries, took), *remote = await asyncio.gather(
        local_part(), *[_start_on_peer(plan, n, es, run_id) for n, es in by_node.items()])
    ex = {"id": run_id, **(extra or {})}
    if took:
        ex["took_over"] = took
    if remote:
        ex["remote"] = remote
    try:
        run = LAUNCH_RUNS.start(name, plan.get("id") or "", launchruns.clean_settings(plan), entries, extra=ex)
    except launchruns.PlanError as e:
        # Don't leave the other machines' parts running without their coordinator.
        await _RemoteParts().stop({"remote": remote}, "the launch couldn't start here")
        raise HTTPException(status_code=409 if isinstance(e, launchruns.Conflict) else 400, detail=str(e))
    if plan.get("id"):
        LAUNCH_PLANS.touch_run(plan["id"], run["id"])
    return LAUNCH_RUNS.public(run)


@app.get("/api/launch-plans")
async def api_launch_plans():
    return {"plans": LAUNCH_PLANS.all(), "timeout_max_minutes": launchruns.TIMEOUT_MAX_MIN,
            "busy": LAUNCH_RUNS.busy_devices()}


@app.post("/api/launch-plans/resolve")
async def api_launch_plan_resolve(request: Request):
    """Dry run for the manifest view: per device, the build that would be
    installed (resolving "latest"), its launch settings, and whether it's
    ready (online, has a build) — nothing is started."""
    body = await _json_body(request)
    try:
        plan = _norm_nodes(launchruns.clean_plan(body.get("plan") if isinstance(body.get("plan"), dict) else body))
    except launchruns.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))
    local, by_node = _split_plan(plan)
    parts = await asyncio.gather(_resolve_local({**plan, "entries": local}),
                                 *[_resolve_on_peer(plan, n, es) for n, es in by_node.items()])
    # Back in the plan's order.
    found = {(r.get("node", ""), r["device"]): r for part in parts for r in part}
    return {"entries": [found[(e.get("node", ""), e["device"])] for e in plan["entries"]
                        if (e.get("node", ""), e["device"]) in found]}


async def _resolve_local(plan: dict) -> list:
    if not plan["entries"]:
        return []
    await DEVICES.scan(max_age=5)
    busy = LAUNCH_RUNS.busy_devices()
    entries = resolve_run_entries(plan)
    # More simulators / emulators than boot slots: the rest wait for a free one.
    lim = VIRTUAL.limit()
    virt = [r for r in entries if r["kind"] in devmod.VIRTUAL_KINDS and r["state"] == "pending"]
    for r in virt[lim:]:
        r["note"] = (r.get("note") + " · " if r.get("note") else "") + \
            f"boots when one of the {lim} simulator/emulator slots frees up"
    for r in entries:
        r.pop("project_dir", None); r.pop("artifact", None)
        if r["device"] in busy and r["state"] == "pending":
            # Still launchable: starting the run takes the device over.
            r["takeover"] = busy[r["device"]]
            r["note"] = f"still running in “{busy[r['device']]}” — launching will stop it there"
    return entries


# --------------------------------------------------------------------------- #
# Cross-machine plans: entries with a "node" are a paired machine's devices
# (see launchruns.py, CROSS-MACHINE RUNS). That machine resolves and runs them.
# --------------------------------------------------------------------------- #

def _norm_nodes(plan: dict) -> dict:
    """This machine's own id in an entry means this machine."""
    for e in plan["entries"]:
        if e.get("node") and e["node"] == PEERS.node_id:
            e.pop("node")
    return plan


def _split_plan(plan: dict) -> tuple[list, dict]:
    local, by_node = [], {}
    for e in plan["entries"]:
        if e.get("node"):
            by_node.setdefault(e["node"], []).append(e)
        else:
            local.append(e)
    return local, by_node


def _peer_name(node: str) -> str:
    return (PEERS.peers.get(node) or {}).get("name") or node


def _peer_sub_plan(plan: dict, entries: list) -> dict:
    """The part of a plan another machine runs, in its own terms (no node)."""
    return {"name": plan.get("name") or "", **launchruns.clean_settings(plan),
            "entries": [{k: v for k, v in e.items() if k != "node"} for e in entries]}


def _peer_skipped(node: str, e: dict, note: str) -> dict:
    return {"device": e["device"], "device_name": e["device"], "kind": "", "kind_label": "", "platform": "",
            "online": False, "project_id": e["project_id"], "project_name": "", "build": e.get("build", ""),
            "build_id": "", "version_label": "", "commit_short": "", "profile": e.get("profile", ""),
            "args": e.get("args", ""), "keep_awake_minutes": 0, "state": "skipped", "note": note,
            "node": node, "node_name": _peer_name(node)}


def _peer_problem(node: str, e: peersmod.PeerError) -> str:
    """The peer's own sentence, without the "<name>: " PeerError puts in front."""
    if e.status == 504:
        return f"{_peer_name(node)} unreachable"
    msg, pre = str(e), f"{_peer_name(node)}: "
    return msg[len(pre):] if msg.startswith(pre) else msg


async def _resolve_on_peer(plan: dict, node: str, entries: list) -> list:
    if node not in PEERS.peers:
        return [_peer_skipped(node, e, "that machine isn't paired any more") for e in entries]
    try:
        r = await PEERS.call(node, "POST", "/api/launch-plans/resolve",
                             {"plan": _peer_sub_plan(plan, entries)}, timeout=20)
    except peersmod.PeerError as e:
        return [_peer_skipped(node, x, _peer_problem(node, e)) for x in entries]
    out = []
    for x in r.get("entries") or [] if isinstance(r, dict) else []:
        if isinstance(x, dict) and x.get("device"):
            out.append({**x, "node": node, "node_name": _peer_name(node)})
    return out


async def _start_on_peer(plan: dict, node: str, entries: list, run_id: str) -> dict:
    """Ask a paired machine to start its part of a cross-machine run."""
    rec = {"node": node, "name": _peer_name(node), "run_id": "", "state": "skipped", "note": "",
           "error": "", "entries": [], "checked_at": time.time()}
    if node not in PEERS.peers:
        rec["note"] = "that machine isn't paired any more"
    else:
        body = {"plan": _peer_sub_plan(plan, entries),
                "parent": {"node_id": PEERS.node_id, "name": PEERS.name, "run_id": run_id}}
        # The clocks' offset, measured now: Playback lines the peer's logs and
        # videos up with this machine's by it.
        try:
            rec["clock"] = await PEERS.clock_offset(node)
        except peersmod.PeerError:
            pass
        try:
            # The peer scans its devices and may take them over from an
            # earlier run (waits for it to stop) before it answers.
            r = await PEERS.call(node, "POST", "/api/launch-runs", body, timeout=150)
        except peersmod.PeerError as e:
            rec["note"] = _peer_problem(node, e)
        else:
            rec.update(run_id=str(r.get("id") or ""), state=r.get("state") or "running",
                       entries=r.get("entries") or [], remaining_s=r.get("remaining_s"))
            return rec
    rec["entries"] = [_peer_skipped(node, e, rec["note"]) for e in entries]
    return rec


class _RemoteParts:
    """launchruns.Ctx.remote: follow and stop the other machines' parts."""

    async def poll(self, run: dict) -> None:
        async def one(r):
            if not r.get("run_id") or r.get("state") == "done":
                return
            try:
                pr = await PEERS.call(r["node"], "GET", f"/api/launch-runs/{urllib.parse.quote(r['run_id'], safe='')}",
                                      timeout=8)
            except (peersmod.PeerError, KeyError) as e:
                r["error"] = str(e)
                r["checked_at"] = time.time()
                if getattr(e, "status", 0) == 404:
                    r["state"] = "done"
                return
            r.update(state=pr.get("state") or r.get("state"), entries=pr.get("entries") or [],
                     stop_reason=pr.get("stop_reason") or "", remaining_s=pr.get("remaining_s"),
                     error="", checked_at=time.time())
        await asyncio.gather(*[one(r) for r in run.get("remote") or []])

    async def stop(self, run: dict, reason: str) -> None:
        async def one(r):
            if not r.get("run_id") or r.get("state") == "done":
                return
            try:
                await PEERS.call(r["node"], "POST", f"/api/launch-runs/{urllib.parse.quote(r['run_id'], safe='')}/stop",
                                 {"reason": f"{reason} (on {PEERS.name})"}, timeout=15)
            except peersmod.PeerError as e:
                if e.status != 409:                 # 409: it had already finished
                    r["error"] = f"couldn't stop it: {e}"
        await asyncio.gather(*[one(r) for r in run.get("remote") or []])


async def _remote_extend(run: dict, minutes) -> list:
    """+N min on the other machines' parts too. Returns problems (best effort)."""
    async def one(r):
        if not r.get("run_id") or r.get("state") == "done":
            return ""
        try:
            await PEERS.call(r["node"], "POST", f"/api/launch-runs/{urllib.parse.quote(r['run_id'], safe='')}/extend",
                             {"minutes": minutes}, timeout=10)
        except peersmod.PeerError as e:
            return str(e)
        return ""
    return [x for x in await asyncio.gather(*[one(r) for r in run.get("remote") or []]) if x]


_lctx.remote = _RemoteParts()


@app.post("/api/launch-plans")
async def api_launch_plan_create(request: Request, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    plan = _clean_plan_or_400(await _json_body(request))
    try:
        return LAUNCH_PLANS.save(plan)
    except launchruns.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/launch-plans/{plan_id}")
async def api_launch_plan_update(plan_id: str, request: Request, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    plan = _clean_plan_or_400(await _json_body(request))
    try:
        return LAUNCH_PLANS.save(plan, plan_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="no such launch plan")
    except launchruns.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/launch-plans/{plan_id}")
async def api_launch_plan_delete(plan_id: str, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    if not LAUNCH_PLANS.delete(plan_id):
        raise HTTPException(status_code=404, detail="no such launch plan")
    return {"removed": True}


@app.post("/api/launch-plans/{plan_id}/run")
async def api_launch_plan_run(plan_id: str, x_build_token: str = Header(default="")):
    """One-tap run of a saved plan."""
    _check_token(x_build_token)
    return await _start_run(_plan_body({"plan_id": plan_id}))


@app.post("/api/launch-runs")
async def api_launch_run(request: Request, x_build_token: str = Header(default="")):
    """Run a plan: {"plan_id": id} for a saved one, or {"plan": {...}} for the
    manifest as it is on screen (optionally with its plan_id, unsaved edits and all)."""
    _check_token(x_build_token)
    body = await _json_body(request)
    extra = None
    if isinstance(body.get("parent"), dict):
        # Another machine's cross-machine run: this is its part here.
        par = body["parent"]
        extra = {"origin": "peer", "parent": {"node_id": str(par.get("node_id") or "")[:64],
                                              "name": str(par.get("name") or "")[:80],
                                              "run_id": str(par.get("run_id") or "")[:40]}}
    return await _start_run(_plan_body(body), extra)


@app.get("/api/launch-runs")
async def api_launch_runs(limit: int = 20):
    return LAUNCH_RUNS.list(limit=max(1, min(limit, 100)))


def _run_or_404(run_id: str) -> dict:
    try:
        run = LAUNCH_RUNS.get(run_id)
    except KeyError:
        run = None
    if not run:
        raise HTTPException(status_code=404, detail="no such launch run")
    return run


@app.get("/api/launch-runs/{run_id}")
async def api_launch_run_get(run_id: str):
    return LAUNCH_RUNS.public(_run_or_404(run_id))


@app.post("/api/launch-runs/{run_id}/stop")
async def api_launch_run_stop(run_id: str, request: Request, x_build_token: str = Header(default="")):
    """Stop now: log tails end, and the apps are stopped if the run says so.
    Optional {"reason": "..."} (a coordinating machine says why)."""
    _check_token(x_build_token)
    _run_or_404(run_id)
    try:
        body = await _json_body(request)
    except HTTPException:
        body = {}
    reason = " ".join(str(body.get("reason") or "").split())[:160] or "stopped"
    try:
        return LAUNCH_RUNS.public(LAUNCH_RUNS.request_stop(run_id, reason))
    except KeyError:
        raise HTTPException(status_code=409, detail="that run has already finished")


@app.post("/api/launch-runs/{run_id}/entries/{idx}/stop")
async def api_launch_run_entry_stop(run_id: str, idx: int, x_build_token: str = Header(default="")):
    """Stop one device of a run (its app, its log); the others keep going. If
    it's the run's last live device, the run ends."""
    _check_token(x_build_token)
    run = _run_or_404(run_id)
    e = next((x for x in run["entries"] if x["idx"] == idx), None)
    if not e:
        raise HTTPException(status_code=404, detail="no such device in this run")
    if e["state"] not in launchruns.ACTIVE_ENTRY:
        raise HTTPException(status_code=409, detail=f"already {e['state']}")
    notes = await LAUNCH_RUNS.release_devices([e["device"]], "stopped from the run view")
    return {"stopped": True, "notes": notes, "run": LAUNCH_RUNS.public(LAUNCH_RUNS.get(run_id) or run)}


@app.post("/api/launch-runs/{run_id}/extend")
async def api_launch_run_extend(run_id: str, request: Request, x_build_token: str = Header(default="")):
    """Push the auto-stop back: {"minutes": N} (default 15)."""
    _check_token(x_build_token)
    _run_or_404(run_id)
    body = await _json_body(request)
    try:
        run = LAUNCH_RUNS.extend(run_id, body.get("minutes", 15))
        problems = await _remote_extend(run, body.get("minutes", 15))
        return {**LAUNCH_RUNS.public(run), **({"remote_problems": problems} if problems else {})}
    except KeyError:
        raise HTTPException(status_code=409, detail="that run has already finished")
    except launchruns.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/launch-runs/{run_id}")
async def api_launch_run_delete(run_id: str, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    _run_or_404(run_id)
    try:
        LAUNCH_RUNS.delete(run_id)
    except launchruns.Conflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"removed": True}


def _run_log(run_id: str, idx: int, kind: str) -> tuple[dict, Path]:
    run = _run_or_404(run_id)
    if not any(e["idx"] == idx for e in run["entries"]):
        raise HTTPException(status_code=404, detail="no such device in this run")
    try:
        return run, LAUNCH_RUNS.log_path(run_id, idx, kind)
    except KeyError:
        raise HTTPException(status_code=400, detail="kind must be device, deploy, crash or record")


LOG_FILTER_MAX_LINES = 5000


def _filter_log(path: Path, show: list, hide: list, limit: int) -> str:
    """Lines of the WHOLE file containing any of `show` (all lines if none)
    and none of `hide` (case-insensitive), numbered, newest last; the last
    `limit` matches if there are more."""
    from collections import deque as _dq
    hits, total, matched = _dq(maxlen=limit), 0, 0
    with open(path, "rb") as f:
        for n, raw in enumerate(f, 1):
            total = n
            line = raw.decode(errors="replace").rstrip("\n")
            low = line.lower()
            if show and not any(t in low for t in show):
                continue
            if hide and any(t in low for t in hide):
                continue
            matched += 1
            hits.append(f"{n:>7}  {line}")
    head = (f"# {matched} of {total} lines match"
            + (f" (showing the last {limit})" if matched > limit else "")
            + (f" · show: {' | '.join(show)}" if show else "") + (f" · hide: {' | '.join(hide)}" if hide else "")
            + "\n")
    return head + "\n".join(hits) + ("\n" if hits else "")


@app.get("/api/launch-runs/{run_id}/logs/{idx}/raw", response_class=PlainTextResponse)
async def api_launch_run_log_raw(run_id: str, idx: int, kind: str = "device", download: bool = False,
                                 show: str = "", hide: str = ""):
    """A run's device / deploy / crash log as text.
      download=1          the whole file as an attachment
      show=a|b, hide=c|d  only lines of the whole file containing a or b and
                          neither c nor d (case-insensitive), numbered
      otherwise           the last 5 MB"""
    run, path = _run_log(run_id, idx, kind)
    if not path.exists():
        return ""
    if download:
        ent = next((e for e in run["entries"] if e["idx"] == idx), {})
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{run.get('name') or 'run'}-{ent.get('device_name') or idx}-{kind}").strip("-")
        return FileResponse(str(path), media_type="text/plain; charset=utf-8", filename=f"{safe[:80]}.log")
    terms = lambda v: [t.strip().lower() for t in (v or "").split("|") if t.strip()][:20]
    if show.strip() or hide.strip():
        return await asyncio.to_thread(_filter_log, path, terms(show), terms(hide), LOG_FILTER_MAX_LINES)
    with open(path, "rb") as f:          # the tail end of a big log, like the build viewer
        size = path.stat().st_size
        if size > 5_000_000:
            f.seek(size - 5_000_000)
        return f.read().decode(errors="replace")


@app.get("/api/launch-runs/{run_id}/logs/{idx}")
async def api_launch_run_log_stream(run_id: str, idx: int, request: Request, kind: str = "device"):
    """SSE tail of one device's log in a run (same protocol as /logs/{build}:
    event ids are byte offsets, so a reconnect resumes where it left off). A
    new viewer starts at most ~256 KB from the end; "full log" is /raw."""
    _run, path = _run_log(run_id, idx, kind)

    def live() -> bool:
        r = LAUNCH_RUNS.active.get(run_id)
        if not r:
            return False
        e = next((x for x in r["entries"] if x["idx"] == idx), None)
        return bool(e and e["state"] in launchruns.ACTIVE_ENTRY)

    try:
        start = int(request.headers.get("last-event-id") or -1)
    except ValueError:
        start = -1
    if start < 0:
        start = max(0, (path.stat().st_size if path.exists() else 0) - 262144)

    async def gen():
        pos, buf = start, b""
        yield "retry: 2000\n\n"
        idle = 0
        while True:
            alive = live()
            if path.exists():
                size = path.stat().st_size
                if size > pos:
                    with open(path, "rb") as f:
                        f.seek(pos); data = f.read(min(size - pos, 4_000_000))
                    pos += len(data); buf += data
                    *lines, buf = buf.split(b"\n")
                    if len(buf) > 262144:
                        lines.append(buf); buf = b""
                    off = pos - len(buf)
                    for i, line in enumerate(lines):
                        txt = line.decode(errors="replace").rstrip("\r")
                        yield (f"id: {off}\ndata: {txt}\n\n" if i == len(lines) - 1 else f"data: {txt}\n\n")
                    continue
            if not alive:
                idle += 1
                if idle >= 2:            # one more look after it ended, for the last lines
                    if buf:
                        yield f"id: {pos}\ndata: {buf.decode(errors='replace')}\n\n"
                    yield "event: done\ndata: done\n\n"
                    return
            await asyncio.sleep(0.7)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/launch-runs/{run_id}/recordings/{idx}/{seg}")
async def api_launch_run_recording(run_id: str, idx: int, seg: int, download: bool = False):
    """One screen-recording segment of a device in a run (mp4, h264).
    Its start time (for lining it up with other devices) is in the run's
    entries[].recordings[].started_at."""
    run = _run_or_404(run_id)
    ent = next((e for e in run["entries"] if e["idx"] == idx), None)
    rec = next((r for r in (ent or {}).get("recordings") or [] if r.get("n") == seg), None)
    if not rec:
        raise HTTPException(status_code=404, detail="no such recording")
    path = LAUNCH_RUNS.run_dir(run_id) / rec["file"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="recording file is gone")
    if download:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{run.get('name') or 'run'}-{ent.get('device_name') or idx}"
                                               f"-{seg:02d}").strip("-")
        return FileResponse(str(path), media_type="video/mp4", filename=f"{safe[:80]}.mp4")
    return FileResponse(str(path), media_type="video/mp4")


@app.get("/api/launch-runs/{run_id}/timeline")
async def api_launch_run_timeline(run_id: str):
    """The playback view's data: the run's time span and, per device, its
    recording segments and its log's markers + offset<->time clock."""
    _run_or_404(run_id)
    try:
        tl = await asyncio.to_thread(LAUNCH_RUNS.timeline, run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="no such launch run")
    for e in tl["entries"]:
        e.update(node=PEERS.node_id, node_name=PEERS.name, run_id=run_id, src_idx=e["idx"])
    remote = (LAUNCH_RUNS.get(run_id) or {}).get("remote") or []
    if remote:
        await _merge_peer_timelines(tl, remote)
    return tl


def _shift_timeline_entry(e: dict, d: float) -> None:
    """Move a peer's timeline entry onto this machine's clock (d = -offset)."""
    def sh(v):
        return round(v + d, 3) if isinstance(v, (int, float)) else v
    for k in ("launched_at", "ended_at"):
        e[k] = sh(e.get(k))
    for g in e.get("recordings") or []:
        g["started_at"], g["ended_at"] = sh(g.get("started_at")), sh(g.get("ended_at"))
    for m in e.get("markers") or []:
        m["t"], m["t_end"] = sh(m.get("t")), sh(m.get("t_end"))
    e["clock"] = [[sh(p[0]), p[1]] for p in e.get("clock") or [] if isinstance(p, (list, tuple)) and len(p) == 2]


async def _merge_peer_timelines(tl: dict, remote: list) -> None:
    """Cross-machine Playback: the other machines' parts of a run, on this
    machine's clock. Each peer's times are shifted by the clock offset measured
    when the run started (measured now for runs from before that). Entries get
    a fresh idx (unique on this timeline); node / run_id / src_idx say where
    their logs and videos are. A machine that can't be reached is listed in
    tl["remote_problems"] and left out."""
    problems, used = [], {e["idx"] for e in tl["entries"]}

    async def one(r):
        node, rid = r.get("node") or "", r.get("run_id") or ""
        if not node or not rid:
            return None
        clock = r.get("clock") or {}
        try:
            ptl = await PEERS.call(node, "GET", _peer_run_path(rid, "/timeline"), timeout=30)
            if not isinstance(clock.get("offset"), (int, float)):
                clock = {**await PEERS.clock_offset(node), "late": True}
        except peersmod.PeerError as e:
            problems.append(f"{r.get('name') or _peer_name(node)}: {e}")
            return None
        return r, ptl, clock

    for got in await asyncio.gather(*[one(r) for r in remote]):
        if not got:
            continue
        r, ptl, clock = got
        node = r["node"]
        d = -float(clock.get("offset") or 0)
        for e in ptl.get("entries") or []:
            if not isinstance(e, dict):
                continue
            _shift_timeline_entry(e, d)
            src = e.get("idx", 0)
            idx = src
            while idx in used:
                idx += 1000
            used.add(idx)
            e.update(idx=idx, src_idx=src, node=node, node_name=r.get("name") or _peer_name(node),
                     run_id=r["run_id"], clock_offset=clock.get("offset"),
                     clock_late=bool(clock.get("late")))
            tl["entries"].append(e)
        for k in ("t0", "t1"):
            v = ptl.get(k)
            if isinstance(v, (int, float)):
                tl[k] = min(tl[k], v + d) if k == "t0" else max(tl[k], v + d)
        tl["live"] = bool(tl["live"] or ptl.get("live"))
        tl["record_screens"] = bool(tl.get("record_screens") or ptl.get("record_screens"))
    tl.setdefault("machines", [])
    tl["machines"] = [{"node": PEERS.node_id, "name": PEERS.name, "offset": 0}] + [
        {"node": r.get("node"), "name": r.get("name") or _peer_name(r.get("node") or ""),
         "offset": (r.get("clock") or {}).get("offset"), "rtt": (r.get("clock") or {}).get("rtt")}
        for r in remote if r.get("run_id")]
    if problems:
        tl["remote_problems"] = problems


@app.get("/api/launch-runs/{run_id}/zip")
async def api_launch_run_zip(run_id: str):
    """Every log of a run (and its manifest / run.json) as one download."""
    _run_or_404(run_id)
    path = await asyncio.to_thread(LAUNCH_RUNS.zip, run_id)
    return FileResponse(str(path), filename=path.name, media_type="application/zip")


# --------------------------------------------------------------------------- #
# Settings (config.json from the UI) — see app/settings.py
# --------------------------------------------------------------------------- #

def _apply_live(cfg: dict) -> None:
    """Put the settings that don't need a restart into effect now."""
    global CFG, BUILD_TOKEN, GITEA_WEBHOOK_SECRET, ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_PATH
    global ANDROID_KEYSTORES, ADB_CFG, KEEP_BUILDS_PER_PROJECT, BROWSE_ROOT, REPO_STATUS_TTL
    global DEPLOY_CAPTURE_LOGS, DEPLOY_LOG_MINUTES, DEPLOY_RECORD_SCREENS, UNLOCK_WAIT_S, DEPLOY_RETRY_MISSED
    global STEAM_WEBAPI_KEY, STEAM_STATUS_TTL
    CFG = cfg
    token_changed = bool(BUILD_TOKEN) and cfg.get("build_token", "") != BUILD_TOKEN
    BUILD_TOKEN = cfg.get("build_token", "")
    if token_changed and BUILD_TOKEN and PEERS.peers:
        _announce_token_soon()
    GITEA_WEBHOOK_SECRET = cfg.get("gitea_webhook_secret", "").encode()
    ASC_KEY_ID = cfg.get("asc_key_id", "")
    ASC_ISSUER_ID = cfg.get("asc_issuer_id", "")
    ASC_KEY_PATH = str(Path(cfg["asc_key_path"]).expanduser()) if cfg.get("asc_key_path") else ""
    if cfg.get("steam_webapi_key", "") != STEAM_WEBAPI_KEY:
        STEAM_STATE.clear()                         # re-read Steam with the new key
    STEAM_WEBAPI_KEY = cfg.get("steam_webapi_key", "")
    STEAM_STATUS_TTL = float(cfg.get("steam_status_ttl_s", 300))
    ANDROID_KEYSTORES = cfg.get("android_keystores", {}) or {}
    ADB_CFG = str(Path(cfg["adb_path"]).expanduser()) if cfg.get("adb_path") else ""
    KEEP_BUILDS_PER_PROJECT = int(cfg.get("keep_builds_per_project", 10))
    BROWSE_ROOT = Path(cfg.get("browse_root") or str(Path.home())).expanduser()
    REPO_STATUS_TTL = float(cfg.get("repo_status_ttl_s", 120))
    DEPLOY_CAPTURE_LOGS = bool(cfg.get("deploy_capture_logs", True))
    DEPLOY_LOG_MINUTES = max(1, min(12 * 60, int(cfg.get("deploy_log_minutes", 120))))
    DEPLOY_RECORD_SCREENS = bool(cfg.get("deploy_record_screens", False))
    DEPLOY_RETRY_MISSED = bool(cfg.get("deploy_retry_missed", True))
    UNLOCK_WAIT_S = max(0, min(30 * 60, int(cfg.get("unlock_wait_s", 120))))
    _lctx.unlock_wait_s = UNLOCK_WAIT_S
    _lctx.log_max_bytes = int(float(cfg.get("launch_log_max_mb", 100)) * 1024 * 1024)
    _lctx.keep_runs = int(cfg.get("keep_launch_runs", 30))
    if int(cfg.get("launch_parallel_deploys", 4)) != _lctx.parallel:
        _lctx.parallel = int(cfg.get("launch_parallel_deploys", 4))
        LAUNCH_RUNS._sem = None                    # the next run makes one this size
    _lctx.record = {"max_size": int(cfg.get("record_max_size", 1280)),
                    "max_fps": int(cfg.get("record_max_fps", 15)),
                    "bit_rate": str(cfg.get("record_bit_rate", "2M"))}
    _lctx.record_max_bytes = int(float(cfg.get("record_max_mb", 2000)) * 1024 * 1024)
    vc = VIRTUAL.cfg
    vc.max_running = int(cfg.get("virtual_max_running", 2))
    vc.slots_during_build = int(cfg.get("virtual_slots_during_build", 1))
    vc.min_free_bytes = int(float(cfg.get("virtual_min_free_gb", 2.5)) * virtmod.GB)
    vc.idle_minutes = int(cfg.get("virtual_idle_minutes", 30))
    vc.boot_timeout_s = int(cfg.get("virtual_boot_timeout_s", 300))
    vc.emulator_args = [str(a) for a in cfg.get("android_emulator_args", ["-gpu", "auto"])]


def _restart_pending() -> list:
    """Settings saved since this process started that only a restart applies."""
    return [f["key"] for f in settingsmod.SCHEMA
            if not f["live"] and CFG.get(f["key"]) != STARTUP_CFG.get(f["key"])]


def _check_settings_token(token: str) -> None:
    """Settings need the token — except on a fresh install with none set yet,
    so the first visit can choose one."""
    if BUILD_TOKEN:
        _check_token(token)


@app.get("/api/server/status")
async def api_server_status():
    """No token needed: is this server set up yet (for the first-run screen),
    and is it up (polled while it restarts)."""
    return {"ok": True, "needs_setup": not BUILD_TOKEN, "pid": os.getpid(),
            "config_exists": CONFIG_PATH.exists()}


@app.get("/api/settings")
async def api_settings_get(x_build_token: str = Header(default="")):
    _check_settings_token(x_build_token)
    return {"schema": settingsmod.SCHEMA, "groups": settingsmod.GROUPS,
            "values": settingsmod.public(CFG), "restart_pending": _restart_pending(),
            "config_path": str(CONFIG_PATH), "config_exists": CONFIG_PATH.exists(),
            "detected": {"adb": _adb_path() if os.path.isabs(_adb_path()) else "",
                         "scrcpy": _scrcpy_path(), "java_home": _java_home(),
                         "env_unity_account": bool(os.environ.get("UNITY_SERVICE_ACCOUNT_ID")),
                         "env_ugs_key": bool(os.environ.get("UGS_CLI_SERVICE_KEY_ID"))},
            "busy": bool(CURRENT and CURRENT.state == "running") or bool(LAUNCH_RUNS.active)}


@app.put("/api/settings")
async def api_settings_put(request: Request, x_build_token: str = Header(default="")):
    """{key: value, ...} for the settings that changed. Secrets: {"set": "x"}
    or {"clear": true}. Live settings apply at once; the rest are listed in
    restart_pending until the server restarts."""
    _check_settings_token(x_build_token)
    body = await _json_body(request)
    try:
        cfg, changed = await asyncio.to_thread(settingsmod.save, CONFIG_PATH, body)
    except settingsmod.SettingsError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"couldn't write {CONFIG_PATH}: {e}")
    _apply_live(cfg)
    return {"changed": changed, "restart_pending": _restart_pending(), "values": settingsmod.public(CFG)}


@app.put("/api/settings/keyfile")
async def api_settings_keyfile(request: Request, name: str = "", x_build_token: str = Header(default="")):
    """Upload a key file (App Store Connect .p8, Android keystore) as the raw
    request body; it's kept in config/keys/ (readable only by this user).
    Returns its path, for the setting / project field that points at it."""
    _check_settings_token(x_build_token)
    data = await request.body()
    try:
        dest = await asyncio.to_thread(settingsmod.save_keyfile, CONFIG_PATH, name, data)
    except settingsmod.SettingsError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"path": str(dest)}


@app.get("/api/settings/keystore")
async def api_settings_keystore_get(path: str = "", x_build_token: str = Header(default="")):
    """Whether a keystore path (as typed on a target) has passwords in
    config.json: its own entry, the "default" one, or none."""
    _check_token(x_build_token)
    return settingsmod.keystore_status(CFG, path)


@app.put("/api/settings/keystore")
async def api_settings_keystore_put(request: Request, x_build_token: str = Header(default="")):
    """{"path", "store_pass", "key_pass", "key_pass_clear"}: set the passwords
    of one keystore (adds its row under Android keystores). An empty password
    keeps the stored one."""
    _check_token(x_build_token)
    body = await _json_body(request)
    try:
        cfg, _ = await asyncio.to_thread(settingsmod.set_keystore, CONFIG_PATH, body)
    except settingsmod.SettingsError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"couldn't write {CONFIG_PATH}: {e}")
    _apply_live(cfg)
    return settingsmod.keystore_status(CFG, str(body.get("path") or ""))


# Config files as text (app/configfiles.py). Always token-gated, even before a
# token is set: they hold every secret.
def _config_dirs() -> list:
    return [CONFIG_PATH.parent, REGISTRY_PATH.parent]


def _config_file_or_400(path: str) -> Path:
    try:
        return configfiles.resolve(_config_dirs(), path)
    except configfiles.ConfigFileError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _is_config_json(p: Path) -> bool:
    try:
        return p == CONFIG_PATH.expanduser().resolve()
    except OSError:
        return False


def _check_config_json(text: str) -> None:
    d = json.loads(text)
    if not str(d.get("build_token") or "").strip():
        raise configfiles.ConfigFileError(
            "config.json must keep a build_token — without one nobody can use the server")


@app.get("/api/config-files")
async def api_config_files(x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    files = await asyncio.to_thread(configfiles.list_files, _config_dirs())
    cfg = str(CONFIG_PATH.expanduser().resolve()) if CONFIG_PATH.exists() else ""
    for f in files:
        f["is_config"] = f["path"] == cfg
    return {"files": files}


@app.get("/api/config-files/content")
async def api_config_file_get(path: str = "", x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    p = _config_file_or_400(path)
    try:
        return await asyncio.to_thread(configfiles.read, p)
    except configfiles.ConfigFileError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/config-files/content")
async def api_config_file_put(request: Request, x_build_token: str = Header(default="")):
    """{"path", "content", "hash"}: hash is what GET returned; 409 if the
    file changed since. A saved config.json applies like a Settings save."""
    _check_token(x_build_token)
    body = await _json_body(request)
    p = _config_file_or_400(str(body.get("path") or ""))
    content = body.get("content")
    if not isinstance(content, str):
        raise HTTPException(status_code=400, detail="content must be text")
    is_cfg = _is_config_json(p)
    try:
        out = await asyncio.to_thread(configfiles.write, p, content, str(body.get("hash") or ""),
                                      _check_config_json if is_cfg else None)
    except configfiles.ConfigFileConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except configfiles.ConfigFileError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"couldn't write {p}: {e}")
    if is_cfg:
        _apply_live(settingsmod.load(CONFIG_PATH))
        out["restart_pending"] = _restart_pending()
    return out


@app.post("/api/server/restart")
async def api_server_restart(x_build_token: str = Header(default="")):
    """Restart this server in place (same process id, so launchd is fine with
    it). Builds and launch runs carry on: they run detached and the new
    process picks them up, as after any restart.

    Windows has no exec (os.execv starts a new process and ends this one), so
    there the server just exits and its supervisor (app/winservice.py) starts
    a new one at once."""
    _check_token(x_build_token)
    if hostos.IS_WINDOWS and os.environ.get("UBS_SUPERVISED") != "1":
        raise HTTPException(409, "This server wasn't started by dev\\windows\\start.ps1 or the "
                                 "service, so nothing would start it again. Restart it by hand.")

    def _reexec():
        print("[settings] restarting to apply settings", flush=True)
        try:
            sys.stdout.flush(); sys.stderr.flush()
        except Exception:
            pass
        if hostos.IS_WINDOWS:
            os._exit(RESTART_EXIT_CODE)       # the supervisor starts a new one
        argv = sys.argv[:]
        if argv and argv[0].endswith("__main__.py"):          # started as python -m uvicorn
            argv = ["-m", Path(argv[0]).parent.name] + argv[1:]
        os.execv(sys.executable, [sys.executable] + argv)

    asyncio.get_running_loop().call_later(0.5, _reexec)
    return {"restarting": True}


# --------------------------------------------------------------------------- #
# Other build machines (peers) — see app/peers.py
# --------------------------------------------------------------------------- #


def _own_port() -> int:
    """The port this server listens on: uvicorn's --port, else config / env."""
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--port" and i + 1 < len(argv):
            try:
                return int(argv[i + 1])
            except ValueError:
                break
        if a.startswith("--port="):
            try:
                return int(a.split("=", 1)[1])
            except ValueError:
                break
    try:
        return int(os.environ.get("UBS_PORT") or CFG.get("port") or peersmod.DEFAULT_PORT)
    except (TypeError, ValueError):
        return peersmod.DEFAULT_PORT


def _peer_discovery_on() -> bool:
    if os.environ.get("UBS_NO_DISCOVERY") == "1":
        return False
    return bool(CFG.get("peer_discovery", True))


PEERS = peersmod.PeerHub(
    Path(CFG.get("peers_path", str(REGISTRY_PATH.parent / "peers.json"))).expanduser(),
    name=lambda: str(CFG.get("node_name") or ""),
    port=_own_port,
    os_name=hostos.OS_NAME,
    platforms=lambda: hostos.host_info().get("build_platforms", []),
    token=lambda: BUILD_TOKEN,
)


def _announce_token_soon() -> None:
    """This server's token changed: hand the new one to each paired machine."""
    async def go():
        missed = await PEERS.announce_token()
        if missed:
            print(f"[peers] couldn't give the new token to: {', '.join(missed)} (pair them again)", flush=True)
    try:
        asyncio.get_running_loop().create_task(go())
    except RuntimeError:
        pass


@app.on_event("shutdown")
async def _peers_shutdown() -> None:
    await PEERS.stop_discovery()


def _peer_http(e: peersmod.PeerError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=str(e))


@app.get("/api/node/info")
async def api_node_info():
    """No token: who this server is (other machines read it before pairing)."""
    return PEERS.info()


@app.get("/api/peers")
async def api_peers():
    """Paired machines (with whether they answered last time) and machines
    found on the LAN that aren't paired yet. Never includes tokens."""
    return PEERS.listing()


@app.post("/api/peers/pair")
async def api_peers_pair(request: Request, x_build_token: str = Header(default="")):
    """{"node_id": "..."} for a machine found on the LAN, or {"address":
    "192.168.1.20:8712"}; "token" = that machine's access token (empty = try
    this server's own). Pairs both ways."""
    _check_token(x_build_token)
    body = await _json_body(request)
    try:
        return await PEERS.pair(address=str(body.get("address") or ""), node_id=str(body.get("node_id") or ""),
                                token=str(body.get("token") or ""))
    except peersmod.PeerError as e:
        raise _peer_http(e)


@app.post("/api/peers/hello")
async def api_peers_hello(request: Request, x_build_token: str = Header(default="")):
    """Another build server pairing with this one. It proves it has our token
    and gives us its own, so we can reach it back."""
    _check_token(x_build_token)
    body = await _json_body(request)
    try:
        return PEERS.accept_hello(body, request.client.host if request.client else "")
    except peersmod.PeerError as e:
        raise _peer_http(e)


@app.post("/api/peers/bye")
async def api_peers_bye(request: Request, x_build_token: str = Header(default="")):
    """A paired machine forgot this one; forget it back."""
    _check_token(x_build_token)
    body = await _json_body(request)
    return PEERS.accept_bye(str(body.get("node_id") or ""))


@app.delete("/api/peers/{node_id}")
async def api_peers_forget(node_id: str, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    try:
        return await PEERS.forget(node_id)
    except peersmod.PeerError as e:
        raise _peer_http(e)


@app.get("/api/peers/{node_id}/overview")
async def api_peer_overview(node_id: str):
    """A paired machine's targets with their build status, and its running and
    queued builds. Needs this server's token (header or session cookie), like
    this server's own lists.
    An unreachable machine is an answer ({"online": false, "error": …}), not an error."""
    try:
        return await PEERS.overview(node_id)
    except peersmod.PeerError as e:
        raise _peer_http(e)


@app.post("/api/peers/{node_id}/build/{project_id}")
async def api_peer_build(node_id: str, project_id: str, request: Request,
                         x_build_token: str = Header(default=""), deploy: Optional[bool] = Query(default=None)):
    """Start a build on a paired machine, exactly as its own Build button does
    (same body: devices, simulator, launch choice)."""
    _check_token(x_build_token)
    body = await _json_body(request)
    q = "" if deploy is None else f"?deploy={'true' if deploy else 'false'}"
    try:
        res = await PEERS.call(node_id, "POST", f"/build/{urllib.parse.quote(project_id, safe='')}{q}",
                               body, timeout=15)
    except peersmod.PeerError as e:
        raise _peer_http(e)
    PEERS.forget_cache(node_id)
    return res


@app.post("/api/peers/{node_id}/cancel/{build_id}")
async def api_peer_cancel(node_id: str, build_id: str, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    try:
        res = await PEERS.call(node_id, "POST", f"/cancel/{urllib.parse.quote(build_id, safe='')}", None,
                               timeout=15)
    except peersmod.PeerError as e:
        raise _peer_http(e)
    PEERS.forget_cache(node_id)
    return res


# A paired machine's APIs, through this server, so this page can show and
# change another machine's devices (Devices host dropdown) and its projects /
# targets (the editor on its section of the Builds tab) without the browser
# talking to it. Only these families pass; reads need no token here (like
# this server's own lists), changes do.
PEER_PROXY_PREFIXES = ("devices", "virtual")
# Finer-grained: (methods, path pattern, read needs the token too). Kept
# explicit so a new endpoint isn't remotely reachable by accident.
_SEG = r"[^/]+"
PEER_PROXY_ROUTES = (
    # Targets: list, edit, re-verify, remove, list origin's branches.
    ({"GET"}, rf"projects", False),
    ({"PATCH", "DELETE"}, rf"projects/{_SEG}", False),
    ({"POST"}, rf"projects/{_SEG}/verify", False),
    ({"GET"}, rf"projects/{_SEG}/branches", False),
    # Projects (groups): list, ⚙ Project, + Target.
    ({"GET"}, rf"groups", False),
    ({"PATCH"}, rf"groups/{_SEG}", False),
    ({"POST"}, rf"groups/{_SEG}/projects", False),
    # Its launch profiles (a target's default launch picks from them).
    ({"GET"}, rf"launch-profiles", False),
    # A keystore's password status / passwords: written to ITS config.json.
    ({"GET", "PUT"}, rf"settings/keystore", True),
)


def _peer_proxy_route(method: str, path: str):
    """(allowed, read needs the token)."""
    if path.split("/", 1)[0] in PEER_PROXY_PREFIXES:
        return True, False
    for methods, pat, gated in PEER_PROXY_ROUTES:
        if method in methods and re.fullmatch(pat, path):
            return True, gated
    return False, False


@app.api_route("/api/peers/{node_id}/api/{path:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"])
async def api_peer_proxy(node_id: str, path: str, request: Request, x_build_token: str = Header(default="")):
    first = path.split("/", 1)[0]
    ok, gated = _peer_proxy_route(request.method, path)
    if not ok or ".." in path.split("/"):
        raise HTTPException(status_code=404, detail="not available through a paired machine")
    if path.endswith("/screenshot"):
        raise HTTPException(status_code=404, detail="use /api/peers/{node}/devices/{id}/screenshot")
    if request.method != "GET" or gated:
        _check_token(x_build_token)
    body = await _json_body(request) if request.method in ("POST", "PATCH", "PUT") else None
    q = request.url.query
    target = "/api/" + "/".join(urllib.parse.quote(seg, safe="") for seg in path.split("/")) + (f"?{q}" if q else "")
    # Creating a simulator or a scan can take a while on the other machine;
    # + Target may fetch the branch to compare Unity versions (up to 5 min).
    timeout = 30
    if first == "virtual" and request.method != "GET":
        timeout = 120
    elif first == "groups" and request.method == "POST":
        timeout = 330
    elif path.endswith(("/verify", "/branches")):
        timeout = 120
    try:
        res = await PEERS.call(node_id, request.method, target, body, timeout=timeout)
    except peersmod.PeerError as e:
        raise _peer_http(e)
    if request.method != "GET":
        PEERS.forget_cache(node_id)
    return res


# A paired machine's launch runs, read through this server: the run card and
# Playback show another machine's devices without the browser talking to it.
# Readable without a token, like this server's own runs.

_PEER_PASS_HEADERS = ("content-type", "content-length", "content-range", "accept-ranges",
                      "content-disposition", "last-modified", "etag", "cache-control", "x-accel-buffering")
_PEER_FWD_HEADERS = ("range", "if-range", "last-event-id")
PEER_STREAM_IDLE_S = 60.0   # an event stream with nothing new this long ends; the browser reconnects and resumes


def _peer_run_path(run_id: str, rest: str = "") -> str:
    return f"/api/launch-runs/{urllib.parse.quote(run_id, safe='')}{rest}"


async def _peer_json(node_id: str, path: str, timeout: float = 10.0):
    try:
        return await PEERS.call(node_id, "GET", path, timeout=timeout)
    except peersmod.PeerError as e:
        raise _peer_http(e)


async def _peer_stream(node_id: str, path: str, request: Request, timeout: float = 15.0):
    """Pass a peer's response through as it arrives: status (200 / 206 for a
    range), the headers a player or download needs, and the body in chunks."""
    q = request.url.query
    fwd = {k: request.headers[k] for k in _PEER_FWD_HEADERS if request.headers.get(k)}
    try:
        resp = await PEERS.open(node_id, path + (f"?{q}" if q else ""), fwd, timeout)
    except peersmod.PeerError as e:
        raise _peer_http(e)
    headers = {k: resp.headers[k] for k in _PEER_PASS_HEADERS if resp.headers.get(k)}
    read = getattr(resp, "read1", None) or resp.read     # read1: whatever has arrived (event streams)

    async def body():
        try:
            while True:
                try:
                    chunk = await asyncio.to_thread(read, 65536)
                except (OSError, ValueError):       # timed out (idle stream) or closed under us
                    return
                if not chunk:
                    return
                yield chunk
        finally:
            resp.close()

    return StreamingResponse(body(), status_code=resp.getcode(), headers=headers,
                             media_type=resp.headers.get("content-type"))


@app.get("/api/peers/{node_id}/launch-runs")
async def api_peer_launch_runs(node_id: str, limit: int = 20):
    return await _peer_json(node_id, f"/api/launch-runs?limit={max(1, min(limit, 100))}")


@app.get("/api/peers/{node_id}/launch-runs/{run_id}")
async def api_peer_launch_run(node_id: str, run_id: str):
    return await _peer_json(node_id, _peer_run_path(run_id))


@app.get("/api/peers/{node_id}/launch-runs/{run_id}/timeline")
async def api_peer_launch_run_timeline(node_id: str, run_id: str):
    return await _peer_json(node_id, _peer_run_path(run_id, "/timeline"), timeout=30)


@app.get("/api/peers/{node_id}/launch-runs/{run_id}/logs/{idx}/raw")
async def api_peer_launch_run_log_raw(node_id: str, run_id: str, idx: int, request: Request):
    """Same query as /api/launch-runs/{run}/logs/{n}/raw (kind, download, show, hide)."""
    return await _peer_stream(node_id, _peer_run_path(run_id, f"/logs/{idx}/raw"), request, timeout=30)


@app.get("/api/peers/{node_id}/launch-runs/{run_id}/logs/{idx}")
async def api_peer_launch_run_log_stream(node_id: str, run_id: str, idx: int, request: Request):
    """The live tail (SSE). Event ids are the peer's byte offsets, so a
    reconnect through here resumes where it left off."""
    return await _peer_stream(node_id, _peer_run_path(run_id, f"/logs/{idx}"), request,
                              timeout=PEER_STREAM_IDLE_S)


@app.get("/api/peers/{node_id}/launch-runs/{run_id}/recordings/{idx}/{seg}")
async def api_peer_launch_run_recording(node_id: str, run_id: str, idx: int, seg: int, request: Request):
    """A screen recording on the peer, with HTTP ranges so the player can seek."""
    return await _peer_stream(node_id, _peer_run_path(run_id, f"/recordings/{idx}/{seg}"), request, timeout=30)


@app.get("/api/peers/{node_id}/devices/{dev_id}/screenshot")
async def api_peer_device_screenshot(node_id: str, dev_id: str, request: Request):
    """A paired machine's device screen (Playback's live view of its devices)."""
    return await _peer_stream(node_id, f"/api/devices/{urllib.parse.quote(dev_id, safe='')}/screenshot",
                              request, timeout=30)


@app.get("/api/peers/{node_id}/launch-runs/{run_id}/zip")
async def api_peer_launch_run_zip(node_id: str, run_id: str, request: Request):
    return await _peer_stream(node_id, _peer_run_path(run_id, "/zip"), request, timeout=120)


# Its plans and run controls, so this machine's Launch tab shows both machines'
# plans and runs together. Controls need this server's token, like Build.

@app.get("/api/peers/{node_id}/launch-plans")
async def api_peer_launch_plans(node_id: str):
    return await _peer_json(node_id, "/api/launch-plans")


async def _peer_post(node_id: str, path: str, body=None, timeout: float = 15.0):
    try:
        return await PEERS.call(node_id, "POST", path, body, timeout=timeout)
    except peersmod.PeerError as e:
        raise _peer_http(e)


@app.post("/api/peers/{node_id}/launch-plans/{plan_id}/run")
async def api_peer_launch_plan_run(node_id: str, plan_id: str, x_build_token: str = Header(default="")):
    """Run one of the peer's saved plans there (it coordinates that run)."""
    _check_token(x_build_token)
    return await _peer_post(node_id, f"/api/launch-plans/{urllib.parse.quote(plan_id, safe='')}/run", timeout=180)


@app.post("/api/peers/{node_id}/launch-runs/{run_id}/stop")
async def api_peer_launch_run_stop(node_id: str, run_id: str, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    return await _peer_post(node_id, _peer_run_path(run_id, "/stop"), {"reason": f"stopped from {PEERS.name}"})


@app.post("/api/peers/{node_id}/launch-runs/{run_id}/extend")
async def api_peer_launch_run_extend(node_id: str, run_id: str, request: Request,
                                     x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    return await _peer_post(node_id, _peer_run_path(run_id, "/extend"), await _json_body(request))


@app.post("/api/peers/{node_id}/launch-runs/{run_id}/entries/{idx}/stop")
async def api_peer_launch_run_entry_stop(node_id: str, run_id: str, idx: int,
                                         x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    return await _peer_post(node_id, _peer_run_path(run_id, f"/entries/{idx}/stop"), timeout=120)


# --------------------------------------------------------------------------- #
# UI
# --------------------------------------------------------------------------- #


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> str:
    """The app for a signed-in browser (or the first-run setup screen when no
    token exists yet); otherwise only the sign-in page, which shows nothing
    about this machine's projects, devices or builds."""
    if not BUILD_TOKEN:
        return INDEX_HTML.replace("<script>", "<script>window.UBS_SETUP = true;\n", 1)
    if request_authed(request):
        # Name the tab "Unity Build · <machine>" from the first paint, the same
        # title the page sets once it loads, so it doesn't change after load.
        name = PEERS.name
        if name:
            return INDEX_HTML.replace("<title>Unity Build</title>",
                                      f"<title>Unity Build · {html.escape(name)}</title>", 1)
        return INDEX_HTML
    return LOGIN_HTML


# --------------------------------------------------------------------------- #
# Project management API
# --------------------------------------------------------------------------- #


@app.get("/api/projects")
async def api_projects():
    out = []
    projs = reg.list()
    for p in projs:
        d = p.public()
        d["shares_folder_with"] = [o.name for o in projs if o.id != p.id and _same_dir(o.local_path, p.local_path)]
        d["host_block"] = host_block(p)
        if not p.ready:
            d["onboard_running"] = p.id in ONBOARD_TASKS
            d["onboard_progress"] = onboarding.read_progress(_onboard_log(p.id))
        out.append(d)
    return out


# How long POST /clone waits for git before answering. Bad URLs, auth failures
# and unknown branches fail inside this window and come back as a plain 400;
# anything still downloading after it is answered with the "cloning" record and
# carries on in the background.
CLONE_FAST_FAIL_S = 8


@app.post("/api/projects/clone")
async def api_clone(request: Request, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    body = await request.json()
    name = (body.get("name") or "").strip()
    repo_url = (body.get("repo_url") or "").strip()
    branch = (body.get("branch") or "main").strip()
    if not name or not repo_url:
        raise HTTPException(status_code=400, detail="name and repo_url required")
    platform = _check_platform(body.get("platform") or "ios")
    dest = onboarding.clone_dest(BUILDS_ROOT, name)
    for other in reg.list():
        if other.local_path and Path(other.local_path).resolve() == dest.resolve():
            raise HTTPException(status_code=400, detail=(
                f"{dest} is already used by project '{other.name}'. "
                "Use a different name for a second project on the same repo."))
    try:
        # True = a clone of this repo is already there (e.g. left by an earlier,
        # interrupted onboarding): it gets reused and only topped up.
        existed = onboarding.check_clone_dest(dest, repo_url)
    except onboarding.OnboardError as e:
        raise HTTPException(status_code=400, detail=str(e))
    dest.mkdir(parents=True, exist_ok=True)
    # Register BEFORE downloading: from here on the project survives a page
    # refresh or a server restart, and the download resumes on startup.
    proj = reg.add(Project(
        id=Registry.new_id(), name=name, repo_url=repo_url, branch=branch,
        local_path=str(dest), platform=platform,
        onboard_state="cloning", onboard_started_at=time.time()))
    proj = _assign_group(proj.id, body.get("group_id") or "", body.get("base") or "",
                         bool(body.get("duplicate")), str(body.get("project_name") or ""))
    task = _start_onboarding(proj.id)
    try:
        await asyncio.wait_for(asyncio.shield(task), timeout=CLONE_FAST_FAIL_S)
    except asyncio.TimeoutError:
        pass   # still downloading — that's the normal case for a real repo
    cur = reg.get(proj.id)
    if cur and cur.onboard_state == "failed" and not existed:
        # Failed straight away (typo'd URL, no access, wrong branch): undo it so
        # the user can just fix the form and resubmit.
        reg.remove(proj.id)
        _remove_clone_dir(dest)
        raise HTTPException(status_code=400, detail=cur.onboard_error or "clone failed")
    return (cur or proj).public()


@app.post("/api/projects/{project_id}/retry-onboard")
async def api_retry_onboard(project_id: str, x_build_token: str = Header(default="")):
    """Restart a failed (or orphaned) clone; resumes from what's on disk."""
    _check_token(x_build_token)
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    if proj.ready:
        return proj.public()
    proj = reg.update(project_id, onboard_state="cloning", onboard_error="")
    _start_onboarding(project_id)
    return proj.public()


@app.get("/api/projects/{project_id}/onboard-log", response_class=PlainTextResponse)
async def api_onboard_log(project_id: str):
    lp = _onboard_log(project_id)
    if not lp.exists():
        return ""
    # git progress overwrites itself with \r; keep only the final state of each line.
    text = lp.read_text(errors="replace")[-200_000:]
    return "\n".join(ln.rsplit("\r", 1)[-1] for ln in text.split("\n"))


def _remove_clone_dir(p: Path) -> None:
    """Delete a clone, but only ever one under builds_root."""
    p = Path(p).resolve()
    root = BUILDS_ROOT.resolve()
    if p != root and root in p.parents and p.exists():
        shutil.rmtree(p, ignore_errors=True)


def _stage_clone_removal(p: Path) -> Optional[Path]:
    """The quick half of deleting a clone: rename it aside (same folder, so
    it's instant) so the path is free for a new clone at once. Returns the
    renamed folder for a background rmtree, or None if there's nothing to do.
    Same rule as _remove_clone_dir: only ever a folder under builds_root."""
    p = Path(p).resolve()
    root = BUILDS_ROOT.resolve()
    if p == root or root not in p.parents or not p.exists():
        return None
    aside = p.with_name(f".{p.name}.deleting-{uuid.uuid4().hex[:8]}")
    try:
        p.rename(aside)
        return aside
    except OSError:
        return p          # can't rename (in use on Windows?): delete it where it is


@app.on_event("startup")
async def _sweep_staged_clones() -> None:
    """Finish deleting clones a restart interrupted (see _stage_clone_removal)."""
    try:
        left = [d for d in BUILDS_ROOT.glob(".*.deleting-*") if d.is_dir()]
    except OSError:
        return
    for d in left:
        asyncio.get_running_loop().run_in_executor(None, shutil.rmtree, d, True)


def _check_platform(p: str) -> str:
    p = (p or "").strip().lower()
    if p not in PLATFORMS:
        raise HTTPException(status_code=400, detail=f"platform must be one of {sorted(PLATFORMS)}")
    return p


@app.post("/api/projects/adopt")
async def api_adopt(request: Request, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    body = await request.json()
    name = (body.get("name") or "").strip()
    local_path = (body.get("local_path") or "").strip()
    if not name or not local_path:
        raise HTTPException(status_code=400, detail="name and local_path required")
    # Keep adoptions inside the browse sandbox.
    rp = Path(local_path).resolve()
    if not str(rp).startswith(str(BROWSE_ROOT.resolve())):
        raise HTTPException(status_code=400, detail="path outside the allowed root")
    platform = _check_platform(body.get("platform") or "ios")
    try:
        proj = onboarding.onboard_from_path(reg, name, str(rp))
    except onboarding.OnboardError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if platform != proj.platform:
        proj = reg.update(proj.id, platform=platform)
    proj = _assign_group(proj.id)
    return proj.public()


@app.patch("/api/projects/{project_id}")
async def api_edit(project_id: str, request: Request, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    body = await request.json()
    allowed = {"name", "branch", "development_team", "bundle_id", "device_udid",
               "webhook_deploys", "record_deploys", "reclaim_disk", "clean_ignored", "pre_build_steps",
               "ccd_project_id", "ccd_environment", "ccd_bucket",
               "addressables_profile", "remote_build_path", "scripting_defines",
               "merge_from", "merge_auto_resolve", "auto_distribute",
               "platform", "android_build_aab", "keystore_path", "keystore_alias",
               "target_kinds", "deploy_devices",
               "bump_version_from_devices", "uninstall_on_conflict",
               "default_launch_profile", "default_launches", "inherit", "group",
               "auto_build", "push_merge", "channel",
               "steam_content_dir", "steam_upload_script", "steam_clean_content",
               "steam_app_id", "steam_branch", "ship_guard", "ship_require_new_version",
               "debug_symbols"}
    fields = {k: v for k, v in body.items() if k in allowed}
    if "steam_app_id" in fields:
        fields["steam_app_id"] = str(fields["steam_app_id"] or "").strip()
        if fields["steam_app_id"] and not fields["steam_app_id"].isdigit():
            raise HTTPException(status_code=400, detail="Steam App ID is a number (Steamworks → App Admin)")
    if "steam_branch" in fields:
        fields["steam_branch"] = str(fields["steam_branch"] or "").strip()[:64]
    for k in ("ship_guard", "ship_require_new_version"):
        if k in fields:
            fields[k] = bool(fields[k])
    for k in ("steam_content_dir", "steam_upload_script"):
        if k in fields:
            fields[k] = str(fields[k] or "").strip().strip('"')[:500]
    if "steam_clean_content" in fields:
        fields["steam_clean_content"] = bool(fields["steam_clean_content"])
    if "debug_symbols" in fields:
        fields["debug_symbols"] = bool(fields["debug_symbols"])
    if "inherit" in fields:
        inh = fields["inherit"]
        if not isinstance(inh, list) or any(k not in INHERITABLE_KEYS for k in inh):
            raise HTTPException(status_code=400, detail="inherit must list inheritable setting names")
        fields["inherit"] = [k for k in INHERITABLE_KEYS if k in inh]
    if "group" in fields:
        fields["group"] = str(fields["group"] or "")
        if fields["group"] and not GROUPS.get(fields["group"]):
            raise HTTPException(status_code=400, detail="no such group")
    if "platform" in fields:
        fields["platform"] = _check_platform(fields["platform"])
    for k in ("auto_build", "push_merge"):
        if k in fields:
            fields[k] = bool(fields[k])
    if "merge_auto_resolve" in fields:
        try:
            fields["merge_auto_resolve"] = mergeresolve.valid_rules(fields["merge_auto_resolve"])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    if "channel" in fields:
        fields["channel"] = str(fields["channel"] or "").strip().lower()
        if fields["channel"] not in CHANNELS:
            raise HTTPException(status_code=400, detail="channel must be '', 'dev' or 'release'")
    names = {x["name"] for x in LAUNCH_PROFILES.all()}
    if "default_launch_profile" in fields:
        d = str(fields["default_launch_profile"] or "")
        if d and d not in names:
            raise HTTPException(status_code=400, detail=f"no launch profile named {d!r}")
        fields["default_launch_profile"] = d
    if "default_launches" in fields:
        dl = fields["default_launches"]
        if not isinstance(dl, dict):
            raise HTTPException(status_code=400, detail="default_launches must be {target: profile}")
        # "" = this target launches plainly even if the project has a default.
        bad = [v for v in dl.values() if v and v not in names]
        if bad:
            raise HTTPException(status_code=400, detail=f"no launch profile named {bad[0]!r}")
        fields["default_launches"] = {str(k): str(v or "") for k, v in dl.items()}
    cur = reg.get(project_id)
    if not cur:
        raise HTTPException(status_code=404, detail="no such project")
    _check_not_stale(body, cur.edited_at, f"{cur.name}'s settings")
    fields["edited_at"] = time.time()
    if "name" in fields:
        # Only the label changes: builds, logs, output dirs, webhooks and
        # launch plans are keyed by id, and the clone keeps its folder.
        fields["name"] = str(fields["name"] or "").strip()[:80]
        if not fields["name"]:
            raise HTTPException(status_code=400, detail="name can't be empty")
        if any(o.id != project_id and o.name.lower() == fields["name"].lower() for o in reg.list()):
            raise HTTPException(status_code=400, detail=f"there's already a target named {fields['name']!r}")
    plat = fields.get("platform", cur.platform)
    if "target_kinds" in fields:
        tk = fields["target_kinds"]
        every = devmod.PLATFORM_KINDS.get(plat, [])
        if not isinstance(tk, list) or any(k not in every for k in tk):
            raise HTTPException(status_code=400, detail=f"target_kinds must be a subset of {every}")
    if "deploy_devices" in fields:
        # Validate against the project AS IT WILL BE (new platform / kinds).
        future = Project.from_record({**cur.public(), **fields})
        fields["deploy_devices"] = validate_device_ids(future, fields["deploy_devices"])
    proj = reg.update(project_id, **fields)
    _NAMES_CACHE["t"] = 0.0
    if "branch" in fields or "merge_from" in fields:
        REPO_STATUS.pop(project_id, None)      # compared against the wrong branches now
        schedule_repo_status(project_id, force=True)
    return proj.public()


# --------------------------------------------------------------------------- #
# Groups (one per repo): shared settings, device list, new branches
# --------------------------------------------------------------------------- #


# What "duplicate" leaves out: identity, where it lives, lifecycle, legacy.
_DUP_SKIP = {"id", "name", "repo_url", "branch", "local_path", "unity_version", "platform",
             "build_script_installed", "onboard_state", "onboard_error", "onboard_started_at",
             "group", "device_udid", "launch_profiles", "keep_awake_after_deploy", "keep_awake_minutes",
             "edited_at"}
# Only copied between targets of the same platform.
_DUP_SAME_PLATFORM = {"target_kinds", "deploy_devices", "default_launches", "scripting_defines",
                      "remote_build_path", "development_team", "auto_distribute", "android_build_aab",
                      "keystore_path", "keystore_alias"}


def _assign_group(project_id: str, group_id: str = "", base_id: str = "",
                  duplicate: bool = False, new_group_name: str = "") -> Project:
    """Put a new project in its repo's group (made if it's the repo's first),
    inheriting every setting the group has. base_id: a sibling whose own
    values of the other inheritable settings are copied, so a new branch
    starts out configured like it. duplicate: copy ALL of base's target
    settings instead (defines, Addressables, devices, launch, what it inherits
    …) — a new target that starts as a copy of an existing one."""
    raw = reg.get_raw(project_id) or {}
    g = GROUPS.get(group_id) if group_id else None
    if not g and norm_repo_url(raw.get("repo_url", "")):
        g = GROUPS.by_repo(raw["repo_url"]) or GROUPS.add(
            new_group_name.strip() or repo_display_name(raw["repo_url"]), raw["repo_url"])
    if not g:
        return reg.get(project_id)
    upd = {"group": g["id"], "inherit": [k for k in INHERITABLE_KEYS if k in (g.get("settings") or {})]}
    base_raw = reg.get_raw(base_id) if (base_id and duplicate) else None
    if base_raw and base_raw.get("group") == g["id"]:
        same = (base_raw.get("platform") or "ios") == (raw.get("platform") or "ios")
        for k, v in base_raw.items():
            if k in _DUP_SKIP or (not same and k in _DUP_SAME_PLATFORM):
                continue
            upd[k] = v
        upd["group"] = g["id"]
        upd["inherit"] = [k for k in (base_raw.get("inherit") or []) if k in (g.get("settings") or {})]
        return reg.update(project_id, **upd)
    base = reg.get(base_id) if base_id else None
    if base:
        for k in INHERITABLE_KEYS:
            if k not in upd["inherit"]:
                upd[k] = getattr(base, k)
    return reg.update(project_id, **upd)


def _check_not_stale(body: dict, edited_at: float, what: str) -> None:
    """409 when the editor's copy (if_edited_at, the edited_at it opened
    with) is older than what's stored: someone saved it in between, here or
    from a paired machine's page. No if_edited_at = no check (scripts)."""
    seen = body.get("if_edited_at") if isinstance(body, dict) else None
    if seen is None:
        return
    try:
        seen = float(seen)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="if_edited_at must be a number")
    if abs(float(edited_at or 0.0) - seen) > 1e-6:
        raise HTTPException(status_code=409, detail=f"{what} were changed elsewhere since you opened them "
                                                    f"(another page or machine). Reopen to see the current values.")


def _group_public(g: dict) -> dict:
    members = [p for p in reg.list() if p.group == g["id"]]
    return {**g, "projects": [p.id for p in members]}


@app.get("/api/groups")
async def api_groups():
    """Groups with their projects, plus which settings a project can inherit
    ({key, label, type, platform})."""
    return {"groups": [_group_public(g) for g in GROUPS.all()],
            "inheritable": [{"key": k, "label": l, "type": t, "platform": pl} for k, l, t, pl in INHERITABLE]}


@app.patch("/api/groups/{group_id}")
async def api_group_edit(group_id: str, request: Request, x_build_token: str = Header(default="")):
    """{"name", "settings": {inheritable key: value}, "devices": [ids],
    "debug_defines": "A;B"}. A
    setting newly added to the group is inherited by the group's projects that
    don't set it themselves (add_inherit: true, the default)."""
    _check_token(x_build_token)
    g = GROUPS.get(group_id)
    if not g:
        raise HTTPException(status_code=404, detail="no such group")
    body = await _json_body(request)
    _check_not_stale(body, g.get("edited_at") or 0.0, f"{g.get('name')}'s project settings")
    fields = {"edited_at": time.time()}
    if "name" in body:
        fields["name"] = body["name"]
    if "settings" in body:
        st = body["settings"]
        if not isinstance(st, dict):
            raise HTTPException(status_code=400, detail="settings must be an object")
        lp = str(st.get("default_launch_profile") or "")
        if lp and not LAUNCH_PROFILES.get(lp):
            raise HTTPException(status_code=400, detail=f"no launch profile named {lp!r}")
        fields["settings"] = st
    if "devices" in body:
        devs = body["devices"]
        if not isinstance(devs, list) or any(not DEVICES.get(str(x)) for x in devs):
            raise HTTPException(status_code=400, detail="devices must be known device ids")
        fields["devices"] = devs
    if "debug_defines" in body:
        fields["debug_defines"] = str(body["debug_defines"] or "")
    before = set((g.get("settings") or {}))
    g = GROUPS.update(group_id, **fields)
    added = [k for k in INHERITABLE_KEYS if k in (g.get("settings") or {}) and k not in before]
    if added and body.get("add_inherit", True):
        for p in reg.list_raw():
            if p.get("group") == group_id:
                inh = list(p.get("inherit") or [])
                # Projects whose own value is empty / the same start inheriting it.
                for k in added:
                    own = p.get(k)
                    if k not in inh and (own in ("", None, [], False) or
                                         json.dumps(own, sort_keys=True) ==
                                         json.dumps(g["settings"][k], sort_keys=True)):
                        inh.append(k)
                if set(inh) != set(p.get("inherit") or []):
                    reg.update(p["id"], inherit=[k for k in INHERITABLE_KEYS if k in inh],
                               edited_at=fields["edited_at"])
    return _group_public(g)


async def _branch_unity_version(folder: str, branch: str) -> tuple:
    """(unity version on origin/<branch>, error) — fetched into the folder."""
    rc, out = await devmod._run(["git", "-C", folder, "fetch", "--quiet", "origin",
                                 f"+refs/heads/{branch}:refs/remotes/origin/{branch}"], timeout=300)
    if rc != 0:
        return "", f"couldn't fetch {branch}: {out.strip()[-200:]}"
    rc, out = await devmod._run(["git", "-C", folder, "show",
                                 f"origin/{branch}:ProjectSettings/ProjectVersion.txt"], timeout=30)
    m = re.search(r"m_EditorVersion:\s*(\S+)", out) if rc == 0 else None
    return (m.group(1) if m else ""), ("" if m else f"no ProjectVersion.txt on {branch}")


@app.post("/api/groups/{group_id}/projects")
async def api_group_add_branch(group_id: str, request: Request, x_build_token: str = Header(default="")):
    """Add a target (a build configuration of a branch) to a group:
      {"name", "branch", "platform", "base": project id to copy settings from,
       "duplicate": copy ALL of base's target settings (not just shareable ones),
       "share_with": project id whose folder (clone + Library) to build in, or "",
       "force": build in a shared folder despite a Unity version mismatch}
    A second target on the same branch sharing the folder costs no disk and
    no branch switch: dev / release / quest variants of one checkout.
    Without share_with it gets its own clone (the usual onboarding). Sharing
    is only offered between projects with the same Unity build target (iOS vs
    Android — Quest is Android) — anything else re-imports the whole Library
    on every switch."""
    _check_token(x_build_token)
    g = GROUPS.get(group_id)
    if not g:
        raise HTTPException(status_code=404, detail="no such group")
    body = await _json_body(request)
    name = str(body.get("name") or "").strip()
    branch = str(body.get("branch") or "").strip()
    platform = _check_platform(body.get("platform") or "ios")
    if not name or not branch:
        raise HTTPException(status_code=400, detail="name and branch required")
    if any(p.name.lower() == name.lower() for p in reg.list()):
        raise HTTPException(status_code=400, detail=f"there's already a project named {name!r}")
    base = str(body.get("base") or "")
    share = str(body.get("share_with") or "")
    if not share:
        # Own clone: the normal onboarding, in this group.
        req = {"name": name, "repo_url": g["repo_url"], "branch": branch, "platform": platform,
               "group_id": group_id, "base": base, "duplicate": bool(body.get("duplicate"))}
        class _R:                                   # api_clone reads request.json()
            async def json(self_inner):
                return req
        return await api_clone(_R(), x_build_token)
    sp = reg.get(share)
    if not sp or sp.group != group_id or not sp.ready:
        raise HTTPException(status_code=400, detail="share_with must be a ready project of this group")
    if (sp.platform or "ios") != platform:
        raise HTTPException(status_code=400, detail=(
            f"{sp.name} builds for {PLATFORM_LABELS.get(sp.platform or 'ios')}; sharing its folder with a "
            f"{PLATFORM_LABELS.get(platform)} branch re-imports the whole Library on every switch. "
            "Give it its own clone instead."))
    if folder_busy(sp):
        raise HTTPException(status_code=409, detail=f"{sp.name} is building — try again when it's done")
    ver, err = await _branch_unity_version(sp.local_path, branch)
    if err:
        raise HTTPException(status_code=400, detail=err)
    if sp.unity_version and ver != sp.unity_version and not body.get("force"):
        raise HTTPException(status_code=409, detail=(
            f"{branch} is on Unity {ver} but {sp.name} is on {sp.unity_version}: sharing the folder would "
            "upgrade / downgrade the whole Library on every switch. Send force to do it anyway."))
    proj = reg.add(Project(id=Registry.new_id(), name=name, repo_url=sp.repo_url, branch=branch,
                           local_path=sp.local_path, platform=platform, unity_version=ver,
                           build_script_installed=True))
    proj = _assign_group(proj.id, group_id, base or sp.id, bool(body.get("duplicate")) and bool(base))
    schedule_repo_status(proj.id, force=True)
    return proj.public()


@app.get("/api/launch-profiles")
async def api_launch_profiles():
    """The shared launch-profile library."""
    return {"profiles": LAUNCH_PROFILES.all()}


@app.put("/api/launch-profiles")
async def api_set_launch_profiles(request: Request, x_build_token: str = Header(default="")):
    """Replace the whole shared library: {"profiles": [{"name", "args"}]}.
    Project defaults that pointed at a removed profile are cleared."""
    _check_token(x_build_token)
    body = await _json_body(request)
    profiles = _clean_profiles(body.get("profiles"))
    try:
        LAUNCH_PROFILES.replace(profiles)
    except RegistryWriteError as e:
        raise HTTPException(status_code=500, detail=str(e))
    names = {x["name"] for x in profiles}
    for p in reg.list():
        upd = {}
        if p.default_launch_profile and p.default_launch_profile not in names:
            upd["default_launch_profile"] = ""
        dl = p.default_launches or {}
        if any(v and v not in names for v in dl.values()):
            upd["default_launches"] = {k: v for k, v in dl.items() if not v or v in names}
        if upd:
            reg.update(p.id, **upd)
    for g in GROUPS.all():
        st = g.get("settings") or {}
        if st.get("default_launch_profile") and st["default_launch_profile"] not in names:
            GROUPS.update(g["id"], settings={**st, "default_launch_profile": ""})
    return {"profiles": profiles}


def _import_peer_profile(shared: list, peer_lp: dict, node_id: str, node_name: str) -> tuple:
    """Where a paired machine's profile lands in this machine's list.
    Returns (local profile, created). Already copied from there = that copy
    (left as it is: updating is the page's call). Same name and settings here =
    that profile, now remembering where it also lives. Same name, different
    settings = a new "<name> (<machine>)"."""
    name = peer_lp["name"]
    for x in shared:
        src = x.get("source") or {}
        if src.get("node_id") == node_id and src.get("name") == name:
            return x, False
    src = clean_profile_source({**peer_lp, "node_id": node_id, "node": node_name, "copied_at": time.time()})
    same = lambda x: x["args"] == peer_lp["args"] and x["keep_awake_minutes"] == peer_lp["keep_awake_minutes"]
    have = next((x for x in shared if x["name"] == name), None)
    if have and same(have):
        if not have.get("source"):
            have["source"] = src
        return have, False
    taken = {x["name"] for x in shared}
    new_name, n = name, 1
    while new_name in taken:
        n += 1
        new_name = f"{name} ({node_name or 'other machine'})" + (f" {n - 1}" if n > 2 else "")
        new_name = new_name[:80]
    lp = clean_profile({**peer_lp, "name": new_name, "source": src})
    shared.append(lp)
    return lp, True


@app.post("/api/launch-profiles/import")
async def api_import_launch_profile(request: Request, x_build_token: str = Header(default="")):
    """Copy a paired machine's launch profile into this machine's library:
    {"node_id", "name"}. The profile is read from that machine now, so a
    plan here keeps working (its own copy) when that machine is off later.
    Returns {"profile": the local profile, "created", "profiles": the library}."""
    _check_token(x_build_token)
    body = await _json_body(request)
    node_id, name = str(body.get("node_id") or ""), str(body.get("name") or "")
    if not node_id or not name:
        raise HTTPException(status_code=400, detail="node_id and name are required")
    try:
        peer = PEERS.get(node_id)
        r = await PEERS.call(node_id, "GET", "/api/launch-profiles")
    except peersmod.PeerError as e:
        raise _peer_http(e)
    theirs = next((x for x in (r or {}).get("profiles") or [] if isinstance(x, dict) and x.get("name") == name), None)
    if not theirs:
        raise HTTPException(status_code=404, detail=f"{peer.get('name') or 'that machine'} has no launch profile named {name!r}")
    theirs = clean_profile({"name": name, "args": _clean_launch_args(theirs.get("args")),
                            "keep_awake_minutes": _clean_awake(theirs.get("keep_awake_minutes"))})
    with LAUNCH_PROFILES._lock:
        shared = LAUNCH_PROFILES.all()
        lp, created = _import_peer_profile(shared, theirs, node_id, str(peer.get("name") or ""))
        try:
            LAUNCH_PROFILES._write(shared)
        except RegistryWriteError as e:
            raise HTTPException(status_code=500, detail=str(e))
    return {"profile": lp, "created": created, "profiles": shared}


@app.get("/api/projects/{project_id}/branches")
async def api_branches(project_id: str, x_build_token: str = Header(default="")):
    """List remote branches via git ls-remote, so the UI can offer a dropdown."""
    _check_token(x_build_token)
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    try:
        out = subprocess.run(
            ["git", "ls-remote", "--heads", proj.repo_url],
            capture_output=True, text=True, timeout=20,
            cwd=proj.local_path or None,
        )
    except Exception as e:
        return {"branches": [], "error": str(e)}
    if out.returncode != 0:
        return {"branches": [], "error": out.stderr.strip() or "git ls-remote failed"}
    branches = []
    for line in out.stdout.splitlines():
        # "<sha>\trefs/heads/<branch>"
        if "refs/heads/" in line:
            branches.append(line.split("refs/heads/", 1)[1].strip())
    return {"branches": sorted(set(branches))}


@app.post("/api/projects/{project_id}/verify")
async def api_verify(project_id: str, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    _require_ready(proj)
    try:
        info = onboarding.verify_project(Path(proj.local_path))
    except onboarding.OnboardError as e:
        raise HTTPException(status_code=400, detail=str(e))
    proj = reg.update(project_id, **{k: info[k] for k in
                      ("unity_version", "build_script_installed")})
    return proj.public()


@app.delete("/api/projects/{project_id}")
async def api_delete(project_id: str, delete_files: bool = Query(default=False),
                     background: bool = Query(default=False),
                     x_build_token: str = Header(default="")):
    """background=1 with delete_files: the target goes at once; its clone is
    moved aside and deleted by a background job (the answer carries "job")."""
    _check_token(x_build_token)
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    # Stop an in-flight clone first (kills git) so it can't recreate files or
    # write the record back after we remove it.
    task = ONBOARD_TASKS.pop(project_id, None)
    if task and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    kept = ""
    job = None
    if delete_files and proj.local_path:
        sharers = folder_sharers(proj)
        if sharers:
            # A shared clone stays while another project builds in it.
            kept = "files kept — " + ", ".join(o.name for o in sharers) + (" still uses" if len(sharers) == 1 else " still use") + " this folder"
        elif background:
            doomed = _stage_clone_removal(Path(proj.local_path))
            if doomed is not None:
                async def work(job: jobsmod.Job) -> dict:
                    job.progress(message=f"Deleting {proj.local_path}…")
                    await asyncio.to_thread(shutil.rmtree, doomed, True)
                    job.progress(message=f"Deleted the clone of {proj.name}.")
                    return {"removed": True}
                job = JOBS.start("project-delete", f"Delete {proj.name}'s files", work)
        else:
            # Only delete clones we made under builds_root — never an adopted path elsewhere.
            _remove_clone_dir(Path(proj.local_path))
    reg.remove(project_id)
    try:
        _onboard_log(project_id).unlink()
    except OSError:
        pass
    return {"removed": True, "note": kept, **({"job": job.public()} if job else {})}


# --------------------------------------------------------------------------- #
# Device inventory API
# --------------------------------------------------------------------------- #


@app.get("/api/devices")
async def api_devices(refresh: bool = Query(default=False)):
    """Every known device with live state. Scans adb + devicectl (cached a few
    seconds, so the UI can poll); refresh=1 forces a fresh scan."""
    devs = await DEVICES.scan(max_age=0 if refresh else 5)
    devs = [{**d, "hold": POWER.info(d["id"])} for d in devs]
    return {"devices": devs, "errors": DEVICES.last_errors,
            "kinds": devmod.KIND_LABEL, "platform_kinds": devmod.PLATFORM_KINDS,
            "virtual": VIRTUAL.capacity()}


@app.get("/api/projects/{project_id}/devices")
async def api_project_devices(project_id: str, refresh: bool = Query(default=False)):
    """Devices this project can deploy to (platform + target_kinds), online
    first, with the project's defaults flagged — feeds the UI's device picker."""
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    devs = await DEVICES.scan(max_age=0 if refresh else 5)
    defaults = set(default_device_ids(proj))
    out = [{**d, "default": d["id"] in defaults} for d in devs if is_compatible(proj, d)]
    hidden = sum(1 for d in devs if not is_compatible(proj, d))
    return {"devices": out, "allowed_kinds": allowed_kinds(proj),
            "incompatible_count": hidden, "errors": DEVICES.last_errors}


@app.patch("/api/devices/{dev_id}")
async def api_device_rename(dev_id: str, request: Request, x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    body = await _json_body(request)
    d = DEVICES.rename(dev_id, str(body.get("name", "")))
    if not d:
        raise HTTPException(status_code=404, detail="no such device")
    return d


@app.delete("/api/devices/{dev_id}")
async def api_device_forget(dev_id: str, x_build_token: str = Header(default="")):
    """Forget a device (it reappears on the next scan if still attached).
    Also drops it from every project's default targets."""
    _check_token(x_build_token)
    if not DEVICES.forget(dev_id):
        raise HTTPException(status_code=404, detail="no such device")
    POWER.forget(dev_id)
    LAUNCH_PLANS.drop_device(dev_id)
    GROUPS.drop_device(dev_id)
    for p in reg.list():
        if dev_id in (p.deploy_devices or []):
            reg.update(p.id, deploy_devices=[x for x in p.deploy_devices if x != dev_id])
    return {"removed": True}


@app.get("/api/devices/{dev_id}/power")
async def api_device_power(dev_id: str):
    """Live screen / lock / battery state plus the device's stay-awake hold."""
    await DEVICES.scan(max_age=5)
    d = DEVICES.get(dev_id)
    if not d:
        raise HTTPException(status_code=404, detail="no such device")
    return {"device": {**d, "hold": POWER.info(dev_id)}, "live": await POWER.status(d),
            "max_minutes": devicepower.MAX_MINUTES}


@app.post("/api/devices/{dev_id}/power")
async def api_device_power_action(dev_id: str, request: Request, x_build_token: str = Header(default="")):
    """{"action": "wake"} | {"action": "stay_awake", "minutes": N (0 = until idle)}
    | {"action": "idle"}. Android / Quest only."""
    _check_token(x_build_token)
    body = await _json_body(request)
    action = body.get("action")
    await DEVICES.scan(max_age=5)
    d = DEVICES.get(dev_id)
    if not d:
        raise HTTPException(status_code=404, detail="no such device")
    if d.get("kind") in devmod.VIRTUAL_KINDS:
        raise HTTPException(status_code=400, detail="simulators / emulators: use Boot / Shut down")
    if d.get("platform") != "android":
        raise HTTPException(status_code=400, detail="iOS devices can't be woken or held awake "
                            "from the Mac — set Auto-Lock to Never on the device instead")
    try:
        if action == "wake":
            await POWER.wake(d)
        elif action == "stay_awake":
            m = body.get("minutes", 60)
            if isinstance(m, bool) or not isinstance(m, int):
                raise ValueError("minutes must be a whole number (0 = until Idle)")
            await POWER.hold(d, m)
        elif action == "idle":
            await POWER.idle(dev_id)
        else:
            raise ValueError("action must be wake, stay_awake or idle")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    d = DEVICES.get(dev_id)
    return {"device": {**d, "hold": POWER.info(dev_id)}, "live": await POWER.status(d)}


def _check_address(addr: str) -> str:
    addr = (addr or "").strip()
    if not devmod.ADDRESS_RE.match(addr):
        raise HTTPException(status_code=400, detail="address must look like 192.168.1.20:5555")
    return addr


@app.post("/api/devices/connect")
async def api_device_connect(request: Request, x_build_token: str = Header(default="")):
    """`adb connect ip:port` — for a headset already in tcpip mode, or one
    that's paired for Wireless Debugging but not advertising over mDNS."""
    _check_token(x_build_token)
    addr = _check_address((await _json_body(request)).get("address", ""))
    rc, out = await devmod._run([_adb_path(), "connect", addr], timeout=10)
    devs = await DEVICES.scan(max_age=0)
    ok = rc == 0 and ("connected" in out and "fail" not in out.lower())
    return {"ok": ok, "output": out.strip(), "devices": devs}


@app.post("/api/devices/pair")
async def api_device_pair(request: Request, x_build_token: str = Header(default="")):
    """`adb pair ip:port code` — one-time Wireless Debugging pairing. On the
    headset/phone: Developer options → Wireless debugging → Pair device with
    pairing code shows the address (its port is the PAIRING port, not the
    connect port) and a 6-digit code. After this, the device is found by mDNS
    and reconnected automatically on every scan, even after reboots."""
    _check_token(x_build_token)
    body = await _json_body(request)
    addr = _check_address(body.get("address", ""))
    code = str(body.get("code", "")).strip()
    if not code.isdigit() or not 4 <= len(code) <= 10:
        raise HTTPException(status_code=400, detail="pairing code is the 6 digits shown on the device")
    rc, out = await devmod._run([_adb_path(), "pair", addr, code], timeout=20)
    ok = rc == 0 and "Successfully paired" in out
    devs = await DEVICES.scan(max_age=0) if ok else DEVICES.list()
    return {"ok": ok, "output": out.strip(), "devices": devs}


# --------------------------------------------------------------------------- #
# Simulators / emulators (app/virtual.py)
# --------------------------------------------------------------------------- #


def _virtual_or_404(dev_id: str) -> dict:
    d = DEVICES.get(dev_id)
    if not d or d.get("kind") not in devmod.VIRTUAL_KINDS:
        raise HTTPException(status_code=404, detail="no such simulator / emulator")
    return d


@app.get("/api/virtual")
async def api_virtual():
    """What can be created (iOS device types x runtimes, Android system images
    x hardware profiles), where they're stored, and the boot slots."""
    opts = await asyncio.to_thread(VIRTUAL.options)
    await VIRTUAL.list()
    # Windows clients: copies of this machine's own Windows builds (app/winlocal.py).
    opts = {**opts, "windows": {"available": winlocal.IS_WINDOWS, "desktop": winlocal.has_desktop(),
                                "count": len(WIN_CLIENTS.list()), "max": winlocal.MAX_CLIENTS,
                                "host": _win_host_name()}}
    return {"options": opts, "capacity": VIRTUAL.capacity(),
            "idle_minutes": VIRTUAL.cfg.idle_minutes}


@app.post("/api/virtual")
async def api_virtual_create(request: Request, x_build_token: str = Header(default="")):
    """{"platform": "ios", "name", "device_type", "runtime", "count"} or
    {"platform": "android", "name", "image", "profile", "count"}. count > 1
    makes numbered copies ("iPhone 16 2", "Pixel_7_2")."""
    _check_token(x_build_token)
    body = await _json_body(request)
    plat = body.get("platform")
    name = str(body.get("name") or "").strip()
    try:
        count = max(1, min(8, int(body.get("count") or 1)))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="count must be 1 to 8")
    made, errors = [], []
    for i in range(count):
        n = name if i == 0 else (f"{name} {i + 1}" if plat in ("ios", "windows") else f"{name}_{i + 1}")
        try:
            if plat == "ios":
                made.append(await VIRTUAL.create_sim(n, str(body.get("device_type") or ""),
                                                     str(body.get("runtime") or "")))
            elif plat == "android":
                made.append(await VIRTUAL.create_avd(n, str(body.get("image") or ""),
                                                     str(body.get("profile") or "")))
            elif plat == "windows":
                if not winlocal.IS_WINDOWS:
                    raise virtmod.VirtualError("Windows clients run on a Windows build machine")
                try:
                    rec = WIN_CLIENTS.add(n if name else "")
                except ValueError as e:
                    raise virtmod.VirtualError(str(e))
                made.append(rec["id"])
            else:
                raise virtmod.VirtualError("platform must be ios, android or windows")
        except virtmod.VirtualError as e:
            errors.append(f"{n}: {e}")
            break
    await DEVICES.scan(max_age=0)
    if errors and not made:
        raise HTTPException(status_code=400, detail=errors[0])
    return {"created": made, "errors": errors, "devices": DEVICES.list()}


@app.post("/api/devices/{dev_id}/virtual")
async def api_virtual_action(dev_id: str, request: Request, x_build_token: str = Header(default="")):
    """{"action": "boot" | "shutdown" | "erase", "force": false}. Boot from here
    doesn't wait for a slot: it fails if the cap is reached. Shut down / erase
    refuse while a launch run uses the device, unless force."""
    _check_token(x_build_token)
    _virtual_or_404(dev_id)
    body = await _json_body(request)
    action = body.get("action")
    busy = LAUNCH_RUNS.busy_devices()
    if action in ("shutdown", "erase") and dev_id in busy:
        if not body.get("force"):
            raise HTTPException(status_code=409, detail=f"in use by launch run “{busy[dev_id]}”")
        # force: end that run's hold on it first (app stopped, log closed).
        await LAUNCH_RUNS.release_devices([dev_id], f"{action} from the device panel")
    try:
        if action == "boot":
            await VIRTUAL.boot(dev_id, "manual", wait=False)
            msg = "booted"
        elif action == "shutdown":
            msg = await VIRTUAL.shutdown(dev_id)
        elif action == "erase":
            msg = await VIRTUAL.erase(dev_id)
        else:
            raise HTTPException(status_code=400, detail="action must be boot, shutdown or erase")
    except virtmod.VirtualError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await DEVICES.scan(max_age=0)
    return {"message": msg, "device": DEVICES.get(dev_id), "capacity": VIRTUAL.capacity()}


@app.delete("/api/virtual/{dev_id}")
async def api_virtual_delete(dev_id: str, x_build_token: str = Header(default="")):
    """Delete a simulator / emulator and its data, and forget it everywhere."""
    _check_token(x_build_token)
    d = DEVICES.get(dev_id)
    win = bool(d and d.get("kind") == winlocal.KIND) or (not d and dev_id.startswith(winlocal.PREFIX))
    if not win:
        _virtual_or_404(dev_id)
    busy = LAUNCH_RUNS.busy_devices()
    if dev_id in busy:
        raise HTTPException(status_code=409, detail=f"in use by launch run “{busy[dev_id]}” — stop it first")
    if win:
        if not WIN_CLIENTS.remove(dev_id) and not d:
            raise HTTPException(status_code=404, detail="no such Windows client")
    else:
        try:
            await VIRTUAL.delete(dev_id)
        except virtmod.VirtualError as e:
            raise HTTPException(status_code=409, detail=str(e))
    DEVICES.forget(dev_id)
    LAUNCH_PLANS.drop_device(dev_id)
    GROUPS.drop_device(dev_id)
    for p in reg.list():
        changes = {}
        if dev_id in (p.deploy_devices or []):
            changes["deploy_devices"] = [x for x in p.deploy_devices if x != dev_id]
        if dev_id in (p.default_launches or {}):
            changes["default_launches"] = {k: v for k, v in p.default_launches.items() if k != dev_id}
        if changes:
            reg.update(p.id, **changes)
    return {"removed": True}


_SHOT_LOCKS: dict = {}


async def _android_screenshot(d: dict) -> bytes:
    """PNG of a physical Android device's (or Quest's) screen via adb. One at a
    time per device, so several viewers don't pile work onto an old phone."""
    if not d.get("online") or not d.get("transport"):
        raise HTTPException(status_code=409, detail="device is offline")
    lock = _SHOT_LOCKS.setdefault(d["id"], asyncio.Lock())
    async with lock:
        try:
            r = await asyncio.to_thread(subprocess.run, [_adb_path(), "-s", d["transport"], "exec-out",
                                                         "screencap", "-p"], capture_output=True, timeout=20)
        except Exception as e:
            raise HTTPException(status_code=409, detail=f"screenshot failed: {e!r}"[:200])
    if r.returncode != 0 or not r.stdout.startswith(b"\x89PNG"):
        raise HTTPException(status_code=409, detail="screenshot failed: "
                            + (r.stderr.decode(errors="replace").strip() or "no image (screen off or locked?)")[:200])
    return r.stdout


async def _win_screenshot(dev_id: str) -> bytes:
    """A Windows client's window, grabbed from the desktop with ffmpeg: only
    while it's running in a launch run (that's where its window is known)."""
    ent = next((e for r in LAUNCH_RUNS.active.values() for e in r["entries"]
                if e["device"] == dev_id and e["state"] == "running"), None)
    if not ent:
        raise HTTPException(status_code=409, detail="not running in a launch run")
    rect = (await asyncio.to_thread(winlocal.client_rect, ent["hwnd"]) if ent.get("hwnd") else None) \
        or tuple(ent.get("rec_rect") or ())
    ff = winlocal.ffmpeg_path(str(CFG.get("ffmpeg_path") or ""))
    if not rect:
        raise HTTPException(status_code=409, detail="this client has no window")
    if not ff:
        raise HTTPException(status_code=409, detail="ffmpeg isn't installed (winget install Gyan.FFmpeg)")
    try:
        p = await asyncio.create_subprocess_exec(*winlocal.screenshot_cmd(ff, rect),
                                                 stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.PIPE, **hproc.group_kwargs())
        out, err = await asyncio.wait_for(p.communicate(), timeout=15)
    except (OSError, asyncio.TimeoutError) as e:
        raise HTTPException(status_code=409, detail=f"screen grab failed: {e!r}")
    if p.returncode != 0 or not out:
        raise HTTPException(status_code=409, detail=f"screen grab failed: {(err or b'').decode(errors='replace')[:200]}")
    return out


@app.get("/api/devices/{dev_id}/screenshot")
async def api_virtual_screenshot(dev_id: str, display: str = ""):
    """PNG of a device's screen: a booted simulator / emulator (they run
    headless), or a physical Android device / Quest over adb. Physical iOS
    devices can't be captured. Multi-display simulators: display= picks the
    screen; the response headers X-Displays (JSON [[id, label], …]) and
    X-Display say which exist / was shot."""
    from fastapi import Response
    d = DEVICES.get(dev_id)
    if d and d.get("kind") == winlocal.KIND:
        return Response(content=await _win_screenshot(dev_id), media_type="image/png",
                        headers={"Cache-Control": "no-store", "X-Display": "", "X-Displays": "[]"})
    if d and d.get("kind") not in devmod.VIRTUAL_KINDS:
        if d.get("platform") != "android":
            raise HTTPException(status_code=409, detail="live screens aren't available for physical iOS devices")
        return Response(content=await _android_screenshot(d), media_type="image/png",
                        headers={"Cache-Control": "no-store", "X-Display": "", "X-Displays": "[]"})
    _virtual_or_404(dev_id)
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".png", prefix="ubs-shot-")
    os.close(fd)
    try:
        shot = await VIRTUAL.screenshot(dev_id, Path(tmp), display)
        data = Path(tmp).read_bytes()
    except virtmod.VirtualError as e:
        raise HTTPException(status_code=409, detail=str(e))
    finally:
        Path(tmp).unlink(missing_ok=True)
    from fastapi import Response
    return Response(content=data, media_type="image/png",
                    headers={"Cache-Control": "no-store", "X-Display": shot or "",
                             "X-Displays": json.dumps(VIRTUAL.displays(dev_id))})


# --------------------------------------------------------------------------- #
# Device panel: activity + the server's apps on a device (app/deviceapps.py)
# --------------------------------------------------------------------------- #

_APPS_LOCKS: dict = {}
_APPS_CACHE: dict = {}          # dev id -> (time, snapshot)
_APPS_CACHE_S = 4.0


def _build_num(b: Build) -> Optional[int]:
    s = str(b.build_number or "").strip()
    return int(s) if s.isdigit() else None


def _targets_device(b: Build, dev_id: str) -> bool:
    """Was / is this build putting its artifact on dev_id?"""
    if not b.deploy:
        return False
    if dev_id in (b.deployed_to or []) or dev_id in (b.virtual_targets or []):
        return True
    if b.state == "queued" and not b.deployed_to:
        # Not resolved yet: the picked devices, else the project's defaults.
        if b.devices:
            return dev_id in b.devices
        p = reg.get(b.project_id)
        return bool(p) and dev_id in default_device_ids(p)
    return False


def _tracked_apps(d: dict) -> list[dict]:
    """The apps this server builds for this device: one per bundle id, with the
    targets (projects) that ship it."""
    groups: dict = {}
    for p in reg.list():
        if not p.bundle_id or p.onboard_state or not is_compatible(p, d):
            continue
        if not deviceapps.valid_bundle(p.bundle_id):
            continue
        groups.setdefault(p.bundle_id, []).append(p)
    return [{"bundle_id": b, "projects": ps} for b, ps in groups.items()]


def _compare_builds(d: dict, projs: list, inst: dict) -> dict:
    """Where the installed copy sits among this server's builds of the app:
    the matching build, the newest one, how many newer ones there are, and
    the last time this server pushed the app to this device."""
    pids = {p.id for p in projs}
    sim = d.get("kind") == "ios-sim"
    ios = d.get("platform") == "ios"
    cands = [b for b in HISTORY if b.project_id in pids and _is_real_build(b) and b.state == "success"
             and (not ios or bool(b.sim) == sim)]
    numbered = [b for b in cands if _build_num(b) is not None]
    latest = max(numbered, key=_build_num) if numbered else (cands[0] if cands else None)
    latest_inst = None
    for p in projs:
        b = latest_installable_build(p, sim=sim)
        if b and (latest_inst is None or (_build_num(b) or 0) > (_build_num(latest_inst) or 0)):
            latest_inst = b

    def brief(b: Optional[Build]) -> Optional[dict]:
        if not b:
            return None
        pb = b.public()
        return {"id": b.id, "project_id": b.project_id, "project_name": pb.get("project_name"),
                "version_label": pb.get("version_label") or "", "build_number": b.build_number,
                "version": b.version, "commit_short": pb.get("commit_short"),
                "branch": b.branch, "created_at": b.created_at, "finished_at": b.finished_at,
                "state": b.state, "source": b.source}

    res: dict = {"latest": brief(latest), "latest_installable": brief(latest_inst),
                 "match": None, "behind": None, "status": "unknown"}
    code = str(inst.get("build") or "").strip()
    if inst.get("installed") is False:
        res["status"] = "not_installed"
    elif inst.get("installed") and code.isdigit():
        n = int(code)
        match = next((b for b in cands if _build_num(b) == n), None)
        res["match"] = brief(match)
        newer = {_build_num(b) for b in numbered if _build_num(b) > n}
        res["behind"] = len(newer)
        if not numbered:
            res["status"] = "no_builds"
        elif newer:
            res["status"] = "behind"
        elif n > _build_num(latest):
            res["status"] = "ahead"          # e.g. built elsewhere / TestFlight
        else:
            res["status"] = "latest"

    # The last time this server put the app on this device (build + deploy,
    # Install, Simulator deploy), finished or still going.
    last = None
    active = [b for b in ([CURRENT, _REATTACH] + list(QUEUE)) if b]
    for b in active + list(HISTORY):
        if b.project_id in pids and _targets_device(b, d["id"]):
            last = b
            break
    lp = brief(last)
    if lp:
        lp["in_progress"] = last.state in ("queued", "running")
        if (last.state == "success" and inst.get("installed") and code
                and last.build_number and str(last.build_number) != code):
            lp["mismatch"] = True        # pushed X, device has Y: install didn't take
    res["last_push"] = lp
    # What "behind" means to a person: commits, not build numbers. Several
    # builds can share one commit (rebuilds, a dev + release target of the same
    # bundle id), so N builds newer is often far fewer commits. Distinct
    # commits among the newer builds is the cheap answer; _add_commits_behind
    # replaces it with a git count from the installed build's commit when the
    # clone has both commits.
    if res["status"] == "behind" and code.isdigit():
        n = int(code)
        shas = {b.commit_sha for b in numbered if _build_num(b) > n and b.commit_sha}
        if match and match.commit_sha:
            shas.discard(match.commit_sha)
        res["behind_commits"] = len(shas)
        res["behind_commits_exact"] = False
    return res


_COMMITS_CACHE: dict = {}       # (cwd, old, new) -> count; commits never change


async def _add_commits_behind(app_row: dict) -> None:
    """Replace the estimate with `git rev-list --count installed..latest` in the
    clone of the installed build's target (no merges: a re-synced branch with
    the same content shouldn't read as behind)."""
    m, latest = app_row.get("match"), app_row.get("latest")
    if app_row.get("status") != "behind" or not m or not latest:
        return
    old, new = _history_build(m["id"]), _history_build(latest["id"])
    if not old or not new or not old.commit_sha or not new.commit_sha:
        return
    if old.commit_sha == new.commit_sha:
        app_row["behind_commits"], app_row["behind_commits_exact"] = 0, True
        return
    p = reg.get(old.project_id) or reg.get(new.project_id)
    if not p or not p.local_path or not Path(p.local_path).expanduser().is_dir():
        return
    key = (p.local_path, old.commit_sha, new.commit_sha)
    if key not in _COMMITS_CACHE:
        n = await repostatus._count(str(Path(p.local_path).expanduser()), f"{old.commit_sha}..{new.commit_sha}",
                             no_merges=True)
        if n is None:
            return
        _COMMITS_CACHE[key] = n
    app_row["behind_commits"], app_row["behind_commits_exact"] = _COMMITS_CACHE[key], True


def _history_build(build_id: str) -> Optional[Build]:
    return next((b for b in HISTORY if b.id == build_id), None)


def _device_activity(dev_id: str) -> list[dict]:
    """What the server itself is doing with this device right now."""
    out = []
    for b in [x for x in ([CURRENT, _REATTACH] + list(QUEUE)) if x]:
        if _targets_device(b, dev_id):
            pb = b.public()
            out.append({"kind": "build", "state": b.state, "link": f"#build={b.id}",
                        "text": f"{pb.get('kind_label') or 'build'} · {pb.get('project_name')}"
                                + (f" {pb.get('version_label')}" if pb.get("version_label") else "")})
    for r in list(LAUNCH_RUNS.active.values()):
        for e in r.get("entries") or []:
            if e.get("device") == dev_id and e.get("state") in launchruns.ACTIVE_ENTRY:
                out.append({"kind": "run", "state": e.get("state"), "link": f"#run={r['id']}",
                            "run_id": r["id"], "idx": e.get("idx"), "project_id": e.get("project_id"),
                            "text": f"{r.get('name') or 'launch run'}"
                                    + (f" — {e['note']}" if e.get("note") else "")})
    return out


async def _device_apps(d: dict, force: bool = False) -> dict:
    dev_id = d["id"]
    lock = _APPS_LOCKS.setdefault(dev_id, asyncio.Lock())
    async with lock:
        hit = _APPS_CACHE.get(dev_id)
        if hit and not force and time.time() - hit[0] < _APPS_CACHE_S:
            return hit[1]
        tracked = _tracked_apps(d)
        transport = _live_transport(dev_id) if d.get("online") or d.get("booted") else ""
        snap = await deviceapps.snapshot(d, transport, _adb_path(), str(VIRTUAL.cfg.sim_set),
                                         [t["bundle_id"] for t in tracked])
        apps = []
        for t in tracked:
            inst = snap["apps"].get(t["bundle_id"]) or {"installed": None}
            apps.append({"bundle_id": t["bundle_id"],
                         "projects": [{"id": p.id, "name": p.name} for p in t["projects"]],
                         **inst, **_compare_builds(d, t["projects"], inst)})
        for a in apps:
            try:
                await _add_commits_behind(a)
            except Exception:
                pass                    # the estimate stays
        lock_state = ""
        if transport and d.get("platform") == "ios" and d.get("kind") not in devmod.VIRTUAL_KINDS:
            lock_state = await launchruns.ios_lock_state(transport)
        res = {"online": bool(transport), "foreground": snap["foreground"],
               "can_foreground": snap["can_foreground"], "running_apps": snap["running_apps"][:12],
               "apps": apps, "notes": snap["notes"], "lock": lock_state, "checked_at": time.time()}
        _APPS_CACHE[dev_id] = (time.time(), res)
        return res


@app.get("/api/devices/{dev_id}/apps")
async def api_device_apps(dev_id: str, refresh: bool = Query(default=False)):
    """The device panel's Activity + Apps sections: foreground app (Android),
    running apps, each tracked app's installed version compared with this
    server's builds, and what the server is doing with the device."""
    await DEVICES.scan(max_age=5)
    d = DEVICES.get(dev_id)
    if not d:
        raise HTTPException(status_code=404, detail="no such device")
    res = await _device_apps(d, force=refresh)
    return {**res, "activity": _device_activity(dev_id)}


@app.post("/api/devices/{dev_id}/apps")
async def api_device_app_action(dev_id: str, request: Request, x_build_token: str = Header(default="")):
    """{"bundle_id": "...", "action": "open" | "close" | "uninstall"} — only for
    apps this server builds for the device. Uninstall wipes the app's data."""
    _check_token(x_build_token)
    body = await _json_body(request)
    bundle, what = str(body.get("bundle_id") or ""), str(body.get("action") or "")
    await DEVICES.scan(max_age=5)
    d = DEVICES.get(dev_id)
    if not d:
        raise HTTPException(status_code=404, detail="no such device")
    if bundle not in {t["bundle_id"] for t in _tracked_apps(d)}:
        raise HTTPException(status_code=400, detail="not an app this server builds for this device")
    transport = _live_transport(dev_id) if d.get("online") or d.get("booted") else ""
    if not transport:
        raise HTTPException(status_code=409, detail="device is offline" + (" (boot it first)" if d.get("kind") in devmod.VIRTUAL_KINDS else ""))
    if what == "open" and d.get("platform") == "android" and d.get("kind") not in devmod.VIRTUAL_KINDS:
        try:
            await POWER.wake(d)      # an app opened behind the lock screen stays paused
        except Exception:
            pass
    try:
        msg = await deviceapps.action(d, transport, _adb_path(), str(VIRTUAL.cfg.sim_set), bundle, what)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=f"{what} failed: {e}")
    if what in ("open", "close"):
        await asyncio.sleep(1.0)     # let the process list catch up
    res = await _device_apps(d, force=True)
    return {"message": msg, **res, "activity": _device_activity(dev_id)}


async def _log_target(proj: Project, device: str) -> str:
    """The adb serial / UDID to read logs from: the picked device, else the
    project's single online default. 4xx with a readable reason otherwise."""
    if device:
        d = DEVICES.get(device)
        if not d or not is_compatible(proj, d):
            raise HTTPException(status_code=400, detail="that device isn't a target for this project")
    else:
        ids = default_device_ids(proj)
        if not ids:
            raise HTTPException(status_code=404, detail="no device picked and no default target set")
        await DEVICES.scan()
        online = [DEVICES.get(x) for x in ids]
        online = [d for d in online if d and d.get("online")]
        if not online:
            # Legacy raw serial the inventory doesn't know: use it as before.
            if proj.device_udid and not DEVICES.find(proj.device_udid):
                return proj.device_udid
            raise HTTPException(status_code=409, detail="none of this project's target devices are online")
        d = online[0]
    await DEVICES.scan()
    d = DEVICES.get(d["id"]) or d
    return d.get("transport") or d.get("udid") or d["id"]


# --------------------------------------------------------------------------- #
# Server-side directory browser (folder picker over the MINI's filesystem)
# --------------------------------------------------------------------------- #


@app.get("/api/browse")
async def api_browse(path: str = Query(default=""), x_build_token: str = Header(default="")):
    _check_token(x_build_token)
    root = BROWSE_ROOT.resolve()
    target = (root if not path else Path(path)).resolve()
    # Never escape the sandbox root.
    if not str(target).startswith(str(root)):
        target = root
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="not a directory")
    entries = []
    try:
        for child in sorted(target.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_dir():
                is_unity = (child / "ProjectSettings" / "ProjectVersion.txt").exists()
                entries.append({"name": child.name, "path": str(child),
                                "is_unity_project": is_unity})
    except PermissionError:
        raise HTTPException(status_code=403, detail="permission denied")
    parent = str(target.parent) if target != root else None
    return {"root": str(root), "path": str(target), "parent": parent, "entries": entries}


# --------------------------------------------------------------------------- #
# Builds
# --------------------------------------------------------------------------- #


@app.post("/build/{project_id}")
async def trigger_build(project_id: str, request: Request, x_build_token: str = Header(default=""),
                        deploy: Optional[bool] = Query(default=None)):
    _check_token(x_build_token)
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    _require_ready(proj)
    why = host_block(proj) or release_block(proj)
    if why:
        raise HTTPException(status_code=400, detail=why)
    do_deploy = True if deploy is None else deploy
    # Optional body {"devices": [...]} — "Build to…" in the UI. Omitted = defaults.
    body = await _json_body(request)
    devs = validate_device_ids(proj, body.get("devices"))
    check_sim_mix(proj, devs)
    # {"simulator": true} builds for the Simulator without picking one.
    sim = True if body.get("simulator") is True and (proj.platform or "ios") == "ios" else None
    if sim and devs and not sim_build_for(proj, devs):
        raise HTTPException(status_code=400, detail="a Simulator build can only deploy to simulators")
    b = enqueue(proj, "phone", do_deploy, devices=devs, sim=sim)
    apply_launch_choice(b, body)   # Build to… may pick launch args; else the default
    save_active()
    return JSONResponse(b.public())


@app.post("/cancel/{build_id}")
async def cancel_build(build_id: str, x_build_token: str = Header(default="")):
    """Cancel a build: if it's running, kill its whole process group (Unity and
    xcodebuild included); if it's only queued, drop it from the queue."""
    _check_token(x_build_token)
    # Case 1: the running build.
    if CURRENT and CURRENT.id == build_id:
        cur = CURRENT
        cur.state = "cancelled"          # finalize_build sees this and labels it
        save_active()                    # a restart mid-cancel stays cancelled
        pid = cur.runner_pid
        # The runner is a session leader: its pid is the process group that
        # holds build.sh, Unity and xcodebuild. Works for reattached builds too.
        if _runner_alive(pid, cur.id):
            if hproc.signal_group(pid, Sig.TERMINATE):   # ask the whole group to stop
                # Escalate to KILL shortly if it's still alive.
                async def _hard_kill(b, g):
                    await asyncio.sleep(8)
                    if _read_exit(b) is None and _runner_alive(g, b.id):
                        hproc.signal_group(g, Sig.KILL)
                asyncio.create_task(_hard_kill(cur, pid))
        return {"cancelling": True, "build_id": build_id}
    # Case 2: a queued build — just remove it.
    for b in list(QUEUE):
        if b.id == build_id:
            b.state = "cancelled"
            try: QUEUE.remove(b)
            except ValueError: pass
            b.log_path.write_text("=== cancelled before it started ===\n")
            HISTORY.appendleft(b); save_history(); save_active()
            return {"cancelled": True, "build_id": build_id}
    raise HTTPException(status_code=404, detail="build not running or queued")


@app.post("/webhook/gitea")
async def gitea_webhook(request: Request, x_gitea_signature: str = Header(default="")):
    body = await request.body()
    if GITEA_WEBHOOK_SECRET:
        expected = hmac.new(GITEA_WEBHOOK_SECRET, body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, x_gitea_signature):
            raise HTTPException(status_code=401, detail="bad webhook signature")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid json")

    # Route to the project whose repo URL matches the push.
    repo = payload.get("repository", {})
    repo_url = repo.get("clone_url") or repo.get("html_url") or ""
    ref = payload.get("ref", "")
    branch = ref.rsplit("/", 1)[-1] if ref else ""

    # One repo can back several projects (ios + android on their own branches,
    # both merging from main), so a push fans out to EVERY matching project
    # whose trigger branch it hit. They queue and run one after another.
    projs = reg.list_by_repo(repo_url)
    if not projs:
        return JSONResponse({"skipped": True, "reason": f"no project matches {repo_url}"})
    after = str(payload.get("after") or "")
    results = []
    for p in projs:
        r = _webhook_for_project(p, branch)
        _record_hook(p.id, branch, after, r)
        results.append(r)
    if len(results) == 1:
        return JSONResponse(results[0])
    return JSONResponse({"projects": results})


def _webhook_for_project(proj: Project, branch: str) -> dict:
    if not proj.ready:
        return {"project": proj.name, "skipped": True,
                "reason": f"project is not onboarded yet ({proj.onboard_state})"}
    # Decide which branch pushes trigger a build:
    #  - If merge_from is set (e.g. ios merges main), the TRIGGER is the merge_from
    #    branch (main). We deliberately do NOT trigger on pushes to the build
    #    branch itself, because the build pushes the merged result back to
    #    origin/<build branch> — triggering on that would queue a redundant
    #    second build (a ripple). So a human push to main builds; the machine's
    #    merge-back push to ios does not.
    #  - If merge_from is NOT set, trigger on the build branch as before.
    #  - With push_merge off the merge is never pushed, so there's no ripple:
    #    pushes to either branch build.
    if not proj.auto_build:
        return {"project": proj.name, "skipped": True,
                "reason": "auto-build is off for this target (manual builds only)"}
    if proj.merge_from and proj.push_merge:
        triggers = {proj.merge_from}
    elif proj.merge_from:
        triggers = {proj.merge_from, proj.branch}
    else:
        triggers = {proj.branch}
    if branch and branch not in triggers:
        return {"project": proj.name, "skipped": True,
                "reason": f"push to '{branch}', this project builds on "
                          + ("/".join(sorted(triggers)))}
    why = host_block(proj) or release_block(proj)
    if why:
        return {"project": proj.name, "skipped": True, "reason": why}
    # Coalesce rapid pushes: don't stack redundant builds for the same project.
    b = enqueue(proj, "gitea", proj.webhook_deploys, coalesce=True)
    if b is None:
        return {"project": proj.name, "coalesced": True,
                "reason": "a build for this project is already queued; "
                          "it will pick up the latest commits"}
    return b.public()


# --------------------------------------------------------------------------- #
# Repo status: last build / last success / freshness vs origin + auto-sync parent
# --------------------------------------------------------------------------- #

# Last push webhook received per project, so the UI can tell "no push arrived"
# (webhook never fired / failed to deliver) from "push arrived but was ignored".
HOOKS_PATH = LOG_DIR / "webhooks.json"
LAST_HOOKS: dict = {}
try:
    LAST_HOOKS = json.loads(HOOKS_PATH.read_text()) if HOOKS_PATH.exists() else {}
except Exception:
    LAST_HOOKS = {}


def _record_hook(project_id: str, branch: str, after: str, result: dict) -> None:
    if result.get("skipped"):
        outcome = "ignored: " + str(result.get("reason", ""))
    elif result.get("coalesced"):
        outcome = "coalesced into the queued build"
    else:
        outcome = "queued build " + str(result.get("id", ""))
    LAST_HOOKS[project_id] = {"time": time.time(), "branch": branch,
                              "after": after[:40], "outcome": outcome[:200]}
    try:
        tmp = HOOKS_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(LAST_HOOKS, indent=2))
        os.replace(tmp, HOOKS_PATH)
    except Exception:
        pass


REPO_STATUS: dict = {}                     # project id -> repostatus.compute() result
REPO_STATUS_TASKS: "dict[str, asyncio.Task]" = {}
REPO_STATUS_TTL = float(CFG.get("repo_status_ttl_s", 120))
_repo_status_sem = asyncio.Semaphore(2)    # don't ls-remote every repo at once


def _is_real_build(b: Build) -> bool:
    return b.source not in DERIVED_SOURCES


def build_summary(p: Project) -> dict:
    """Last build / last successful build of a project, from history (newest first)."""
    last = last_ok = None
    for b in HISTORY:
        if b.project_id != p.id or not _is_real_build(b):
            continue
        if last is None:
            last = b
        if b.state == "success":
            last_ok = b
            break
    running = CURRENT if (CURRENT and CURRENT.project_id == p.id) else None
    queued = [b for b in QUEUE if b.project_id == p.id]
    # Success rate of the recent finished builds (cancelled ones don't count).
    recent = [b for b in HISTORY if b.project_id == p.id and _is_real_build(b)
              and b.state in ("success", "failed", "interrupted")][:RECENT_BUILDS_N]

    def brief(b: Optional[Build]) -> Optional[dict]:
        if not b:
            return None
        d = b.public()
        return {k: d.get(k) for k in ("id", "state", "source", "created_at", "created_iso",
                                      "finished_at", "elapsed", "version_label", "commit_short",
                                      "has_artifact", "artifact_url", "has_symbols", "symbols_url",
                                      "label", "returncode")}
    return {"last": brief(last), "last_success": brief(last_ok),
            "running": brief(running), "queued": len(queued),
            "recent": {"success": sum(1 for b in recent if b.state == "success"), "total": len(recent)},
            "last_hook": LAST_HOOKS.get(p.id)}


RECENT_BUILDS_N = 10


def _same_dir(a: str, b: str) -> bool:
    if not a or not b:
        return False
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except OSError:
        return False


def folder_sharers(p: Project) -> list:
    """Other projects that build in the same folder (a shared clone)."""
    return [o for o in reg.list() if o.id != p.id and _same_dir(o.local_path, p.local_path)]


def folder_busy(p: Project) -> bool:
    """A build is running in this project's folder (its own, or a project
    sharing the clone)."""
    if not CURRENT or CURRENT.state != "running":
        return False
    if CURRENT.project_id == p.id:
        return True
    cur = reg.get(CURRENT.project_id)
    return bool(cur and _same_dir(cur.local_path, p.local_path))


async def _refresh_repo_status(p: Project) -> None:
    built = ""
    attempted = ""
    for b in HISTORY:   # newest first; short shas are resolved by git
        if b.project_id == p.id and _is_real_build(b) and b.commit_sha:
            if not attempted:
                attempted = b.commit_sha
            if b.state == "success":
                built = b.commit_sha
                break
    busy = folder_busy(p)       # a shared clone is busy while ANY of its projects builds
    async with _repo_status_sem:
        try:
            REPO_STATUS[p.id] = await repostatus.compute(
                p.local_path, p.branch, p.merge_from, built_sha=built,
                attempted_sha=attempted, allow_fetch=not busy)
        except Exception as e:   # never let the panel take the server down
            REPO_STATUS[p.id] = {"checked_at": time.time(), "error": f"status check failed: {e!r}"}


def schedule_repo_status(project_id: str, force: bool = False) -> bool:
    """Start a background refresh if the cached one is old (or force). Returns
    True if a refresh is now running."""
    t = REPO_STATUS_TASKS.get(project_id)
    if t and not t.done():
        return True
    p = reg.get(project_id)
    if not p or not p.ready:
        return False
    cached = REPO_STATUS.get(project_id)
    if not force and cached and time.time() - cached.get("checked_at", 0) < REPO_STATUS_TTL:
        return False
    try:
        t = asyncio.get_running_loop().create_task(_refresh_repo_status(p))
    except RuntimeError:
        return False
    REPO_STATUS_TASKS[project_id] = t
    return True


# --------------------------------------------------------------------------- #
# Versions and what's shipped (Steam / TestFlight) — see app/shipping.py
# --------------------------------------------------------------------------- #
# A target's card shows the version + build number of its last successful
# build, the build number its next build gets, the bundleVersion committed on
# origin, and where the app stands on its store: this server's own Steam
# uploads / TestFlight distributes (of every target that ships the same app),
# plus, with a Steamworks Web API key, what Steam itself reports. ☁ Steam and
# 🚀 Distribute refuse a build that wouldn't move the app forward (409), unless
# forced.

CHANNEL_LABELS = {"steam": "Steam", "testflight": "TestFlight"}
STEAM_STATE: dict = {}                      # app id -> {"at", "data", "error"}
STEAM_TASKS: "dict[str, asyncio.Task]" = {}
STEAM_API = shipping.SteamWebApi()
STEAM_GUARD_MAX_AGE = 60                    # an upload re-reads Steam if older (s)


def ship_channel(p: Project) -> str:
    plat = p.platform or "ios"
    return "steam" if plat == "windows" else "testflight" if plat == "ios" else ""


def _ship_peers(p: Project, channel: str) -> set:
    """Targets whose uploads count as the same app on this channel: the same
    Steam App ID, or iOS targets with the same bundle id."""
    if channel == "steam" and p.steam_app_id:
        return {o.id for o in reg.list() if o.steam_app_id == p.steam_app_id} | {p.id}
    if channel == "testflight" and p.bundle_id:
        return {o.id for o in reg.list()
                if (o.platform or "ios") == "ios" and o.bundle_id == p.bundle_id} | {p.id}
    return {p.id}


def local_shipped(p: Project, channel: str) -> list:
    """This server's uploads of the app on a channel: successful runs, and
    ones queued / running now (so two uploads can't race past the guard)."""
    src = "steam" if channel == "steam" else "distribute"
    peers = _ship_peers(p, channel)
    out, seen = [], set()
    for b in [x for x in ([CURRENT, _REATTACH] + list(QUEUE)) if x] + list(HISTORY):
        if b.id in seen or b.source != src or b.project_id not in peers:
            continue
        seen.add(b.id)
        pending = b.state in ("queued", "running")
        if not pending and b.state != "success":
            continue
        out.append({"version": b.version or "", "build_number": b.build_number or "",
                    "steam_build_id": b.steam_build_id if b.steam_build_id != "uploaded" else "",
                    "build_id": b.from_build or "", "run_id": b.id, "project_id": b.project_id,
                    "time": b.finished_at or b.created_at, "from": "server", "pending": pending})
    return out


def _steam_remote(data: dict, local: list) -> list:
    """Steam's builds this server has no record of, whose description says
    their build number / version (uploads from elsewhere, or older ones)."""
    known = {e["steam_build_id"] for e in local if e.get("steam_build_id")}
    return [{"version": b["version"], "build_number": b["build_number"],
             "steam_build_id": b["build_id"], "time": b["created"], "from": "steam",
             "description": b["description"]}
            for b in (data or {}).get("builds", [])
            if b["build_id"] not in known and (b["build_number"] or b["version"])]


def _steam_live(branch: str, data: dict, entries: list) -> dict:
    """The build live on a branch, with its version when we can tell."""
    br = next((x for x in data.get("branches", []) if x["name"] == branch), None)
    if not br:
        return {"branch": branch, "missing": True,
                "branches": [x["name"] for x in data.get("branches", [])]}
    bid = br["build_id"]
    known = next((e for e in entries if bid and e.get("steam_build_id") == bid), None)
    if not known:
        sb = next((b for b in data.get("builds", []) if b["build_id"] == bid), None)
        known = {"version": sb["version"], "build_number": sb["build_number"]} if sb else {}
    return {"branch": branch, "build_id": bid, "updated": br.get("updated", 0),
            "version": known.get("version", ""), "build_number": known.get("build_number", ""),
            "label": shipping.label(known), "build": known.get("build_id", "")}


def ship_entries(p: Project) -> tuple:
    """(info, entries): what the card shows about the target's store, and the
    shipped entries the guard compares against. info is None for platforms
    without a channel here (Android)."""
    ch = ship_channel(p)
    if not ch:
        return None, []
    local = local_shipped(p, ch)
    entries = list(local)
    info: dict = {"channel": ch, "label": CHANNEL_LABELS[ch], "guard": bool(p.ship_guard),
                  "require_new_version": bool(p.ship_require_new_version),
                  "remote": "", "remote_error": "", "checked_at": None, "live": None}
    if ch == "steam":
        info["app_id"] = p.steam_app_id
        info["branch"] = shipping.normalize_branch_name(p.steam_branch)
        if p.steam_app_id and STEAM_WEBAPI_KEY:
            info["remote"] = "steam"
            st = STEAM_STATE.get(p.steam_app_id)
            if st:
                info["checked_at"] = st["at"]
                info["remote_error"] = st.get("error", "")
                if st.get("data"):
                    entries += _steam_remote(st["data"], local)
                    info["live"] = _steam_live(info["branch"], st["data"], entries)
                    info["steam_builds"] = len(st["data"].get("builds", []))
        else:
            sc = _steamcmd_branches(p)
            if sc:
                # No Web API key, but ↻ check's steamcmd test saw the branches.
                info["remote"] = "steamcmd"
                info["checked_at"] = sc["at"]
                info["live"] = _steam_live(info["branch"], sc["data"], entries)
            elif p.steam_app_id:
                info["remote_note"] = ("add a Steamworks Web API key (⚙ Settings → Steam), or press "
                                       "↻ check to read it with steamcmd, to see what's live")
    top = shipping.newest(entries)
    info["latest"] = ({k: top.get(k) for k in ("version", "build_number", "steam_build_id", "from",
                                                "pending", "time", "build_id")}
                      | {"label": shipping.label(top)}) if top else None
    info["count"] = len(entries)
    return info, entries


async def refresh_steam(app_id: str) -> None:
    prev = STEAM_STATE.get(app_id) or {}
    try:
        data = await asyncio.to_thread(STEAM_API.app_state, STEAM_WEBAPI_KEY, app_id)
        STEAM_STATE[app_id] = {"at": time.time(), "data": data, "error": ""}
    except shipping.SteamApiError as e:
        STEAM_STATE[app_id] = {"at": time.time(), "data": prev.get("data"), "error": str(e)}
    except Exception as e:                      # never let a bad reply break the page
        STEAM_STATE[app_id] = {"at": time.time(), "data": prev.get("data"), "error": f"Steam check failed: {e!r}"}


def schedule_steam(app_id: str, force: bool = False) -> bool:
    """Background Steam re-read when the cached one is old (or forced)."""
    if not app_id or not STEAM_WEBAPI_KEY:
        return False
    t = STEAM_TASKS.get(app_id)
    if t and not t.done():
        return True
    st = STEAM_STATE.get(app_id)
    if not force and st and time.time() - st["at"] < STEAM_STATUS_TTL:
        return False
    try:
        STEAM_TASKS[app_id] = asyncio.get_running_loop().create_task(refresh_steam(app_id))
    except RuntimeError:
        return False
    return True


# ---- Steam setup check ------------------------------------------------------ #
# ↻ check on a Windows target also checks its Steam upload setup: the batch
# file, the ContentBuilder .vdfs, the content folder and steamcmd's saved
# login (app/steamcheck.inspect, files only), then runs steamcmd's login +
# app_info_print with the batch file's account (steamcheck.probe), so the
# setup can be verified without uploading anything. Without ↻ check only the
# file part runs (every STEAM_SETUP_TTL s), never steamcmd.

STEAM_SETUP: dict = {}                      # project id -> cached result
STEAM_SETUP_TASKS: "dict[str, asyncio.Task]" = {}
STEAM_SETUP_TTL = 60                        # re-read the files after (s)
STEAM_PROBE_MIN_GAP = 30                    # don't log in to Steam more often (s)
STEAM_PROBE_TIMEOUT = 120


def _steam_setup_sig(p: Project) -> tuple:
    return (p.steam_content_dir, p.steam_upload_script, p.steam_app_id, p.steam_branch)


def _steam_upload_active() -> bool:
    """A Steam upload queued or running: steamcmd mustn't run twice at once."""
    return any(b and b.source == "steam" and b.state in ("queued", "running")
               for b in [CURRENT, _REATTACH] + list(QUEUE))


async def _run_steam_setup(p: Project, probe: bool) -> None:
    sig = _steam_setup_sig(p)
    prev = STEAM_SETUP.get(p.id) or {}
    rep = await asyncio.to_thread(steamcheck.inspect, p.steam_content_dir, p.steam_upload_script,
                                  p.steam_app_id, shipping.normalize_branch_name(p.steam_branch))
    plan = rep.pop("plan")
    entry = {"at": time.time(), "sig": sig, **rep,
             "probe": prev.get("probe") if prev.get("sig") == sig else None,
             "probe_note": ""}
    if probe:
        if _steam_upload_active():
            entry["probe_note"] = "steamcmd test skipped: a Steam upload is queued or running"
        else:
            entry["probe_note"] = ""
            STEAM_SETUP[p.id] = {**entry, "probing": True}
            res = await asyncio.to_thread(steamcheck.probe, plan, STEAM_PROBE_TIMEOUT)
            entry["probe"] = res
    STEAM_SETUP[p.id] = entry


def schedule_steam_setup(p: Project, force: bool = False) -> bool:
    """Background Steam setup check: files when stale; files + steamcmd when
    forced (↻ check). Returns True while one is running."""
    if (p.platform or "ios") != "windows":
        return False
    t = STEAM_SETUP_TASKS.get(p.id)
    if t and not t.done():
        return True
    st = STEAM_SETUP.get(p.id)
    fresh = st and st.get("sig") == _steam_setup_sig(p) and time.time() - st["at"] < STEAM_SETUP_TTL
    probe = bool(force)
    if probe and st and st.get("probe") and time.time() - st["probe"].get("at", 0) < STEAM_PROBE_MIN_GAP:
        probe = False                           # just did one: don't hammer Steam's login
        if fresh:
            return False
    if not probe and fresh:
        return False
    try:
        STEAM_SETUP_TASKS[p.id] = asyncio.get_running_loop().create_task(_run_steam_setup(p, probe))
    except RuntimeError:
        return False
    return True


def steam_setup_view(p: Project, checking: bool) -> Optional[dict]:
    """What the card shows (no password, no plan)."""
    if (p.platform or "ios") != "windows":
        return None
    st = STEAM_SETUP.get(p.id)
    if not st:
        return {"checking": checking, "level": "", "items": [], "checked_at": None}
    pr = st.get("probe") or None
    items = list(st.get("items") or [])
    if pr:
        items += pr.get("items") or []
    if st.get("probe_note"):
        items.append({"level": "info", "what": "steamcmd test", "detail": st["probe_note"]})
    return {"checking": checking, "probing": bool(st.get("probing")),
            "level": steamcheck.summarize(items), "items": items,
            "checked_at": st["at"], "probed_at": pr.get("at") if pr else None,
            "log": pr.get("log", "") if pr else "",
            "configured": bool(p.steam_content_dir or p.steam_upload_script)}


def _steamcmd_branches(p: Project) -> Optional[dict]:
    """Branches from the last steamcmd test, shaped like the Web API's
    snapshot (no build list): used for "what's live" when there's no key."""
    st = STEAM_SETUP.get(p.id) or {}
    pr = st.get("probe") or {}
    app = pr.get("app")
    if not app or not app.get("branches"):
        return None
    return {"at": pr.get("at"), "data": {"branches": app["branches"], "builds": []}}


def ship_block(p: Project, version: str, number: str) -> str:
    """Why the guard refuses (version, number) on the target's channel ("" =
    it may go). Uses what's cached; see ship_guard for a fresh Steam read."""
    if not p.ship_guard:
        return ""
    info, entries = ship_entries(p)
    if not info:
        return ""
    r = shipping.check(version, number, entries, p.ship_require_new_version, channel=info["label"])
    return "" if r["ok"] else r["reason"]


async def ship_guard(p: Project, b: Build, force: bool) -> None:
    """Raise 409 if b mustn't go out (and force isn't set). Re-reads Steam
    first when the cached state is older than a minute."""
    if force or not p.ship_guard:
        return
    if ship_channel(p) == "steam" and p.steam_app_id and STEAM_WEBAPI_KEY:
        st = STEAM_STATE.get(p.steam_app_id)
        if not st or time.time() - st["at"] > STEAM_GUARD_MAX_AGE:
            try:
                await asyncio.wait_for(refresh_steam(p.steam_app_id), timeout=20)
            except asyncio.TimeoutError:
                pass                            # Steam slow: judge on what we have
    why = ship_block(p, b.version, b.build_number)
    if why:
        raise HTTPException(status_code=409, detail=why, headers={"X-UBS-Ship-Guard": "1"})


async def _force_flag(request: Request, force: bool) -> bool:
    if force:
        return True
    body = await _json_body(request)
    return bool(body.get("force")) if isinstance(body, dict) else False


def version_info(p: Project) -> dict:
    """Last successful build's version / number, the next build number and
    the bundleVersion on origin (the version the next build gets)."""
    built = next((b for b in HISTORY if b.project_id == p.id and _is_real_build(b)
                  and b.state == "success"), None)
    ver = (REPO_STATUS.get(p.id) or {}).get("version") or {}
    cands = [v for v in (ver.get("branch"), ver.get("parent")) if v]
    origin = max(cands, key=shipping.version_key) if cands else ""
    nxt = reg.peek_build_number(p.id)
    return {"built": {"id": built.id, "version": built.version, "build_number": built.build_number,
                      "label": shipping.label({"version": built.version, "build_number": built.build_number}),
                      "steam_build_id": built.steam_build_id} if built else None,
            "next_build_number": str(nxt) if nxt else "",
            "origin_version": origin, "origin_versions": ver}


def ship_status(p: Project, vinfo: dict) -> Optional[dict]:
    """ship_entries' info plus the guard's verdict on the last successful
    build (can it be uploaded?) and on the next one (will it be?)."""
    info, entries = ship_entries(p)
    if not info:
        return None
    built = vinfo.get("built")
    if built:
        # Already shipped this exact build? Then it's not a candidate any more.
        r = shipping.check(built["version"], built["build_number"], entries,
                           p.ship_require_new_version, channel=info["label"])
        info["built_check"] = {"ok": r["ok"], "reason": r["reason"],
                               "shipped": any(e.get("build_id") == built["id"] for e in entries)}
    nv = vinfo.get("origin_version") or (built or {}).get("version") or ""
    r = shipping.check(nv, vinfo.get("next_build_number"), entries,
                       p.ship_require_new_version, channel=info["label"])
    info["next_check"] = {"ok": r["ok"], "reason": r["reason"]}
    return info


@app.get("/api/projects/{project_id}/shipping")
async def api_project_shipping(project_id: str, refresh: bool = False,
                               x_build_token: str = Header(default="")):
    """What the target's store channel holds: this server's uploads, and with
    a Steam key Steam's branches and recent builds (raw, normalised), for
    checking the setup. ?refresh=1 re-reads Steam first."""
    _check_token(x_build_token)
    p = reg.get(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="no such project")
    if refresh and ship_channel(p) == "steam" and p.steam_app_id and STEAM_WEBAPI_KEY:
        await refresh_steam(p.steam_app_id)
    vinfo = version_info(p)
    info, entries = ship_entries(p)
    st = STEAM_STATE.get(p.steam_app_id) if p.steam_app_id else None
    return {"version": vinfo, "ship": ship_status(p, vinfo), "entries": entries,
            "steam": (st or {}).get("data") if info and info["channel"] == "steam" else None}


# --------------------------------------------------------------------------- #
# Merge conflicts (targets with merge_from): resolve on the server (app/mergeresolve.py)
# --------------------------------------------------------------------------- #

def _merge_target(project_id: str) -> Project:
    p = reg.get(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="no such project")
    if not p.merge_from or p.merge_from == p.branch:
        raise HTTPException(status_code=400, detail="this target doesn't auto-merge another branch")
    if not p.local_path or not Path(p.local_path).expanduser().is_dir():
        raise HTTPException(status_code=409, detail="the clone isn't on this machine yet")
    return p


@app.get("/api/projects/{project_id}/merge")
async def api_merge_prepare(project_id: str, x_build_token: str = Header(default="")):
    """Merge origin/<merge_from> into origin/<branch> in memory and list the
    conflicts: {state: up_to_date | clean | conflicts, ours, theirs, files:
    [{path, kind: text|whole|binary|deleted, hunks: [{ours, theirs, base,
    before, after}], rule}]}. Fetches into refs/ubs-merge/*; no checkout."""
    _check_token(x_build_token)
    p = _merge_target(project_id)
    try:
        res = await mergeresolve.prepare(str(Path(p.local_path).expanduser()), p.branch, p.merge_from,
                                         p.merge_auto_resolve or [])
    except mergeresolve.MergeError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    res["rules"] = p.merge_auto_resolve or []
    res["push_merge"] = p.push_merge
    return res


@app.post("/api/projects/{project_id}/merge")
async def api_merge_resolve(project_id: str, request: Request, x_build_token: str = Header(default="")):
    """Body: {ours, theirs (the shas GET returned), files: {path: {take: ours|theirs}
    | {hunks: [ours|theirs|both|both_theirs_first|{text}]}}, remember: [paths],
    build: bool}. Commits the merge and pushes it to origin/<branch>; remember
    saves whole-file picks as auto-resolve rules; build queues a build after."""
    _check_token(x_build_token)
    p = _merge_target(project_id)
    body = await _json_body(request)
    files = body.get("files")
    if not isinstance(files, dict) or not files:
        raise HTTPException(status_code=400, detail="files: {path: choice} is required")
    cwd = str(Path(p.local_path).expanduser())
    try:
        res = await mergeresolve.resolve(cwd, p.branch, p.merge_from, str(body.get("ours") or ""),
                                         str(body.get("theirs") or ""), files)
    except mergeresolve.MergeError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    remember = [x for x in (body.get("remember") or []) if isinstance(x, str)]
    if remember:
        rules = [r for r in (p.merge_auto_resolve or []) if r.get("path") not in remember]
        for path in remember:
            take = (files.get(path) or {}).get("take")
            if take in mergeresolve.TAKES:
                rules.append({"path": path, "take": take})
        p = reg.update(p.id, merge_auto_resolve=mergeresolve.valid_rules(rules))
        res["rules"] = p.merge_auto_resolve
    REPO_STATUS.pop(p.id, None)
    schedule_repo_status(p.id, force=True)
    if body.get("build"):
        if not (host_block(p) or release_block(p)):
            b = enqueue(p, "phone", True)        # same as the card's Build button
            res["build_id"] = b.id if b else None
    return res


@app.get("/api/projects/status")
async def api_projects_status(refresh: bool = False, project_id: str = ""):
    """Per-project status for the cards: build summary (live, from history) plus
    the git freshness check (cached for REPO_STATUS_TTL seconds and refreshed in
    the background — the response never waits on git). ?refresh=1 forces a
    re-check; poll again a few seconds later to see the result."""
    out = {}
    try:
        last_logs = await asyncio.to_thread(LAUNCH_RUNS.latest_by_project)
    except Exception:
        last_logs = {}
    for p in reg.list():
        if project_id and p.id != project_id:
            continue
        if not p.ready:
            continue
        d = build_summary(p)
        d["last_log"] = last_logs.get(p.id)
        d["checking"] = schedule_repo_status(p.id, force=refresh)
        d["git"] = REPO_STATUS.get(p.id)
        d["branch"] = p.branch
        d["merge_from"] = p.merge_from
        d["trigger_branch"] = p.merge_from or p.branch
        d["version"] = version_info(p)
        if ship_channel(p) == "steam" and p.steam_app_id:
            d["ship_checking"] = schedule_steam(p.steam_app_id, force=refresh)
        if ship_channel(p) == "steam":
            d["steam_setup"] = steam_setup_view(p, schedule_steam_setup(p, force=refresh))
        d["ship"] = ship_status(p, d["version"])
        out[p.id] = d
    return out


def _disk_free_gb(path: Path) -> Optional[float]:
    u = hostos.disk_usage(path)
    return round(u["free"] / 1e9, 1) if u else None


def _dir_size_bytes(path: Path) -> int:
    """Total size of a directory tree, following no symlinks. Cheap-ish; build
    output dirs are big but not pathologically deep."""
    total = 0
    try:
        for root_, _dirs, files in os.walk(path, followlinks=False):
            for fn in files:
                fp = os.path.join(root_, fn)
                try:
                    total += os.lstat(fp).st_size
                except OSError:
                    pass
    except Exception:
        pass
    return total


@app.get("/api/disk")
async def api_disk():
    """Disk usage report: the volume holding build output (total/used/free) plus
    a per-project, per-build breakdown of how much the historical builds occupy.
    Used by the UI's storage panel and to decide whether there's room for more
    projects. Sizes are measured live from the filesystem."""
    # Volume stats for the output location.
    vol = {"path": str(OUTPUT_ROOT)}
    try:
        u = shutil.disk_usage(str(OUTPUT_ROOT))     # os.statvfs isn't on Windows
        total, free = u.total, u.free
        vol.update({
            "total_gb": round(total / 1e9, 1),
            "free_gb": round(free / 1e9, 1),
            "used_gb": round((total - free) / 1e9, 1),
            "used_pct": round((total - free) / total * 100) if total else None,
        })
    except Exception as e:
        vol["error"] = repr(e)

    # Per-project build output sizes. Walk OUTPUT_ROOT/<project>/<build>/ (old
    # id-only folders and new <name>--<id> ones; outputdirs.id_of reads either).
    projects = []
    builds_total = 0
    names = {p.id: p.name for p in reg.list()}
    try:
        for proj_dir in sorted(OUTPUT_ROOT.iterdir()):
            if not proj_dir.is_dir():
                continue
            pid = outputdirs.id_of(proj_dir.name)
            build_rows = []
            proj_bytes = 0
            for bdir in sorted(proj_dir.iterdir()):
                if not bdir.is_dir():
                    continue
                sz = _dir_size_bytes(bdir)
                proj_bytes += sz
                try:
                    mt = bdir.stat().st_mtime
                except OSError:
                    mt = 0
                build_rows.append({
                    "build_id": outputdirs.id_of(bdir.name),
                    "folder": bdir.name,
                    "bytes": sz,
                    "mb": round(sz / 1e6, 1),
                    "mtime": mt,
                    "mtime_iso": time.strftime("%Y-%m-%d %H:%M", time.localtime(mt)) if mt else "",
                })
            builds_total += proj_bytes
            build_rows.sort(key=lambda r: r["bytes"], reverse=True)
            projects.append({
                "project_id": pid,
                "project_name": names.get(pid, pid),
                "bytes": proj_bytes,
                "gb": round(proj_bytes / 1e9, 2),
                "build_count": len(build_rows),
                "builds": build_rows,
            })
    except Exception as e:
        return {"volume": vol, "error": repr(e), "projects": []}

    projects.sort(key=lambda p: p["bytes"], reverse=True)
    return {
        "volume": vol,
        "builds_total_bytes": builds_total,
        "builds_total_gb": round(builds_total / 1e9, 2),
        "project_count": len(projects),
        "projects": projects,
    }


# --------------------------------------------------------------------------- #
# Host disk: what's using the space, who needs it, and reclaiming it
# --------------------------------------------------------------------------- #

def _log_keep_ids() -> set:
    """Build logs that "Clear logs" never removes: anything in flight, and each
    project's newest build and newest success (the card links to both)."""
    keep = {b.id for b in QUEUE}
    if CURRENT:
        keep.add(CURRENT.id)
    newest, ok = set(), set()
    for b in HISTORY:                       # newest first
        if b.project_id not in newest:
            newest.add(b.project_id); keep.add(b.id)
        if b.state == "success" and b.project_id not in ok:
            ok.add(b.project_id); keep.add(b.id)
    return keep


def _hostdisk_projects() -> list:
    return [{"id": p.id, "name": p.name, "platform": p.platform,
             "unity_version": p.unity_version, "local_path": p.local_path,
             "ready": p.ready} for p in reg.list()]


def _launch_delete_quiet(run_id: str) -> bool:
    try:
        return LAUNCH_RUNS.delete(run_id)
    except (launchruns.Conflict, KeyError):   # started running meanwhile, or not a run dir
        return False


hostdisk.CTX = hostdisk.Context(
    log_dir=LOG_DIR,
    output_root=OUTPUT_ROOT,
    builds_root=BUILDS_ROOT,
    cache_path=REGISTRY_PATH.parent / "hostdisk_cache.json",
    server_logs=[Path(__file__).resolve().parent.parent / "dev" / "server.log"],
    projects=_hostdisk_projects,
    devices=lambda: DEVICES.list(),
    busy=lambda: bool(CURRENT and CURRENT.state == "running"),
    log_keep=_log_keep_ids,
    history_ids=lambda: {b.id for b in HISTORY},
    launch_dir=LOG_DIR / "runs",
    launch_active=lambda: set(LAUNCH_RUNS.active),
    launch_delete=_launch_delete_quiet,
    virtual_usage=VIRTUAL.usage,
)
hostdisk.load_persisted()


@app.get("/api/hostdisk")
async def api_hostdisk():
    """Last scan's report (sizes, who needs what, capacity) plus scan progress."""
    return hostdisk.status()


@app.post("/api/hostdisk/scan")
async def api_hostdisk_scan(force: bool = Query(default=False)):
    """Measure in the background; poll GET /api/hostdisk. Big installs (editors,
    Xcode) reuse their cached size unless force=1."""
    started = hostdisk.start_scan(force)
    return {"started": started, **hostdisk.status()}


@app.post("/api/hostdisk/clean")
async def api_hostdisk_clean(request: Request, x_build_token: str = Header(default="")):
    """Body: {"ids": [...item ids from the report], "force": false}. force lets
    you remove something a project still needs (it gets reinstalled by its next
    build). Toolchain changes are refused while a build runs. Rescans after."""
    _check_token(x_build_token)
    body = await _json_body(request)
    ids = [str(i) for i in (body.get("ids") or [])][:200]
    if not ids:
        raise HTTPException(status_code=400, detail="no ids")
    force, days = bool(body.get("force")), float(body.get("older_than_days") or 0)
    if body.get("background"):
        # {"background": true}: answer with {"job": …}; the results arrive as the job's result.
        async def work(job: jobsmod.Job) -> dict:
            job.progress(0, len(ids), f"Removing {len(ids)} item(s)…")
            results = await asyncio.to_thread(hostdisk.clean, ids, force, days)
            hostdisk.start_scan()
            job.progress(len(ids), message=_disk_summary(results))
            return {"results": results}
        job = JOBS.start("disk-clean", f"Free disk space ({len(ids)} item{'s' if len(ids) != 1 else ''})", work)
        return {"job": job.public()}
    results = await asyncio.to_thread(hostdisk.clean, ids, force, days)
    hostdisk.start_scan()
    return {"results": results}


def _disk_summary(results: list) -> str:
    """One line for a finished disk job (the page shows the details)."""
    ok = [r for r in results if isinstance(r, dict) and r.get("ok")]
    bad = len(results) - len(ok)
    freed = sum(max(int(r.get("freed") or 0), int(r.get("estimate") or 0)) for r in ok)
    msg = f"Freed about {freed / 1e9:.1f} GB." if freed >= 1e8 else (
        f"Freed about {freed / 1e6:.0f} MB." if ok else "Nothing was removed.")
    return msg + (f" {bad} not done." if bad else "")


@app.post("/api/hostdisk/clear-logs")
async def api_hostdisk_clear_logs(request: Request, x_build_token: str = Header(default="")):
    """Clear every log on the machine the server knows about: old build logs
    (keeps in-flight + each project's newest / newest success), finished
    onboarding logs, the server's output log, Unity / Hub / crash / simulator /
    Gradle daemon logs. Body: {"older_than_days": N} to keep recent ones."""
    _check_token(x_build_token)
    body = await _json_body(request)
    days = float(body.get("older_than_days") or 0)
    if body.get("background"):
        async def work(job: jobsmod.Job) -> dict:
            job.progress(message="Clearing logs…")
            results = await asyncio.to_thread(hostdisk.clear_logs, days)
            hostdisk.start_scan()
            job.progress(message=_disk_summary(results))
            return {"results": results}
        job = JOBS.start("clear-logs", "Clear logs" + (f" older than {days:g} days" if days else ""), work)
        return {"job": job.public()}
    results = await asyncio.to_thread(hostdisk.clear_logs, days)
    hostdisk.start_scan()
    return {"results": results}


def _all_waits() -> list:
    """Deploys blocked on a person (locked devices): the banner's list."""
    waits = _build_waits(CURRENT) if CURRENT and CURRENT.state == "running" else []
    return waits + LAUNCH_RUNS.waits()


UNLOCK_NOTIFIER = notifymod.UnlockNotifier(
    cfg=lambda: CFG, waits=_all_waits,
    node_name=lambda: str(CFG.get("node_name") or ""))


@app.post("/api/notify/test")
async def api_notify_test(x_build_token: str = Header(default="")):
    """Send a test notification through every configured channel."""
    _check_token(x_build_token)
    if not notifymod.configured(CFG):
        raise HTTPException(status_code=400, detail="Set a push URL or an email address (and SMTP server) "
                                                    "in Settings → Notifications first.")
    base = str(CFG.get("public_url") or "").rstrip("/")
    errs = await notifymod.send(CFG, "Test from the Unity build server",
                                "Notifications work. You'll get one like this when a deploy waits for a "
                                "locked device.", base + "/" if base else "", urgent=False)
    if errs:
        raise HTTPException(status_code=502, detail="; ".join(errs))
    return {"ok": True}


@app.get("/status")
async def status():
    cur = None
    if CURRENT:
        cur = CURRENT.public()
        # For ETA/progress: same target, same kind of run (see avg_duration_info).
        info = avg_duration_info(CURRENT)
        cur["avg_duration"] = info["avg"]
        cur["avg_basis"] = info
    # Free space where build outputs land, so the UI can warn before it fills.
    free = _disk_free_gb(OUTPUT_ROOT)
    # Deploys blocked on a person (locked devices), for the countdown banner.
    waits = _all_waits()
    return {
        "now": time.time(),          # the UI's countdown uses server time (no clock skew)
        "waits": waits,
        "current": cur,
        "queued": [b.public() for b in QUEUE],
        "history": [b.public() for b in list(HISTORY)[:10]],
        "disk_free_gb": free,
        "disk_low": (free is not None and free < 5),   # warn under 5 GB
    }


# Host utilisation widget (see app/hoststats.py). Watch the volumes builds use.
hoststats.VOLUMES = [OUTPUT_ROOT, BUILDS_ROOT, LOG_DIR]


def _build_pid() -> int:
    b = CURRENT
    return b.runner_pid if (b and b.state in ("running", "cancelled")) else 0


@app.get("/api/host")
async def api_host():
    """CPU / memory / disk / I/O of the build machine, plus what the running
    build's process tree uses, with ~10 min of history for sparklines."""
    snap = hoststats.snapshot()
    snap["building"] = bool(CURRENT)
    snap["build_project"] = CURRENT.project_name if CURRENT else ""
    snap["queued"] = len(QUEUE)
    return snap


@app.get("/api/host/info")
async def api_host_info():
    """What this build machine is: its OS, how it controls processes, and
    which platforms it can build (app/hostos). The basis for pairing machines
    later: a peer reads this to know what to send here."""
    return hostos.host_info()


@app.get("/logs/{build_id}/raw", response_class=PlainTextResponse)
async def logs_raw(build_id: str):
    b = find_build(build_id)
    if not b or not b.log_path.exists():
        raise HTTPException(status_code=404, detail="no such build/log")
    return b.log_path.read_text(errors="replace")


@app.get("/api/builds/{build_id}/timing")
async def build_timing(build_id: str):
    """Where the time went: build.sh phases (recorded live; builds from before
    this feature have none) plus Unity's own asset-pipeline categories."""
    b = find_build(build_id)
    if not b:
        raise HTTPException(status_code=404, detail="no such build")
    return {"total": b.duration(), "phases": b.timing(),
            "unity": await asyncio.to_thread(unity_breakdown, b.log_path)}


@app.get("/logs/{build_id}")
async def logs_stream(build_id: str, request: Request):
    """SSE live log. Every event carries the byte offset just past its line as
    its id, so when the connection drops (e.g. the server restarts mid-build)
    the browser's automatic reconnect sends Last-Event-ID and the stream
    resumes exactly there instead of replaying the whole log."""
    b = find_build(build_id)
    if not b:
        raise HTTPException(status_code=404, detail="no such build")
    try:
        start = max(0, int(request.headers.get("last-event-id") or 0))
    except ValueError:
        start = 0

    async def gen():
        pos = start
        buf = b""
        if start:
            yield "retry: 2000\n\n"
        while True:
            p = b.log_path
            finished = b.state in ("success", "failed", "cancelled", "interrupted")
            if p.exists():
                size = p.stat().st_size
                if size < pos:            # log was rewritten (shouldn't happen); start over
                    pos, buf = 0, b""
                if size > pos:
                    with open(p, "rb") as f:
                        f.seek(pos); data = f.read(size - pos)
                    pos += len(data)
                    buf += data
                    # Only whole lines, so a reconnect never splits one; a giant
                    # unterminated line (IL2CPP) is flushed once it's huge.
                    *lines, buf = buf.split(b"\n")
                    if len(buf) > 262144:
                        lines.append(buf); buf = b""
                    off = pos - len(buf)
                    for i, line in enumerate(lines):
                        txt = line.decode(errors="replace").rstrip("\r")
                        # id only on the last event of the batch (offset after it)
                        if i == len(lines) - 1:
                            yield f"id: {off}\ndata: {txt}\n\n"
                        else:
                            yield f"data: {txt}\n\n"
            if finished and (not p.exists() or p.stat().st_size <= pos):
                if buf:
                    yield f"id: {pos}\ndata: {buf.decode(errors='replace')}\n\n"
                yield f"event: done\ndata: {b.state}\n\n"; break
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --------------------------------------------------------------------------- #
# Android device logs (adb logcat). Same three UI buttons as iOS:
#   live (relaunch + stream), last run (dump the ring buffer, no relaunch), zip.
# --------------------------------------------------------------------------- #

# Unity's Debug.Log goes to the "Unity" tag; Java crashes to AndroidRuntime;
# native crashes (IL2CPP) to DEBUG/libc/CRASH. Everything else silenced.
_LOGCAT_FILTER = ["Unity:V", "AndroidRuntime:E", "DEBUG:V", "libc:E", "CRASH:V",
                  "ActivityManager:W", "*:S"]


def _adb_cmd(serial: str, *args: str) -> list[str]:
    return [_adb_path(), "-s", serial, *args]


async def _adb_connect_if_wifi(serial: str) -> str:
    """ADB-over-WiFi: a serial of host:port needs `adb connect` first (after a
    one-time `adb tcpip 5555` over USB). No-op for USB serials."""
    if ":" not in serial:
        return ""
    _rc, out = await _run_capture([_adb_path(), "connect", serial], timeout=15)
    return out


async def _sse_proc(cmd: list[str], cap_s: int = 0):
    """Run cmd, yield its output as SSE data lines (chunked, long-line safe).
    cap_s > 0 stops after that many seconds (for endless streams like logcat)."""
    yield f"data: $ {' '.join(cmd)}\n\n"
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            limit=1024 * 1024, **hproc.group_kwargs())
    except FileNotFoundError:
        yield f"data: (command not found: {cmd[0]} — install android-platform-tools "\
              "or set adb_path in config.json)\n\n"
        return
    start = time.time()
    buf = b""
    try:
        while True:
            try:
                chunk = await asyncio.wait_for(proc.stdout.read(16384), timeout=5)
            except asyncio.TimeoutError:
                chunk = None
            if chunk == b"":
                break
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    one, buf = buf.split(b"\n", 1)
                    yield f"data: {one.decode(errors='replace').rstrip(chr(13))}\n\n"
            if cap_s and time.time() - start > cap_s:
                yield f"data: --- stopped after {cap_s // 60} min; tap again to resume ---\n\n"
                break
        if buf:
            yield f"data: {buf.decode(errors='replace')}\n\n"
    finally:
        if proc.returncode is None:
            hproc.signal_group(proc.pid, Sig.TERMINATE)


def _android_device_logs(proj: Project, serial: str):
    pkg = proj.bundle_id

    async def gen():
        note = await _adb_connect_if_wifi(serial)
        if note:
            yield f"data: {note.strip()}\n\n"
        # Clear the ring buffer so the stream starts at THIS launch.
        await _run_capture(_adb_cmd(serial, "logcat", "-c"), timeout=15)
        if pkg:
            yield f"data: launching {pkg}…\n\n"
            # force-stop first so this is a fresh process (matches iOS relaunch).
            await _run_capture(_adb_cmd(serial, "shell", "am", "force-stop", pkg), timeout=15)
            _rc, out = await _run_capture(_adb_cmd(
                serial, "shell", "monkey", "-p", pkg, "-c",
                "android.intent.category.LAUNCHER", "1"), timeout=20)
            if "No activities found" in out or "monkey aborted" in out:
                yield f"data: (could not launch {pkg} — is it installed? {out.strip()})\n\n"
        else:
            yield "data: (no package name set — streaming without relaunch)\n\n"
        async for line in _sse_proc(_adb_cmd(serial, "logcat", "-v", "time", *_LOGCAT_FILTER),
                                    cap_s=180):
            yield line
        yield "event: done\ndata: done\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


def _android_last_logs(proj: Project, serial: str):

    async def gen():
        yield "data: === Last-run logs from the device ring buffer (no relaunch) ===\n\n"
        note = await _adb_connect_if_wifi(serial)
        if note:
            yield f"data: {note.strip()}\n\n"
        yield "data: \n\n"
        yield "data: --- Unity + crash tags (logcat -d) ---\n\n"
        async for line in _sse_proc(_adb_cmd(serial, "logcat", "-d", "-v", "time", *_LOGCAT_FILTER)):
            yield line
        yield "data: \n\n"
        yield "data: --- crash buffer (logcat -b crash) ---\n\n"
        async for line in _sse_proc(_adb_cmd(serial, "logcat", "-d", "-b", "crash", "-v", "time")):
            yield line
        yield "data: \n\n"
        yield "data: (logcat is a rolling buffer — a long session after the failure "\
              "can push it out. Use ⤓ Logs zip for the full buffer.)\n\n"
        yield "event: done\ndata: done\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


async def _android_logs_zip(proj: Project, serial: str):
    import tempfile, zipfile
    pkg = proj.bundle_id
    work = tempfile.mkdtemp(prefix="logzip-")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    manifest = [f"Unity build server — Android log bundle",
                f"project: {proj.name}  ({proj.id})", f"device:  {serial}",
                f"app:     {pkg}", f"created: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}", ""]
    try:
        zippath = os.path.join(work, f"devicelogs-{proj.id}-{stamp}.zip")
        with zipfile.ZipFile(zippath, "w", zipfile.ZIP_DEFLATED) as zf:
            note = await _adb_connect_if_wifi(serial)
            if note:
                zf.writestr("commands/adb-connect.txt", note)
            for name, args in (("logcat-unity.txt", ["logcat", "-d", "-v", "time", *_LOGCAT_FILTER]),
                               ("logcat-all.txt", ["logcat", "-d", "-v", "threadtime"]),
                               ("logcat-crash.txt", ["logcat", "-d", "-b", "crash", "-v", "time"])):
                rc, out = await _run_capture(_adb_cmd(serial, *args), timeout=120)
                zf.writestr(name, out)
                manifest.append(f"{name}: {'ok' if rc == 0 else f'rc={rc}'}")
            # App-written logs under persistentDataPath (/sdcard/Android/data/<pkg>/files).
            if pkg:
                dest = os.path.join(work, "appdata")
                os.makedirs(dest, exist_ok=True)
                rc, out = await _run_capture(_adb_cmd(
                    serial, "pull", f"/sdcard/Android/data/{pkg}/files", dest), timeout=180)
                zf.writestr("commands/appdata-pull.txt", out)
                added = 0
                for root_, _d, files in os.walk(dest):
                    for fn in files:
                        low = fn.lower()
                        if low.endswith((".log", ".txt")) or "log" in low:
                            fp = os.path.join(root_, fn)
                            zf.write(fp, os.path.join("app-logs", os.path.relpath(fp, dest)))
                            added += 1
                manifest.append(f"app-logs: {added} file(s) from persistentDataPath")
            zf.writestr("manifest.txt", "\n".join(manifest) + "\n")
        out_zip = os.path.join(tempfile.gettempdir(), os.path.basename(zippath))
        shutil.move(zippath, out_zip)
        return FileResponse(out_zip, filename=os.path.basename(out_zip),
                            media_type="application/zip")
    finally:
        shutil.rmtree(work, ignore_errors=True)


@app.get("/device-logs/{project_id}")
async def device_logs(project_id: str, device: str = ""):
    """Stream the device console (xcrun devicectl) for a project's target device,
    so the app's runtime output (addressables errors, exceptions) is visible in
    the UI. Filtered to the app's process when possible. SSE, like build logs.
    Android projects stream adb logcat instead. ?device=<id> picks the device."""
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    target = await _log_target(proj, device)
    if proj.platform == "android":
        return _android_device_logs(proj, target)

    if not proj.bundle_id:
        raise HTTPException(status_code=400, detail="project has no bundle id to launch")

    async def gen():
        # devicectl has NO `console` command. The reliable way to see a Unity
        # app's Debug.Log output is to LAUNCH it with --console attached, which
        # streams the app's stdout/stderr as it runs. This also (re)launches the
        # app, so the user doesn't launch it separately.
        # Correct, verified form: launch with --console attaches the app's
        # stdout/stderr (Unity Debug.Log). devicectl has no standalone console
        # command, so launching with --console is the supported way to see output.
        cmd = ["xcrun", "devicectl", "device", "process", "launch",
               "--console", "--device", target, proj.bundle_id]
        yield f"data: launching {proj.bundle_id} with console attached…\n\n"
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, **hproc.group_kwargs(),
                limit=1024 * 1024)   # tolerate long lines (see build reader note)
        except Exception as e:
            yield f"data: could not launch with console: {e!r}\n\n"
            yield "event: done\ndata: error\n\n"; return
        try:
            import time as _t
            start = _t.time()
            assert proc.stdout is not None
            # Chunked read so an over-long console line can't kill the stream.
            buf = b""
            while True:
                chunk = await proc.stdout.read(16384)
                if not chunk:
                    if buf:
                        yield f"data: {buf.decode(errors='replace')}\n\n"
                    break
                buf += chunk
                while b"\n" in buf:
                    one, buf = buf.split(b"\n", 1)
                    yield f"data: {one.decode(errors='replace')}\n\n"
                if _t.time() - start > 180:   # 3 min cap
                    yield "data: --- stopped after 3 min; tap again to resume ---\n\n"
                    break
        finally:
            hproc.signal_group(proc.pid, Sig.TERMINATE)
        yield "event: done\ndata: done\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


async def _run_capture(cmd: list[str], timeout: int = 300) -> tuple[int, str]:
    """Run a command, return (returncode, combined stdout+stderr). Used by the
    log-zip endpoint, which doesn't stream — it just collects everything."""
    header = "$ " + " ".join(cmd) + "\n"
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, **hproc.group_kwargs(),
            limit=1024 * 1024)
    except FileNotFoundError:
        return 127, header + f"(command not found: {cmd[0]})\n"
    except Exception as e:
        return 1, header + f"(failed to run: {e!r})\n"
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        hproc.signal_group(proc.pid, Sig.TERMINATE)
        return 124, header + "(timed out)\n"
    return proc.returncode or 0, header + (out.decode(errors="replace") if out else "")


@app.get("/device-logs-zip/{project_id}")
async def device_logs_zip(project_id: str, minutes: int = 30, device: str = ""):
    """Collect ALL last-run log sources into a single downloadable zip:
      - the app-written log file(s) from the data container (the full file, not
        the truncated live view),
      - crash reports (.ips) matching the app, plus an index of all crash files,
      - the unified log (if `log collect` works on this host), and
      - a manifest.txt describing what was and wasn't collected.
    This is the right way to grab a long play session's logs — it can be many MB,
    so it's a file download, not a stream. Does NOT relaunch the app.
    """
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    udid = await _log_target(proj, device)
    if proj.platform == "android":
        return await _android_logs_zip(proj, udid)
    proc_name = (getattr(proj, "device_process_name", "") or "").strip()
    if not proc_name and proj.bundle_id:
        proc_name = proj.bundle_id.split(".")[-1]

    import tempfile, os as _os, shutil as _sh, zipfile, re as _re, time as _t
    work = tempfile.mkdtemp(prefix="logzip-")
    manifest: list[str] = []
    stamp = _t.strftime("%Y%m%d-%H%M%S")

    def note(s: str):
        manifest.append(s)

    try:
        note(f"Unity build server — last-run log bundle")
        note(f"project: {proj.name}  ({proj.id})")
        note(f"device:  {udid}")
        note(f"app:     {proj.bundle_id}  (process ~{proc_name})")
        note(f"created: {_t.strftime('%Y-%m-%d %H:%M:%S %Z')}")
        note("")

        zippath = _os.path.join(work, f"devicelogs-{proj.id}-{stamp}.zip")
        zf = zipfile.ZipFile(zippath, "w", zipfile.ZIP_DEFLATED)

        # --- 1. App container: pull it and add every log/txt file --------------
        if proj.bundle_id:
            contdir = _os.path.join(work, "container")
            _os.makedirs(contdir, exist_ok=True)
            rc, out = await _run_capture(
                ["xcrun", "devicectl", "device", "copy", "from",
                 "--device", udid, "--domain-type", "appDataContainer",
                 "--domain-identifier", proj.bundle_id, "--user", "mobile",
                 "--source", ".", "--destination", contdir], timeout=180)
            zf.writestr("commands/container-pull.txt", out)
            added = 0
            for root_, _dirs, files in _os.walk(contdir):
                for fn in files:
                    low = fn.lower()
                    if (low.endswith(".log") or low.endswith(".txt")
                            or "log" in low or "player" in low or "output" in low):
                        fp = _os.path.join(root_, fn)
                        rel = _os.path.relpath(fp, contdir)
                        try:
                            zf.write(fp, _os.path.join("app-logs", rel))
                            added += 1
                        except Exception as e:
                            note(f"  (couldn't add {rel}: {e!r})")
            note(f"app-logs: {added} file(s) from the data container"
                 + ("" if added else "  — NONE (app writes no log file on iOS by default)"))
        else:
            note("app-logs: skipped (project has no bundle id)")

        # --- 2. Crash reports --------------------------------------------------
        crashdir = _os.path.join(work, "crashes")
        _os.makedirs(crashdir, exist_ok=True)
        rc, out = await _run_capture(
            ["xcrun", "devicectl", "device", "copy", "from",
             "--device", udid, "--domain-type", "systemCrashLogs",
             "--source", ".", "--destination", crashdir], timeout=120)
        zf.writestr("commands/crash-pull.txt", out)
        core = _re.sub(r"[^A-Za-z0-9]", "", proc_name).lower() if proc_name else ""
        allcrash, appcrash = [], 0
        for root_, _dirs, files in _os.walk(crashdir):
            for fn in files:
                if not (fn.endswith(".ips") or fn.endswith(".crash") or fn.endswith(".panic")):
                    continue
                allcrash.append(fn)
                fp = _os.path.join(root_, fn)
                # App-matching crashes go in crashes/app/, the rest in crashes/all/.
                if core and core in _re.sub(r"[^A-Za-z0-9]", "", fn).lower():
                    zf.write(fp, _os.path.join("crashes", "app", fn)); appcrash += 1
                else:
                    zf.write(fp, _os.path.join("crashes", "all", fn))
        zf.writestr("crashes/INDEX.txt", "\n".join(sorted(allcrash, reverse=True)))
        note(f"crashes: {len(allcrash)} total on device, {appcrash} matching the app")

        # --- 3. Unified log (best-effort; often fails on Apple Silicon/USB) ----
        archive = _os.path.join(work, "unified.logarchive")
        rc, out = await _run_capture(
            ["sudo", "-n", "log", "collect", "--device-udid", udid,
             "--last", f"{minutes}m", "--output", archive], timeout=180)
        zf.writestr("commands/unified-collect.txt", out)
        if _os.path.isdir(archive):
            # Export a filtered text view so you don't need Console to read it.
            pred = (f'process CONTAINS[c] "{core}" OR processImagePath CONTAINS[c] "{core}"'
                    if core else 'eventType == logEvent')
            rc2, out2 = await _run_capture(
                ["log", "show", "--archive", archive, "--predicate", pred,
                 "--info", "--debug", "--style", "compact"], timeout=180)
            zf.writestr("unified-log.txt", out2)
            # Also zip the raw archive for Console.app.
            for root_, _dirs, files in _os.walk(archive):
                for fn in files:
                    fp = _os.path.join(root_, fn)
                    rel = _os.path.relpath(fp, _os.path.dirname(archive))
                    zf.write(fp, _os.path.join("unified", rel))
            note(f"unified-log: collected ({minutes}m lookback); see unified-log.txt")
        else:
            note("unified-log: NOT collected (log collect failed — see "
                 "commands/unified-collect.txt. On Apple Silicon over USB this "
                 "commonly fails with 'Device not configured'. The app-logs above "
                 "are the primary source.)")

        zf.writestr("manifest.txt", "\n".join(manifest) + "\n")
        zf.close()

        # Move the zip somewhere it survives the finally-cleanup of `work`.
        out_zip = _os.path.join(tempfile.gettempdir(), _os.path.basename(zippath))
        _sh.move(zippath, out_zip)
        return FileResponse(out_zip, filename=_os.path.basename(out_zip),
                            media_type="application/zip")
    finally:
        _sh.rmtree(work, ignore_errors=True)


@app.get("/device-logs-last/{project_id}")
async def device_logs_last(project_id: str, minutes: int = 10, device: str = ""):
    """Retrieve the LAST run's logs from the device WITHOUT relaunching the app.

    Unlike /device-logs (which launches with --console and only shows the run it
    starts), this pulls what iOS has already stored:
      1. The unified log (os_log) — captured into a .logarchive with `log collect`
         and read back filtered to the app process. This holds Unity Debug.Log /
         Addressables errors from the previous run, as long as they're still in
         the device's rolling buffer (hence the `minutes` lookback).
      2. Any recent crash reports (.ips) for the app, pulled via devicectl.
    Neither step starts the app, so a crash log survives and is grabbable after
    the fact. Streamed as SSE so the (slow) `log collect` shows progress.
    """
    proj = reg.get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="no such project")
    udid = await _log_target(proj, device)
    if proj.platform == "android":
        return _android_last_logs(proj, udid)

    # Unity's player process name is the product name, not the bundle id. Default
    # to the bundle id's last path component if no explicit process name is set.
    proc_name = (getattr(proj, "device_process_name", "") or "").strip()
    if not proc_name and proj.bundle_id:
        proc_name = proj.bundle_id.split(".")[-1]

    async def run(cmd: list[str], timeout: int = 300):
        """Run a command, stream stdout/stderr lines. Returns returncode."""
        yield f"data: $ {' '.join(cmd)}\n\n"
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, **hproc.group_kwargs(),
                limit=1024 * 1024)
        except FileNotFoundError:
            yield f"data: (command not found: {cmd[0]})\n\n"
            return
        except Exception as e:
            yield f"data: (failed to run: {e!r})\n\n"
            return
        import time as _t
        start = _t.time()
        assert proc.stdout is not None
        buf = b""
        while True:
            try:
                chunk = await asyncio.wait_for(proc.stdout.read(16384), timeout=5)
            except asyncio.TimeoutError:
                if _t.time() - start > timeout:
                    yield "data: (timed out)\n\n"
                    hproc.signal_group(proc.pid, Sig.TERMINATE)
                    break
                continue
            if not chunk:
                if buf:
                    yield f"data: {buf.decode(errors='replace')}\n\n"
                break
            buf += chunk
            while b"\n" in buf:
                one, buf = buf.split(b"\n", 1)
                yield f"data: {one.decode(errors='replace')}\n\n"
        await proc.wait()

    async def gen():
        import tempfile, os as _os, shutil as _sh
        workdir = tempfile.mkdtemp(prefix="devlogs-")
        archive = _os.path.join(workdir, "last.logarchive")
        try:
            yield f"data: === Fetching last-run logs for {proc_name or '(app)'} (no relaunch) ===\n\n"
            yield f"data: device {udid}, looking back {minutes} min\n\n"

            # --- 1. Unified log snapshot (does NOT launch the app) -------------
            # `log collect` grabs the device's in-memory log into a .logarchive.
            # Collecting from an ATTACHED DEVICE requires root, so we run it via
            # `sudo -n` (non-interactive). If passwordless sudo isn't set up for
            # this one command, that fails cleanly and we tell the user the exact
            # sudoers line to add (see the message below).
            yield "data: \n\n"
            yield "data: --- collecting unified log (needs sudo; ~15-30s) ---\n\n"
            collected = True
            async for line in run(
                ["sudo", "-n", "log", "collect", "--device-udid", udid,
                 "--last", f"{minutes}m", "--output", archive],
                timeout=180):
                yield line
            if not _os.path.isdir(archive):
                collected = False
                yield "data: (unified-log collect didn't produce an archive.)\n\n"
                yield "data: 'log collect' needs root for an attached device. Enable it "\
                      "once (no password prompt afterwards) by running on the mini:\n\n"
                yield "data:     sudo ./dev/enable-devicelogs-sudo.sh\n\n"
                yield "data: That installs a sudoers rule for ONLY 'log collect'. The crash "\
                      "pull below needs no root and still works.\n\n"

            # --- 2. Read it back, filtered to the app process -----------------
            if collected:
                yield "data: \n\n"
                yield f"data: --- app log (~{proc_name}) from the archive ---\n\n"
                # Match forgivingly: the Unity process name is the PRODUCT name
                # (e.g. "VoxelMage"), which may differ from the bundle-id tail
                # (e.g. "Voxel-Mage") by punctuation/casing. Strip non-alphanumerics
                # and match on CONTAINS so either spelling hits. Falls back to all
                # log events if we have no name at all.
                import re as _re
                core = _re.sub(r"[^A-Za-z0-9]", "", proc_name) if proc_name else ""
                if core:
                    pred = (f'process CONTAINS[c] "{core}" '
                            f'OR processImagePath CONTAINS[c] "{core}"')
                else:
                    pred = 'eventType == logEvent'
                async for line in run(
                    ["log", "show", "--archive", archive,
                     "--predicate", pred, "--info", "--debug",
                     "--style", "compact"],
                    timeout=120):
                    yield line

            # --- 2c. Hunt for an app-written log file in the container ---------
            # Unity on iOS logs to the device console by default (no file), but an
            # app CAN write its own log (e.g. via Application.logMessageReceived)
            # into its data container. We don't know where, so pull the WHOLE
            # container and walk it for .log/.txt files. No root needed.
            if proj.bundle_id:
                yield "data: \n\n"
                yield "data: --- hunting for an app-written log file in the container ---\n\n"
                contdir = _os.path.join(workdir, "container")
                _os.makedirs(contdir, exist_ok=True)
                async for line in run(
                    ["xcrun", "devicectl", "device", "copy", "from",
                     "--device", udid,
                     "--domain-type", "appDataContainer",
                     "--domain-identifier", proj.bundle_id,
                     "--user", "mobile",
                     "--source", ".",
                     "--destination", contdir],
                    timeout=180):
                    yield line
                # Find candidate log files: by extension, or named like a log.
                logcands = []
                for root_, _dirs, files in _os.walk(contdir):
                    for fn in files:
                        low = fn.lower()
                        if (low.endswith(".log") or low.endswith(".txt")
                                or "log" in low or "player" in low or "output" in low):
                            fp = _os.path.join(root_, fn)
                            rel = _os.path.relpath(fp, contdir)
                            try:
                                sz = _os.path.getsize(fp); mt = _os.path.getmtime(fp)
                            except OSError:
                                sz, mt = 0, 0
                            logcands.append((mt, sz, rel, fp))
                logcands.sort(reverse=True)   # newest first
                if not logcands:
                    yield "data: (no .log/.txt files anywhere in the container. Unity "\
                          "isn't writing a Player.log here — on iOS it logs to the device "\
                          "console by default. To get a file, add a log sink in-app that "\
                          "writes to Application.persistentDataPath.)\n\n"
                else:
                    yield f"data: found {len(logcands)} candidate log file(s):\n\n"
                    for _mt, sz, rel, _fp in logcands[:30]:
                        yield f"data:   {rel}  ({sz} bytes)\n\n"
                    # Print the newest few in full (tail-limited).
                    for _mt, _sz, rel, fp in logcands[:3]:
                        yield f"data: \n\n"
                        yield f"data: ===== {rel} (last 2000 lines) =====\n\n"
                        try:
                            with open(fp, "r", errors="replace") as fh:
                                for ln in fh.read().splitlines()[-2000:]:
                                    yield f"data: {ln}\n\n"
                        except Exception as e:
                            yield f"data: (couldn't read {rel}: {e!r})\n\n"

            # --- 3. Recent crash reports (.ips) from the system crash store ----
            # The RIGHT domain for crashes is systemCrashLogs, not the app
            # container. This pulls recent .ips crash reports (device-wide).
            yield "data: \n\n"
            yield "data: --- recent crash reports (systemCrashLogs) ---\n\n"
            crashdir = _os.path.join(workdir, "crashes")
            _os.makedirs(crashdir, exist_ok=True)
            async for line in run(
                ["xcrun", "devicectl", "device", "copy", "from",
                 "--device", udid,
                 "--domain-type", "systemCrashLogs",
                 "--source", ".",
                 "--destination", crashdir],
                timeout=120):
                yield line
            # List EVERY crash file pulled, newest first, so you can see what's
            # there even if the name doesn't obviously match. Then print the full
            # contents of ones that match the app (Unity product name), and just
            # name the rest.
            import re as _re2
            core2 = _re2.sub(r"[^A-Za-z0-9]", "", proc_name).lower() if proc_name else ""
            crashfiles = []
            for root_, _dirs, files in _os.walk(crashdir):
                for fn in files:
                    if fn.endswith(".ips") or fn.endswith(".crash") or fn.endswith(".panic"):
                        fp = _os.path.join(root_, fn)
                        try:
                            mt = _os.path.getmtime(fp)
                        except OSError:
                            mt = 0
                        crashfiles.append((mt, fn, fp))
            crashfiles.sort(reverse=True)   # newest first

            if not crashfiles:
                yield "data: (no .ips/.crash files were pulled — the crash store is "\
                      "empty or has nothing for this device. A graceful failure like "\
                      "an HTTP 401 does NOT crash, so it won't appear here — use the "\
                      "unified log above for those.)\n\n"
            else:
                yield f"data: pulled {len(crashfiles)} crash file(s) (newest first):\n\n"
                for _mt, fn, _fp in crashfiles[:40]:
                    yield f"data:   {fn}\n\n"
                # Print full contents of app-matching reports (or all, if we have
                # no name to match and there are only a few).
                shown = 0
                for _mt, fn, fp in crashfiles:
                    nmatch = core2 and core2 in _re2.sub(r"[^A-Za-z0-9]", "", fn).lower()
                    if not (nmatch or (not core2 and len(crashfiles) <= 5)):
                        continue
                    shown += 1
                    yield f"data: \n\n"
                    yield f"data: ===== {fn} =====\n\n"
                    try:
                        with open(fp, "r", errors="replace") as fh:
                            for ln in fh.read().splitlines()[:500]:
                                yield f"data: {ln}\n\n"
                    except Exception as e:
                        yield f"data: (couldn't read {fn}: {e!r})\n\n"
                if shown == 0:
                    yield f"data: \n\n"
                    yield f"data: (none of the pulled crash files match '{proc_name}'. "\
                          "If your app crashed, it may be under a different process "\
                          "name — the list above shows everything available.)\n\n"

            yield "event: done\ndata: done\n\n"
        finally:
            try:
                _sh.rmtree(workdir, ignore_errors=True)
            except Exception:
                pass

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/artifact/{build_id}")
async def download_artifact(build_id: str):
    b = find_build(build_id)
    if not b or not b.artifact or not Path(b.artifact).exists():
        raise HTTPException(status_code=404, detail="no artifact for this build")
    p = Path(b.artifact)
    # A .app or .xcarchive is a directory; zip it on the fly for download.
    if p.is_dir():
        import tempfile, zipfile
        tmp = Path(tempfile.gettempdir()) / f"{b.id}-{p.name}.zip"
        if not tmp.exists():
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for f in p.rglob("*"):
                    z.write(f, f.relative_to(p.parent))
        return FileResponse(str(tmp), filename=tmp.name)
    return FileResponse(str(p), filename=p.name)


def _symbols_of(build_id: str) -> tuple:
    b = find_build(build_id)
    if not b or not b.artifact or not Path(b.artifact).exists():
        raise HTTPException(status_code=404, detail="no artifact for this build")
    if not b.symbols or not Path(b.symbols).exists():
        raise HTTPException(status_code=404, detail="this build has no debug symbols")
    return b, Path(b.artifact), Path(b.symbols)


@app.get("/artifact/{build_id}/symbols")
async def download_symbols(build_id: str):
    """The build's debug symbols zip on its own (Play / Meta / crash reporter upload)."""
    _b, _art, sym = _symbols_of(build_id)
    return FileResponse(str(sym), filename=sym.name, media_type="application/zip")


@app.get("/artifact/{build_id}/bundle")
async def download_bundle(build_id: str):
    """The artifact and its symbols zip in one download."""
    b, art, sym = _symbols_of(build_id)
    import tempfile
    stem = (art.stem if art.is_file() else art.name).replace(" ", "_")
    dest = Path(tempfile.gettempdir()) / f"{b.id}-{stem}-with-symbols.zip"
    path = await asyncio.to_thread(symbolsmod.bundle, art, sym, dest)
    return FileResponse(path, filename=dest.name.split("-", 1)[1], media_type="application/zip")


def _reject_derived(b: Build, what: str) -> None:
    """Install / distribute runs only reuse another build's artifact: point
    the caller at that build instead."""
    if is_derived(b):
        raise HTTPException(status_code=400, detail=(
            f"This is {'an' if b.source == 'install' else 'a'} {b.source} run, not a build — it can't be {what} itself. "
            + (f"Use the build it came from ({b.from_build})." if b.from_build else "")).strip())


@app.post("/build/{project_id}/install/{build_id}")
async def install_artifact(project_id: str, build_id: str, request: Request,
                           x_build_token: str = Header(default="")):
    """Re-run a device install for an already-built artifact. Body
    {"devices": [...]} picks the targets (the UI's device picker); omitted =
    the project's defaults."""
    _check_token(x_build_token)
    proj = reg.get(project_id)
    b = find_build(build_id)
    if not proj or not b or not b.artifact:
        raise HTTPException(status_code=404, detail="no such project/build/artifact")
    _reject_derived(b, "installed")
    _require_ready(proj)
    if (b.platform or proj.platform or "ios") not in DEVICE_PLATFORMS:
        raise HTTPException(status_code=400, detail=f"{PLATFORM_LABELS.get(b.platform, b.platform)} builds "
                            "don't install onto devices — download the zip (⤓) instead.")
    body = await _json_body(request)
    devs = validate_device_ids(proj, body.get("devices"))
    if not devs and not default_device_ids(proj):
        raise HTTPException(status_code=400, detail="pick at least one device")
    check_sim_mix(proj, devs, sim=bool(b.sim))
    # Enqueue a lightweight install-only build; the script sees UBS_INSTALL_ONLY.
    nb = enqueue(proj, "install", True, devices=devs, sim=bool(b.sim))
    nb.artifact = b.artifact
    nb.from_build = b.id
    _inherit_source(nb, b)
    apply_launch_choice(nb, body)
    save_active()
    return JSONResponse(nb.public())


@app.post("/build/{project_id}/distribute/{build_id}")
async def distribute_build(project_id: str, build_id: str, request: Request, force: bool = False,
                           x_build_token: str = Header(default="")):
    """Export a built archive for App Store and upload it to TestFlight.
    409 when the ship guard refuses it; ?force=1 (or {"force": true}) overrides."""
    _check_token(x_build_token)
    proj = reg.get(project_id)
    b = find_build(build_id)
    if not proj or not b:
        raise HTTPException(status_code=404, detail="no such project/build")
    _reject_derived(b, "distributed")
    if (b.platform or proj.platform) == "windows":
        raise HTTPException(status_code=400, detail="Distribute is TestFlight-only. "
                            "For Windows, use ☁ Steam on the build (set the target's Steam "
                            "content folder and upload batch file first).")
    if (b.platform or proj.platform) == "android":
        raise HTTPException(status_code=400, detail="Distribute is TestFlight-only for now. "
                            "For Android, download the APK/AAB and sideload it, upload it to "
                            "Play Console, or push it to a Quest release channel.")
    if not (ASC_KEY_ID and ASC_ISSUER_ID and ASC_KEY_PATH):
        raise HTTPException(status_code=400, detail="App Store Connect key not configured "
                            "(set asc_key_id / asc_issuer_id / asc_key_path in config.json)")
    if b.sim:
        raise HTTPException(status_code=400, detail="Simulator builds can't go to TestFlight — "
                            "distribute a device build")
    archive = _find_archive(b)
    if not archive:
        raise HTTPException(status_code=404, detail="no .xcarchive for this build to distribute")
    await ship_guard(proj, b, await _force_flag(request, force))
    nb = enqueue(proj, "distribute", False)
    nb.artifact = archive   # the build script reads this as UBS_DISTRIBUTE_ARCHIVE
    nb.from_build = b.id
    _inherit_source(nb, b)
    save_active()
    return JSONResponse(nb.public())


def steam_setup_problem(proj: Project) -> str:
    """Why this target can't upload to Steam from this machine ("" = it can)."""
    if (proj.platform or "ios") != "windows":
        return "Steam uploads are for Windows targets"
    if not proj.steam_content_dir or not proj.steam_upload_script:
        return "set the Steam content folder and upload batch file in the target's Edit panel"
    if not Path(proj.steam_upload_script).expanduser().is_file():
        return f"upload batch file not found on this machine: {proj.steam_upload_script}"
    if not Path(proj.steam_content_dir).expanduser().is_dir():
        return f"Steam content folder not found on this machine: {proj.steam_content_dir}"
    return ""


@app.post("/build/{project_id}/steam/{build_id}")
async def steam_upload(project_id: str, build_id: str, request: Request, force: bool = False,
                       x_build_token: str = Header(default="")):
    """Hand a finished Windows build to the target's SteamPipe ContentBuilder:
    fill its content folder with the player and run its upload batch file
    (scripts/ubsbuild/steam.py). Queued like Distribute, with its own log.
    409 when the ship guard refuses it; ?force=1 (or {"force": true}) overrides."""
    _check_token(x_build_token)
    proj = reg.get(project_id)
    b = find_build(build_id)
    if not proj or not b or b.project_id != project_id:
        raise HTTPException(status_code=404, detail="no such project/build")
    _reject_derived(b, "uploaded")
    _require_ready(proj)
    if (b.platform or proj.platform) != "windows":
        raise HTTPException(status_code=400, detail="Steam uploads are for Windows builds")
    if b.state != "success" or not b.artifact or not b.artifact.lower().endswith(".zip") \
            or not Path(b.artifact).exists():
        raise HTTPException(status_code=400, detail="that build has no Windows zip any more — rebuild it")
    why = steam_setup_problem(proj)
    if why:
        raise HTTPException(status_code=400, detail=why)
    await ship_guard(proj, b, await _force_flag(request, force))
    nb = enqueue(proj, "steam", False)
    nb.artifact = b.artifact      # build.py steam reads it as UBS_INSTALL_ARTIFACT
    nb.from_build = b.id
    _inherit_source(nb, b)
    save_active()
    return JSONResponse(nb.public())


# --------------------------------------------------------------------------- #
# Background jobs (app/jobs.py): deletions that outlive the page that asked.
# --------------------------------------------------------------------------- #

JOBS = jobsmod.Jobs()


@app.get("/api/jobs")
async def api_jobs():
    """Running background jobs and the last few finished ones (newest first)."""
    return {"jobs": JOBS.list()}


@app.get("/api/jobs/{job_id}")
async def api_job(job_id: str):
    j = JOBS.get(job_id)
    if not j:
        raise HTTPException(status_code=404, detail="no such job (finished long ago, or the server restarted)")
    return j.public()


def _delete_one_build(b: "Build") -> bool:
    """Remove a build's output dir (only under OUTPUT_ROOT), its log, and its
    history entry. Never deletes a build that's currently running or queued."""
    files = _detach_build(b)
    if files is None:
        return False
    _remove_build_files(files)
    return True


def _detach_build(b: "Build") -> Optional[tuple]:
    """The quick half of deleting a build, on the event loop: take it out of
    the history (it disappears from every list at once) and return what's
    left on disk for _remove_build_files. None for an in-flight build."""
    if (CURRENT and CURRENT.id == b.id) or any(q.id == b.id for q in QUEUE):
        return None   # don't delete an in-flight build
    try:
        HISTORY.remove(b)
    except ValueError:
        pass
    out = None
    if b.output_dir:
        p = Path(b.output_dir).resolve()
        if str(p).startswith(str(OUTPUT_ROOT.resolve())):
            out = p
    return (out, b.log_path)


def _remove_build_files(files: tuple) -> None:
    """The slow half (run it in a thread): the output folder and the log."""
    out, log = files
    if out is not None and out.exists():
        shutil.rmtree(out, ignore_errors=True)
    try:
        if log.exists():
            log.unlink()
    except OSError:
        pass


def _builds_delete_job(title: str, kind: str, detached: list, run_dirs: list, summary: dict):
    """Background job deleting the files of builds already taken out of the
    history (and launch-run folders already hidden): see app/jobs.py."""
    async def work(job: jobsmod.Job) -> dict:
        total = len(detached) + len(run_dirs)
        job.progress(0, total, f"Deleting {len(detached)} build(s)…" if detached else "Deleting deployment logs…")
        for i, files in enumerate(detached, 1):
            await asyncio.to_thread(_remove_build_files, files)
            job.progress(i)
        for j, d in enumerate(run_dirs, 1):
            await asyncio.to_thread(shutil.rmtree, d, True)
            job.progress(len(detached) + j)
        bits = [f"deleted {summary['removed']} build(s)"]
        if run_dirs:
            bits.append(f"{len(run_dirs)} deployment log run(s)")
        msg = " and ".join(bits)
        if summary.get("locked"):
            msg += f"; kept {summary['locked']} locked"
        job.progress(message=msg[0].upper() + msg[1:] + ".")
        return summary
    return JOBS.start(kind, title, work)


@app.get("/api/builds")
async def list_builds(offset: int = 0, limit: int = 20, project_id: str = "", state: str = "",
                      group_id: str = ""):
    """Paginated full build history (newest first). The UI pages through this;
    /status still carries just the few most-recent for the live top view.
    state=success → only successful; state=failed → failed, cancelled or
    interrupted; any other value → that exact state."""
    bad = {"failed", "cancelled", "interrupted"}
    in_group = {p.id for p in reg.list() if p.group == group_id} if group_id else None
    def keep(b: Build) -> bool:
        if project_id and b.project_id != project_id:
            return False
        if in_group is not None and b.project_id not in in_group:
            return False
        if state == "failed":
            return b.state in bad
        return not state or b.state == state
    items = [b for b in HISTORY if keep(b)]
    total = len(items)
    page = items[offset: offset + max(1, min(limit, 200))]
    return {"total": total, "offset": offset, "limit": limit,
            "builds": [b.public() for b in page]}


@app.get("/api/builds/{build_id}")
async def get_build(build_id: str):
    """One build (for deep links: the UI opens #build=<id>)."""
    b = find_build(build_id)
    if not b:
        raise HTTPException(status_code=404, detail="no such build")
    return b.public()


def _inherit_source(nb: Build, b: Build) -> None:
    """Install / distribute runs reuse another build's artifact: show that
    build's branch, commit and version rather than the target's current ones."""
    for f in ("branch", "merge_from", "merge_from_sha", "branch_base_sha", "commit_sha", "commit_subject", "commit_author",
              "commit_time", "version", "build_number"):
        setattr(nb, f, getattr(b, f))


def _repo_web_url(repo_url: str) -> str:
    """Browser URL of a git remote (GitHub, Gitea, GitLab...), or "" if it
    can't be guessed. https://user:tok@host/a/b.git, git@host:a/b.git and
    ssh://git@host:22/a/b.git all become https://host/a/b (http kept as is)."""
    u = (repo_url or "").strip()
    if not u or u.startswith(("/", "file:")):
        return ""
    m = re.match(r"^(https?)://(?:[^@/]+@)?([^/]+)/(.+?)(?:\.git)?/?$", u)
    if m:
        return f"{m.group(1)}://{m.group(2)}/{m.group(3)}"
    m = re.match(r"^ssh://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+?)(?:\.git)?/?$", u)
    if m:
        return f"https://{m.group(1)}/{m.group(2)}"
    m = re.match(r"^(?:[^@/]+@)?([^/:]+):(?!\d+/)(.+?)(?:\.git)?/?$", u)
    if m:
        return f"https://{m.group(1)}/{m.group(2)}"
    return ""


async def _merge_details(b: Build, proj, web: str) -> Optional[dict]:
    """What the auto-merge brought into this build: the merged-in branch's head
    commit, the target's own tip, and the newest commits between them.

    Recorded by build.sh (merge-from.txt) for new builds. For older ones it is
    read off the build's commit: merges are --no-ff, so a merge commit's 2nd
    parent is the merged-in head and its 1st the target's tip (inferred)."""
    cwd = proj.local_path
    if not cwd or not Path(cwd, ".git").exists():
        return None
    head, base, inferred = b.merge_from_sha, b.branch_base_sha, False
    if not head and b.commit_sha:
        p2 = await repostatus._resolve(cwd, f"{b.commit_sha}^2")
        if p2:
            head, base, inferred = p2, await repostatus._resolve(cwd, f"{b.commit_sha}^1"), True
    if not head:
        return None
    name = b.merge_from or (proj.merge_from if inferred else "")
    info = await repostatus._commit_info(cwd, head)
    out = {"branch": name, "inferred": inferred, "head": info,
           "head_url": f"{web}/commit/{info.get('sha') or head}" if web else "",
           "count": None, "commits": [], "up_to_date": False}
    if base:
        # Commits the merge brought in (on the merged branch, not yet on ours).
        out["count"] = await repostatus._count(cwd, f"{base}..{head}", no_merges=True)
        out["commits"] = await repostatus._pending_commits(cwd, [head], [base], n=5)
        # Nothing new: the target already had them, so no merge commit was made.
        out["up_to_date"] = out["count"] == 0
        if web:
            out["compare_url"] = f"{web}/compare/{base[:12]}...{head[:12]}"
    return out


@app.get("/api/builds/{build_id}/details")
async def build_details(build_id: str):
    """One build plus what the build-info modal shows: the commit's subject /
    author / time (from the local clone, cached on the build) and web links."""
    b = find_build(build_id)
    if not b:
        raise HTTPException(status_code=404, detail="no such build")
    proj = reg.get(b.project_id)
    if b.commit_sha and not b.commit_subject and proj and proj.local_path \
            and Path(proj.local_path, ".git").exists():
        info = await repostatus._commit_info(proj.local_path, b.commit_sha)
        if info.get("subject") or info.get("author"):
            if len(info.get("sha", "")) > len(b.commit_sha):
                b.commit_sha = info["sha"]
            b.commit_subject = info.get("subject", "")
            b.commit_author = info.get("author", "")
            b.commit_time = int(info.get("time") or 0)
            if b in HISTORY:
                save_history()
    d = b.public()
    d["branch_inferred"] = False
    if not b.branch and b.commit_sha and proj and proj.local_path \
            and Path(proj.local_path, ".git").exists():
        # Builds from before branches were recorded: name the remote branches
        # that contain the commit, the target's own branch first. A guess, so
        # it is shown as one and not saved.
        rc, out = await repostatus._git(proj.local_path, "branch", "-r", "--contains", b.commit_sha,
                                        "--format=%(refname:short)", timeout=10)
        names = [n.split("/", 1)[1] for n in out.splitlines()
                 if rc == 0 and "/" in n and not n.endswith("/HEAD")]
        if proj.branch in names:
            names = [proj.branch]
        if names:
            d["branch"] = ", ".join(names[:3]) + (" …" if len(names) > 3 else "")
            d["branch_inferred"] = True
    web = _repo_web_url(proj.repo_url) if proj else ""
    d["merge"] = await _merge_details(b, proj, web) if proj else None
    d["commit_url"] = f"{web}/commit/{b.commit_sha}" if web and b.commit_sha else ""
    d["log_size"] = b.log_path.stat().st_size if b.log_path.exists() else 0
    src = find_build(b.from_build) if b.from_build else None
    d["from_build_label"] = (src.public().get("version_label") or src.id) if src else ""
    return d


@app.patch("/api/builds/{build_id}")
async def label_build(build_id: str, request: Request, x_build_token: str = Header(default="")):
    """Update a build's user metadata. Body (any subset):
    {"label": "demo for Dan"} sets the tag; {"locked": true} protects it from
    "trim to current" / output pruning and from deletion until unlocked."""
    _check_token(x_build_token)
    b = find_build(build_id)
    if not b:
        raise HTTPException(status_code=404, detail="no such build")
    body = await request.json()
    if "label" in body:
        b.label = str(body.get("label") or "").strip()[:120]
    if "locked" in body:
        b.locked = bool(body.get("locked"))
    save_history(); save_active()
    return b.public()


@app.delete("/api/builds/{build_id}")
async def delete_build(build_id: str, x_build_token: str = Header(default=""),
                       background: bool = Query(default=False)):
    """background=1: answer at once with {"removed": true, "job": {...}} and
    delete the files in a background job (GET /api/jobs)."""
    _check_token(x_build_token)
    b = find_build(build_id)
    if not b:
        raise HTTPException(status_code=404, detail="no such build")
    if b.locked:
        raise HTTPException(status_code=409, detail="build is locked; unlock it first")
    files = _detach_build(b)
    if files is None:
        raise HTTPException(status_code=409, detail="build is running or queued; cancel it first")
    save_history()
    if background:
        job = _builds_delete_job(f"Delete build: {b.project_name}", "builds-delete", [files], [],
                                 {"removed": 1, "requested": 1, "locked": 0, "runs_removed": 0})
        return {"removed": True, "job": job.public()}
    await asyncio.to_thread(_remove_build_files, files)
    return {"removed": True}


@app.post("/api/builds/delete")
async def batch_delete_builds(request: Request, x_build_token: str = Header(default="")):
    """Delete many builds at once. Body: {"ids": [...]} to delete specific builds,
    or a rule: {"keep_current": true} (per target, everything older than its
    newest successful build, plus every failed / cancelled / interrupted
    build and every install run), {"older_than_days": N} or {"keep_newest": N}; optionally scoped
    with {"project_id": "..."}. Add {"clear_launch_runs": true} to also delete
    the deployment logs of finished launch runs (except those attached to a
    build that's kept). In-flight and locked builds are always skipped.
    {"background": true}: the builds leave the history at once and the answer
    carries {"job": {...}}; their files are deleted by that background job
    (GET /api/jobs), so closing the page doesn't cut it short."""
    _check_token(x_build_token)
    body = await request.json()
    background = bool(body.get("background"))
    ids = set(body.get("ids") or [])
    older_than = body.get("older_than_days")
    keep_newest = body.get("keep_newest")
    keep_current = bool(body.get("keep_current"))
    clear_runs = bool(body.get("clear_launch_runs"))
    project_id = body.get("project_id") or ""

    candidates = [b for b in list(HISTORY) if not project_id or b.project_id == project_id]
    to_delete = []
    if ids:
        to_delete = [b for b in candidates if b.id in ids]
    elif keep_current:
        # Newest successful real build (not an install / distribute run) per
        # target; everything created before it goes, and so does every
        # unsuccessful build and every install run at any age (targets that
        # never succeeded too). Distribute runs past the cutoff are kept as a
        # record of what went to TestFlight.
        current: dict = {}
        for b in candidates:
            if b.state == "success" and not is_derived(b):
                c = current.get(b.project_id)
                if c is None or b.created_at > c.created_at:
                    current[b.project_id] = b
        failed = {"failed", "cancelled", "interrupted"}
        to_delete = [b for b in candidates
                     if b.state in failed or b.source == "install"
                     or (b.project_id in current and b is not current[b.project_id]
                         and b.created_at < current[b.project_id].created_at)]
    elif older_than is not None:
        cutoff = time.time() - float(older_than) * 86400
        to_delete = [b for b in candidates if b.created_at < cutoff]
    elif keep_newest is not None:
        # candidates are newest-first in HISTORY; keep the first N, delete the rest.
        to_delete = candidates[int(keep_newest):]
    else:
        raise HTTPException(status_code=400, detail="specify ids, keep_current, older_than_days, or keep_newest")

    locked = [b for b in to_delete if b.locked]
    to_delete = [b for b in to_delete if not b.locked]
    detached = [f for f in (_detach_build(b) for b in to_delete) if f is not None]
    save_history()
    run_dirs = []
    if clear_runs:
        # Keep the device logs a surviving build links to ("Device logs").
        keep = {b.log_run for b in HISTORY if b.log_run}
        run_dirs = LAUNCH_RUNS.clear_begin(keep)
    summary = {"removed": len(detached), "requested": len(to_delete), "locked": len(locked),
               "runs_removed": len(run_dirs)}
    if background:
        title = "Trim to current" if keep_current else f"Delete {len(detached)} build(s)"
        job = _builds_delete_job(title, "trim" if keep_current else "builds-delete", detached, run_dirs, summary)
        return {**summary, "job": job.public()}
    for f in detached:
        await asyncio.to_thread(_remove_build_files, f)
    for d in run_dirs:
        await asyncio.to_thread(shutil.rmtree, d, True)
    return summary