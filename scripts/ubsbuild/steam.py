"""
Steam upload: hand a finished Windows build to your SteamPipe ContentBuilder.

    build.py steam

This deliberately doesn't own the Steam integration. You keep the
ContentBuilder (or SteamTools) setup you already use: app_build / depot_build
.vdf files, steamcmd, and a batch file that logs in and runs the build. The
server only:

  1. empties the content folder you pointed it at (the one your depot .vdf's
     ContentRoot / FileMapping reads), with guards so a mistyped path can't
     wipe something else,
  2. extracts the build's zip into it (the player folder, without IL2CPP's
     do-not-ship folders, exactly what the ⤓ zip holds),
  3. runs your batch file from its own folder and streams its output into the
     run's log,
  4. decides success from the exit status AND steamcmd's output (steamcmd
     often exits 0 after "ERROR! Failed to commit build"), and pulls out the
     BuildID Steam assigned.

The Steam account is whatever your batch file logs in as, so a different
account per project is just a different batch file per project / target.
Steam Guard: run the batch file once by hand on this machine and enter the
code; steamcmd caches the login, and later unattended runs reuse it.

Inputs (env, set by the server):
  UBS_INSTALL_ARTIFACT    the build's <game>-<n>-win64.zip
  UBS_STEAM_CONTENT_DIR   folder to fill (must already exist)
  UBS_STEAM_SCRIPT        .bat / .cmd (Windows) or .sh to run afterwards
  UBS_STEAM_CLEAN         "1" (default) = empty the content folder first
  UBS_STEAM_DESC          a description you can pass on to steamcmd from your
                          batch file (%UBS_STEAM_DESC%), e.g. "+run_app_build
                          -desc ..." — "<target> b<number> <commit>"
Also available to the batch file: UBS_BUILD_NUMBER, UBS_BRANCH, UBS_COMMIT.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import List, Optional

from .common import IS_WINDOWS, env, err, log, out, output_dir
from .procs import _group_kwargs

MARKER = ".ubs-steam-content"
# steamcmd's ways of saying it failed, even with exit status 0.
FAIL_RE = re.compile(r"^ERROR!|\bLogin Failure\b|\bFailed to (?:commit|upload|build|init)\b|"
                     r"\bInvalid Password\b|\bAccount Logon Denied\b|\bRate Limit Exceeded\b|"
                     r"\bERROR \(.*\)\s*$", re.I | re.M)
GUARD_RE = re.compile(r"Steam Guard|two-factor|Two Factor|auth(?:entication)? code", re.I)
BUILD_ID_RE = re.compile(r"BuildID\s*(\d+)", re.I)
SUCCESS_RE = re.compile(r"Successfully finished App(?:ID)?\s*\d+\s*build", re.I)


def content_dir_problem(path: Path) -> str:
    """Why this folder mustn't be emptied ("" = fine). A drive root, the home
    folder, the server's own folders and anything shallow are refused."""
    try:
        p = path.resolve()
    except OSError as e:
        return f"can't resolve {path}: {e}"
    if not p.is_dir():
        return f"{p} doesn't exist (create it in your ContentBuilder setup first)"
    home = Path.home().resolve()
    if p == p.parent or p == home or p in home.parents or len(p.parts) < 3:
        return f"{p} is too close to the top of the disk to empty safely"
    here = Path(__file__).resolve().parents[2]          # the server checkout
    if p == here or here in p.parents or p in here.parents:
        return f"{p} overlaps the build server's own folder"
    return ""


def _empty(path: Path) -> int:
    n = 0
    for child in path.iterdir():
        if child.name == MARKER:
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
        n += 1
    return n


def extract_player(zip_path: Path, dest: Path) -> int:
    """Extract the zip's single top folder (<game>/...) straight into dest, so
    the .exe sits at dest's top like a normal depot. Refuses paths that would
    land outside dest. Returns the number of files written."""
    n = 0
    dest_r = dest.resolve()
    with zipfile.ZipFile(zip_path) as z:
        names = [i for i in z.infolist() if not i.is_dir()]
        tops = {i.filename.split("/", 1)[0] for i in names if "/" in i.filename}
        strip = next(iter(tops)) + "/" if len(tops) == 1 and all("/" in i.filename for i in names) else ""
        for info in names:
            rel = info.filename[len(strip):] if strip else info.filename
            target = (dest / rel).resolve()
            if dest_r != target and dest_r not in target.parents:
                raise ValueError(f"zip entry escapes the content folder: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return n


def script_argv(script: Path) -> List[str]:
    ext = script.suffix.lower()
    if ext in (".bat", ".cmd"):
        if not IS_WINDOWS:
            raise ValueError(f"{script.name} is a Windows batch file; this machine isn't Windows")
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "call", str(script)]
    if ext == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    if ext == ".sh":
        return ["bash", str(script)]
    return [str(script)]


def run_script(argv: List[str], cwd: Path) -> tuple:
    """Run the upload script, echoing its output (indented) as it comes.
    stdin is closed: a `pause` returns at once, and a Steam Guard prompt fails
    instead of hanging the build forever. Returns (rc, full output)."""
    kw = dict(_group_kwargs())
    p = subprocess.Popen(argv, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, **kw)
    chunks: List[str] = []
    assert p.stdout is not None
    for raw in iter(p.stdout.readline, b""):
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        chunks.append(line)
        out("    " + line)
    return p.wait(), "\n".join(chunks)


def verdict(rc: int, text: str) -> tuple:
    """(ok, steam build id or "", why-not)."""
    bid = ""
    m = None
    for m in BUILD_ID_RE.finditer(text):
        pass
    if m:
        bid = m.group(1)
    fail = FAIL_RE.search(text)
    if rc != 0:
        return False, bid, f"the upload script exited with status {rc}"
    if fail and not SUCCESS_RE.search(text[fail.end():]):
        a = text.rfind("\n", 0, fail.start()) + 1
        b = text.find("\n", fail.end())
        line = text[a:b if b >= 0 else len(text)].strip()
        return False, bid, f"steamcmd reported: {line[:200]}"
    return True, bid, ""


def upload() -> int:
    art = Path(env("UBS_INSTALL_ARTIFACT"))
    content = Path(env("UBS_STEAM_CONTENT_DIR")).expanduser()
    script = Path(env("UBS_STEAM_SCRIPT")).expanduser()
    if not env("UBS_INSTALL_ARTIFACT") or not art.is_file() or art.suffix.lower() != ".zip":
        log(f"ERROR: no Windows build zip to upload ({art or 'none'}) — rebuild the target")
        return 1
    if not env("UBS_STEAM_CONTENT_DIR") or not env("UBS_STEAM_SCRIPT"):
        log("ERROR: set the Steam content folder and upload batch file in the target's Edit panel")
        return 1
    if not script.is_file():
        log(f"ERROR: upload script not found: {script}")
        return 1
    why = content_dir_problem(content)
    if why:
        log(f"ERROR: Steam content folder: {why}")
        return 1

    log(f"Steam: filling {content}")
    if env("UBS_STEAM_CLEAN", "1") == "1":
        removed = _empty(content)
        out(f"    emptied it first ({removed} item{'s' if removed != 1 else ''} removed)")
    try:
        n = extract_player(art, content)
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        log(f"ERROR: couldn't extract {art.name}: {e}")
        return 1
    out(f"    {n} files from {art.name}")
    try:
        (content / MARKER).write_text(f"{art.name}\n", encoding="utf-8")
    except OSError:
        pass

    try:
        argv = script_argv(script)
    except ValueError as e:
        log(f"ERROR: {e}")
        return 1
    desc = env("UBS_STEAM_DESC")
    log(f"Steam: running {script.name}" + (f" — desc: {desc}" if desc else ""))
    try:
        rc, text = run_script(argv, script.parent)
    except OSError as e:
        log(f"ERROR: couldn't start {script}: {e}")
        return 1
    ok, bid, why = verdict(rc, text)
    if not ok:
        log(f"ERROR: Steam upload failed — {why}")
        if GUARD_RE.search(text):
            err("  steamcmd wants a Steam Guard code. Run the batch file once by hand on this")
            err("  machine (as the user the server runs as) and enter the code; steamcmd caches")
            err("  the login and later uploads reuse it.")
        return 1
    log("Steam upload done" + (f" — Steam BuildID {bid}" if bid else
                               " (no BuildID in the output: check Steamworks → Builds)"))
    try:
        output_dir().mkdir(parents=True, exist_ok=True)
        (output_dir() / "steam.json").write_text(json.dumps(
            {"build_id": bid, "content_dir": str(content), "script": str(script)}), encoding="utf-8")
    except OSError:
        pass
    log("DONE")
    return 0


if __name__ == "__main__":       # pragma: no cover
    sys.exit(upload())
