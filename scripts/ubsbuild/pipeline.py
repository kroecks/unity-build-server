"""
The build, from git to player: `build.py build`.

  1   sync the clone to origin/<branch>             (gitsync.sync)
  1a  merge another branch in, clean-only            (gitsync.merge)
  1b  (re)install Assets/Editor/BuildScript.cs
  2   editor version + build-support module          (editor.ensure_editor)
  2b  the target's pre-build steps
  2c  release guard: no debug-only defines
  3   Unity batchmode player build -> APK/AAB (Android) / Xcode project (iOS) /
      Windows IL2CPP player, + build-info.json
  4a  Android: find the artifact, install to the target devices
  4w  Windows: zip the player (the artifact); no devices

iOS stops after step 3 with status 0: build.sh carries on with the Xcode
stage (compile, sign, archive, install), which stays in bash for now.

Messages, outputs (commit.txt, merge-from.txt, build-info.json,
installed.txt) and exit statuses are build.sh's, so the server reads a
Python build exactly as it read a bash one.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Optional

from . import android, editor, gitsync
from .common import devices, env, err, log, output_dir
from .procs import IS_WINDOWS, Exit, call

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
BUILD_TARGETS = {"ios": "iOS", "android": "Android", "windows": "Win64"}


class Ctx:
    def __init__(self) -> None:
        self.project_dir = env("UBS_PROJECT_DIR")
        self.branch = env("UBS_BRANCH", "main")
        self.deploy = env("UBS_DEPLOY", "0") == "1"
        self.output_dir = output_dir()
        self.xcode_dir = Path(env("UBS_XCODE_BUILD_DIR", str(self.output_dir / "xcode")))
        self.platform = env("UBS_PLATFORM", "ios")
        if self.platform not in BUILD_TARGETS:
            err(f"ERROR: unknown UBS_PLATFORM {self.platform!r}")
            raise Exit(1)
        self.build_target = env("UBS_BUILD_TARGET", BUILD_TARGETS[self.platform])
        self.android_out = self.output_dir / "android"
        self.windows_out = self.output_dir / "windows"
        self.commit_short = ""
        self.unity_exec = ""


# --- 1b ------------------------------------------------------------------- #

def install_build_script(ctx: Ctx) -> None:
    """The clean in step 1 wipes untracked files, so the service's build entry
    point is written on every build; the repo needn't contain it."""
    dest = Path(ctx.project_dir) / "Assets" / "Editor"
    dest.mkdir(parents=True, exist_ok=True)
    src = SCRIPTS_DIR / "BuildScript.cs"
    if not src.is_file():
        log(f"ERROR: {SCRIPTS_DIR}/BuildScript.cs not found — cannot install build entry point")
        raise Exit(1)
    shutil.copyfile(src, dest / "BuildScript.cs")
    log("Installed BuildScript.cs into Assets/Editor/")


# --- 2b ------------------------------------------------------------------- #

def _step_field(step, key: str) -> str:
    if not isinstance(step, dict):
        err(f"ERROR: pre-build step is not an object: {step!r}")
        raise Exit(1)
    return str(step.get(key, "")).rstrip("\n")


def _shell_step(cmd: str, cwd: str) -> int:
    """A "shell" pre-build step, in the project dir with the UBS_* env. bash
    -lc as always; on Windows Git Bash if it's on PATH, else cmd.exe."""
    if IS_WINDOWS and not shutil.which("bash"):
        return call(["cmd", "/c", cmd], cwd=cwd)
    return call(["bash", "-lc", cmd], cwd=cwd)


def pre_build_steps(ctx: Ctx) -> None:
    """The target's own steps, a JSON array of {name, type, value}, IN ORDER;
    the first failure aborts the build (e.g. content build -> CCD upload must
    both succeed before the player build)."""
    try:
        steps = json.loads(env("UBS_PRE_BUILD_STEPS", "[]"))
        n = len(steps)
    except (ValueError, TypeError):
        steps, n = [], 0
    if not n:
        return
    log(f"Running {n} pre-build step(s)")
    for i, step in enumerate(steps, 1):
        name, typ, value = (_step_field(step, k) for k in ("name", "type", "value"))
        log(f"Pre-build step {i}/{n}: {name or value} [{typ}]")
        if typ == "executeMethod":
            ulog = ctx.output_dir / f"prestep-{i}.unity.log"
            if editor.run_unity(ctx.unity_exec, ctx.project_dir, ctx.build_target, value, ulog) != 0:
                log(f"ERROR: pre-build step '{name}' (executeMethod {value}) failed — aborting build.")
                editor.tail_lines(ulog, 40)
                raise Exit(1)
        elif typ == "shell":
            if _shell_step(value, ctx.project_dir) != 0:
                log(f"ERROR: pre-build step '{name}' (shell) failed — aborting build.")
                raise Exit(1)
        else:
            log(f"ERROR: unknown pre-build step type '{typ}' — aborting build.")
            raise Exit(1)
        log(f"Pre-build step {i} OK")
    log("All pre-build steps succeeded")


# --- 2c ------------------------------------------------------------------- #

def _split_defines(v: Optional[str]) -> set:
    return {t for t in re.split(r"[;,\s]+", v or "") if t}


def debug_defines_found(settings_asset: Path, platform: str) -> list:
    """Forbidden (debug-only) defines that this build would compile with: the
    target's own scripting defines plus ProjectSettings' for this platform."""
    forbidden = _split_defines(env("UBS_FORBIDDEN_DEFINES"))
    found = _split_defines(env("UBS_SCRIPTING_DEFINES"))
    # scriptingDefineSymbols keys: build target group names (newer Unity) or numbers.
    keys = {"android": {"Android", "7"}, "ios": {"iPhone", "iOS", "4"},
            "windows": {"Standalone", "1"}}.get(platform, set())
    try:
        lines = settings_asset.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    inside, indent = False, None
    for ln in lines:
        if re.match(r"^\s*scriptingDefineSymbols:\s*$", ln):
            inside, indent = True, None
            continue
        if inside:
            m = re.match(r"^(\s+)([^:]+):\s*(.*)$", ln)
            if not m or (indent is not None and len(m.group(1)) != indent):
                inside = False
                continue
            indent = len(m.group(1))
            if m.group(2).strip() in keys:
                found |= _split_defines(m.group(3))
    return sorted(found & forbidden)


def release_guard(ctx: Ctx) -> None:
    """Only release targets set UBS_FORBIDDEN_DEFINES. Checked after the
    pre-build steps, so it sees what Unity will compile with."""
    if not env("UBS_FORBIDDEN_DEFINES"):
        return
    bad = debug_defines_found(Path(ctx.project_dir) / "ProjectSettings" / "ProjectSettings.asset",
                              ctx.platform)
    if bad:
        log(f"ERROR: release target would ship debug-only define(s): {' '.join(bad)}")
        err("  Remove them from the target's scripting defines, or from ProjectSettings in the repo.")
        err("  (The project's debug-only defines are listed in its ⚙ Project settings.)")
        raise Exit(1)
    log(f"Release guard: none of the debug-only defines ({env('UBS_FORBIDDEN_DEFINES')}) are set")


# --- 3 -------------------------------------------------------------------- #

def _android_signing() -> None:
    """A configured keystore MUST be complete — never silently fall back to
    the debug key for a build that was meant to be signed."""
    ks = env("UBS_KEYSTORE_PATH")
    if not ks:
        log("No keystore configured — Unity debug keystore (fine for sideloading / Quest dev)")
        return
    if not os.path.isfile(ks):
        log(f"ERROR: keystore not found: {ks}")
        raise Exit(1)
    if not env("UBS_KEYSTORE_ALIAS"):
        log("ERROR: keystore set but no key alias.")
        raise Exit(1)
    if not env("UBS_KEYSTORE_PASS"):
        log(f"ERROR: no password for keystore {ks}.")
        err('  Add it to config.json under "android_keystores" (keyed by that path, or')
        err('  "default"), then restart the server.')
        raise Exit(1)
    log(f"Signing with release keystore {os.path.basename(ks)} (alias {env('UBS_KEYSTORE_ALIAS')})")


def player_build(ctx: Ctx) -> Path:
    """Unity batchmode build. Returns where the player went (APK/AAB path, or
    the Xcode project dir)."""
    log(f"Running Unity batchmode build ({ctx.build_target})")
    if ctx.platform == "android":
        _android_signing()
        ext = "aab" if env("UBS_ANDROID_AAB", "0") == "1" else "apk"
        shutil.rmtree(ctx.android_out, ignore_errors=True)
        ctx.android_out.mkdir(parents=True, exist_ok=True)
        # Named after package + build number so downloads are self-describing.
        name = re.sub(r"[^A-Za-z0-9._-]", "_", env("UBS_BUNDLE_ID", "app"))
        player_out = ctx.android_out / f"{name}-{env('UBS_BUILD_NUMBER', 'local')}.{ext}"
        unity_log = ctx.output_dir / "android.unity-build.log"
    elif ctx.platform == "windows":
        # BuildScript names the exe after the game's product name.
        shutil.rmtree(ctx.windows_out, ignore_errors=True)
        player_out = ctx.windows_out / "player"
        player_out.mkdir(parents=True, exist_ok=True)
        unity_log = ctx.output_dir / "windows.unity-build.log"
    else:
        shutil.rmtree(ctx.xcode_dir, ignore_errors=True)
        player_out = ctx.xcode_dir
        unity_log = Path(str(ctx.xcode_dir).rstrip("/") + ".unity-build.log")
    # BuildScript writes what the player was really built with here
    # (version + applied build number / versionCode); write_build_info reads it.
    info = ctx.output_dir / "player-info.json"
    info.unlink(missing_ok=True)
    os.environ["UBS_PLAYER_INFO"] = str(info)
    rc = editor.run_unity(ctx.unity_exec, ctx.project_dir, ctx.build_target,
                          env("UBS_BUILD_METHOD", "BuildScript.PerformiOSBuild"), unity_log,
                          ["-customBuildPath", str(player_out)])
    if rc != 0:
        log(f"Unity build failed (exit {rc}). Last lines of the Unity log:")
        editor.tail_lines(unity_log, 40)
        raise Exit(rc)
    return player_out


def write_build_info(ctx: Ctx) -> None:
    """version / build number / commit, read back by the server for display.
    bundleVersion lives in ProjectSettings.asset ("  bundleVersion: 1.4.2")."""
    version = ""
    try:
        for ln in (Path(ctx.project_dir) / "ProjectSettings" / "ProjectSettings.asset").read_text(
                errors="replace").splitlines():
            if "  bundleVersion:" in ln:
                version = re.sub(r".*bundleVersion:\s*", "", ln).replace("\r", "")
                break
    except OSError:
        pass
    wanted = env("UBS_BUILD_NUMBER").strip()
    number = wanted
    # What Unity actually stamped into the player (Android versionCode / iOS
    # build number). The server shows this, so the UI can't claim a number the
    # APK doesn't have.
    try:
        player = json.loads((ctx.output_dir / "player-info.json").read_text())
        number = str(player.get("build_number", "") or "").strip() or number
        version = str(player.get("version", "") or "").strip() or version
    except (OSError, ValueError):
        pass
    if wanted and number != wanted:
        log(f"WARNING: asked for build number {wanted} but the player was built with {number}.")
        err("  The store sees the player's number. Something after BuildScript changed it")
        err("  (a pre-build step or build processor setting bundleVersionCode?).")
    info = {"version": version.strip(), "build_number": number,
            "commit_sha": ctx.commit_short.strip()}
    try:
        with open(ctx.output_dir / "build-info.json", "w") as f:
            json.dump(info, f, indent=2)
    except OSError:
        pass
    log(f"Recorded build-info.json: version={version} build={number} "
        f"commit={ctx.commit_short}")


# --- 4a ------------------------------------------------------------------- #

def _du_h(path: Path) -> str:
    """`du -h`'s size column, near enough: whole 4 KiB blocks, 1024-based,
    one decimal under 10 ("4.0K", "1.5M", "54M")."""
    try:
        n = path.stat().st_size
    except OSError:
        return "?"
    if n == 0:
        return "0"
    size = float(-(-n // 4096) * 4096)
    for unit in "KMGT":
        size /= 1024
        if size < 1024 or unit == "T":
            break
    if size < 10:
        return f"{math.ceil(size * 10) / 10:.1f}{unit}"
    return f"{math.ceil(size)}{unit}"


def android_artifact_and_deploy(ctx: Ctx, player_out: Path) -> None:
    if not player_out.is_file():
        # Unity occasionally adjusts the name; take whatever it wrote.
        found = sorted([*ctx.android_out.glob("*.apk"), *ctx.android_out.glob("*.aab")],
                       key=lambda p: p.stat().st_mtime, reverse=True)
        player_out = found[0] if found else Path("")
    if not str(player_out) or not player_out.is_file():
        log(f"ERROR: Unity reported success but no .apk/.aab is in {ctx.android_out}")
        raise Exit(1)
    log(f"Artifact: {player_out} ({_du_h(player_out)})")
    if ctx.deploy:
        # The build is good even if an install didn't land; Install can push
        # it later. (No device online: lists what adb sees.)
        if android.deploy("after-build", str(player_out)) != 0:
            log("DONE (build succeeded, some installs pending — see above)")
            return
    log("DONE")


# --- 4w: Windows ----------------------------------------------------------- #

# Folders IL2CPP writes next to the player that must not ship: Burst's debug
# info and IL2CPP's generated C++ / symbols (keep them for crash reports).
NOT_SHIPPED = ("_BurstDebugInformation_DoNotShip", "_BackUpThisFolder_ButDontShipItWithYourGame")


def windows_host_check(ctx: Ctx) -> None:
    """Fail up front, before the git sync, on a machine that can't build it."""
    if ctx.platform != "windows" or editor.IS_WINDOWS:
        return
    log("ERROR: this target builds a Windows IL2CPP player, and this build machine isn't Windows.")
    err("  Unity builds Windows IL2CPP players only on Windows (they need Microsoft's C++")
    err("  compiler). Build this target on a Windows build machine.")
    raise Exit(1)


def windows_toolchain(ctx: Ctx) -> None:
    if ctx.platform != "windows":
        return
    problem = editor.msvc_problem()
    if problem:
        log(f"ERROR: {problem} — IL2CPP needs it to compile the player.")
        err("  Install Visual Studio 2022 (Community is fine) or its Build Tools with the")
        err("  \"Desktop development with C++\" workload (MSVC + a Windows SDK), then rebuild.")
        raise Exit(1)


def windows_zip(ctx: Ctx, player_dir: Path) -> None:
    """Zip the player (into a folder named after the game) as the build's
    artifact, leaving out IL2CPP's do-not-ship folders."""
    exes = sorted(p for p in player_dir.glob("*.exe") if p.name.lower() != "unitycrashhandler64.exe")
    if not exes:
        log(f"ERROR: Unity reported success but no .exe is in {player_dir}")
        raise Exit(1)
    stem = exes[0].stem
    name = re.sub(r"[^A-Za-z0-9._-]", "_", stem) or "game"
    zip_path = ctx.windows_out / f"{name}-{env('UBS_BUILD_NUMBER', 'local')}-win64.zip"
    left_out = []
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for top in sorted(player_dir.iterdir()):
            if top.is_dir() and top.name.endswith(NOT_SHIPPED):
                left_out.append(top.name)
                continue
            files = [top] if top.is_file() else sorted(f for f in top.rglob("*") if f.is_file())
            for f in files:
                z.write(f, f"{name}/{f.relative_to(player_dir).as_posix()}")
    log(f"Artifact: {zip_path} ({_du_h(zip_path)}) — {exes[0].name}")
    if left_out:
        err(f"  Not in the zip (keep them for crash symbols / debugging): {', '.join(left_out)}")
    log("DONE")


# --- The whole thing --------------------------------------------------------- #

def build() -> int:
    ctx = Ctx()
    windows_host_check(ctx)
    gitsync.no_prompts()
    ctx.output_dir.mkdir(parents=True, exist_ok=True)
    gitsync.sync(ctx.project_dir, ctx.branch)
    gitsync.merge(ctx.project_dir, ctx.branch, env("UBS_MERGE_FROM"), ctx.output_dir)
    ctx.commit_short = gitsync.record_commit(ctx.output_dir)
    install_build_script(ctx)
    version = editor.target_version(ctx.project_dir)
    log(f"Project targets Unity {version}")
    ctx.unity_exec = editor.ensure_editor(version, ctx.platform, ctx.build_target)
    windows_toolchain(ctx)
    pre_build_steps(ctx)
    release_guard(ctx)
    player_out = player_build(ctx)
    write_build_info(ctx)
    if ctx.platform == "android":
        android_artifact_and_deploy(ctx, player_out)
    elif ctx.platform == "windows":
        windows_zip(ctx, player_out)
    return 0


# --- build.sh's top level, for machines without bash ------------------------ #

def run() -> int:
    """`build.py run`: what build.sh does, for every platform but iOS — the
    Install / launch-only short-circuit, Distribute's refusal, then build().
    A Windows build machine has no bash, so the server runs this instead of
    build.sh there; messages and exit statuses are build.sh's."""
    platform = env("UBS_PLATFORM", "ios")
    if platform not in BUILD_TARGETS:
        err(f"ERROR: unknown UBS_PLATFORM {platform!r}")
        return 1
    if platform == "ios":
        log("ERROR: iOS builds and installs need scripts/build.sh on a Mac (the Xcode stage is bash).")
        return 1
    output_dir().mkdir(parents=True, exist_ok=True)

    if env("UBS_INSTALL_ONLY", "0") == "1":
        targets = devices()
        if not targets:
            log("ERROR: no target device is online (see deploy targets above).")
            return 1
        if env("UBS_SKIP_INSTALL", "0") == "1":
            log(f"Launch-only: starting the installed app on {len(targets)} device(s)")
            if platform == "android":
                return _done(android.deploy("launch-only"))
            log("DONE")
            return 0
        log(f"Install-only: pushing existing artifact to {len(targets)} device(s)")
        art = env("UBS_INSTALL_ARTIFACT")
        if not art or not os.path.exists(art):
            log(f"ERROR: artifact not found: {art}")
            return 1
        if platform == "android":
            return _done(android.deploy("install-only", art))
        log(f"ERROR: {platform} builds have no devices to install to.")
        return 1

    if env("UBS_DISTRIBUTE", "0") == "1":
        log(f"ERROR: Distribute is TestFlight-only; not supported for {platform} yet.")
        return 1
    return build()


def _done(rc: int) -> int:
    if rc == 0:
        log("DONE")
        return 0
    return 1
