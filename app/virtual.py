"""
Virtual devices: iOS Simulators and Android Emulators that the server creates,
boots and shuts down itself, so a Launch run or a build's deploy can target
several of them next to the real phones and headsets.

Where they live (off the internal disk, except Apple's simulator runtimes):
  iOS       a private CoreSimulator device set (`xcrun simctl --set <dir>`),
            config "ios_sim_device_set", default <output_root>/../ubs-simulators.
            Xcode's own simulators (and Simulator.app's list) are untouched.
  Android   a standalone SDK with the emulator and system images (config
            "android_emulator_sdk") and the AVDs (config "android_avd_home",
            default <sdk>/avd). dev/setup-android-emulator.sh installs both.

Ids (stable; used in devices.json, project targets and launch plans):
  sim:<UDID>    an iOS Simulator in the server's device set
  avd:<name>    an Android Virtual Device

Lifecycle. A virtual device is always "online" for targeting: shut down just
means it's booted first. Each one holds roughly 1.5-3 GB of RAM while it runs,
so booting is capped (max_running, fewer while a Unity build runs, and a
free-memory floor); a boot for a run waits for a slot. Devices booted for a
run are shut down when the run ends (unless another run took them over);
devices booted by hand are shut down after idle_minutes with nothing running
on them. Everything runs headless (no Simulator.app / emulator window).
"""

from __future__ import annotations

import asyncio
import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import hoststats

SIM_PREFIX = "sim:"
AVD_PREFIX = "avd:"
GB = 1_000_000_000

AVD_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SIM_NAME_RE = re.compile(r"^[^\x00-\x1f/]{1,64}$")
UDID_RE = re.compile(r"^[0-9A-Fa-f-]{36}$")
# Common hardware profiles for new AVDs (avdmanager -d). The full list needs
# Java and takes seconds (`avdmanager list device`); these cover phones/tablets.
AVD_DEVICE_PROFILES = [
    ("pixel_8", "Pixel 8"), ("pixel_7", "Pixel 7"), ("pixel_6", "Pixel 6"),
    ("medium_phone", "Medium Phone"), ("pixel_tablet", "Pixel Tablet"),
    ("medium_tablet", "Medium Tablet"),
]


class VirtualError(Exception):
    """A virtual-device action failed; the message is shown to the user."""


@dataclass
class Config:
    sim_set: Path                       # simctl --set directory
    sdk: Optional[Path]                 # Android SDK with emulator/ + system-images/
    avd_home: Optional[Path]
    state_path: Path                    # owners, emulator pids/ports
    adb: Callable[[], str]
    build_running: Callable[[], bool] = lambda: False
    busy: Callable[[], set] = lambda: set()     # device ids held by an active launch run
    max_running: int = 2
    slots_during_build: int = 1         # max running while a Unity build runs
    min_free_bytes: int = int(2.5 * GB)
    idle_minutes: int = 30              # hand-booted devices: shut down when idle this long (0 = never)
    boot_timeout_s: int = 300
    emulator_args: list = field(default_factory=lambda: ["-gpu", "auto"])
    java_home: Callable[[], str] = lambda: ""


def _run(cmd: list, timeout: float = 30, env: Optional[dict] = None,
         stdin: Optional[str] = None) -> tuple:
    """(rc, stdout, stderr); never raises."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env,
                           input=stdin, start_new_session=True)
        return r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout:.0f}s: {' '.join(cmd[:4])}"
    except (OSError, ValueError) as e:
        return 127, "", f"{cmd[0]}: {e}"


def _pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _mem_available() -> Optional[int]:
    try:
        if hoststats.SAMPLES:
            return hoststats.SAMPLES[-1]["mem"].get("available")
    except Exception:
        pass
    return None


# Width / height pairs that aren't the device's own screen: external
# displays (AirPlay / USB-C up to 8K), texture / capture limits and the like.
_NOT_SCREEN = re.compile(r"extern|airplay|max|limit|texture|camera|capture|video|mirror|tv|hdmi|support", re.I)
# Nothing Apple ships as a built-in iPhone / iPad screen is bigger than this.
_MAX_SCREEN_SIDE = 3400


def _device_screen(bundle: str) -> dict:
    """Screen size of a simulator device type, in pixels, from the plists in
    its bundle. The layout differs between Xcode versions (one main screen,
    or a list of displays on multi-screen models), so dicts holding a numeric
    *width* and *height* count — except ones whose key path says they're
    something else (external displays, limits) or that are too big for a
    built-in screen. Keys naming the main screen win; then the largest
    (the bigger display of a foldable). {} if none."""
    if not bundle:
        return {}
    found = []                                   # (main?, pixels, w, h)

    def walk(x, path="", scale=None):
        if isinstance(x, dict):
            sc = next((v for k, v in x.items() if "scale" in k.lower()
                       and isinstance(v, (int, float)) and v > 0), scale)
            for kw, vw in x.items():
                if "width" not in kw.lower() or not isinstance(vw, (int, float)):
                    continue
                if _NOT_SCREEN.search(path + "/" + kw):
                    continue
                # The height that goes with this width: same prefix, else any.
                stem = re.sub(r"(?i)width", "", kw)
                hk = next((k for k in x if k.lower() == (stem + "height").lower()
                           or re.sub(r"(?i)height", "", k) == stem and "height" in k.lower()), None)
                hk = hk or next((k for k in x if "height" in k.lower() and not _NOT_SCREEN.search(k)), None)
                vh = x.get(hk) if hk else None
                if not isinstance(vh, (int, float)) or vw <= 100 or vh <= 100:
                    continue
                w, h = int(vw), int(vh)
                if sc and sc > 1 and max(w, h) < 1100:       # points, not pixels
                    w, h = int(w * sc), int(h * sc)
                if max(w, h) > _MAX_SCREEN_SIDE:
                    continue
                main = bool(re.search(r"main|screen|display|lcd", path + "/" + kw, re.I))
                found.append((main, w * h, min(w, h), max(w, h)))
            for k, v in x.items():
                if not _NOT_SCREEN.search(str(k)):
                    walk(v, f"{path}/{k}", sc)
        elif isinstance(x, list):
            for v in x:
                walk(v, path, scale)

    for root in (os.path.join(bundle, "Contents", "Resources"), os.path.join(bundle, "Resources"), bundle):
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for n in names:
            if n.endswith(".plist"):
                try:
                    with open(os.path.join(root, n), "rb") as f:
                        walk(plistlib.load(f), n)
                except Exception:
                    continue
        if found:
            break
    if not found:
        return {}
    best = max(found)                            # main-screen keys first, then largest
    return {"width": best[2], "height": best[3]}


def runtime_version(identifier: str) -> str:
    """com.apple.CoreSimulator.SimRuntime.iOS-27-2 -> 27.2"""
    m = re.search(r"\.([A-Za-z]+)-([\d-]+)$", identifier or "")
    return m.group(2).replace("-", ".") if m else ""


def runtime_platform(identifier: str) -> str:
    m = re.search(r"\.([A-Za-z]+)-[\d-]+$", identifier or "")
    return m.group(1) if m else ""


def _version_key(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def _read_ini(path: Path) -> dict:
    out = {}
    try:
        for ln in path.read_text(errors="replace").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def sim_displays(msg: str) -> list:
    """[(id, label)] from simctl's "Cannot choose between 2 displays. Specify
    one with --display: --display=3 LCD-1 (primary-1) 2007x2853 --display=..."."""
    opts = re.findall(r"--display=(\S+)([^-]*(?:-(?!-display)[^-]*)*)", msg)
    out = []
    for i, rest in opts:
        label = " ".join(rest.split())
        # Keep "name (role) WxH"; drop error text simctl appends after it.
        m = re.match(r"(.*?\b\d+x\d+)\b", label)
        out.append((i, m.group(1) if m else label))
    return out


def pick_sim_display(msg: str) -> str:
    """The primary display's id (else the first listed)."""
    opts = sim_displays(msg)
    for test in (lambda l: "(primary)" in l, lambda l: "primary" in l):
        for ident, label in opts:
            if test(label.lower()):
                return ident
    return opts[0][0] if opts else ""


class VirtualDevices:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._lock = threading.Lock()          # state file
        self._slot_lock_obj: Optional[asyncio.Lock] = None
        self._slot_loop = None
        self._booting: set = set()
        self._cache: dict = {}                  # id -> last listed device
        self._idle_since: dict = {}
        self._displays: dict = {}              # sim id -> [(display id, label)] when it has several
        self._waiting: dict = {}               # id -> why a boot is waiting (shown as its state)

    @property
    def _slot_lock(self) -> asyncio.Lock:
        """Created on (and re-bound to) the running event loop."""
        loop = asyncio.get_running_loop()
        if self._slot_lock_obj is None or self._slot_loop is not loop:
            self._slot_lock_obj, self._slot_loop = asyncio.Lock(), loop
        return self._slot_lock_obj

    # ---- availability ------------------------------------------------------ #
    @property
    def ios_ok(self) -> bool:
        return bool(shutil.which("xcrun"))

    @property
    def emulator_bin(self) -> Optional[Path]:
        if not self.cfg.sdk:
            return None
        p = self.cfg.sdk / "emulator" / "emulator"
        return p if p.exists() else None

    @property
    def avdmanager_bin(self) -> Optional[Path]:
        if not self.cfg.sdk:
            return None
        for p in sorted(self.cfg.sdk.glob("cmdline-tools/*/bin/avdmanager"), reverse=True):
            return p
        return None

    def _sim(self, *args) -> list:
        return ["xcrun", "simctl", "--set", str(self.cfg.sim_set), *args]

    def _android_env(self) -> dict:
        env = os.environ.copy()
        if self.cfg.sdk:
            env["ANDROID_SDK_ROOT"] = env["ANDROID_HOME"] = str(self.cfg.sdk)
        if self.cfg.avd_home:
            env["ANDROID_AVD_HOME"] = str(self.cfg.avd_home)
            # Where avdmanager / the emulator keep their own settings; next to
            # the AVDs, so nothing lands in ~/.android on the internal disk.
            env["ANDROID_USER_HOME"] = str(self.cfg.avd_home.parent / ".android-user")
        jh = self.cfg.java_home()
        if jh:
            env["JAVA_HOME"] = jh
            env["PATH"] = f"{jh}/bin:" + env.get("PATH", "")
        return env

    # ---- state file --------------------------------------------------------- #
    def _state(self) -> dict:
        try:
            d = json.loads(self.cfg.state_path.read_text())
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self, d: dict) -> None:
        self.cfg.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cfg.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=2))
        os.replace(tmp, self.cfg.state_path)

    def _update_state(self, fn) -> None:
        with self._lock:
            d = self._state()
            fn(d)
            self._save_state(d)

    def owner(self, dev_id: str) -> str:
        return ((self._state().get("owners") or {}).get(dev_id) or {}).get("by", "")

    def _set_owner(self, dev_id: str, by: str) -> None:
        def f(d):
            o = d.setdefault("owners", {})
            if by:
                o[dev_id] = {"by": by, "at": time.time()}
            else:
                o.pop(dev_id, None)
        self._update_state(f)

    def claim(self, dev_id: str, by: str) -> None:
        """A run takes over a device that was already booted (by an earlier run)."""
        self._set_owner(dev_id, by)

    # ---- listing -------------------------------------------------------------- #
    def list_sync(self) -> list:
        devs = []
        if self.ios_ok:
            devs += self._list_sims()
        if self.cfg.avd_home:
            devs += self._list_avds()
        for d in devs:
            if d["id"] in self._booting and not d["booted"]:
                d["state"] = "booting"
            elif d["id"] in self._waiting and not d["booted"]:
                d["state"] = "waiting to boot: " + self._waiting[d["id"]]
        self._cache = {d["id"]: d for d in devs}
        return devs

    async def list(self) -> list:
        return await asyncio.to_thread(self.list_sync)

    def cached(self, dev_id: str) -> Optional[dict]:
        return self._cache.get(dev_id)

    def transport(self, dev_id: str) -> str:
        d = self._cache.get(dev_id)
        return (d or {}).get("transport", "") if d and d.get("booted") else ""

    def _list_sims(self) -> list:
        self.cfg.sim_set.mkdir(parents=True, exist_ok=True)
        rc, out, _ = _run(self._sim("list", "devices", "-j"), timeout=30)
        try:
            data = json.loads(out) if rc == 0 else {}
        except ValueError:
            data = {}
        res = []
        for rt, items in (data.get("devices") or {}).items():
            plat = runtime_platform(rt)
            if plat not in ("iOS", ""):
                continue
            for s in items or []:
                udid = s.get("udid") or ""
                if not UDID_RE.match(udid):
                    continue
                st = (s.get("state") or "").lower()          # booted / shutdown / booting / shutting down
                avail = s.get("isAvailable", True)
                dt = s.get("deviceTypeIdentifier") or ""
                model = dt.rsplit(".", 1)[-1].replace("-", " ") if dt else "Simulator"
                booted = st == "booted"
                res.append({
                    "id": SIM_PREFIX + udid, "udid": udid, "platform": "ios", "kind": "ios-sim",
                    "virtual": True, "model": model, "name_hint": s.get("name") or model,
                    "os_version": runtime_version(rt), "runtime": rt,
                    "online": bool(avail), "booted": booted,
                    "state": ("booted" if booted else "booting" if st == "booting" else
                              "shutting down" if st == "shutting down" else "shut down")
                             if avail else ("unavailable: " + (s.get("availabilityError") or "runtime missing")),
                    "transport": udid, "connection": "virtual",
                    "family": "ipad" if "ipad" in dt.lower() else "iphone",
                })
        return res

    def _emulators_on_adb(self) -> dict:
        """port -> adb state for running emulators adb can see."""
        adb = self.cfg.adb()
        rc, out, _ = _run([adb, "devices"], timeout=10)
        found = {}
        for ln in out.splitlines():
            m = re.match(r"^emulator-(\d+)\s+(\S+)", ln.strip())
            if m:
                found[int(m.group(1))] = m.group(2)
        return found

    def _list_avds(self) -> list:
        home = self.cfg.avd_home
        try:
            inis = sorted(home.glob("*.ini"))
        except OSError:
            inis = []
        st = self._state()
        emus = dict(st.get("emus") or {})
        on_adb = self._emulators_on_adb() if inis else {}
        # Emulators started outside the server (or before a state reset): ask
        # each unknown one which AVD it runs.
        known_ports = {int(v.get("port") or 0) for v in emus.values()}
        for port, state in on_adb.items():
            if port not in known_ports:
                rc, out, _ = _run([self.cfg.adb(), "-s", f"emulator-{port}", "emu", "avd", "name"], timeout=8)
                name = (out.strip().splitlines() or [""])[0].strip()
                if rc == 0 and AVD_NAME_RE.match(name):
                    emus[name] = {"port": port, "pid": 0, "external": True}
        # Forget emulators that are gone (crashed / killed outside the server).
        dead = [n for n, e in (st.get("emus") or {}).items()
                if not e.get("external") and AVD_PREFIX + n not in self._booting
                and int(e.get("port") or 0) not in on_adb and not _pid_alive(int(e.get("pid") or 0))]
        if dead:
            self._update_state(lambda s: [(s.get("emus") or {}).pop(n, None) for n in dead])
            for n in dead:
                emus.pop(n, None)
        res = []
        for ini in inis:
            name = ini.stem
            if not AVD_NAME_RE.match(name):
                continue
            meta = _read_ini(ini)
            adir = Path(meta.get("path") or (home / f"{name}.avd"))
            cfg = _read_ini(adir / "config.ini")
            sysdir = cfg.get("image.sysdir.1", "").rstrip("/")
            api = re.search(r"android-(\d+)", meta.get("target", "") + " " + sysdir)
            e = emus.get(name) or {}
            port = int(e.get("port") or 0)
            alive = bool(port) and (port in on_adb or _pid_alive(int(e.get("pid") or 0)))
            adb_state = on_adb.get(port, "")
            booted = alive and adb_state == "device" and bool(e.get("ready", e.get("external")))
            model = cfg.get("hw.device.name", "").replace("_", " ").title() or "Emulator"
            res.append({
                "id": AVD_PREFIX + name, "avd": name, "platform": "android", "kind": "android-emu",
                "virtual": True, "model": model,
                "name_hint": cfg.get("avd.ini.displayname") or name.replace("_", " "),
                "os_version": f"API {api.group(1)}" if api else "",
                "image": sysdir, "abi": cfg.get("abi.type", ""),
                "online": bool(self.emulator_bin), "booted": booted,
                "state": ("booted" if booted else "booting" if alive else "shut down")
                         if self.emulator_bin else "emulator not installed (dev/setup-android-emulator.sh)",
                "transport": f"emulator-{port}" if alive else "", "connection": "virtual",
            })
        return res

    def running(self, devs: Optional[list] = None) -> list:
        devs = devs if devs is not None else list(self._cache.values())
        return [d for d in devs if d.get("booted") or d["state"] in ("booting", "shutting down")
                or d["id"] in self._booting]

    def limit(self) -> int:
        n = max(0, int(self.cfg.max_running))
        if self.cfg.build_running():
            n = min(n, max(0, int(self.cfg.slots_during_build)))
        return n

    def capacity(self) -> dict:
        run = self.running()
        mem = _mem_available()
        return {"running": len(run), "limit": self.limit(), "max_running": self.cfg.max_running,
                "build_running": bool(self.cfg.build_running()),
                "mem_available": mem, "min_free": self.cfg.min_free_bytes,
                "running_ids": [d["id"] for d in run]}

    # ---- boot / shutdown ------------------------------------------------------ #
    def _no_slot_reason(self, devs: list) -> str:
        run = self.running(devs)
        lim = self.limit()
        if len(run) >= lim:
            why = f"{len(run)}/{lim} simulators/emulators running"
            if self.cfg.build_running() and lim < self.cfg.max_running:
                why += " while a Unity build runs"
            return why
        mem = _mem_available()
        if mem is not None and mem < self.cfg.min_free_bytes:
            return (f"only {mem / GB:.1f} GB memory free (keeping {self.cfg.min_free_bytes / GB:.1f} GB "
                    "free before booting another)")
        return ""

    async def boot(self, dev_id: str, by: str, wait: bool = True,
                   note: Callable[[str], None] = lambda s: None,
                   should_stop: Callable[[], bool] = lambda: False) -> tuple:
        """Boot (if needed) and wait until it's ready. Returns (transport,
        booted_now). wait=False raises at once when no slot is free; otherwise
        waits for one (checking should_stop)."""
        try:
            d = await self._wait_for_slot(dev_id, by, wait, note, should_stop)
        except BaseException:
            self._waiting.pop(dev_id, None)
            raise
        if d is None:                         # already running
            return self.transport(dev_id), False
        return await self._do_boot(d, dev_id, by, note, should_stop)

    async def _wait_for_slot(self, dev_id, by, wait, note, should_stop):
        """Reserve a boot slot (returns the device) or None if it's already
        booted; waits while every slot is taken."""
        waited = False
        while True:
            async with self._slot_lock:
                devs = await self.list()
                d = next((x for x in devs if x["id"] == dev_id), None)
                if not d:
                    raise VirtualError("no such simulator/emulator (deleted?)")
                if not d["online"]:
                    raise VirtualError(d["state"])
                if d["booted"]:
                    if by and self.owner(dev_id) != "manual":
                        self._set_owner(dev_id, by)
                    self._waiting.pop(dev_id, None)
                    return None
                if d["state"] in ("booting", "shutting down") or dev_id in self._booting:
                    why = f"{d['state']} — waiting"
                else:
                    why = self._no_slot_reason(devs)
                    if not why:
                        self._booting.add(dev_id)
                        break
            if not wait:
                raise VirtualError(f"can't boot now: {why}")
            if should_stop():
                self._waiting.pop(dev_id, None)
                raise VirtualError("stopped while waiting to boot")
            self._waiting[dev_id] = why
            if not waited or why:
                note(f"waiting to boot: {why}")
            waited = True
            await asyncio.sleep(4)
        self._waiting.pop(dev_id, None)
        return d

    async def _do_boot(self, d, dev_id, by, note, should_stop) -> tuple:
        try:
            note("booting")
            self._set_owner(dev_id, by or "manual")
            self._idle_since.pop(dev_id, None)
            if dev_id.startswith(SIM_PREFIX):
                t = await self._boot_sim(d)
            else:
                t = await self._boot_avd(d, should_stop)
        except BaseException:
            self._set_owner(dev_id, "")
            raise
        finally:
            self._booting.discard(dev_id)
        await self.list()
        return t, True

    async def _boot_sim(self, d: dict) -> str:
        udid = d["udid"]
        rc, out, err = await asyncio.to_thread(_run, self._sim("boot", udid), 120)
        if rc != 0 and "current state: Booted" not in (out + err):
            raise VirtualError(f"simctl boot failed: {(err or out).strip()[:300]}")
        rc, out, err = await asyncio.to_thread(_run, self._sim("bootstatus", udid), self.cfg.boot_timeout_s)
        if rc != 0:
            raise VirtualError(f"simulator didn't finish booting: {(err or out).strip()[:300]}")
        return udid

    def _free_port(self) -> int:
        used = set(self._emulators_on_adb())
        used |= {int(v.get("port") or 0) for v in (self._state().get("emus") or {}).values()}
        for port in range(5554, 5684, 2):
            if port not in used and port + 1 not in used:
                return port
        raise VirtualError("no free emulator port (5554-5682)")

    def ensure_platform_tools(self) -> str:
        """The emulator only accepts an SDK folder that has platform-tools/
        (else it "guesses" another root and quits). Point it at the adb the
        server already uses (Unity's), so there's still one adb version.
        Returns a note, "" if nothing was needed."""
        if not self.cfg.sdk:
            return ""
        pt = self.cfg.sdk / "platform-tools"
        if (pt / "adb").exists():
            return ""
        adb = shutil.which(self.cfg.adb()) or self.cfg.adb()
        src = Path(adb).resolve() if adb and Path(adb).exists() else None
        if not src:
            raise VirtualError("no adb found to give the emulator SDK a platform-tools folder")
        try:
            if pt.is_symlink() or (pt.exists() and not any(pt.iterdir())):
                pt.unlink() if pt.is_symlink() else pt.rmdir()
            if src.parent.name == "platform-tools":
                pt.symlink_to(src.parent, target_is_directory=True)
            else:
                pt.mkdir(parents=True, exist_ok=True)
                (pt / "adb").symlink_to(src)
        except OSError as e:
            raise VirtualError(f"couldn't link platform-tools into {self.cfg.sdk}: {e}")
        return f"linked {pt} → {src.parent if src.parent.name == 'platform-tools' else src}"

    async def _boot_avd(self, d: dict, should_stop) -> str:
        emu = self.emulator_bin
        if not emu:
            raise VirtualError("the Android emulator isn't installed — run dev/setup-android-emulator.sh")
        linked = await asyncio.to_thread(self.ensure_platform_tools)
        name = d["avd"]
        port = await asyncio.to_thread(self._free_port)
        st = self._state()
        wipe = name in (st.get("wipe_next") or [])
        log_path = self.cfg.state_path.parent / "emulators" / f"{name}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(emu), "-avd", name, "-port", str(port), "-no-window", "-no-audio",
               "-no-boot-anim", "-no-snapshot-save", *self.cfg.emulator_args]
        if wipe:
            cmd.append("-wipe-data")
        with open(log_path, "w") as lf:
            if linked:
                lf.write(f"(platform-tools: {linked})\n")
            lf.write(f"$ {' '.join(cmd)}\n")
            lf.flush()
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf,
                                 env=self._android_env(), start_new_session=True, close_fds=True)

        def rec(s):
            s.setdefault("emus", {})[name] = {"pid": p.pid, "port": port, "started": time.time(),
                                             "ready": False}
            if wipe:
                s["wipe_next"] = [x for x in s.get("wipe_next") or [] if x != name]
        self._update_state(rec)
        serial = f"emulator-{port}"
        adb = self.cfg.adb()
        deadline = time.time() + self.cfg.boot_timeout_s
        try:
            while True:
                if p.poll() is not None:
                    tail = ""
                    try:
                        tail = "\n".join(log_path.read_text(errors="replace").splitlines()[-6:])
                    except OSError:
                        pass
                    raise VirtualError(f"emulator exited during boot (rc={p.returncode}): {tail[-400:]}")
                if should_stop():
                    raise VirtualError("stopped while booting")
                if time.time() > deadline:
                    raise VirtualError(f"emulator didn't finish booting within {self.cfg.boot_timeout_s}s "
                                       f"(log: {log_path})")
                rc, out, _ = await asyncio.to_thread(
                    _run, [adb, "-s", serial, "shell", "getprop", "sys.boot_completed"], 10)
                if rc == 0 and out.strip() == "1":
                    break
                await asyncio.sleep(3)
        except BaseException:
            await self._kill_emulator(name, serial, p.pid)
            raise

        # Ready: unlock and keep the screen on while it runs (a Unity app
        # behind the keyguard stays paused).
        await asyncio.to_thread(_run, [adb, "-s", serial, "shell",
                                       "svc power stayon true; input keyevent 82; wm dismiss-keyguard"], 15)

        def ready(s):
            e = (s.get("emus") or {}).get(name)
            if e:
                e["ready"] = True
        self._update_state(ready)
        return serial

    async def _kill_emulator(self, name: str, serial: str, pid: int) -> None:
        if serial:
            await asyncio.to_thread(_run, [self.cfg.adb(), "-s", serial, "emu", "kill"], 15)
        for _ in range(40):
            if not _pid_alive(pid):
                break
            await asyncio.sleep(0.5)
        if _pid_alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
            await asyncio.sleep(3)
            if _pid_alive(pid):
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
        self._update_state(lambda s: (s.get("emus") or {}).pop(name, None))

    async def shutdown(self, dev_id: str) -> str:
        d = self._cache.get(dev_id) or next((x for x in await self.list() if x["id"] == dev_id), None)
        if not d:
            raise VirtualError("no such simulator/emulator")
        if dev_id.startswith(SIM_PREFIX):
            rc, out, err = await asyncio.to_thread(_run, self._sim("shutdown", d["udid"]), 120)
            if rc != 0 and "current state: Shutdown" not in (out + err):
                raise VirtualError(f"simctl shutdown failed: {(err or out).strip()[:300]}")
        else:
            e = (self._state().get("emus") or {}).get(d["avd"]) or {}
            await self._kill_emulator(d["avd"], d.get("transport") or
                                      (f"emulator-{e['port']}" if e.get("port") else ""),
                                      int(e.get("pid") or 0))
        self._set_owner(dev_id, "")
        self._idle_since.pop(dev_id, None)
        await self.list()
        return "shut down"

    async def erase(self, dev_id: str) -> str:
        """Factory reset: apps and data gone, the device itself stays."""
        d = next((x for x in await self.list() if x["id"] == dev_id), None)
        if not d:
            raise VirtualError("no such simulator/emulator")
        if d["booted"] or d["state"] == "booting":
            await self.shutdown(dev_id)
        if dev_id.startswith(SIM_PREFIX):
            rc, out, err = await asyncio.to_thread(_run, self._sim("erase", d["udid"]), 120)
            if rc != 0:
                raise VirtualError(f"simctl erase failed: {(err or out).strip()[:300]}")
            return "erased"

        def mark(s):
            w = s.setdefault("wipe_next", [])
            if d["avd"] not in w:
                w.append(d["avd"])
        self._update_state(mark)
        return "data is wiped on its next boot"

    async def delete(self, dev_id: str) -> None:
        d = next((x for x in await self.list() if x["id"] == dev_id), None)
        if not d:
            raise VirtualError("no such simulator/emulator")
        if d["booted"] or d["state"] == "booting":
            await self.shutdown(dev_id)
        if dev_id.startswith(SIM_PREFIX):
            rc, out, err = await asyncio.to_thread(_run, self._sim("delete", d["udid"]), 120)
            if rc != 0:
                raise VirtualError(f"simctl delete failed: {(err or out).strip()[:300]}")
        else:
            name = d["avd"]
            home = self.cfg.avd_home
            meta = _read_ini(home / f"{name}.ini")
            adir = Path(meta.get("path") or (home / f"{name}.avd"))
            # Only ever remove an AVD folder inside avd_home.
            if adir.resolve().parent == home.resolve() and adir.name == f"{name}.avd":
                shutil.rmtree(adir, ignore_errors=True)
            (home / f"{name}.ini").unlink(missing_ok=True)
        self._set_owner(dev_id, "")
        await self.list()

    def displays(self, dev_id: str) -> list:
        return self._displays.get(dev_id, [])

    async def screenshot(self, dev_id: str, out: Path, display: str = "") -> str:
        """PNG of the screen; returns the display shot ("" = the only one).
        Multi-display simulators (foldables) default to simctl's primary
        display; display= picks another (see displays())."""
        d = next((x for x in await self.list() if x["id"] == dev_id), None)
        if not d or not d["booted"]:
            raise VirtualError("boot it first")
        if dev_id.startswith(SIM_PREFIX):
            cmd = self._sim("io", d["udid"], "screenshot", "--type=png")
            if display and not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", display):
                raise VirtualError("bad display id")
            disp = display
            if not disp:
                rc, o, err = await asyncio.to_thread(_run, cmd + [str(out)], 30)
                if rc == 0:
                    return ""
                if "--display" not in (err + o):
                    raise VirtualError(f"screenshot failed: {(err or o).strip()[:300]}")
                # More than one screen (foldables, external display): simctl
                # lists them in its error. Remember them; take the primary.
                self._displays[dev_id] = sim_displays(err + o)
                disp = pick_sim_display(err + o)
            rc, o, err = await asyncio.to_thread(_run, cmd + [f"--display={disp}", str(out)], 30)
            if rc != 0:
                raise VirtualError(f"screenshot failed: {(err or o).strip()[:300]}")
            return disp
        try:
            r = await asyncio.to_thread(subprocess.run, [self.cfg.adb(), "-s", d["transport"], "exec-out",
                                                        "screencap", "-p"], capture_output=True, timeout=30)
        except Exception as e:
            raise VirtualError(f"screenshot failed: {e!r}")
        if r.returncode != 0 or not r.stdout.startswith(b"\x89PNG"):
            raise VirtualError("screenshot failed: " + r.stderr.decode(errors="replace")[:200])
        out.write_bytes(r.stdout)
        return ""

    # ---- creating ------------------------------------------------------------- #
    def options(self) -> dict:
        """What can be created: iOS device types x runtimes, Android system
        images x hardware profiles."""
        res = {"ios": {"available": self.ios_ok, "device_types": [], "runtimes": [],
                       "device_set": str(self.cfg.sim_set)},
               "android": {"available": bool(self.emulator_bin), "can_create": bool(self.avdmanager_bin),
                           "images": [], "profiles": [{"id": i, "name": n} for i, n in AVD_DEVICE_PROFILES],
                           "sdk": str(self.cfg.sdk or ""), "avd_home": str(self.cfg.avd_home or "")}}
        if self.ios_ok:
            rc, out, _ = _run(["xcrun", "simctl", "list", "devicetypes", "-j"], timeout=30)
            try:
                for t in json.loads(out).get("devicetypes") or []:
                    if t.get("productFamily") in ("iPhone", "iPad"):
                        res["ios"]["device_types"].append({
                            "id": t["identifier"], "name": t.get("name", ""), "family": t["productFamily"],
                            # Which iOS versions the model runs (e.g. "16.0" .. "65535.255.255").
                            "min_os": t.get("minRuntimeVersionString", ""),
                            "max_os": t.get("maxRuntimeVersionString", ""),
                            **_device_screen(t.get("bundlePath", "")),
                        })
            except (ValueError, KeyError):
                pass
            rc, out, _ = _run(["xcrun", "simctl", "list", "runtimes", "-j"], timeout=30)
            try:
                rts = [r for r in json.loads(out).get("runtimes") or []
                       if r.get("isAvailable") and (r.get("platform") == "iOS"
                                                    or runtime_platform(r.get("identifier", "")) == "iOS")]
                rts.sort(key=lambda r: _version_key(r.get("version", "")), reverse=True)
                res["ios"]["runtimes"] = [{"id": r["identifier"], "name": r.get("name") or r["identifier"],
                                           "version": r.get("version", ""), "build": r.get("buildversion", ""),
                                           # The models this runtime build runs (the authority:
                                           # device-specific builds run only new hardware).
                                           "device_types": [x.get("identifier") for x in
                                                            r.get("supportedDeviceTypes") or []
                                                            if x.get("identifier")]}
                                          for r in rts]
            except (ValueError, KeyError):
                pass
        res["android"]["images"] = [{"id": i, "name": self._image_label(i)} for i in self.system_images()]
        return res

    def system_images(self) -> list:
        """Installed system images as sdkmanager package ids
        (system-images;android-34;google_apis;arm64-v8a)."""
        if not self.cfg.sdk:
            return []
        out = []
        for p in sorted((self.cfg.sdk / "system-images").glob("*/*/*")):
            if p.is_dir() and ((p / "system.img").exists() or (p / "build.prop").exists()
                               or (p / "source.properties").exists()):
                out.append("system-images;" + ";".join(p.relative_to(self.cfg.sdk / "system-images").parts))
        return out

    @staticmethod
    def _image_label(pkg: str) -> str:
        parts = pkg.split(";")
        if len(parts) != 4:
            return pkg
        api = parts[1].replace("android-", "API ")
        tag = {"google_apis": "Google APIs", "google_apis_playstore": "Google Play",
               "default": "AOSP"}.get(parts[2], parts[2])
        return f"{api} · {tag} · {parts[3]}"

    async def create_sim(self, name: str, device_type: str, runtime: str) -> str:
        if not self.ios_ok:
            raise VirtualError("xcrun not found — Xcode is needed for iOS Simulators")
        name = " ".join((name or "").split())
        if not SIM_NAME_RE.match(name):
            raise VirtualError("give it a name (up to 64 characters)")
        opts = await asyncio.to_thread(self.options)
        if device_type not in {t["id"] for t in opts["ios"]["device_types"]}:
            raise VirtualError("unknown device type")
        rt = next((r for r in opts["ios"]["runtimes"] if r["id"] == runtime), None)
        if not rt:
            raise VirtualError("that iOS runtime isn't installed (Xcode → Settings → Components)")
        self.cfg.sim_set.mkdir(parents=True, exist_ok=True)
        rc, out, err = await asyncio.to_thread(_run, self._sim("create", name, device_type, runtime), 120)
        udid = out.strip().splitlines()[-1].strip() if out.strip() else ""
        if rc != 0 or not UDID_RE.match(udid):
            msg = (err or out).strip()
            if re.search(r"incompatible|not supported|unsupported", msg, re.I):
                raise VirtualError(f"{rt['name']} can't run that model — pick a newer one ({msg[:200]})")
            raise VirtualError(f"simctl create failed: {msg[:300]}")
        await self.list()
        return SIM_PREFIX + udid

    async def create_avd(self, name: str, image: str, profile: str) -> str:
        avdm = self.avdmanager_bin
        if not avdm or not self.cfg.avd_home:
            raise VirtualError("Android SDK command-line tools aren't installed — run "
                               "dev/setup-android-emulator.sh (or set android_emulator_sdk)")
        if not AVD_NAME_RE.match(name or ""):
            raise VirtualError("AVD names: letters, digits, . _ - (no spaces), up to 64")
        if image not in self.system_images():
            raise VirtualError("that system image isn't installed")
        if profile and profile not in {i for i, _ in AVD_DEVICE_PROFILES}:
            raise VirtualError("unknown hardware profile")
        home = self.cfg.avd_home
        home.mkdir(parents=True, exist_ok=True)
        if (home / f"{name}.ini").exists():
            raise VirtualError(f"there's already an AVD named {name}")
        cmd = [str(avdm), "create", "avd", "-n", name, "-k", image, "-p", str(home / f"{name}.avd")]
        if profile:
            cmd += ["-d", profile]
        env = self._android_env()
        rc, out, err = await asyncio.to_thread(_run, cmd, 180, env, "no\n")
        if rc != 0:
            raise VirtualError(f"avdmanager failed: {(err or out).strip()[-400:]}")
        # avdmanager writes <name>.ini under ANDROID_AVD_HOME; older versions
        # ignore it and use ~/.android/avd. Move it next to the AVD if so.
        if not (home / f"{name}.ini").exists():
            for alt in (Path(env.get("ANDROID_USER_HOME", "")) / "avd", Path.home() / ".android/avd"):
                if (alt / f"{name}.ini").exists():
                    shutil.move(str(alt / f"{name}.ini"), str(home / f"{name}.ini"))
                    break
        cfgp = home / f"{name}.avd" / "config.ini"
        if cfgp.exists():
            txt = cfgp.read_text()
            # A hardware keyboard and the GPU, which Unity needs to render.
            for k, v in (("hw.keyboard", "yes"), ("hw.gpu.enabled", "yes")):
                if re.search(rf"^{re.escape(k)}\s*=", txt, re.M):
                    txt = re.sub(rf"^{re.escape(k)}\s*=.*$", f"{k}={v}", txt, flags=re.M)
                else:
                    txt += f"\n{k}={v}"
            cfgp.write_text(txt.rstrip("\n") + "\n")
        await self.list()
        return AVD_PREFIX + name

    # ---- usage (Storage panel) ------------------------------------------------- #
    def usage(self) -> dict:
        """Which simulator runtimes and system images the server's devices use."""
        devs = self.list_sync() if (self.ios_ok or self.cfg.avd_home) else []
        rts, imgs = {}, {}
        for d in devs:
            if d.get("runtime"):
                rts.setdefault(d["runtime"], []).append(d.get("name_hint") or d["id"])
            if d.get("image"):
                imgs.setdefault(d["image"].rstrip("/"), []).append(d.get("name_hint") or d["id"])
        return {"sim_set": str(self.cfg.sim_set), "runtimes": rts,
                "sdk": str(self.cfg.sdk or ""), "avd_home": str(self.cfg.avd_home or ""),
                "images": imgs, "sims": sum(1 for d in devs if d["kind"] == "ios-sim"),
                "avds": sum(1 for d in devs if d["kind"] == "android-emu")}

    # ---- idle shutdown ------------------------------------------------------------ #
    async def run(self) -> None:
        """Background: shut down devices nobody is using. Run-owned devices
        whose run is gone (server restart mid-run) and hand-booted ones idle
        for idle_minutes. 0 disables it."""
        while True:
            await asyncio.sleep(60)
            try:
                await self._reap()
            except Exception as e:
                print(f"[virtual] idle check failed: {e!r}", flush=True)

    async def _reap(self) -> None:
        idle_s = int(self.cfg.idle_minutes) * 60
        if idle_s <= 0:
            return
        busy = self.cfg.busy()
        now = time.time()
        for d in self.running(await self.list()):
            if not d.get("booted"):
                continue
            if d["id"] in busy:
                self._idle_since.pop(d["id"], None)
                continue
            since = self._idle_since.setdefault(d["id"], now)
            if now - since >= idle_s:
                print(f"[virtual] shutting down idle {d['id']} ({d.get('name_hint')})", flush=True)
                try:
                    await self.shutdown(d["id"])
                except VirtualError as e:
                    print(f"[virtual] {e}", flush=True)
