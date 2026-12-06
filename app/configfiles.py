"""
Config files, editable as text from the Settings tab.

The server's own stores (config.json, projects.json, groups.json, devices.json,
launch_profiles.json, launch_plans.json …) are plain files in the config folder
(and the folder of the project list, if that's elsewhere). This lists them and
reads / writes one as text, so a remote browser with the access token can fix
one without a shell on the Mac.

Safety rails:
  * only top-level files of those folders, of a text type, at most MAX_BYTES —
    never key files (config/keys/), temp files or backups;
  * a .json file must parse, and stay an object if it was one; a .plist must
    parse;
  * the save carries the hash of what the editor loaded, so a file the server
    (or someone else) changed meanwhile isn't silently overwritten;
  * the previous version is kept in <folder>/.backups/ (newest KEEP_BACKUPS);
  * the write is atomic and keeps the file's permissions (config.json is 0600).
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import time
from pathlib import Path

TEXT_SUFFIXES = (".json", ".plist", ".txt", ".ini", ".yaml", ".yml", ".md", ".conf", ".cfg")
SKIP_SUFFIXES = (".tmp", ".bak")
MAX_BYTES = 2 * 1024 * 1024
KEEP_BACKUPS = 10
BACKUP_DIR = ".backups"


class ConfigFileError(ValueError):
    pass


class ConfigFileConflict(ConfigFileError):
    pass


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _editable(p: Path) -> bool:
    n = p.name
    if n.startswith(".") or n.endswith(SKIP_SUFFIXES) or not n.endswith(TEXT_SUFFIXES):
        return False
    try:
        return p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_BYTES
    except OSError:
        return False


def list_files(dirs: list[Path]) -> list[dict]:
    out, seen = [], set()
    for d in dirs:
        try:
            d = d.expanduser().resolve()
        except OSError:
            continue
        if d in seen or not d.is_dir():
            continue
        seen.add(d)
        for p in sorted(d.iterdir(), key=lambda x: x.name.lower()):
            if not _editable(p):
                continue
            st = p.stat()
            out.append({"path": str(p), "name": p.name, "dir": str(d),
                        "size": st.st_size, "mtime": st.st_mtime})
    return out


def resolve(dirs: list[Path], path: str) -> Path:
    """The file at `path` if it's one list_files would offer, else an error.
    Nothing outside those folders (no .., no symlinks, no subfolders)."""
    if not path:
        raise ConfigFileError("no file given")
    p = Path(path).expanduser()
    if p.is_symlink():
        raise ConfigFileError("not an editable config file")
    try:
        p = p.resolve()
    except OSError:
        raise ConfigFileError("no such file")
    allowed = set()
    for d in dirs:
        try:
            allowed.add(d.expanduser().resolve())
        except OSError:
            pass
    if p.parent not in allowed or not _editable(p):
        raise ConfigFileError("not an editable config file")
    return p


def read(p: Path) -> dict:
    data = p.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigFileError(f"{p.name} isn't UTF-8 text")
    return {"path": str(p), "name": p.name, "content": text, "hash": _sha(data),
            "mtime": p.stat().st_mtime, "kind": p.suffix.lstrip(".")}


def validate(p: Path, text: str, old: bytes) -> None:
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ConfigFileError("too big")
    if p.suffix == ".json":
        try:
            new = json.loads(text)
        except json.JSONDecodeError as e:
            raise ConfigFileError(f"not valid JSON — line {e.lineno}, column {e.colno}: {e.msg}")
        try:
            was = json.loads(old.decode("utf-8") or "null")
        except (ValueError, UnicodeDecodeError):
            was = None
        if isinstance(was, dict) and not isinstance(new, dict):
            raise ConfigFileError(f"{p.name} must stay a JSON object {{ … }}")
        if isinstance(was, list) and not isinstance(new, list):
            raise ConfigFileError(f"{p.name} must stay a JSON list [ … ]")
    elif p.suffix == ".plist":
        try:
            plistlib.loads(text.encode("utf-8"))
        except Exception as e:
            raise ConfigFileError(f"not a valid plist: {e}")


def _backup(p: Path, data: bytes) -> None:
    d = p.parent / BACKUP_DIR
    d.mkdir(exist_ok=True)
    os.chmod(d, 0o700)
    dest = d / f"{p.name}.{time.strftime('%Y%m%d-%H%M%S')}"
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    olds = sorted(d.glob(f"{p.name}.*"), key=lambda x: x.name, reverse=True)
    for x in olds[KEEP_BACKUPS:]:
        try:
            x.unlink()
        except OSError:
            pass


def write(p: Path, text: str, base_hash: str, check=None) -> dict:
    """Replace p with text. base_hash = the hash read() gave the editor; if the
    file has changed since, ConfigFileConflict. check(text) may raise
    ConfigFileError for file-specific rules (e.g. config.json keeps a token)."""
    old = p.read_bytes()
    if base_hash and base_hash != _sha(old):
        raise ConfigFileConflict(f"{p.name} changed on the server since you opened it — "
                                 "reload it (your edits will be lost) or copy them out first")
    validate(p, text, old)
    if check:
        check(text)
    if not text.endswith("\n"):
        text += "\n"
    data = text.encode("utf-8")
    if data == old:
        return read(p)
    _backup(p, old)
    mode = p.stat().st_mode & 0o777
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, p)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return read(p)
