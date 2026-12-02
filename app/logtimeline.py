"""
Device logs on a timeline, for the playback view.

A launch run's device log is either an iOS console (Unity's stdout: no
timestamps) or `adb logcat -v time`. To put its lines on the same clock as
the screen recordings, every byte offset of the log gets a time:

  sampled   the run's log clock (<log>.clock, "time size" lines written while
            the log tail ran): a byte arrived between two samples
  logcat    logcat's own timestamps (device clock; runs from before the clock)
  approx    spread evenly between the launch and the log's last write (iOS
            runs from before the clock) — good enough to find things, not to
            line them up to the frame

Log ENTRIES (a Unity message with its stack and source-file trailer) are
grouped, classified (crash / exception / error / warning; plain Debug.Log is
not a marker), and repeats of the same message close together are collapsed
into one marker with a count, so per-frame spam is one marker, not thousands.
"""

from __future__ import annotations

import bisect
import json
import re
import time
from pathlib import Path
from typing import Optional

MAX_PARSE_BYTES = 64 * 1024 * 1024
MAX_MARKERS = 1500
MAX_CLOCK_POINTS = 4000
CLUSTER_GAP_S = 10.0
SAMPLE_S = 0.5                  # how often the log clock samples (launchruns)
SEVERITY = {"crash": 4, "exception": 3, "error": 2, "warning": 1}

_LOGCAT = re.compile(rb"^(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d{3})\s+([VDIWEF])/([^(]*?)\s*\(\s*\d+\):\s?(.*)$")
# Unity's source-file tags: "[./Runtime/x.cpp line N]" comes BEFORE the
# engine message it belongs to (iOS console); "(Filename: x Line: N)" after it.
_SRC_BEFORE = re.compile(rb"^\s*\[\.?/.*\bline -?\d+\]\s*$")
_SRC_AFTER = re.compile(rb"^\s*\(Filename: .*Line: -?\d+\)\s*$")
_WARNISH = re.compile(r"warn|deprecated|obsolete", re.I)
_CRASH = re.compile(r"SIGABRT|SIGSEGV|SIGBUS|SIGILL|EXC_BAD_ACCESS|EXC_CRASH|Terminating app due to|"
                    r"Fatal error|FATAL EXCEPTION|terminated due to signal|Crashed:|ANR in ", re.I)
_EXCEPTION = re.compile(r"\b\w*Exception\b")
_ERRORISH = re.compile(r"error|fail|invalid|not inside|cannot|can't|couldn't|missing|null|denied|abort", re.I)
_NUMS = re.compile(r"0x[0-9a-f]+|\d+", re.I)

_cache: dict = {}
CACHE_VERSION = 1


def _norm(head: str) -> str:
    return _NUMS.sub("#", head.strip())[:160]


def _classify_console(lines: list[str], has_trailer: bool) -> str:
    text = "\n".join(lines)
    head = lines[0] if lines else ""
    if _CRASH.search(text):
        return "crash"
    if "Debug:LogException" in text or _EXCEPTION.search(head):
        return "exception"
    if "Debug:LogError" in text or "Debug:LogAssertion" in text:
        return "error"
    if "Debug:LogWarning" in text:
        return "warning"
    if "Debug:Log" in text:
        return ""                                   # plain Debug.Log
    if has_trailer:                                 # engine-internal message
        return "warning" if _WARNISH.search(head) else "error"
    return "error" if _ERRORISH.search(head) and re.search(r"\berror\b", head, re.I) else ""


_BLANK = re.compile(rb"\n(?:[ \t]*\r?\n)+")       # one or more blank lines


def _console_blocks(data: bytes):
    """(offset, lines, kind) per Unity entry of an iOS console log. Entries
    are separated by blank lines; a lone source-file tag marks its entry as
    an engine message (and is kept as the entry's source).

    Split with one regex (C speed), and classify each distinct entry text
    once: per-frame spam is the same few entries over and over."""
    seen: dict = {}
    out = []
    pending_src = None
    pos = 0
    n = len(data)
    seps = [m.span() for m in _BLANK.finditer(data)]
    seps.append((n, n))
    for a, b in seps:
        off, chunk = pos, data[pos:a]
        pos = b
        if not chunk.strip():
            continue
        lines = chunk.split(b"\n")
        if len(lines) == 1:
            one = lines[0].rstrip(b"\r")
            if _SRC_BEFORE.match(one):
                pending_src = one.strip()           # belongs to the next entry
                continue
            if _SRC_AFTER.match(one):
                if out:                             # belongs to the previous one
                    o, txt, _k, _t = out[-1]
                    src = one.strip().decode(errors="replace")
                    out[-1] = (o, txt + [src], _classify_console(txt, True), None)
                continue
        key = (pending_src, chunk)
        hit = seen.get(key)
        if hit is None:
            txt = [l.rstrip(b"\r").decode(errors="replace") for l in lines[:40]]
            if txt[0].startswith(("=== ", "$ ", "--- ")):
                hit = False                         # the server's own headers
            else:
                src = pending_src.decode(errors="replace") if pending_src else ""
                hit = (txt + ([src] if src else []), _classify_console(txt, bool(src)))
            if len(seen) < 20000:
                seen[key] = hit
        pending_src = None
        if hit:
            out.append((off, hit[0], hit[1], None))
    return out


def _logcat_blocks(data: bytes, year: int):
    """(offset, lines, kind, device time) per logcat entry: consecutive lines
    with the same timestamp, level and tag (a multi-line message)."""
    out = []
    cur = None
    pos = 0
    for raw in data.split(b"\n"):
        line_off = pos
        pos += len(raw) + 1
        m = _LOGCAT.match(raw.rstrip(b"\r"))
        if not m:
            continue
        mo, d, hh, mi, ss, ms, lvl, tag, msg = m.groups()
        key = (m.group(1, 2, 3, 4, 5, 6), lvl, tag)
        if cur and cur[0] == key:
            cur[2].append(msg.decode(errors="replace"))
            continue
        if cur:
            out.append(cur)
        try:
            t = time.mktime((year, int(mo), int(d), int(hh), int(mi), int(ss), 0, 0, -1)) + int(ms) / 1000
        except (OverflowError, ValueError):
            t = None
        cur = [key, line_off, [msg.decode(errors="replace")], lvl.decode(), tag.decode().strip(), t]
    if cur:
        out.append(cur)
    res = []
    for _key, off, lines, lvl, tag, t in out:
        text = "\n".join(lines)
        if lvl == "F" or _CRASH.search(text) or (tag in ("DEBUG", "libc", "CRASH") and lvl in "EF"):
            kind = "crash"
        elif lvl == "E":
            kind = "exception" if _EXCEPTION.search(lines[0]) else "error"
        elif lvl == "W":
            kind = "warning"
        else:
            kind = ""
        res.append((off, lines[:40], kind, t))
    return res


def read_clock(path: Path) -> list[tuple[float, int]]:
    pts = []
    try:
        with open(path) as f:
            for line in f:
                a = line.split()
                if len(a) == 2:
                    try:
                        pts.append((float(a[0]), int(a[1])))
                    except ValueError:
                        pass
    except OSError:
        pass
    return pts


class Clock:
    """Byte offset <-> time for one log."""

    def __init__(self, pts: list[tuple[float, int]], mode: str):
        self.mode = mode
        self.pts = sorted(pts, key=lambda p: (p[1], p[0]))
        self.sizes = [p[1] for p in self.pts]

    def time_of(self, off: int) -> Optional[float]:
        if not self.pts:
            return None
        if self.mode == "sampled":
            # The sample at which the size first exceeded off is when the byte
            # had arrived; it arrived within the sampling interval before.
            i = bisect.bisect_right(self.sizes, off)
            if i >= len(self.pts):
                return self.pts[-1][0]
            t = self.pts[i][0]
            prev = self.pts[i - 1][0] if i else t - SAMPLE_S
            return max(prev, t - SAMPLE_S / 2)
        i = bisect.bisect_right(self.sizes, off)
        if i == 0:
            return self.pts[0][0]
        if i >= len(self.pts):
            return self.pts[-1][0]
        (t0, s0), (t1, s1) = self.pts[i - 1], self.pts[i]
        return t0 if s1 == s0 else t0 + (t1 - t0) * (off - s0) / (s1 - s0)

    def points(self) -> list[list]:
        """For the client (offset -> time there too), thinned to a size."""
        pts = self.pts
        if len(pts) > MAX_CLOCK_POINTS:
            step = len(pts) / MAX_CLOCK_POINTS
            pts = [pts[int(i * step)] for i in range(MAX_CLOCK_POINTS)] + [pts[-1]]
        return [[round(t, 3), s] for t, s in pts]


def analyze(log: Path, clock_path: Path, *, platform: str, start: float, end: float) -> dict:
    """Markers and the offset<->time clock for one device log."""
    try:
        st = log.stat()
    except OSError:
        return {"mode": "none", "clock": [], "markers": [], "log_bytes": 0}
    key = (str(log), st.st_size, st.st_mtime, clock_path.exists() and clock_path.stat().st_mtime, platform)
    if key in _cache:
        return _cache[key]
    # A finished log is parsed once: the result is kept next to it.
    disk = log.with_suffix(".timeline.json")
    try:
        saved = json.loads(disk.read_text())
        if saved.get("key") == list(key[1:]) and saved.get("v") == CACHE_VERSION:
            _cache[key] = saved["result"]
            return saved["result"]
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    with open(log, "rb") as f:
        data = f.read(MAX_PARSE_BYTES)
    year = time.localtime(start or time.time()).tm_year
    blocks = _logcat_blocks(data, year) if platform == "android" else _console_blocks(data)

    pts = read_clock(clock_path)
    if len(pts) >= 2:
        clock = Clock(pts, "sampled")
    elif platform == "android" and any(b[3] for b in blocks):
        cp, last = [], -1.0
        for off, _l, _k, t in blocks:
            if t is not None and t >= last:
                cp.append((t, off)); last = t
        cp.append((last, st.st_size))
        clock = Clock(cp, "logcat")
    else:
        clock = Clock([(start, 0), (max(start, min(end, st.st_mtime)), st.st_size)], "approx")

    clusters: dict = {}
    markers = []
    for off, lines, kind, own_t in blocks:
        if not kind:
            continue
        t = own_t if clock.mode == "logcat" and own_t is not None else clock.time_of(off)
        if t is None:
            continue
        sig = (kind, _norm(lines[0] if lines else ""))
        c = clusters.get(sig)
        if c and 0 <= t - c["t_end"] <= CLUSTER_GAP_S:
            c["count"] += 1
            c["t_end"] = t
            continue
        c = {"t": round(t, 3), "t_end": t, "kind": kind, "count": 1, "offset": off,
             "head": (lines[0] if lines else "")[:300], "lines": [l[:300] for l in lines[:12]]}
        clusters[sig] = c
        markers.append(c)
    for c in markers:
        c["t_end"] = round(c["t_end"], 3)
    if len(markers) > MAX_MARKERS:
        # Keep the most severe (then the earliest), shown in time order.
        markers = sorted(sorted(markers, key=lambda m: (-SEVERITY[m["kind"]], m["t"]))[:MAX_MARKERS],
                         key=lambda m: m["t"])
    res = {"mode": clock.mode, "clock": clock.points(), "markers": markers, "log_bytes": st.st_size,
           "truncated": st.st_size > MAX_PARSE_BYTES}
    if len(_cache) > 64:
        _cache.clear()
    _cache[key] = res
    if st.st_size > 256 * 1024:                     # small logs are quick anyway
        try:
            tmp = disk.with_suffix(".tmp")
            tmp.write_text(json.dumps({"v": CACHE_VERSION, "key": list(key[1:]), "result": res}))
            tmp.replace(disk)
        except OSError:
            pass
    return res
