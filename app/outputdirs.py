"""
Readable names for build output folders.

Old layout (still read):   <output_root>/<project id>/<build id>/
New layout:                <output_root>/<target name>--<project id>/
                               <YYYY-MM-DD_HHMM>_b<build #>_<branch>--<build id>/

Names are kept short (Windows' 260-character path limit: a player's own
folders nest a few levels below these): target name ≤ 32, branch ≤ 24.

The ids stay in the names (after the last "--"), so every lookup by id keeps
working, and renaming a target doesn't lose its folder: the folder keeps the
name it was created under (like the clone folder) and is found by its id.
Existing folders aren't moved: a build records its own output_dir, and a
project that already has an id-only folder keeps using it.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Optional

SEP = "--"
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def slug(text: str, maxlen: int = 40) -> str:
    """Safe on every OS (no spaces, no Windows-reserved characters), never
    contains SEP, never empty."""
    s = _UNSAFE.sub("_", str(text or "")).strip("._-")
    s = re.sub(r"-{2,}", "-", s)
    s = re.sub(r"_{2,}", "_", s)
    return s[:maxlen].rstrip("._-") or "x"


def id_of(dirname: str) -> str:
    """The id a folder name carries: the part after the last SEP, or the
    whole name (old id-only folders)."""
    return dirname.rsplit(SEP, 1)[-1] if SEP in dirname else dirname


def find_project_dir(root: Path, project_id: str) -> Optional[Path]:
    """The project's existing output folder (old or new style), or None."""
    root = Path(root)
    legacy = root / project_id
    if legacy.is_dir():
        return legacy
    try:
        for p in root.glob(f"*{SEP}{project_id}"):
            if p.is_dir() and id_of(p.name) == project_id:
                return p
    except OSError:
        pass
    return None


def project_dir(root: Path, project_id: str, name: str = "") -> Path:
    """Where this project's build folders go: the existing folder if there is
    one, else <name>--<id> (not created here)."""
    found = find_project_dir(root, project_id)
    if found:
        return found
    return Path(root) / (f"{slug(name, 32)}{SEP}{project_id}" if name else project_id)


def build_dir_name(build_id: str, *, number: str = "", branch: str = "",
                   source: str = "", when: Optional[float] = None) -> str:
    """2026-12-06_1432_b57_main--9f8e7d6c5b4a. Install / distribute runs
    reuse an existing build, so they say what they are instead of a number."""
    bits = [time.strftime("%Y-%m-%d_%H%M", time.localtime(when or time.time()))]
    if source in ("install", "distribute", "steam"):
        bits.append(source)
    elif number:
        bits.append(f"b{slug(number, 12)}")
    if branch:
        bits.append(slug(branch, 24))
    return "_".join(bits) + SEP + build_id
