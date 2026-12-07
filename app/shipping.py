"""
What's already out on a store, and whether a build may go out after it.

Two pieces, kept free of server state so they're easy to test:

* The **ship guard** (`check`): a Steam upload or a TestFlight distribute is
  refused when the build would not move the app forward: its build number is
  not above every build already shipped on that channel, or its version
  (bundleVersion) is older than one already shipped. With
  `require_new_version` the same version twice is refused too. The caller
  decides what "shipped" means (this server's own uploads, plus whatever the
  store says) and can override with force.

* The **Steamworks Web API** (`SteamWebApi`): with a publisher Web API key the
  partner endpoints say which BuildID is live on each branch (GetAppBetas) and
  list recent builds with their descriptions (GetAppBuilds). Steam's BuildID is
  Steam's own counter, not the game's version, so a BuildID is mapped back to a
  version through (a) this server's records of its own uploads, or (b) the
  build description, which the server hands the upload script as
  UBS_STEAM_DESC: "<target> b<number> v<version> <commit>" (`make_desc`;
  `parse_desc` also reads the older "<target> b<number> <version> <commit>").

Valve documents those endpoints' parameters but not their response bodies, so
the normalisers below accept the shapes seen in the wild (dicts keyed by
branch name / BuildID, or lists) with any key casing, and keep the raw reply
for the debug endpoint.
"""

from __future__ import annotations

import functools
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Optional

# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #

_PART = re.compile(r"\d+|[A-Za-z]+")


def _parts(v: str) -> list:
    return [int(p) if p.isdigit() else p.lower() for p in _PART.findall(str(v or "").strip())]


def compare_versions(a: str, b: str) -> int:
    """-1 / 0 / 1 for two bundleVersions: "1.10.0" > "1.9.3", "1.4" == "1.4.0".
    Numbers compare as numbers; a letter part (1.4.0b2) sorts below the bare
    release (pre-release), which is what Unity / stores usually mean. A missing
    part counts as 0 against a number and as "the release" against a letter."""
    pa, pb = _parts(a), _parts(b)
    for i in range(max(len(pa), len(pb))):
        x = pa[i] if i < len(pa) else None
        y = pb[i] if i < len(pb) else None
        if x is None:
            x = 0 if isinstance(y, int) else ""
        if y is None:
            y = 0 if isinstance(x, int) else ""
        if isinstance(x, int) and isinstance(y, int):
            if x != y:
                return (x > y) - (x < y)
        elif isinstance(x, str) and isinstance(y, str):
            if x != y:
                if x == "" or y == "":          # release beats pre-release
                    return 1 if x == "" else -1
                return (x > y) - (x < y)
        else:                                    # number vs letter: 1.4.1 > 1.4.b
            return 1 if isinstance(x, int) else -1
    return 0


version_key = functools.cmp_to_key(compare_versions)
"""Sort key for bundleVersions (max(..., key=version_key))."""


def build_num(x) -> Optional[int]:
    s = str(x if x is not None else "").strip()
    return int(s) if s.isdigit() else None


def label(entry: Optional[dict]) -> str:
    """'1.4.2 (57)', '1.4.2', 'build 57' or ''."""
    if not entry:
        return ""
    v, n = entry.get("version") or "", entry.get("build_number") or ""
    if v and n:
        return f"{v} ({n})"
    return v or (f"build {n}" if n else "")


# --------------------------------------------------------------------------- #
# Steam build descriptions
# --------------------------------------------------------------------------- #

def make_desc(target: str, number: str = "", version: str = "", commit: str = "") -> str:
    """The description handed to the upload script (UBS_STEAM_DESC)."""
    bits = [target or ""]
    if number:
        bits.append(f"b{number}")
    if version:
        bits.append(f"v{version}")
    if commit:
        bits.append(commit[:8])
    return " ".join(b for b in bits if b)


_DESC_NUM = re.compile(r"(?:^|\s)b(\d+)(?=\s|$)")
_DESC_VER = re.compile(r"(?:^|\s)v(\d[\w.+-]*)(?=\s|$)")
_DESC_BARE_VER = re.compile(r"^\d+(?:\.\d+)+[\w.+-]*$")      # needs a dot: not a sha


def parse_desc(desc: str) -> dict:
    """{"build_number", "version"} read back from a Steam build description
    ("" for what isn't there). Reads make_desc's format and the older one
    without the v prefix ("<target> b57 1.4.2 abcd1234")."""
    d = str(desc or "")
    out = {"build_number": "", "version": ""}
    m = None
    for m in _DESC_NUM.finditer(d):          # the last bNN wins (a target named "b2" …)
        pass
    if m:
        out["build_number"] = m.group(1)
    mv = _DESC_VER.search(d)
    if mv:
        out["version"] = mv.group(1)
    elif m:
        nxt = d[m.end():].split()
        if nxt and _DESC_BARE_VER.match(nxt[0]):
            out["version"] = nxt[0]
    return out


# --------------------------------------------------------------------------- #
# The guard
# --------------------------------------------------------------------------- #

def newest(entries: list) -> Optional[dict]:
    """The entry with the highest build number (version breaks ties / covers
    entries without a number)."""
    best = None
    for e in entries or []:
        k = (build_num(e.get("build_number")) or -1, version_key(e.get("version") or ""))
        if best is None or k > best[0]:
            best = (k, e)
    return best[1] if best else None


def _where(e: dict) -> str:
    bits = []
    if e.get("pending"):
        bits.append("queued / uploading now")
    if e.get("steam_build_id"):
        bits.append(f"Steam BuildID {e['steam_build_id']}")
    if e.get("from") == "steam":
        bits.append("seen on Steam")
    return f" ({', '.join(bits)})" if bits else ""


def check(version: str, number, entries: list, require_new_version: bool = False,
          channel: str = "the store") -> dict:
    """May a build (version, number) go out after `entries` (what's already
    shipped)? → {"ok", "reason", "against"}. Unknown values never block: a
    build with no number is only checked on its version, and vice versa."""
    n = build_num(number)
    v = str(version or "").strip()
    nums = [e for e in entries or [] if build_num(e.get("build_number")) is not None]
    if n is not None and nums:
        top = max(nums, key=lambda e: build_num(e["build_number"]))
        tn = build_num(top["build_number"])
        if n <= tn:
            what = "is already on" if n == tn else f"is older than build {tn}, already on"
            return {"ok": False, "against": top,
                    "reason": f"Build {n} {what} {channel}{_where(top)}"
                              + (f" as {label(top)}" if n != tn and label(top) else "")
                              + ". Ship a newer build."}
    vers = [e for e in entries or [] if (e.get("version") or "").strip()]
    if v and vers:
        top = max(vers, key=lambda e: version_key(e["version"]))
        c = compare_versions(v, top["version"])
        if c < 0:
            return {"ok": False, "against": top,
                    "reason": f"Version {v} is older than {top['version']}, already on {channel}"
                              f"{_where(top)}. Bump bundleVersion (Player Settings → Version)."}
        if c == 0 and require_new_version:
            return {"ok": False, "against": top,
                    "reason": f"Version {v} is already on {channel}{_where(top)}, and this target "
                              f"requires a new version for every upload. Bump bundleVersion "
                              f"(Player Settings → Version)."}
    return {"ok": True, "reason": "", "against": newest(entries)}


# --------------------------------------------------------------------------- #
# Steamworks Web API (partner)
# --------------------------------------------------------------------------- #

PARTNER = "https://partner.steam-api.com/ISteamApps"


class SteamApiError(Exception):
    pass


def _http_get_json(url: str, params: dict, timeout: float = 15.0) -> dict:
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers={"Accept": "application/json",
                                                       "User-Agent": "unity-build-server"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", errors="replace") or "{}")
    except urllib.error.HTTPError as e:
        # Never echo the URL: it carries the key.
        if e.code in (401, 403):
            raise SteamApiError(f"Steam refused the Web API key (HTTP {e.code}) — it must be a "
                                "publisher key of the group that owns this app") from None
        raise SteamApiError(f"Steam answered HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise SteamApiError(f"couldn't reach Steam: {getattr(e, 'reason', e)}") from None
    except (OSError, ValueError) as e:
        raise SteamApiError(f"bad answer from Steam: {e}") from None


def _ci(d: dict, *names, default=None):
    """d[name] with any casing / underscores ("BuildID", "buildid", "build_id")."""
    if not isinstance(d, dict):
        return default
    want = {n.lower().replace("_", "") for n in names}
    for k, v in d.items():
        if str(k).lower().replace("_", "") in want:
            return v
    return default


def _items(x, key_name: str) -> list:
    """A dict keyed by name/id or a list of dicts → [(key, dict)]."""
    if isinstance(x, dict):
        return [(str(k), v) for k, v in x.items() if isinstance(v, dict)]
    if isinstance(x, list):
        return [(str(_ci(v, key_name, "name", default="")), v) for v in x if isinstance(v, dict)]
    return []


def _response(j: dict) -> dict:
    r = j.get("response", j) if isinstance(j, dict) else {}
    if isinstance(r, dict):
        res = _ci(r, "result")
        if res not in (None, 1, "1", True) and not _ci(r, "betas", "builds"):
            raise SteamApiError(str(_ci(r, "message", "error", default="") or f"Steam result {res}"))
    return r if isinstance(r, dict) else {}


def normalize_branch_name(name: str) -> str:
    """Steamworks shows the default branch as "default"; the API calls it "public"."""
    n = str(name or "").strip()
    return "public" if n.lower() in ("", "default", "public") else n


def normalize_betas(j: dict) -> list:
    """GetAppBetas → [{"name", "build_id", "description", "updated", "password"}]."""
    r = _response(j)
    out = []
    for name, info in _items(_ci(r, "betas", default={}), "betakey"):
        bid = _ci(info, "buildid")
        out.append({"name": normalize_branch_name(_ci(info, "betakey", "name", default="") or name),
                    "build_id": str(bid) if bid not in (None, "") else "",
                    "description": str(_ci(info, "description", default="") or ""),
                    "updated": int(_ci(info, "timeupdated", "lastupdated", "updated",
                                       "timebuildupdated", default=0) or 0),
                    "password": bool(_ci(info, "reqpassword", "password", default=False))})
    out.sort(key=lambda b: (b["name"] != "public", b["name"]))
    return out


def normalize_builds(j: dict) -> list:
    """GetAppBuilds → [{"build_id", "description", "created", "version", "build_number"}],
    newest first."""
    r = _response(j)
    out = []
    for bid, info in _items(_ci(r, "builds", default={}), "buildid"):
        b = str(_ci(info, "buildid", default="") or bid)
        if not b.isdigit():
            continue
        desc = str(_ci(info, "description", default="") or "")
        out.append({"build_id": b, "description": desc,
                    "created": int(_ci(info, "creationtime", "timecreated", "created", default=0) or 0),
                    **parse_desc(desc)})
    out.sort(key=lambda b: int(b["build_id"]), reverse=True)
    return out


class SteamWebApi:
    """GetAppBetas + GetAppBuilds for one app, as one snapshot."""

    def __init__(self, fetch: Optional[Callable[[str, dict], dict]] = None):
        self._fetch = fetch or _http_get_json

    def app_state(self, key: str, app_id: str, count: int = 25) -> dict:
        if not key:
            raise SteamApiError("no Steamworks Web API key (⚙ Settings → Steam)")
        if not str(app_id or "").isdigit():
            raise SteamApiError("the target has no Steam App ID")
        p = {"key": key, "appid": str(app_id)}
        betas = self._fetch(f"{PARTNER}/GetAppBetas/v1/", p)
        builds = self._fetch(f"{PARTNER}/GetAppBuilds/v1/", {**p, "count": str(count)})
        return {"app_id": str(app_id), "fetched_at": time.time(),
                "branches": normalize_betas(betas), "builds": normalize_builds(builds)}
