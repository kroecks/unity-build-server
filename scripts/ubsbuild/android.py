"""
Android / Quest deploy over adb: readiness, install (with failure triage),
wake, wait for unlock, keep-awake, launch with arguments.

Ported from build.sh's adb helpers; each function keeps the name, messages and
decisions of the bash one it replaces (android_device_ready,
install_apk_to_device, uninstall_for_reinstall, wake_android,
android_lock_state, wait_for_unlock, keep_awake_android,
launch_android_app_with_args, launch_android_app), plus the per-device loops
of build.sh's install-only path and its post-build deploy (deploy()).

Environment (set by the server, see build.sh's header): UBS_ADB, UBS_DEVICES,
UBS_BUNDLE_ID, UBS_LAUNCH_PLAN, UBS_QUEST_SERIALS, UBS_HELD_AWAKE,
UBS_SKIP_LAUNCH, UBS_UNINSTALL_ON_CONFLICT, UBS_DEVICE_IDS (stable ids, one per UBS_DEVICES entry), UBS_UNLOCK_WAIT_SECS,
UBS_OUTPUT_DIR, UBS_BUILD_ID.
"""

from __future__ import annotations

import glob
import os
import random
import re
import shutil
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import List, Optional

from .common import (IS_WINDOWS, env, err, in_list, indent, install_summary, log, now, out,
                     read_launch_plan, run, spawn_detached, tmp_dir, unlock_wait_secs,
                     wait_begin, wait_end, devices)

BUILD_PY = Path(__file__).resolve().parent.parent / "build.py"

LAUNCH_FAILED_HINT ="  (launch failed — start it from the device; on Quest: Library → Unknown Sources)"


# --- adb ------------------------------------------------------------------- #

_ADB: Optional[str] = None


def _bundled_adb() -> str:
    """adb from a Hub editor's Android module, newest path first (build.sh's
    `ls -1d … | sort -r | head -n1` over both Hub roots)."""
    exe = "adb.exe" if IS_WINDOWS else "adb"
    if IS_WINDOWS:
        pf = env("ProgramFiles", r"C:\Program Files")
        patterns = [os.path.join(pf, "Unity", "Hub", "Editor", "*", "Editor", "Data",
                                 "PlaybackEngines", "AndroidPlayer", "SDK", "platform-tools", exe)]
    else:
        home = str(Path.home())
        rel = "*/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb"
        patterns = [f"{home}/Applications/Unity/Hub/Editor/{rel}",
                    f"/Applications/Unity/Hub/Editor/{rel}",
                    f"{home}/Unity/Hub/Editor/*/Editor/Data/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb"]
    hits: List[str] = []
    for p in patterns:
        hits += glob.glob(p)
    return sorted(hits, reverse=True)[0] if hits else ""


def resolve_adb() -> bool:
    global _ADB
    a = _ADB if _ADB is not None else env("UBS_ADB")
    if a and os.path.isfile(a) and os.access(a, os.X_OK):
        _ADB = a
        return True
    _ADB = shutil.which("adb") or _bundled_adb()
    return bool(_ADB)


def adb_path() -> str:
    return _ADB if _ADB is not None else env("UBS_ADB")


def adb(serial: str, *args: str, stderr: bool = True):
    return run([adb_path(), "-s", serial, *args], stderr=stderr)


def bundle_id() -> str:
    return env("UBS_BUNDLE_ID")


# --- Device readiness ------------------------------------------------------ #

def device_ready(serial: str) -> bool:
    """True if the adb serial is connected and authorized. Connects first for
    host:port (ADB over WiFi)."""
    if not resolve_adb():
        log("adb not found (brew install android-platform-tools, or set adb_path).")
        return False
    if ":" in serial:
        log(f"ADB-over-WiFi: adb connect {serial}")
        _, o = run([adb_path(), "connect", serial])
        indent(o)
    _, o = run([adb_path(), "devices", "-l"])
    indent(o)
    _, state = adb(serial, "get-state")
    state = state.rstrip("\r\n")
    if state == "device":
        return True
    if "unauthorized" in state:
        log(f"Device {serial} is UNAUTHORIZED.")
        err("  Put on the headset / unlock the phone and accept 'Allow USB debugging'")
        err("  (tick 'Always allow from this computer').")
    else:
        log(f"Device {serial} not reachable (state: {state or 'none'}).")
        err("  USB: cable in, Developer Mode on (Quest: via the Meta Horizon app).")
        err("  WiFi: headset awake and on the same network; pair it once from the UI's")
        err("  Devices → + WiFi device (Wireless debugging), or 'adb tcpip 5555' over USB.")
    return False


def device_ready_quiet(serial: str) -> bool:
    with open(os.devnull, "w") as dn, redirect_stdout(dn), redirect_stderr(dn):
        return device_ready(serial)


# --- Transport drift ---------------------------------------------------------- #
# The server resolves each target's adb transport when the build STARTS. A
# build takes minutes; meanwhile a Quest over WiFi can get a new Wireless
# debugging port (sleep, reboot, an adb server restart — Unity's own bundled
# adb kills a server of another version, dropping every WiFi connection). The
# old transport then fails at install time, while a later Install (resolved
# fresh) works. So before installing, check the transport still answers and,
# if not, find the same device (UBS_DEVICE_IDS: its stable id, ro.serialno)
# under whatever transport it has now.

_MDNS_SERIAL = re.compile(r"^adb-(.+)-[A-Za-z0-9]{6}$")
_ADDRESS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]*:\d{1,5}$")


def device_id_for(serial: str) -> str:
    """The stable device id the server paired with this transport, if given."""
    ts, ids = devices(), env("UBS_DEVICE_IDS").split()
    if len(ids) == len(ts) and serial in ts:
        return ids[ts.index(serial)]
    return ""


def _state(t: str) -> str:
    _, s = adb(t, "get-state", stderr=False)
    return s.strip()


def _attached() -> List[str]:
    _, o = run([adb_path(), "devices"], stderr=False)
    return [ln.split()[0] for ln in o.splitlines()[1:] if len(ln.split()) >= 2 and ln.split()[1] == "device"]


def _find_transport(dev_id: str) -> str:
    def match(t: str) -> bool:
        if t == dev_id:
            return True
        m = _MDNS_SERIAL.match(t.split(".", 1)[0])
        if m:
            return m.group(1) == dev_id
        if ":" in t:
            _, sn = adb(t, "shell", "getprop", "ro.serialno", stderr=False)
            return sn.strip() == dev_id
        return False
    for t in _attached():
        if match(t):
            return t
    # Not attached: the headset's Wireless debugging service on mDNS.
    _, o = run([adb_path(), "mdns", "services"], stderr=False)
    for ln in o.splitlines():
        parts = ln.split()
        if len(parts) >= 3 and "_adb" in parts[1] and "pairing" not in parts[1] and _ADDRESS.match(parts[2]):
            m = _MDNS_SERIAL.match(parts[0])
            if (m.group(1) if m else parts[0]) == dev_id:
                run([adb_path(), "connect", parts[2]])
                if _state(parts[2]) == "device":
                    return parts[2]
    return ""


def current_transport(serial: str) -> str:
    """serial if it still answers, else the device's transport now (or serial
    unchanged when it can't be found — device_ready then reports why)."""
    if not resolve_adb():
        return serial
    if ":" in serial:
        run([adb_path(), "connect", serial])
    if _state(serial) == "device":
        return serial
    dev_id = device_id_for(serial)
    if not dev_id:
        return serial
    for attempt in range(3):
        t = _find_transport(dev_id)
        if t:
            if t != serial:
                log(f"{dev_id}: transport changed during the build ({serial} -> {t}); installing over {t}.")
            return t
        if attempt < 2:
            time.sleep(5)       # mDNS needs a moment after an adb server restart
    return serial


# --- Install ---------------------------------------------------------------- #

def _uninstall_for_reinstall(serial: str, why: str, already: bool) -> bool:
    """Opt-in (project setting "Uninstall & reinstall"): remove the installed
    app so a conflicting build can go on. WIPES its data. At most once per
    install (`already`)."""
    if env("UBS_UNINSTALL_ON_CONFLICT", "0") != "1" or already:
        return False
    if not bundle_id():
        log("Can't uninstall: no package name set on the project.")
        return False
    log(f"Installed {bundle_id()} on {serial} {why} — uninstalling (app data is wiped) and reinstalling")
    _, o = adb(serial, "uninstall", bundle_id())
    indent(o, captured=True)
    if "Success" not in o:
        log("Uninstall failed — see above.")
        return False
    return True


def install_apk(apk: str, serial: str) -> bool:
    """Install an APK via adb, classifying failures so only transient ones
    retry. The downgrade (-d) and uninstall fallbacks each happen at most
    once, so the loop stays bounded."""
    if apk.endswith(".aab"):
        log(f"INSTALL SKIPPED: {apk} is an App Bundle (.aab) — adb can't install it.")
        err("  Untick 'Build AAB' to get an installable .apk, or use bundletool.")
        return False
    if not device_ready(serial):
        return False
    log(f"Installing {apk} to {serial}")
    flags = ["-r"]
    uninstalled = False
    attempt = 0
    while attempt < 3:
        rc, o = adb(serial, "install", *flags, apk)
        out(o.rstrip("\n"))
        # adb sometimes exits 0 while printing Failure — check the text too.
        if rc == 0 and "Failure" not in o:
            return True
        if re.search(r"INSTALL_FAILED_UPDATE_INCOMPATIBLE|signatures do not match", o):
            if _uninstall_for_reinstall(serial, "signed with a different key", uninstalled):
                uninstalled = True
                continue
            log("INSTALL FAILED: the installed app is signed with a DIFFERENT key.")
            err("  (e.g. a debug-keystore build over a release-signed one, or vice versa.)")
            err("  Uninstall it first — this WIPES the app's data on the device:")
            err(f"    {adb_path()} -s {serial} uninstall {bundle_id() or '<package>'}")
            err("  then tap Install on this build — or tick 'Uninstall & reinstall' in the")
            err("  project settings to have it done automatically (off by default to protect saves).")
            return False
        if "INSTALL_FAILED_VERSION_DOWNGRADE" in o:
            # Non-destructive first: -d allows a downgrade for debuggable (dev)
            # builds and keeps the app's data. Release builds refuse it.
            if "-d" not in flags:
                log("Device has a newer versionCode — retrying as a downgrade (adb install -d, keeps data)")
                flags = ["-r", "-d"]
                continue
            if _uninstall_for_reinstall(serial, "has a HIGHER versionCode", uninstalled):
                uninstalled = True
                continue
            log("INSTALL FAILED: device has a HIGHER versionCode than this build.")
            err("  Uninstall the app on the device, or tick 'Uninstall & reinstall' in the")
            err("  project settings (wipes app data). New builds bump past the device's")
            err("  versionCode automatically when 'Bump the build number' is ticked.")
            return False
        if re.search(r"INSTALL_FAILED_INSUFFICIENT_STORAGE|not enough space", o):
            log("INSTALL FAILED: the DEVICE is out of storage. Free space, then tap Install.")
            return False
        if re.search(r"INSTALL_FAILED_NO_MATCHING_ABIS|INSTALL_PARSE_FAILED|INSTALL_FAILED_OLDER_SDK", o):
            log("INSTALL FAILED: APK incompatible with this device (ABI / minSdk / bad package).")
            err("  Quest needs ARM64 + IL2CPP. Fix Player Settings and rebuild.")
            return False
        attempt += 1
        if attempt >= 3:
            break
        log(f"Install attempt {attempt} failed (transient?). Retrying in 5s…")
        time.sleep(5)
        device_ready_quiet(serial)
    log("INSTALL FAILED after 3 tries.")
    return False


# --- Wake / lock ------------------------------------------------------------ #

def wake(serial: str) -> None:
    """Wake the screen and dismiss a swipe-only lock screen: a Unity app
    started behind the keyguard stays paused. A PIN / pattern can't be
    dismissed over adb. Never fails."""
    adb(serial, "shell", "input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard")


def lock_state(serial: str) -> str:
    """locked / unlocked / unknown. Run after wake(), so "locked" means PIN /
    pattern. "unknown" never blocks a deploy."""
    _, o = adb(serial, "shell",
               "dumpsys window policy 2>/dev/null | grep -m1 -oE "
               "'isKeyguardShowing=(true|false)|mShowingLockscreen=(true|false)'; "
               "dumpsys activity activities 2>/dev/null | grep -m1 -oE 'mKeyguardShowing=(true|false)'",
               stderr=False)
    if "=true" in o:
        return "locked"
    if "=false" in o:
        return "unlocked"
    return "unknown"


def wait_for_unlock(serial: str, what: str) -> bool:
    """Wait (up to UBS_UNLOCK_WAIT_SECS) for the device to be unlocked, with
    the UI's countdown banner. True = unlocked (or state unreadable), False =
    still locked when time ran out."""
    if lock_state(serial) != "locked":
        return True
    secs = unlock_wait_secs()
    if secs == 0:
        err(f"  {serial} is locked (UBS_UNLOCK_WAIT_SECS=0: not waiting).")
        return False
    deadline = now() + secs
    key = f"unlock-{serial}"
    log(f"Waiting for unlock: {serial} is locked — unlock it within {secs}s to {what}")
    wait_begin(key, serial, f"Unlock to {what}", deadline)
    while now() < deadline:
        time.sleep(2)
        if lock_state(serial) != "locked":
            wait_end(key)
            log(f"Unlocked — continuing ({what} on {serial})")
            return True
    wait_end(key)
    log(f"LOCKED OUT: {serial} stayed locked for {secs}s")
    return False


# --- Keep awake ------------------------------------------------------------- #

def keep_awake(serial: str, mins: str, key: str = "") -> None:
    """Launch setting "keep awake N min" (0 = off). Quest: act as worn
    (proximity override, like MQDH's toggle). Other Android: "Stay awake while
    charging". A detached timer undoes it; a newer deploy to the same device
    takes the timer over (per-serial token file). Devices held awake from the
    device panel (UBS_HELD_AWAKE) are left to the server. Never fails."""
    if not mins.isdigit() or int(mins) < 1:
        return
    key = key or serial
    if in_list(key, env("UBS_HELD_AWAKE")) or in_list(serial, env("UBS_HELD_AWAKE")):
        err(f"  Keep-awake: {serial} is held awake from the device panel — leaving its hold as is.")
        return
    secs = int(mins) * 60
    if in_list(key, env("UBS_QUEST_SERIALS")):
        on = "am broadcast -a com.oculus.vrpowermanager.prox_close"
        off = "am broadcast -a com.oculus.vrpowermanager.automation_disable"
        what = "will act as worn"
    else:
        on, off = "svc power stayon true", "svc power stayon false"
        what = "will stay awake while charging"
    rc, _ = adb(serial, "shell", on)
    if rc != 0:
        log(f"  (keep-awake: couldn't reach {serial} — adb dropped?)")
        return
    state_dir = tmp_dir() / "ubs-keep-awake"
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    token_file = state_dir / re.sub(r"[^A-Za-z0-9._-]", "_", serial)
    token = f"{env('UBS_BUILD_ID', 'build')}-{os.getpid()}-{random.randint(0, 32767)}"
    try:
        token_file.write_text(token)
    except OSError:
        pass
    spawn_detached([sys.executable, "-I", str(BUILD_PY), "android", "_revert-awake",
                    adb_path(), serial, str(secs), token, str(token_file), off])
    log(f"  Keep-awake: {serial} {what} for {mins} min.")
    err(f"    End it early: {adb_path()} -s {serial} shell {off}")


def revert_awake(adb_bin: str, serial: str, secs: str, token: str, token_file: str, off: str) -> int:
    """The detached timer: after secs, undo keep-awake unless a newer deploy
    to this device has taken over."""
    time.sleep(int(secs))
    try:
        current = Path(token_file).read_text()
    except OSError:
        return 0
    if current == token:
        run([adb_bin, "-s", serial, "shell", off])
        try:
            os.unlink(token_file)
        except OSError:
            pass
    return 0


# --- Launch ----------------------------------------------------------------- #

def launch_with_args(serial: str, args: str) -> None:
    """Launch with args as Unity's command line: `am start -e unity "<args>"`
    (Unity reads the "unity" intent extra as player arguments). Needs the
    launcher activity, so ask the package manager for it."""
    _, o = adb(serial, "shell", "cmd", "package", "resolve-activity", "--brief",
               "-c", "android.intent.category.LAUNCHER", bundle_id(), stderr=False)
    comps = [ln for ln in o.replace("\r", "").split("\n") if "/" in ln]
    comp = comps[-1] if comps else ""
    if not comp:
        comp = f"{bundle_id()}/com.unity3d.player.UnityPlayerActivity"
        log(f"  (couldn't resolve the launcher activity; trying {comp})")
    # adb shell joins its arguments into ONE command line for the device's sh,
    # so single-quote the args for it (and escape single quotes inside).
    q = args.replace("'", "'\\''")
    log(f"  Launching {comp} with args: {args}")
    # -S: force-stop first, so the args always reach a fresh start.
    _, o = adb(serial, "shell", "am", "start", "-S", "-n", comp, "-e", "unity", f"'{q}'")
    if re.search(r"(?im)^Error|Exception", o):
        indent(o, captured=True, to_stderr=True)
        log(LAUNCH_FAILED_HINT)


def launch(serial: str, key: str = "") -> None:
    """key = the transport the server named this target by (launch plan,
    Quest list) when serial is the one it has now."""
    key = key or serial
    awake, args = read_launch_plan(key)
    wake(serial)
    # A PIN / pattern can't be dismissed over adb: give someone time to unlock
    # it. Launching anyway after a lockout is fine (the app waits behind the
    # lock screen). Quest's keyguard state means nothing off-head.
    if not in_list(key, env("UBS_QUEST_SERIALS")):
        if not wait_for_unlock(serial, "launch"):
            err("  Launching anyway — the app stays paused behind the lock screen until it's unlocked.")
    keep_awake(serial, awake, key)
    if not bundle_id():
        log("No package name set — not launching.")
        return
    if args:
        launch_with_args(serial, args)
        return
    # Force-stop first so this is always a fresh start, never a resume.
    adb(serial, "shell", "am", "force-stop", bundle_id())
    rc, _ = adb(serial, "shell", "monkey", "-p", bundle_id(),
                "-c", "android.intent.category.LAUNCHER", "1")
    if rc != 0:
        log(LAUNCH_FAILED_HINT)


# --- Per-device deploy loops ------------------------------------------------- #

DEPLOY_MODES = ("launch-only", "install-only", "after-build")


def deploy(mode: str, artifact: str = "") -> int:
    """The device loop of one of build.sh's three Android deploys:
      launch-only   Launch tab "launch only": start what's installed
      install-only  Install button / Launch tab: push an existing build
      after-build   right after a successful build (UBS_DEPLOY=1)
    Returns the install summary's status (0 = every device got it);
    after-build with no device online prints the devices and returns 0."""
    skip_launch = env("UBS_SKIP_LAUNCH", "0") == "1"
    targets = devices()
    if not targets:
        if mode == "after-build":
            log("Deploy requested but no target device is online (see deploy targets at the top).")
            if resolve_adb():
                err("  Connected devices right now:")
                _, o = run([adb_path(), "devices", "-l"])
                indent(o, to_stderr=True)
            return 0
        log("ERROR: no target device is online (see deploy targets above).")
        return 1
    installed: List[str] = []
    failed: List[str] = []
    for serial in targets:
        if mode == "launch-only":
            if not device_ready(serial):
                failed.append(serial)
                continue
            if not skip_launch:
                # Fresh start even when the app is already open (monkey would
                # only bring it to the front, keeping the old process and args).
                if bundle_id():
                    adb(serial, "shell", "am", "force-stop", bundle_id())
                launch(serial)
            installed.append(serial)
            continue
        # installed.txt and the launch plan name the target by the transport
        # the server gave; adb talks to the one the device has now.
        t = current_transport(serial)
        if install_apk(artifact, t):
            installed.append(serial)
            if mode == "after-build" and skip_launch:
                log(f"Installed on {t} (the server launches it and saves its log).")
            elif not skip_launch:
                log(f"Installed on {t}. Launching…")
                launch(t, serial)
        else:
            failed.append(serial)
    return install_summary(installed, failed)
