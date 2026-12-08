"""
Windows clients on the build machine itself: run a Windows build's player
several times at once (host + clients, a VR client …) from the Launch tab.

Each client is a "device" in the inventory, so launch plans, runs, logs,
recording and Playback treat it like a phone:

    id        win:1 … win:N  (created / removed under Devices → + Sim / Emu;
                             kept in win_clients.json, see ClientStore)
    kind      "win-local"    (platform "windows")
    transport "local"

A device can only be in a plan once, so N slots = up to N clients at a time;
each entry has its own launch profile / args (-host, -vrmode …).

There's nothing to install: the player is the build's own windows/player
folder (or its zip, extracted once next to it when the folder was pruned).
Each client is started with `-logFile <run>/devNN-device.log`, so every client
has its own Player.log in the run, and the run sees it exit when its process
ends.

Windows only exist on a desktop. When the run records (or has several
windowed clients), each windowed client is given its own tile of the primary
screen (no overlap: a region of the desktop is what's recorded, see
launchruns._rec_cmd), and its title gets " · <slot name>" so you can tell them
apart. A client whose args make it fullscreen, VR, or headless is left alone.

The Win32 calls are ctypes, so this module imports (and its pure parts are
tested) on any OS; the calls themselves are no-ops off Windows.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import sys
import threading
import zipfile
from pathlib import Path
from typing import Optional

IS_WINDOWS = sys.platform == "win32"
PREFIX = "win:"
KIND = "win-local"
DEFAULT_SLOTS = 4
# Args after which a client isn't tiled: it's fullscreen, VR, or has no window.
UNTILED_RE = re.compile(r"(?:^|\s)-(?:screen-fullscreen\s+1|window-mode\s+(?:exclusive|borderless)|"
                        r"vrmode\b|batchmode\b|nographics\b|popupwindow\b)", re.I)
CRASH_HANDLER = "unitycrashhandler"
_extract_lock = threading.Lock()


# --------------------------------------------------------------------------- #
# Devices
# --------------------------------------------------------------------------- #

def session_id() -> Optional[int]:
    """The Windows session the server runs in (0 = services' session, no
    desktop: what install-service.ps1 -AtStartup gives you). None off Windows."""
    if not IS_WINDOWS:
        return None
    try:
        import ctypes
        sid = ctypes.c_ulong(0)
        if ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:
        pass
    return None


def has_desktop() -> bool:
    return IS_WINDOWS and session_id() != 0


MAX_CLIENTS = 16


class ClientStore:
    """The Windows clients this machine has: [{"id": "win:N", "name": ...}]
    in win_clients.json. Created / removed from Devices → + Sim / Emu (and the
    device panel's Delete) like simulators. The first time, it's seeded with
    `seed` slots (the old windows_local_clients setting) so plans that use
    win:1 … keep working."""

    def __init__(self, path: Path, seed: int = DEFAULT_SLOTS):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._seed = max(0, min(int(seed), MAX_CLIENTS))

    def _read(self) -> list:
        import json
        try:
            with open(self.path) as f:
                data = json.load(f)
            return [c for c in data if isinstance(c, dict) and str(c.get("id", "")).startswith(PREFIX)] \
                if isinstance(data, list) else []
        except FileNotFoundError:
            return [{"id": f"{PREFIX}{i}", "name": ""} for i in range(1, self._seed + 1)]
        except (OSError, ValueError):
            return []

    def _write(self, data: list) -> None:
        import json
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self.path)

    def list(self) -> list:
        with self._lock:
            return self._read()

    def add(self, name: str = "") -> dict:
        with self._lock:
            data = self._read()
            if len(data) >= MAX_CLIENTS:
                raise ValueError(f"at most {MAX_CLIENTS} Windows clients")
            used = {c["id"] for c in data}
            n = next(i for i in range(1, MAX_CLIENTS * 4) if f"{PREFIX}{i}" not in used)
            rec = {"id": f"{PREFIX}{n}", "name": " ".join(str(name or "").split())[:60]}
            data.append(rec)
            self._write(data)
            return rec

    def remove(self, dev_id: str) -> bool:
        with self._lock:
            data = self._read()
            keep = [c for c in data if c["id"] != dev_id]
            if len(keep) == len(data):
                return False
            self._write(keep)
            return True


def devices(clients, host_name: str = "This PC") -> list:
    """The client slots as device-scan results (DeviceStore._apply format).
    clients: a ClientStore's list(), or (older callers) a number of slots."""
    if isinstance(clients, int):
        clients = [{"id": f"{PREFIX}{i}", "name": ""} for i in range(1, max(0, min(clients, MAX_CLIENTS)) + 1)]
    if not IS_WINDOWS or not clients:
        return []
    desk = has_desktop()
    state = "available" if desk else "no desktop (session 0) — headless clients only"
    return [{"id": c["id"], "platform": "windows", "kind": KIND,
             "model": "Windows client",
             "name_hint": c.get("name") or f"{host_name} · client {c['id'][len(PREFIX):]}",
             "online": True, "state": state, "transport": "local", "connection": "local",
             "virtual": True}
            for c in clients]


# --------------------------------------------------------------------------- #
# Finding the player
# --------------------------------------------------------------------------- #

def _exe_in(folder: Path) -> Optional[Path]:
    try:
        exes = sorted(p for p in folder.glob("*.exe") if not p.name.lower().startswith(CRASH_HANDLER))
    except OSError:
        return None
    return exes[0] if exes else None


def find_player(artifact: str) -> tuple:
    """(exe path, note) for a Windows build whose artifact is its zip
    (<output>/windows/<game>-<n>-win64.zip). Uses <output>/windows/player when
    it's still there, else extracts the zip once to <output>/windows/extracted.
    exe is None when there's nothing to run (note says why)."""
    if not artifact:
        return None, "the build has no artifact"
    z = Path(artifact)
    wdir = z.parent if z.suffix.lower() == ".zip" else z
    exe = _exe_in(wdir / "player")
    if exe:
        return exe, f"running from the build's player folder {exe.parent}"
    out = wdir / "extracted"
    with _extract_lock:
        exe = _first_exe_below(out)
        if exe:
            return exe, f"running from {exe.parent} (extracted earlier)"
        if not z.is_file() or z.suffix.lower() != ".zip":
            return None, f"neither {wdir / 'player'} nor the build's zip is on disk any more — rebuild it"
        tmp = wdir / "extracted.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            with zipfile.ZipFile(z) as zf:
                root = tmp.resolve()
                for info in zf.infolist():
                    target = (tmp / info.filename).resolve()
                    if root != target and root not in target.parents:
                        raise ValueError(f"zip entry escapes the folder: {info.filename}")
                zf.extractall(tmp)
            shutil.rmtree(out, ignore_errors=True)
            os.replace(tmp, out)
        except (OSError, zipfile.BadZipFile, ValueError) as e:
            shutil.rmtree(tmp, ignore_errors=True)
            return None, f"couldn't extract {z.name}: {e}"
        exe = _first_exe_below(out)
        if not exe:
            return None, f"no .exe in {z.name}"
        return exe, f"extracted {z.name} to {exe.parent}"


def _first_exe_below(folder: Path) -> Optional[Path]:
    if not folder.is_dir():
        return None
    exe = _exe_in(folder)
    if exe:
        return exe
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        exe = _exe_in(sub)
        if exe:
            return exe
    return None


# --------------------------------------------------------------------------- #
# Arguments and layout
# --------------------------------------------------------------------------- #

HEADLESS_RE = re.compile(r"(?:^|\s)-(?:batchmode|nographics)\b", re.I)


def wants_tile(args: str) -> bool:
    return not UNTILED_RE.search(args or "")


def is_headless(args: str) -> bool:
    """No window at all (a dedicated server / bot client)."""
    return bool(HEADLESS_RE.search(args or ""))


def tiles(n: int, area: tuple) -> list:
    """n non-overlapping (x, y, w, h) rectangles filling area (x, y, w, h):
    a grid as square as the count allows, wider than tall (2 → side by
    side, 3-4 → 2×2, 5-6 → 3×2). Sizes are even (h264 wants even
    dimensions for the recording)."""
    if n <= 0:
        return []
    ax, ay, aw, ah = area
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    w, h = aw // cols, ah // rows
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        out.append((ax + c * w, ay + r * h, w - (w % 2), h - (h % 2)))
    return out


def window_args(tile: Optional[tuple]) -> list:
    """Unity player args that start the client windowed at about its tile's
    size (the window is then moved onto the tile exactly)."""
    if not tile:
        return []
    _x, _y, w, h = tile
    return ["-screen-fullscreen", "0", "-screen-width", str(max(320, w - 16)),
            "-screen-height", str(max(240, h - 39))]


# --------------------------------------------------------------------------- #
# Win32 (ctypes; no-ops elsewhere)
# --------------------------------------------------------------------------- #

def _user32():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                              wintypes.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    u.GetWindow.restype = wintypes.HWND
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    u.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    u.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
    return u, ctypes, wintypes


def dpi_aware() -> None:
    """Work in physical pixels, like ffmpeg's gdigrab does, so a tile and its
    recording region line up on a scaled (125 % / 150 %) display."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        # PER_MONITOR_AWARE_V2 (-4); older Windows: the system-wide call.
        if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def work_area() -> tuple:
    """The primary screen minus the taskbar, (x, y, w, h)."""
    if not IS_WINDOWS:
        return (0, 0, 1920, 1080)
    try:
        u, ctypes, wintypes = _user32()
        r = wintypes.RECT()
        if u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):     # SPI_GETWORKAREA
            return (r.left, r.top, r.right - r.left, r.bottom - r.top)
    except Exception:
        pass
    return (0, 0, 1920, 1080)


def windows_of(pid: int) -> list:
    """Visible top-level windows (handles) owned by pid."""
    if not IS_WINDOWS or not pid:
        return []
    try:
        u, ctypes, wintypes = _user32()
    except Exception:
        return []
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        owner = wintypes.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd) and not u.GetWindow(hwnd, 4):  # GW_OWNER
            found.append(hwnd)
        return True
    try:
        u.EnumWindows(cb, 0)
    except Exception:
        return []
    return found


def title(hwnd) -> str:
    try:
        u, ctypes, _w = _user32()
        buf = ctypes.create_unicode_buffer(512)
        u.GetWindowTextW(hwnd, buf, 512)
        return buf.value
    except Exception:
        return ""


def set_title(hwnd, text: str) -> None:
    try:
        u, _c, _w = _user32()
        u.SetWindowTextW(hwnd, text)
    except Exception:
        pass


def place(hwnd, tile: tuple) -> None:
    """Move / size the window onto its tile (outer frame), without
    activating it (SWP_NOZORDER | SWP_NOACTIVATE)."""
    try:
        u, _c, _w = _user32()
        x, y, w, h = tile
        u.SetWindowPos(hwnd, None, int(x), int(y), int(w), int(h), 0x0004 | 0x0010)
    except Exception:
        pass


def client_rect(hwnd) -> Optional[tuple]:
    """The window's drawing area in screen pixels (x, y, w, h), w / h even."""
    try:
        u, ctypes, wintypes = _user32()
        r = wintypes.RECT()
        if not u.GetClientRect(hwnd, ctypes.byref(r)):
            return None
        pt = wintypes.POINT(0, 0)
        u.ClientToScreen(hwnd, ctypes.byref(pt))
        w, h = r.right - r.left, r.bottom - r.top
        if w < 16 or h < 16:
            return None
        return (pt.x, pt.y, w - (w % 2), h - (h % 2))
    except Exception:
        return None


def close(pid: int) -> int:
    """Ask the client to quit like the window's ✕ (WM_CLOSE), so Unity
    flushes its log. Returns how many windows were asked."""
    n = 0
    try:
        u, _c, _w = _user32()
    except Exception:
        return 0
    for hwnd in windows_of(pid):
        try:
            u.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE
            n += 1
        except Exception:
            pass
    return n


def ffmpeg_path(configured: str = "") -> str:
    """ffmpeg for recording clients ("" = not found): the configured path,
    PATH, then winget's / Chocolatey's / Scoop's usual places."""
    if configured:
        p = Path(configured).expanduser()
        return str(p) if p.is_file() else ""
    hit = shutil.which("ffmpeg")
    if hit:
        return hit
    if IS_WINDOWS:
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        cands = [Path(r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"),
                 Path.home() / "scoop" / "shims" / "ffmpeg.exe",
                 Path(r"C:\ffmpeg\bin\ffmpeg.exe")]
        try:
            cands += sorted(local.glob("Gyan.FFmpeg*/*/bin/ffmpeg.exe"), reverse=True)
        except OSError:
            pass
        for c in cands:
            if c.is_file():
                return str(c)
    return ""


def record_cmd(ffmpeg: str, rect: tuple, out: Path, fps: int = 15, bit_rate: str = "2M") -> list:
    """Record a region of the desktop (the client's drawing area) to an mp4.
    Fragmented, so a recorder that has to be killed (Windows can't send ^C to
    another console program) still leaves a file that plays."""
    x, y, w, h = rect
    return [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
            "-f", "gdigrab", "-framerate", str(int(fps)), "-draw_mouse", "0",
            "-offset_x", str(int(x)), "-offset_y", str(int(y)), "-video_size", f"{int(w)}x{int(h)}",
            "-i", "desktop",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-pix_fmt", "yuv420p",
            "-b:v", str(bit_rate), "-maxrate", str(bit_rate), "-bufsize", str(bit_rate),
            "-movflags", "+frag_keyframe+empty_moov+default_base_moof", str(out)]


def screenshot_cmd(ffmpeg: str, rect: tuple) -> list:
    """One PNG frame of a region of the desktop, to stdout."""
    x, y, w, h = rect
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "gdigrab", "-draw_mouse", "0",
            "-offset_x", str(int(x)), "-offset_y", str(int(y)), "-video_size", f"{int(w)}x{int(h)}",
            "-i", "desktop", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
