"""Debug symbols for a finished build, for store / crash-report uploads.

collect() runs once when a build finishes and leaves one zip per build in
<output>/symbols/, next to the artifact:

  android / quest  Unity's own <app>-<version>-v<code>.symbols.zip (written
                   next to the .apk/.aab when BuildScript turns symbols on).
                   Play Console → App bundle explorer → Native debug symbols,
                   and Meta's dashboard take it as is.
  ios              every .dSYM inside the build's .xcarchive (dSYMs/), the
                   same ones Xcode's Organizer uploads; zipped.
  windows          the player's .pdb files and IL2CPP's
                   *_BurstDebugInformation_DoNotShip folder; zipped. The
                   generated C++ in *_BackUpThisFolder_ButDontShipItWithYourGame
                   is only searched for .pdb files (the rest is source, and
                   large).

bundle() makes the "app + symbols" download: one zip holding the artifact
(a folder artifact keeps its folder) and the symbols zip.
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

SYMBOLS_DIR = "symbols"
BURST_DIR_SUFFIX = "_BurstDebugInformation_DoNotShip"


def _safe(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in "._-" else "_" for c in (name or "").strip())
    return keep.strip("._") or "build"


def _zip_tree(z: zipfile.ZipFile, root: Path, arc_prefix: str) -> int:
    n = 0
    if root.is_file():
        z.write(root, f"{arc_prefix}/{root.name}" if arc_prefix else root.name)
        return 1
    for f in sorted(root.rglob("*")):
        if f.is_file():
            rel = f.relative_to(root.parent).as_posix()
            z.write(f, f"{arc_prefix}/{rel}" if arc_prefix else rel)
            n += 1
    return n


def _android(out: Path) -> list[Path]:
    hits = [*out.glob("android/*.symbols.zip"), *out.glob("android/*symbols*.zip")]
    return sorted(set(hits), key=lambda p: p.stat().st_mtime, reverse=True)[:1]


def _ios(out: Path) -> list[Path]:
    dsyms: list[Path] = []
    for arch in sorted(out.glob("**/*.xcarchive")):
        dsyms.extend(sorted((arch / "dSYMs").glob("*.dSYM")))
    if not dsyms:   # no archive (a Simulator build): any loose .dSYM the build left
        dsyms = sorted(p for p in out.glob("**/*.dSYM") if p.is_dir())
    return dsyms


def _windows(out: Path) -> list[Path]:
    player = out / "windows" / "player"
    if not player.is_dir():
        return []
    found = sorted(p for p in player.glob(f"*{BURST_DIR_SUFFIX}") if p.is_dir())
    found += sorted(p for p in player.rglob("*.pdb") if p.is_file()
                    and not any(part.endswith(BURST_DIR_SUFFIX) for part in p.parts))
    return found


def collect(out_dir: str | Path, platform: str, name: str, build_number: str = "") -> str:
    """Gather the build's debug symbols into <out>/symbols/<name>-<n>-symbols.zip.
    Returns its path, or "" when the build left none. Never raises."""
    try:
        out = Path(out_dir)
        if not out.is_dir():
            return ""
        dest_dir = out / SYMBOLS_DIR
        stem = _safe(name) + (f"-{_safe(build_number)}" if build_number else "")
        dest = dest_dir / f"{stem}-symbols.zip"
        if platform == "android":
            src = _android(out)
            if not src:
                return ""
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src[0], dest)
            return str(dest)
        parts = _ios(out) if platform == "ios" else _windows(out) if platform == "windows" else []
        if not parts:
            return ""
        dest_dir.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".zip.part")
        n = 0
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in parts:
                if platform == "windows" and p.is_file():
                    rel = p.relative_to(out / "windows" / "player").as_posix()
                    z.write(p, rel)
                    n += 1
                else:
                    n += _zip_tree(z, p, "dSYMs" if platform == "ios" else "")
        if n == 0:
            tmp.unlink(missing_ok=True)
            return ""
        tmp.replace(dest)
        return str(dest)
    except Exception:
        return ""


def bundle(artifact: str | Path, symbols: str | Path, dest: str | Path) -> str:
    """One zip with the artifact and its symbols zip side by side."""
    art, sym, dest = Path(artifact), Path(symbols), Path(dest)
    if dest.exists():
        return str(dest)
    tmp = dest.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if art.is_dir():
            _zip_tree(z, art, "")
        else:
            # Already-compressed artifacts (.zip/.apk/.aab/.ipa) are stored, not re-deflated.
            z.write(art, art.name, compress_type=zipfile.ZIP_STORED)
        z.write(sym, f"{SYMBOLS_DIR}/{sym.name}", compress_type=zipfile.ZIP_STORED)
    tmp.replace(dest)
    return str(dest)
