#!/usr/bin/env python3
"""
Stand-ins for Unity, for testing the build pipeline without it.

As `unity` (the CLI; this file symlinked / copied as "unity" on PATH):
    unity auth status                 rc from FAKE_UNITY_AUTH_RC (default 0)
    unity editors -i --json           the editors under FAKE_UNITY_HUB, CLI-shaped
                                      (FAKE_UNITY_EDITORS_RAW overrides the output)
    unity install <ver> -m <mods...>  creates the editor (+ modules unless
                                      FAKE_UNITY_NO_MODULES=1)
    unity uninstall -e <ver>          removes it

As the editor (FAKE_UNITY_AS_EDITOR=1, or invoked via an editor path): writes
a Unity-like log to -logFile, creates the player at -customBuildPath (a file
for .apk/.aab, a folder otherwise), and exits with FAKE_UNITY_RC_<method>
(dots -> _) or FAKE_UNITY_RC. FAKE_UNITY_ARTIFACT_NAME writes the player
under another name; FAKE_UNITY_NO_ARTIFACT=1 writes none. Android / iOS
builds write UBS_PLAYER_INFO with the stamped build number
(FAKE_UNITY_VERSION_CODE overrides it).

Layout (FAKE_UNITY_LAYOUT=mac|windows|linux, default mac):
    mac      <hub>/<ver>/Unity.app/Contents/MacOS/Unity,  <hub>/<ver>/PlaybackEngines
    windows  <hub>/<ver>/Editor/Unity.exe,                <hub>/<ver>/Editor/Data/PlaybackEngines
"""

import json
import os
import shutil
import stat
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()


def hub() -> Path:
    return Path(os.environ["FAKE_UNITY_HUB"])


def layout() -> str:
    return os.environ.get("FAKE_UNITY_LAYOUT", "mac")


def editor_paths(ver: str):
    d = hub() / ver
    if layout() == "mac":
        return d, d / "Unity.app", d / "Unity.app/Contents/MacOS/Unity", d / "PlaybackEngines"
    exe = d / "Editor" / ("Unity.exe" if layout() == "windows" else "Unity")
    return d, exe, exe, d / "Editor" / "Data" / "PlaybackEngines"


def install(ver: str, mods) -> None:
    d, loc, exe, pe = editor_paths(ver)
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text(f"#!/bin/sh\nFAKE_UNITY_AS_EDITOR=1 exec {sys.executable} {HERE} \"$@\"\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    if os.environ.get("FAKE_UNITY_NO_MODULES") == "1":
        return
    for m in mods:
        if m == "android":
            for sub in ("SDK", "NDK", "OpenJDK"):
                (pe / "AndroidPlayer" / sub).mkdir(parents=True, exist_ok=True)
        elif m == "ios":
            (pe / "iOSSupport").mkdir(parents=True, exist_ok=True)
        elif m == "windows-il2cpp":
            (pe / "WindowsStandaloneSupport/Variations/win64_player_nondevelopment_il2cpp").mkdir(
                parents=True, exist_ok=True)


def cli(argv) -> int:
    if argv[:2] == ["auth", "status"]:
        return int(os.environ.get("FAKE_UNITY_AUTH_RC", "0"))
    if argv[:1] == ["editors"]:
        if "FAKE_UNITY_EDITORS_RAW" in os.environ:
            print(os.environ["FAKE_UNITY_EDITORS_RAW"])
            return 0
        items = []
        if hub().is_dir():
            for d in sorted(hub().iterdir()):
                items.append({"version": d.name, "location": str(editor_paths(d.name)[1])})
        print(json.dumps({"success": True, "data": {"items": items}}))
        return 0
    if argv[:1] == ["install"]:
        ver = argv[1]
        mods = argv[argv.index("-m") + 1:] if "-m" in argv else []
        print(f"Installing {ver} ({' '.join(mods)})… done")
        install(ver, mods)
        return int(os.environ.get("FAKE_UNITY_INSTALL_RC", "0"))
    if argv[:1] == ["uninstall"]:
        shutil.rmtree(editor_paths(argv[argv.index("-e") + 1])[0], ignore_errors=True)
        return 0
    print(f"fake unity: unhandled {argv}", file=sys.stderr)
    return 1


def editor(argv) -> int:
    def arg(name, default=""):
        return argv[argv.index(name) + 1] if name in argv else default
    method = arg("-executeMethod")
    logf = Path(arg("-logFile"))
    out = arg("-customBuildPath")
    with open(logf, "a") as f:
        f.write("Unity Editor version:    fake\n")
        f.write(f"Batchmode quit successfully invoked - method {method}\n")
        f.flush()
        time.sleep(0.3)
        f.write(f"[Build] target={arg('-buildTarget')} project={arg('-projectPath')}\n")
        f.write("\tImportOutOfDateAssets: 123.456ms\n")
    rc = int(os.environ.get("FAKE_UNITY_RC_" + method.replace(".", "_"),
                            os.environ.get("FAKE_UNITY_RC", "0")))
    # BuildScript stamps UBS_BUILD_NUMBER and reports what it built with
    # (FAKE_UNITY_VERSION_CODE = a player that ended up with another number).
    info = os.environ.get("UBS_PLAYER_INFO")
    if info and rc == 0 and method in ("BuildScript.PerformAndroidBuild", "BuildScript.PerformiOSBuild"):
        code = os.environ.get("FAKE_UNITY_VERSION_CODE") or os.environ.get("UBS_BUILD_NUMBER", "") or "1"
        Path(info).write_text(json.dumps({"version": "1.4.2", "build_number": code}))
    if out and rc == 0 and os.environ.get("FAKE_UNITY_NO_ARTIFACT") != "1":
        p = Path(out)
        if os.environ.get("FAKE_UNITY_ARTIFACT_NAME"):
            p = p.parent / os.environ["FAKE_UNITY_ARTIFACT_NAME"]
        if p.suffix in (".apk", ".aab"):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\0" * 5000)
        elif arg("-buildTarget") == "Win64":
            # A Windows IL2CPP player folder, as Unity lays it out.
            game = os.environ.get("FAKE_UNITY_PRODUCT", "My Game")
            p.mkdir(parents=True, exist_ok=True)
            (p / f"{game}.exe").write_bytes(b"MZ" + b"\0" * 100)
            (p / "UnityCrashHandler64.exe").write_bytes(b"MZ")
            (p / "GameAssembly.dll").write_bytes(b"\0" * 100)
            for sub, f in ((f"{game}_Data", "globalgamemanagers"), (f"{game}_Data/il2cpp_data", "x.dat"),
                           (f"{game}_BurstDebugInformation_DoNotShip", "burst.pdb"),
                           (f"{game}_BackUpThisFolder_ButDontShipItWithYourGame", "il2cppOutput.cpp")):
                (p / sub).mkdir(parents=True, exist_ok=True)
                (p / sub / f).write_text("x")
        else:
            p.mkdir(parents=True, exist_ok=True)
            (p / "Unity-iPhone.xcodeproj").mkdir(exist_ok=True)
    with open(logf, "a") as f:
        f.write(f"Exiting batchmode with code {rc}\n")
    return rc


if __name__ == "__main__":
    if os.environ.get("FAKE_UNITY_AS_EDITOR") == "1":
        sys.exit(editor(sys.argv[1:]))
    sys.exit(cli(sys.argv[1:]))
