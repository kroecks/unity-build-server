"""Debug symbols gathered next to a build's artifact (app/symbols.py)."""
import zipfile
from pathlib import Path

from app import symbols


def _touch(p: Path, data: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def test_android_copies_unitys_symbols_zip(tmp_path):
    _touch(tmp_path / "android" / "app.apk")
    _touch(tmp_path / "android" / "app-1.0-v5.symbols.zip", b"zipdata")
    out = symbols.collect(tmp_path, "android", "vm quest", "5")
    assert out.endswith("vm_quest-5-symbols.zip")
    assert Path(out).read_bytes() == b"zipdata"


def test_android_without_symbols_is_empty(tmp_path):
    _touch(tmp_path / "android" / "app.apk")
    assert symbols.collect(tmp_path, "android", "x") == ""


def test_ios_zips_dsyms_from_archive(tmp_path):
    arch = tmp_path / "xcode" / "App.xcarchive"
    _touch(arch / "dSYMs" / "UnityFramework.framework.dSYM" / "Contents" / "Info.plist")
    _touch(arch / "dSYMs" / "App.app.dSYM" / "Contents" / "Resources" / "DWARF" / "App")
    out = symbols.collect(tmp_path, "ios", "game", "12")
    names = zipfile.ZipFile(out).namelist()
    assert "dSYMs/App.app.dSYM/Contents/Resources/DWARF/App" in names
    assert "dSYMs/UnityFramework.framework.dSYM/Contents/Info.plist" in names


def test_windows_takes_pdbs_and_burst_info_only(tmp_path):
    player = tmp_path / "windows" / "player"
    _touch(player / "Game.exe")
    _touch(player / "Game_BackUpThisFolder_ButDontShipItWithYourGame" / "GameAssembly.pdb")
    _touch(player / "Game_BackUpThisFolder_ButDontShipItWithYourGame" / "il2cppOutput" / "a.cpp")
    _touch(player / "Game_BurstDebugInformation_DoNotShip" / "Data" / "Plugins" / "lib_burst_generated.txt")
    out = symbols.collect(tmp_path, "windows", "game", "3")
    names = set(zipfile.ZipFile(out).namelist())
    assert "Game_BackUpThisFolder_ButDontShipItWithYourGame/GameAssembly.pdb" in names
    assert "Game_BurstDebugInformation_DoNotShip/Data/Plugins/lib_burst_generated.txt" in names
    assert not any(n.endswith(".cpp") or n.endswith(".exe") for n in names)


def test_bundle_has_app_and_symbols(tmp_path):
    art = _touch(tmp_path / "game.apk", b"apk")
    sym = _touch(tmp_path / "game-symbols.zip", b"sym")
    out = symbols.bundle(art, sym, tmp_path / "dl.zip")
    z = zipfile.ZipFile(out)
    assert sorted(z.namelist()) == ["game.apk", "symbols/game-symbols.zip"]
    assert z.read("game.apk") == b"apk"
