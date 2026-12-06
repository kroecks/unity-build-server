"""
Where Unity Hub puts editors on each OS, and where things are inside one.

Before this module, "/Applications/Unity/Hub/Editor/<ver>/Unity.app" was
spelled out in server.py (adb, Java) and hostdisk.py (editor list, modules,
uninstall). Each OS has an EditorLayout; app.hostos.unity_layout is the one
for this machine.

                     macOS                                Windows
  Hub editor roots   /Applications/Unity/Hub/Editor,      %ProgramFiles%\\Unity\\Hub\\Editor,
                     ~/Applications/Unity/Hub/Editor      Hub's secondary install path
  editor dir         <root>/<version>                     <root>\\<version>
  executable         Unity.app/Contents/MacOS/Unity       Editor\\Unity.exe
  PlaybackEngines    PlaybackEngines (modules),           Editor\\Data\\PlaybackEngines
                     Unity.app/Contents/PlaybackEngines
                     (built in)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterator, Optional


class EditorLayout:
    os_name = "abstract"
    exe_suffix = ""
    # Path of the Android module inside an editor dir.
    android_player_rel: tuple = ()

    def roots(self, user_first: bool = False) -> list[Path]:
        """Folders Unity Hub installs editors into, most likely first."""
        raise NotImplementedError

    def is_editor_dir(self, d: Path) -> bool:
        """Is d a Hub editor folder (<root>/<version>)?"""
        raise NotImplementedError

    def executable(self, d: Path) -> Path:
        raise NotImplementedError

    def editor_dir_from_location(self, loc: str) -> Path:
        """`unity editors --json` gives the executable / bundle; -> editor dir."""
        raise NotImplementedError

    def playback_engines(self, d: Path) -> list[tuple[Path, bool]]:
        """(PlaybackEngines folder, whether its modules can be removed)."""
        raise NotImplementedError

    def hub_app(self) -> Optional[Path]:
        return None

    # Shared helpers --------------------------------------------------------

    def exe(self, name: str) -> str:
        return name + self.exe_suffix

    def android_player(self, d: Path) -> Path:
        return d.joinpath(*self.android_player_rel)

    def bundled_android(self, *sub: str, user_first: bool = False) -> Iterator[Path]:
        """Paths <editor>/<Android module>/<sub...> across every Hub editor,
        newest version first within each root (as the old globs did)."""
        pattern = "/".join(("*", *self.android_player_rel, *sub))
        for root in self.roots(user_first=user_first):
            try:
                hits = sorted(root.glob(pattern), reverse=True)
            except OSError:
                continue
            yield from hits


class MacLayout(EditorLayout):
    os_name = "macos"
    android_player_rel = ("PlaybackEngines", "AndroidPlayer")

    def roots(self, user_first: bool = False) -> list[Path]:
        system = Path("/Applications/Unity/Hub/Editor")
        user = Path.home() / "Applications/Unity/Hub/Editor"
        return [user, system] if user_first else [system, user]

    def is_editor_dir(self, d: Path) -> bool:
        return (d / "Unity.app").exists()

    def executable(self, d: Path) -> Path:
        return d / "Unity.app/Contents/MacOS/Unity"

    def editor_dir_from_location(self, loc: str) -> Path:
        p = Path(loc)
        return p.parent if p.name.endswith(".app") else p

    def playback_engines(self, d: Path) -> list[tuple[Path, bool]]:
        return [(d / "PlaybackEngines", True), (d / "Unity.app/Contents/PlaybackEngines", False)]

    def hub_app(self) -> Optional[Path]:
        return Path("/Applications/Unity Hub.app")


class WindowsLayout(EditorLayout):
    os_name = "windows"
    exe_suffix = ".exe"
    android_player_rel = ("Editor", "Data", "PlaybackEngines", "AndroidPlayer")

    @staticmethod
    def _program_files() -> Path:
        return Path(os.environ.get("ProgramFiles") or r"C:\Program Files")

    @staticmethod
    def _secondary_root() -> Optional[Path]:
        """Hub's "Installs location" setting, if it was changed from the default."""
        appdata = os.environ.get("APPDATA")
        if not appdata:
            return None
        try:
            v = json.loads((Path(appdata) / "UnityHub" / "secondaryInstallPath.json").read_text())
        except (OSError, ValueError):
            return None
        return Path(v) if isinstance(v, str) and v.strip() else None

    def roots(self, user_first: bool = False) -> list[Path]:
        default = self._program_files() / "Unity" / "Hub" / "Editor"
        second = self._secondary_root()
        out = [second, default] if user_first else [default, second]
        return [p for p in out if p is not None]

    def is_editor_dir(self, d: Path) -> bool:
        return (d / "Editor" / "Unity.exe").exists()

    def executable(self, d: Path) -> Path:
        return d / "Editor" / "Unity.exe"

    def editor_dir_from_location(self, loc: str) -> Path:
        p = Path(loc)
        if p.suffix.lower() == ".exe":
            p = p.parent
        return p.parent if p.name.lower() == "editor" else p

    def playback_engines(self, d: Path) -> list[tuple[Path, bool]]:
        return [(d / "Editor" / "Data" / "PlaybackEngines", True)]

    def hub_app(self) -> Optional[Path]:
        return self._program_files() / "Unity Hub"


class LinuxLayout(EditorLayout):
    os_name = "linux"
    android_player_rel = ("Editor", "Data", "PlaybackEngines", "AndroidPlayer")

    def roots(self, user_first: bool = False) -> list[Path]:
        return [Path.home() / "Unity" / "Hub" / "Editor"]

    def is_editor_dir(self, d: Path) -> bool:
        return (d / "Editor" / "Unity").exists()

    def executable(self, d: Path) -> Path:
        return d / "Editor" / "Unity"

    def editor_dir_from_location(self, loc: str) -> Path:
        p = Path(loc)
        if p.name == "Unity":
            p = p.parent
        return p.parent if p.name == "Editor" else p

    def playback_engines(self, d: Path) -> list[tuple[Path, bool]]:
        return [(d / "Editor" / "Data" / "PlaybackEngines", True)]
