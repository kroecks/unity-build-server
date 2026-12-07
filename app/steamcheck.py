"""
Steam setup check: is a Windows target's Steam upload wired up right?

The upload itself (scripts/ubsbuild/steam.py) only fills a content folder and
runs your batch file, so a broken setup used to show up only when a real
upload failed. This module looks at the same pieces ahead of time and says,
item by item, what it found:

* **inspect()** — files only, no network, fast:
    - the content folder: exists, safe for the server to empty, what's in it,
      which build was put there last;
    - the batch file: where steamcmd is, which account it logs in as (never
      the password), which app_build .vdf it runs, whether it passes
      %UBS_STEAM_DESC%;
    - the app_build .vdf and its depot .vdfs: AppID (vs. the target's Steam
      App ID), Preview (a preview build uploads nothing), SetLive, and above
      all whether the folder the depots read is the folder the server fills;
    - steamcmd's own config.vdf: has this account logged in on this machine
      before (i.e. is the Steam Guard login cached for unattended runs)?

* **probe()** — runs steamcmd once, the way your batch file does:
      steamcmd +@ShutdownOnFailedCommand 1 +@NoPromptForPassword 1
               +login <user> [<password>] +app_info_update 1
               +app_info_print <appid> +quit
  and reports whether the login worked (or wants Steam Guard), and what
  Steam says about the app: its name and each branch's live BuildID. That
  needs no Steamworks Web API key: the account in the batch file is enough.
  The password is read from the batch file only to pass it on, and is masked
  in everything this module returns.

Both return plain dicts (see Report) so the server can cache them and the UI
can render them; nothing here touches server state.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

IS_WINDOWS = os.name == "nt"
MARKER = ".ubs-steam-content"           # written by ubsbuild/steam.py after a fill
SERVER_ROOT = Path(__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #

LEVELS = ("ok", "info", "warn", "bad")


class Report:
    """A list of findings: {"level": ok|info|warn|bad, "what", "detail"}."""

    def __init__(self):
        self.items: List[dict] = []

    def add(self, level: str, what: str, detail: str = "") -> None:
        assert level in LEVELS
        self.items.append({"level": level, "what": what, "detail": detail})

    ok = lambda self, w, d="": self.add("ok", w, d)          # noqa: E731
    info = lambda self, w, d="": self.add("info", w, d)      # noqa: E731
    warn = lambda self, w, d="": self.add("warn", w, d)      # noqa: E731
    bad = lambda self, w, d="": self.add("bad", w, d)        # noqa: E731


def summarize(items: List[dict]) -> str:
    """Worst level among the items ("ok" when there are none worse)."""
    worst = "ok"
    for it in items:
        if LEVELS.index(it["level"]) > LEVELS.index(worst):
            worst = it["level"]
    return worst


# --------------------------------------------------------------------------- #
# Valve KeyValues (.vdf)
# --------------------------------------------------------------------------- #

_TOKEN_ESC = re.compile(r'\s+|//[^\n]*|"((?:\\.|[^"\\])*)"|([{}])|([^\s{}"]+)')
_TOKEN_RAW = re.compile(r'\s+|//[^\n]*|"([^"\n]*)"|([{}])|([^\s{}"]+)')


def parse_vdf(text: str, escapes: bool = False) -> list:
    """KeyValues text → [(key, value)], value a str or a nested list. Keys
    may repeat (several FileMapping blocks), so it's a list, not a dict.
    Conditionals like [$WIN32] are dropped. Forgiving: stray tokens are
    skipped rather than raising.

    Build scripts (.vdf files) have no escapes: "..\\content\\" is a path
    ending in a backslash, as SteamPipe reads it. steamcmd's own printouts
    (app_info_print) do escape quotes: pass escapes=True for those."""
    toks: List[Tuple[str, str]] = []           # (kind, text): s = string, { }
    for m in (_TOKEN_ESC if escapes else _TOKEN_RAW).finditer(text or ""):
        if m.group(1) is not None:
            s = m.group(1)
            if escapes:
                s = s.replace('\\"', '"').replace("\\\\", "\\")
            toks.append(("s", s))
        elif m.group(2):
            toks.append((m.group(2), m.group(2)))
        elif m.group(3):
            t = m.group(3)
            if t.startswith("[") and t.endswith("]"):
                continue
            toks.append(("s", t))
    pos = 0

    def block() -> list:
        nonlocal pos
        out = []
        while pos < len(toks):
            kind, t = toks[pos]
            if kind == "}":
                pos += 1
                return out
            if kind != "s":
                pos += 1
                continue
            pos += 1
            if pos < len(toks) and toks[pos][0] == "{":
                pos += 1
                out.append((t, block()))
            elif pos < len(toks) and toks[pos][0] == "s":
                out.append((t, toks[pos][1]))
                pos += 1
        return out

    return block()


def kv_get(kv, *path, default=None):
    """kv_get(tree, "AppBuild", "AppID") — case-insensitive, first match."""
    cur = kv
    for key in path:
        if not isinstance(cur, list):
            return default
        k = key.lower()
        cur = next((v for kk, v in cur if kk.lower() == k), None)
        if cur is None:
            return default
    return cur


def kv_all(kv, key: str) -> list:
    k = key.lower()
    return [v for kk, v in (kv if isinstance(kv, list) else []) if kk.lower() == k]


def _unwrap(tree: list, *names: str) -> list:
    """The body of a top-level "AppBuild" { … } / "DepotBuildConfig" { … },
    or the tree itself when there's no wrapper."""
    for n in names:
        v = kv_get(tree, n)
        if isinstance(v, list):
            return v
    if len(tree) == 1 and isinstance(tree[0][1], list):
        return tree[0][1]
    return tree


# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #

def _native(p: str) -> str:
    """Windows-style paths from .vdf / .bat files, usable on this OS."""
    return p if IS_WINDOWS else p.replace("\\", "/")


def resolve_from(base: Path, p: str) -> Path:
    q = Path(os.path.expandvars(_native(p.strip()))).expanduser()
    return q if q.is_absolute() else (base / q)


def norm(p: Path) -> str:
    try:
        p = p.resolve()
    except OSError:
        pass
    return os.path.normcase(os.path.normpath(str(p)))


def is_within(child: Path, parent: Path) -> bool:
    c, pa = norm(child), norm(parent)
    return c == pa or c.startswith(pa.rstrip(os.sep) + os.sep)


def content_dir_problem(path: Path) -> str:
    """Same guard ubsbuild/steam.py applies before emptying the folder."""
    try:
        p = path.resolve()
    except OSError as e:
        return f"can't resolve {path}: {e}"
    if not p.is_dir():
        return f"{p} doesn't exist"
    home = Path.home().resolve()
    if p == p.parent or p == home or p in home.parents or len(p.parts) < 3:
        return f"{p} is too close to the top of the disk to empty safely"
    here = SERVER_ROOT
    if p == here or here in p.parents or p in here.parents:
        return f"{p} overlaps the build server's own folder"
    return ""


def _read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# The batch file
# --------------------------------------------------------------------------- #

_SET_BAT = re.compile(r'^\s*@?set\s+(?:/a\s+)?"?([A-Za-z_][\w]*)=(.*?)"?\s*$', re.I)
_SET_SH = re.compile(r'^\s*(?:export\s+)?([A-Za-z_]\w*)=(.*)$')


def _logical_lines(text: str, sh: bool) -> List[str]:
    """Lines with continuations joined: ^ in batch files, \\ in shell scripts
    (a trailing \\ in a batch file is a path like C:\\x\\, not a continuation)."""
    out, cur = [], ""
    for line in text.splitlines():
        s = line.rstrip()
        if (not sh and s.endswith("^")) or (sh and s.endswith("\\")):
            cur += s[:-1] + " "
            continue
        out.append(cur + s)
        cur = ""
    if cur:
        out.append(cur)
    return out


def _expand(s: str, vars_: dict, script_dir: Path) -> str:
    """%VAR% / %~dp0 (batch) and $VAR / ${VAR} (sh) from what the script set
    or the environment. Unknown variables are left as they are."""
    def look(name: str) -> Optional[str]:
        if name.upper() in vars_:
            return vars_[name.upper()]
        return os.environ.get(name)

    s = s.replace('"$(dirname "$0")"', str(script_dir)).replace('$(dirname "$0")', str(script_dir))
    s = re.sub(r"%~dp0", lambda _: str(script_dir) + os.sep, s, flags=re.I)
    s = re.sub(r"%([A-Za-z_]\w*)%", lambda m: look(m.group(1)) if look(m.group(1)) is not None
               else m.group(0), s)
    s = re.sub(r"\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)",
               lambda m: look(m.group(1) or m.group(2)) if look(m.group(1) or m.group(2)) is not None
               else m.group(0), s)
    return s


def split_args(line: str) -> List[str]:
    """Split like cmd.exe / sh would for simple cases: whitespace-separated,
    double (and, for sh, single) quotes grouping, quotes removed."""
    out, cur, q, have = [], "", "", False
    for ch in line:
        if q:
            if ch == q:
                q = ""
            else:
                cur += ch
        elif ch in "\"'":
            q, have = ch, True
        elif ch.isspace():
            if cur or have:
                out.append(cur)
            cur, have = "", False
        else:
            cur += ch
    if cur or have:
        out.append(cur)
    return out


def parse_script(text: str, script_dir: Path, sh: bool = False) -> dict:
    """What the batch file does with steamcmd:
    {"steamcmd", "user", "password", "app_build", "uses_desc", "preview_flag",
     "line"} — "" where it couldn't tell. The password is returned so a probe
    can log in the same way; callers must never show it."""
    vars_: dict = {}
    res = {"steamcmd": "", "user": "", "password": "", "app_build": "", "uses_desc": False,
           "preview_flag": False, "line": "", "steamcmd_lines": 0}
    sh = sh or text.lstrip().startswith("#!")
    for raw in _logical_lines(text, sh):
        line = raw.strip()
        if not line or line.startswith(("::", "#")) or re.match(r"(?i)^@?rem(\s|$)", line):
            continue
        m = (_SET_SH if sh else _SET_BAT).match(line)
        if m and "+login" not in line:
            val = m.group(2).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            vars_[m.group(1).upper()] = _expand(val, vars_, script_dir)
            continue
        if "+login" not in line.lower() and "+run_app_build" not in line.lower():
            continue
        res["steamcmd_lines"] += 1
        if res["line"]:
            continue                                   # first steamcmd call wins
        res["uses_desc"] = "UBS_STEAM_DESC" in line
        args = split_args(_expand(line, vars_, script_dir))
        # drop a leading "call" / "start" / "&" / "exec"
        while args and args[0].lower() in ("call", "start", "exec", "&", "@call"):
            args = args[1:]
        if not args:
            continue
        exe_i = next((i for i, a in enumerate(args) if re.search(r"steamcmd(\.exe|\.sh)?$", a, re.I)), None)
        if exe_i is None and not args[0].startswith("+"):
            exe_i = 0
        if exe_i is not None:
            res["steamcmd"] = args[exe_i]
        cmd = args[(exe_i + 1) if exe_i is not None else 0:]
        res["line"] = mask(" ".join(cmd), "")
        i = 0
        while i < len(cmd):
            a = cmd[i]
            al = a.lower()
            if al == "+login":
                vals = []
                j = i + 1
                while j < len(cmd) and not cmd[j].startswith("+") and len(vals) < 3:
                    vals.append(cmd[j])
                    j += 1
                res["user"] = vals[0] if vals else ""
                res["password"] = vals[1] if len(vals) > 1 else ""
                i = j
                continue
            if al in ("+run_app_build", "+run_app_build_http"):
                j = i + 1
                while j < len(cmd) and not cmd[j].startswith("+"):
                    t = cmd[j]
                    if t.lower() == "-desc":
                        j += 2
                        continue
                    if t.lower() == "-preview":
                        res["preview_flag"] = True
                    elif not t.startswith("-") and not res["app_build"]:
                        res["app_build"] = t
                    j += 1
                i = j
                continue
            i += 1
    if res["password"]:
        res["line"] = mask(res["line"], res["password"])
    return res


def mask(text: str, secret: str) -> str:
    if not secret:
        return text
    return text.replace(secret, "••••••")


def find_steamcmd(token: str, script_dir: Path) -> Optional[Path]:
    if not token:
        return None
    p = resolve_from(script_dir, token)
    cands = [p]
    if IS_WINDOWS and p.suffix.lower() != ".exe":
        cands.append(p.with_name(p.name + ".exe"))
    for c in cands:
        if c.is_file():
            return c
    if os.sep not in _native(token) and "/" not in token:
        w = shutil.which(token)
        if w:
            return Path(w)
    return None


# --------------------------------------------------------------------------- #
# app_build / depot .vdf
# --------------------------------------------------------------------------- #

def _strip_wild(local: str) -> str:
    """'.\\windows\\*' → 'windows', '*' → '', 'game\\*.dll' → 'game'."""
    parts = [x for x in re.split(r"[\\/]+", local.strip()) if x not in ("", ".")]
    keep = []
    for x in parts:
        if any(c in x for c in "*?"):
            break
        keep.append(x)
    # a mapping of a single file ("readme.txt") reads that file's folder
    if keep and len(keep) == len(parts) and "." in keep[-1]:
        keep = keep[:-1]
    return os.sep.join(keep)


def read_app_build(path: Path) -> dict:
    """{"app_id", "desc", "preview", "set_live", "content_root", "build_output",
       "depots": [{"id", "file", "roots": [Path…], "error"}], "error"}."""
    out: dict = {"path": str(path), "app_id": "", "desc": "", "preview": False, "set_live": "",
                 "content_root": None, "build_output": None, "depots": [], "error": ""}
    try:
        tree = _unwrap(parse_vdf(_read_text(path)), "AppBuild", "appbuild")
    except OSError as e:
        out["error"] = f"can't read it: {e}"
        return out
    base = path.parent
    out["app_id"] = str(kv_get(tree, "AppID", default="") or "").strip()
    out["desc"] = str(kv_get(tree, "Desc", default="") or "")
    out["preview"] = str(kv_get(tree, "Preview", default="0")).strip() == "1"
    out["set_live"] = str(kv_get(tree, "SetLive", default="") or "").strip()
    cr = kv_get(tree, "ContentRoot")
    root = resolve_from(base, cr) if isinstance(cr, str) and cr.strip() else base
    out["content_root"] = root
    bo = kv_get(tree, "BuildOutput")
    out["build_output"] = resolve_from(base, bo) if isinstance(bo, str) and bo.strip() else None
    depots = kv_get(tree, "Depots", default=[])
    for did, val in depots if isinstance(depots, list) else []:
        d = {"id": did, "file": "", "roots": [], "error": "", "mappings": 0}
        if isinstance(val, str):
            dp = resolve_from(base, val)
            d["file"] = str(dp)
            try:
                dtree = _unwrap(parse_vdf(_read_text(dp)), "DepotBuildConfig", "DepotBuild")
            except OSError as e:
                d["error"] = f"depot file {dp} can't be read: {e.strerror or e}"
                out["depots"].append(d)
                continue
            dbase = dp.parent
        else:
            dtree, dbase = val, base
        dcr = kv_get(dtree, "ContentRoot")
        droot = resolve_from(dbase, dcr) if isinstance(dcr, str) and dcr.strip() else root
        maps = kv_all(dtree, "FileMapping")
        d["mappings"] = len(maps)
        for fm in maps:
            lp = kv_get(fm, "LocalPath", default="")
            if isinstance(lp, str):
                sub = _strip_wild(_native(lp))
                d["roots"].append(Path(os.path.normpath(droot / sub if sub else droot)))
        if not maps:
            d["error"] = "no FileMapping — this depot uploads nothing"
        out["depots"].append(d)
    return out


# --------------------------------------------------------------------------- #
# steamcmd's login cache
# --------------------------------------------------------------------------- #

def cached_accounts(steamcmd: Path) -> Optional[list]:
    """Account names steamcmd remembers on this machine (config/config.vdf →
    …/Accounts), or None when there's no config yet (never run here)."""
    cfg = steamcmd.parent / "config" / "config.vdf"
    if not cfg.is_file():
        return None
    try:
        tree = parse_vdf(_read_text(cfg))
    except OSError:
        return None
    names: list = []

    def walk(kv):
        for k, v in kv:
            if isinstance(v, list):
                if k.lower() == "accounts":
                    names.extend(kk for kk, vv in v if isinstance(vv, list))
                walk(v)
    walk(tree)
    return names


# --------------------------------------------------------------------------- #
# inspect(): files only
# --------------------------------------------------------------------------- #

def inspect(content_dir: str, script: str, app_id: str = "", branch: str = "") -> dict:
    """Look at the target's Steam setup on disk. Returns
    {"items", "level", "plan"}; plan is what probe() needs (it holds the
    password: the server keeps it out of what it sends to the browser)."""
    r = Report()
    plan: dict = {"steamcmd": "", "user": "", "password": "", "app_id": "", "branch": branch}
    if not content_dir and not script:
        r.info("Steam isn't set up for this target",
               "Edit → Steam: the ContentBuilder content folder and the batch file that runs steamcmd.")
        return {"items": r.items, "level": "info", "plan": plan}

    # ---- content folder --------------------------------------------------- #
    cdir = Path(content_dir).expanduser() if content_dir else None
    if not cdir:
        r.bad("Content folder not set", "Edit → Steam → Steam content folder.")
    else:
        why = content_dir_problem(cdir)
        if why:
            r.bad("Content folder", why)
        else:
            try:
                kids = [k for k in cdir.iterdir() if k.name != MARKER]
            except OSError as e:
                kids = []
                r.bad("Content folder", f"can't list {cdir}: {e}")
            exes = [k.name for k in kids if k.suffix.lower() == ".exe"]
            last = ""
            try:
                last = (cdir / MARKER).read_text(encoding="utf-8").strip()
            except OSError:
                pass
            if not kids:
                r.ok("Content folder", f"{cdir} — empty; the next upload fills it")
            else:
                d = f"{cdir} — {len(kids)} item{'s' if len(kids) != 1 else ''}"
                d += f", {', '.join(exes[:3])}" if exes else ", no .exe at the top"
                d += f"; last filled by this server from {last}" if last else \
                     "; not filled by this server yet (it will be emptied before the first upload)"
                r.ok("Content folder", d)

    # ---- batch file ------------------------------------------------------- #
    sp = Path(script).expanduser() if script else None
    parsed: dict = {}
    if not sp:
        r.bad("Upload batch file not set", "Edit → Steam → Steam upload batch file.")
    elif not sp.is_file():
        r.bad("Upload batch file", f"not found on this machine: {sp}")
    else:
        ext = sp.suffix.lower()
        if ext in (".bat", ".cmd") and not IS_WINDOWS:
            r.bad("Upload batch file", f"{sp.name} is a Windows batch file; this server isn't on Windows")
        try:
            parsed = parse_script(_read_text(sp), sp.parent, sh=ext == ".sh")
        except OSError as e:
            r.bad("Upload batch file", f"can't read {sp}: {e}")
        if parsed:
            if not parsed["line"]:
                r.warn("Upload batch file", f"{sp.name}: no steamcmd line with +login / +run_app_build "
                       "found, so the rest can't be checked. (Fine if it calls another script; the "
                       "check only reads this one.)")
            else:
                r.ok("Upload batch file", f"{sp} — runs: steamcmd {parsed['line']}")
            if parsed["steamcmd_lines"] > 1:
                r.info("Upload batch file", f"{parsed['steamcmd_lines']} steamcmd lines; checked the first")

    # ---- steamcmd + login ------------------------------------------------- #
    exe = None
    if parsed.get("line"):
        exe = find_steamcmd(parsed["steamcmd"], sp.parent)
        if not exe:
            r.bad("steamcmd", f"not found: {parsed['steamcmd'] or '(no path in the batch file)'}"
                  f" (relative paths are taken from {sp.parent})")
        else:
            r.ok("steamcmd", str(exe))
            plan["steamcmd"] = str(exe)
        user = parsed["user"]
        if not user:
            r.bad("Steam account", "the batch file has no +login <account>")
        elif user.lower() == "anonymous":
            r.bad("Steam account", "+login anonymous can't upload builds; use the account that has "
                  "Edit App Metadata / Publish permissions for this app")
        elif "%" in user or "$" in user:
            r.warn("Steam account", f"account comes from a variable the check can't see ({user})")
        else:
            plan["user"] = user
            pw = parsed["password"]
            plan["password"] = pw if pw and "%" not in pw and not pw.startswith("$") else ""
            how = "with a password in the batch file" if pw else "without a password (cached login)"
            r.ok("Steam account", f"account {user}, {how}")
            if exe:
                acc = cached_accounts(exe)
                if acc is None:
                    r.warn("Steam Guard", "steamcmd has never logged in on this machine (no "
                           "config/config.vdf). Run the batch file once by hand, as the user the "
                           "server runs as, and enter the Steam Guard code; unattended uploads "
                           "stop at that prompt otherwise.")
                elif user.lower() in (a.lower() for a in acc):
                    r.ok("Steam Guard", f"steamcmd has a saved login for {user} on this machine")
                else:
                    r.warn("Steam Guard", f"steamcmd has no saved login for {user} on this machine"
                           f"{' (it has: ' + ', '.join(acc) + ')' if acc else ''}. Run the batch file "
                           "once by hand and enter the Steam Guard code.")
        if parsed["uses_desc"]:
            r.ok("Build description", "passes %UBS_STEAM_DESC% — Steam's build list will show "
                 "version and build number, and the ship guard can read them back")
        else:
            r.info("Build description", "the batch file doesn't pass %UBS_STEAM_DESC%. Optional: "
                   "+run_app_build -desc \"%UBS_STEAM_DESC%\" … labels Steam builds with version "
                   "and build number")
        if parsed["preview_flag"]:
            r.bad("Preview", "+run_app_build -preview: steamcmd only simulates the build, nothing is uploaded")

    # ---- app_build.vdf ---------------------------------------------------- #
    ab = None
    if parsed.get("app_build"):
        tok = parsed["app_build"]
        # steamcmd runs from its own folder, so relative .vdf paths are taken
        # from there (ContentBuilder's run_build.bat relies on that); the
        # batch file's folder is the fallback.
        bases = ([exe.parent] if exe else []) + [sp.parent]
        cands = [Path(os.path.normpath(resolve_from(b, tok))) for b in bases]
        abp = next((c for c in cands if c.is_file()), None)
        if not abp:
            r.bad("app_build .vdf", f"not found: {tok} (looked in {', '.join(str(b) for b in bases)})")
        else:
            ab = read_app_build(abp)
            if ab["error"]:
                r.bad("app_build .vdf", f"{abp}: {ab['error']}")
                ab = None
            else:
                r.ok("app_build .vdf", str(abp))
    elif parsed.get("line"):
        r.bad("app_build .vdf", "the batch file has no +run_app_build <app_build_….vdf>")

    if ab:
        vid = ab["app_id"]
        if not vid:
            r.bad("AppID", "the app_build .vdf has no AppID")
        elif app_id and app_id != vid:
            r.bad("AppID", f"the .vdf uploads to AppID {vid}, but the target's Steam App ID is {app_id}")
        elif app_id:
            r.ok("AppID", vid)
        else:
            r.info("AppID", f"{vid} (from the .vdf). Put it in Edit → Steam → Steam App ID too, so "
                   "the card can show what's live and the ship guard counts your uploads per app.")
        plan["app_id"] = app_id or vid
        if ab["preview"]:
            r.bad("Preview", "the app_build .vdf has \"Preview\" \"1\": steamcmd only simulates the "
                  "build, nothing is uploaded. Set it to \"0\".")
        if ab["set_live"] and ab["set_live"].lower() in ("default", "public"):
            r.bad("SetLive", f"\"SetLive\" \"{ab['set_live']}\": Steam doesn't let builds go live on the "
                  "default branch automatically, so the upload fails at the end. Leave SetLive empty "
                  "(set it live in Steamworks → Builds) or use a beta branch.")
        elif ab["set_live"]:
            r.info("SetLive", f"each upload goes live on branch “{ab['set_live']}” straight away")
        else:
            r.info("SetLive", "uploads don't go live by themselves; set them live in Steamworks → Builds")

        if not ab["depots"]:
            r.bad("Depots", "the app_build .vdf lists no depots")
        roots: List[Path] = []
        for d in ab["depots"]:
            if d["error"]:
                r.bad(f"Depot {d['id']}", d["error"])
            roots += d["roots"]
        if cdir and roots:
            same = [x for x in roots if norm(x) == norm(cdir)]
            inside = [x for x in roots if x not in same and is_within(x, cdir)]
            above = [x for x in roots if x not in same and is_within(cdir, x)]
            if same:
                r.ok("Depot content", f"the depot reads {cdir}, the folder this server fills")
            elif inside:
                r.bad("Depot content", f"the depot reads {inside[0]}, a subfolder of the content folder "
                      f"{cdir}. The server extracts the build at the top of {cdir}, so set the content "
                      f"folder to {inside[0]} (or the depot's LocalPath to \"*\").")
            elif above:
                r.warn("Depot content", f"the depot reads {above[0]}, which contains the content folder "
                       f"{cdir}: the build lands in a subfolder of the depot. Fine if that's on purpose.")
            else:
                r.bad("Depot content", f"the depot reads {roots[0]}, but the server fills {cdir}. Steam "
                      "would upload whatever is in the depot's folder, not the new build. Point the "
                      "target's content folder at the depot's folder.")
            missing = [x for x in roots if not x.exists()]
            for x in missing[:2]:
                r.warn("Depot content", f"{x} doesn't exist")

    level = summarize(r.items)
    return {"items": r.items, "level": level, "plan": plan}


# --------------------------------------------------------------------------- #
# probe(): run steamcmd
# --------------------------------------------------------------------------- #

LOGIN_OK_RE = re.compile(r"Logging in user .*?\.\.\.\s*OK|Waiting for user info\.\.\.\s*OK|"
                         r"Logged in OK|Logging in using cached credentials\.?\s*\n.*OK", re.I)
GUARD_RE = re.compile(r"Steam Guard|two-factor|Two Factor|auth(?:entication)? code|"
                      r"confirm the login in the Steam Mobile app|Mobile Authenticator", re.I)
FAIL_RE = re.compile(r"FAILED[^\n]*|Login Failure[^\n]*|Invalid Password[^\n]*|"
                     r"Rate Limit Exceeded[^\n]*|Account Logon Denied[^\n]*|"
                     r"password[^\n]*(?:required|prompt)[^\n]*|ERROR![^\n]*", re.I)
NO_INFO_RE = re.compile(r"No app info for AppID|AppID\s*\d+\s*not found", re.I)


def probe_argv(plan: dict) -> List[str]:
    exe = plan["steamcmd"]
    argv = [exe]
    if exe.lower().endswith(".sh"):
        argv = ["bash", exe]
    argv += ["+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1",
             "+login", plan["user"]]
    if plan.get("password"):
        argv.append(plan["password"])
    if plan.get("app_id"):
        argv += ["+app_info_update", "1", "+app_info_print", plan["app_id"]]
    argv.append("+quit")
    return argv


def _run(argv: List[str], cwd: str, timeout: float) -> Tuple[Optional[int], str, bool]:
    kw: dict = {}
    if IS_WINDOWS:
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | \
            getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    else:
        kw["start_new_session"] = True
    p = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, **kw)
    try:
        outb, _ = p.communicate(timeout=timeout)
        return p.returncode, outb.decode("utf-8", errors="replace"), False
    except subprocess.TimeoutExpired:
        try:
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                import signal
                os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            outb, _ = p.communicate(timeout=5)
        except Exception:
            outb = b""
        return None, (outb or b"").decode("utf-8", errors="replace"), True


def parse_app_info(text: str, app_id: str) -> Optional[dict]:
    """The "<appid>" { … } block app_info_print prints → {"name", "type",
    "branches": [{"name", "build_id", "updated", "password", "description"}]}."""
    m = None
    for m in re.finditer(r'^\s*"%s"\s*$\s*\{' % re.escape(str(app_id)), text, re.M):
        pass                                      # the last print wins
    if not m:
        return None
    start = text.index("{", m.start())
    depth, i = 0, start
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                break
        i += 1
    tree = parse_vdf(text[start + 1:i], escapes=True)
    out = {"name": str(kv_get(tree, "common", "name", default="") or ""),
           "type": str(kv_get(tree, "common", "type", default="") or ""), "branches": []}
    br = kv_get(tree, "depots", "branches", default=[])
    for name, v in br if isinstance(br, list) else []:
        if not isinstance(v, list):
            continue
        out["branches"].append({
            "name": "public" if name.lower() in ("public", "default") else name,
            "build_id": str(kv_get(v, "buildid", default="") or ""),
            "updated": int(str(kv_get(v, "timeupdated", default="0") or "0").strip() or 0)
            if str(kv_get(v, "timeupdated", default="0") or "0").strip().isdigit() else 0,
            "password": str(kv_get(v, "pwdrequired", default="0")) == "1",
            "description": str(kv_get(v, "description", default="") or "")})
    out["branches"].sort(key=lambda b: (b["name"] != "public", b["name"]))
    return out


def probe(plan: dict, timeout: float = 120.0, runner=None) -> dict:
    """Run steamcmd's login (+ app_info_print) as the batch file would.
    → {"items", "level", "log", "app": {...} | None, "at"}. The log is the
    tail of steamcmd's output with the password masked."""
    r = Report()
    res = {"items": r.items, "level": "info", "log": "", "app": None, "at": time.time()}
    if not plan.get("steamcmd") or not plan.get("user"):
        r.info("steamcmd test", "skipped: needs steamcmd and an account from the batch file (see above)")
        res["level"] = summarize(r.items)
        return res
    argv = probe_argv(plan)
    run = runner or _run
    t0 = time.time()
    try:
        rc, text, timed_out = run(argv, str(Path(plan["steamcmd"]).parent), timeout)
    except OSError as e:
        r.bad("steamcmd test", f"couldn't start steamcmd: {e}")
        res["level"] = summarize(r.items)
        return res
    secs = time.time() - t0
    text = mask(text, plan.get("password", ""))
    lines = [ln for ln in text.splitlines() if ln.strip()]
    res["log"] = "\n".join(lines[-80:])

    guard = GUARD_RE.search(text)
    fail = FAIL_RE.search(text)
    logged_in = bool(LOGIN_OK_RE.search(text))
    if timed_out:
        if guard:
            r.bad("Steam login", "steamcmd is waiting for Steam Guard (a code, or approval in the "
                  "Steam Mobile app). Run the batch file once by hand on this machine, as the user "
                  "the server runs as, and complete it; steamcmd then remembers the login.")
        else:
            r.bad("steamcmd test", f"steamcmd didn't finish within {int(timeout)} s (first runs "
                  "download updates; try ↻ check again). See the output below.")
    elif guard and not logged_in:
        r.bad("Steam login", "Steam wants a Steam Guard code for this machine. Run the batch file "
              "once by hand, as the user the server runs as, and enter the code; steamcmd then "
              "remembers the login and unattended uploads work.")
    elif not logged_in:
        why = fail.group(0).strip() if fail else (f"exit status {rc}" if rc else "no login confirmation in the output")
        hint = ""
        if fail and re.search(r"Invalid Password", fail.group(0), re.I):
            hint = " — the password in the batch file is wrong"
        elif fail and re.search(r"Rate Limit", fail.group(0), re.I):
            hint = " — too many login attempts; wait a while before trying again"
        elif not plan.get("password"):
            hint = (" — the batch file passes no password, so this relies on a saved login, and "
                    "there isn't one. Run it once by hand with the password")
        r.bad("Steam login", f"failed: {why}{hint}")
    else:
        r.ok("Steam login", f"logged in as {plan['user']} ({secs:.0f} s)")

    if logged_in and plan.get("app_id"):
        app = parse_app_info(text, plan["app_id"])
        res["app"] = app
        if NO_INFO_RE.search(text) or not app:
            r.warn("App on Steam", f"Steam returned no info for AppID {plan['app_id']} to {plan['user']}. "
                   "Check the AppID, and that this account is in the app's Steamworks group.")
        else:
            name = app["name"] or f"AppID {plan['app_id']}"
            r.ok("App on Steam", f"{name} ({plan['app_id']}{', ' + app['type'] if app['type'] else ''})")
            want = plan.get("branch") or "public"
            bs = app["branches"]
            if not bs:
                r.info("Branches", "Steam listed no branches (no builds set live yet?)")
            else:
                for b in bs:
                    label = "default" if b["name"] == "public" else b["name"]
                    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(b["updated"])) if b["updated"] else ""
                    lvl = "ok" if b["name"] == want else "info"
                    r.add(lvl, f"Branch {label}", f"BuildID {b['build_id'] or '—'}"
                          + (f" · set live {when}" if when else "")
                          + (" · password" if b["password"] else "")
                          + (" ← the target's branch" if b["name"] == want else ""))
                if not any(b["name"] == want for b in bs):
                    r.warn("Branch", f"the target watches branch “{want}”, which Steam doesn't list "
                           f"(has: {', '.join('default' if b['name'] == 'public' else b['name'] for b in bs)})")
    elif logged_in:
        r.info("App on Steam", "no AppID to look up (set it in Edit → Steam or the app_build .vdf)")
    res["level"] = summarize(r.items)
    return res


if __name__ == "__main__":                          # pragma: no cover
    # python -m app.steamcheck <content dir> <batch file> [appid] [--probe]
    import json
    a = [x for x in sys.argv[1:] if x != "--probe"]
    rep = inspect(a[0] if a else "", a[1] if len(a) > 1 else "", a[2] if len(a) > 2 else "")
    plan = rep.pop("plan")
    print(json.dumps(rep, indent=2))
    if "--probe" in sys.argv:
        print(json.dumps(probe(plan), indent=2))
