"""
Readable output folders, Steam uploads (build.py steam) and Windows clients
on the build machine (app/winlocal.py + the launch-run engine).

    python3 -m unittest discover -s tests -v

The Windows client tests run the real run engine with a stand-in "player"
(a shell script named Game.exe) on POSIX, so they cover starting, the
per-client -logFile and args, exit detection and stopping; the Win32 window
calls are no-ops off Windows.
"""

import asyncio
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app import outputdirs, winlocal                        # noqa: E402
from ubsbuild import steam                                   # noqa: E402

POSIX = os.name != "nt"


class OutputDirs(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ubs-out-"))

    def test_slug_is_safe_and_never_holds_the_separator(self):
        self.assertEqual(outputdirs.slug("Voxel Mage: iOS / dev"), "Voxel_Mage_iOS_dev")
        self.assertNotIn(outputdirs.SEP, outputdirs.slug("a--b---c"))
        self.assertEqual(outputdirs.slug(""), "x")
        self.assertEqual(outputdirs.slug("..\\..\\etc"), "etc")

    def test_ids_are_read_back_from_old_and_new_names(self):
        self.assertEqual(outputdirs.id_of("a1b2c3d4e5f6"), "a1b2c3d4e5f6")
        self.assertEqual(outputdirs.id_of("vm_win--a1b2c3d4e5f6"), "a1b2c3d4e5f6")
        self.assertEqual(outputdirs.id_of("2026-12-06_1432_b57_main--9f8e7d6c5b4a"), "9f8e7d6c5b4a")

    def test_new_project_gets_name_and_id(self):
        p = outputdirs.project_dir(self.root, "abc123abc123", "VoxelMage Win")
        self.assertEqual(p.name, "VoxelMage_Win--abc123abc123")

    def test_existing_folder_is_kept_after_a_rename_and_old_layout_still_used(self):
        (self.root / "Old_Name--abc123abc123").mkdir()
        self.assertEqual(outputdirs.project_dir(self.root, "abc123abc123", "New Name").name,
                         "Old_Name--abc123abc123")
        (self.root / "fff000fff000").mkdir()
        self.assertEqual(outputdirs.project_dir(self.root, "fff000fff000", "Whatever").name, "fff000fff000")
        self.assertIsNone(outputdirs.find_project_dir(self.root, "nope00nope00"))

    def test_build_folder_name(self):
        when = time.mktime((2026, 12, 6, 14, 32, 0, 0, 0, -1))
        self.assertEqual(outputdirs.build_dir_name("9f8e7d6c5b4a", number="57", branch="feature/net", when=when),
                         "2026-12-06_1432_b57_feature_net--9f8e7d6c5b4a")
        self.assertEqual(outputdirs.build_dir_name("9f8e7d6c5b4a", number="57", branch="main",
                                                   source="steam", when=when),
                         "2026-12-06_1432_steam_main--9f8e7d6c5b4a")


def _make_zip(path: Path, top: str = "Game", files=None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for rel, data in (files or {"Game.exe": "exe", "Game_Data/level0": "lvl"}).items():
            z.writestr(f"{top}/{rel}" if top else rel, data)
    return path


class SteamStep(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ubs-steam-"))

    def test_verdict_reads_steamcmd_not_just_the_exit_status(self):
        ok = "Building depot 1001...\nSuccessfully finished AppID 1000 build (BuildID 1234567)."
        self.assertEqual(steam.verdict(0, ok), (True, "1234567", ""))
        bad = "Uploading content...\nERROR! Failed to commit build for AppID 1000 : Failure"
        good, _bid, why = steam.verdict(0, bad)
        self.assertFalse(good)
        self.assertIn("ERROR! Failed to commit build", why)
        self.assertFalse(steam.verdict(0, "Logging in user 'ci' to Steam Public...\nFAILED (Invalid Password)")[0])
        self.assertFalse(steam.verdict(5, ok)[0])

    def test_extract_strips_the_game_folder_and_refuses_escapes(self):
        z = _make_zip(self.tmp / "g.zip")
        dest = self.tmp / "content"
        dest.mkdir()
        self.assertEqual(steam.extract_player(z, dest), 2)
        self.assertTrue((dest / "Game.exe").is_file())
        self.assertTrue((dest / "Game_Data" / "level0").is_file())
        evil = self.tmp / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("Game/../../outside.txt", "x")
        with self.assertRaises(ValueError):
            steam.extract_player(evil, dest)
        self.assertFalse((self.tmp / "outside.txt").exists())

    def test_content_folder_guards(self):
        self.assertIn("doesn't exist", steam.content_dir_problem(self.tmp / "missing"))
        self.assertIn("too close", steam.content_dir_problem(Path.home()))
        self.assertIn("too close", steam.content_dir_problem(Path(Path.home().anchor)))
        self.assertIn("build server", steam.content_dir_problem(ROOT / "scripts"))
        ok = self.tmp / "ContentBuilder" / "content" / "windows"
        ok.mkdir(parents=True)
        self.assertEqual(steam.content_dir_problem(ok), "")

    def _run(self, script_body: str, clean: bool = True):
        content = self.tmp / "ContentBuilder" / "content" / "windows"
        content.mkdir(parents=True, exist_ok=True)
        (content / "stale.dll").write_text("old")
        script = self.tmp / "ContentBuilder" / "run_build.sh"
        script.write_text(script_body)
        out = self.tmp / "out"
        env = {**os.environ, "UBS_INSTALL_ARTIFACT": str(_make_zip(self.tmp / "Game-7-win64.zip")),
               "UBS_STEAM_CONTENT_DIR": str(content), "UBS_STEAM_SCRIPT": str(script),
               "UBS_STEAM_CLEAN": "1" if clean else "0", "UBS_STEAM_DESC": "vm_win b7 1.2.0 abcdef12",
               "UBS_OUTPUT_DIR": str(out)}
        p = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "build.py"), "steam"],
                           env=env, capture_output=True, text=True, timeout=60)
        return p, content, out

    @unittest.skipUnless(POSIX, "runs a .sh upload script")
    def test_build_py_steam_fills_the_folder_and_runs_the_script(self):
        p, content, out = self._run(
            'echo "desc=$UBS_STEAM_DESC cwd=$(basename "$PWD")"; ls content/windows\n'
            'echo "Successfully finished AppID 1000 build (BuildID 424242)."\n')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse((content / "stale.dll").exists())
        self.assertTrue((content / "Game.exe").is_file())
        self.assertIn("desc=vm_win b7 1.2.0 abcdef12 cwd=ContentBuilder", p.stdout)
        self.assertIn("Steam BuildID 424242", p.stdout)
        self.assertEqual(json.loads((out / "steam.json").read_text())["build_id"], "424242")

    @unittest.skipUnless(POSIX, "runs a .sh upload script")
    def test_build_py_steam_fails_on_steamcmd_error_and_explains_steam_guard(self):
        p, content, _out = self._run('echo "Steam Guard code:"; echo "ERROR (Account Logon Denied)"\n',
                                     clean=False)
        self.assertEqual(p.returncode, 1)
        self.assertTrue((content / "stale.dll").exists())        # clean off: left alone
        self.assertIn("Steam upload failed", p.stdout)
        self.assertIn("Steam Guard code", p.stderr)


class WinLocalPure(unittest.TestCase):
    def test_tiles_never_overlap_and_are_even(self):
        area = (0, 0, 1920, 1040)
        for n in range(1, 8):
            ts = winlocal.tiles(n, area)
            self.assertEqual(len(ts), n)
            for i, a in enumerate(ts):
                self.assertEqual((a[2] % 2, a[3] % 2), (0, 0))
                self.assertLessEqual(a[0] + a[2], 1920)
                self.assertLessEqual(a[1] + a[3], 1040)
                for b in ts[i + 1:]:
                    apart = a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]
                    self.assertTrue(apart, (n, a, b))
        self.assertEqual(winlocal.tiles(2, area), [(0, 0, 960, 1040), (960, 0, 960, 1040)])

    def test_which_clients_are_tiled(self):
        self.assertTrue(winlocal.wants_tile("-host -port 7777"))
        for a in ("-screen-fullscreen 1", "-vrmode OpenXR", "-batchmode -nographics", "-popupwindow",
                  "-window-mode exclusive"):
            self.assertFalse(winlocal.wants_tile(a), a)
        self.assertTrue(winlocal.is_headless("-server -batchmode"))
        self.assertFalse(winlocal.is_headless("-vrmode"))
        self.assertEqual(winlocal.window_args(None), [])
        self.assertEqual(winlocal.window_args((0, 0, 960, 1040))[:2], ["-screen-fullscreen", "0"])

    def test_no_client_slots_off_windows(self):
        if not winlocal.IS_WINDOWS:
            self.assertEqual(winlocal.devices(4), [])

    def test_find_player_prefers_the_player_folder_then_extracts_the_zip_once(self):
        out = Path(tempfile.mkdtemp(prefix="ubs-wl-")) / "windows"
        z = _make_zip(out / "Game-3-win64.zip",
                      files={"Game.exe": "x", "UnityCrashHandler64.exe": "x", "Game_Data/a": "a"})
        exe, note = winlocal.find_player(str(z))
        self.assertEqual(exe, out / "extracted" / "Game" / "Game.exe")
        self.assertIn("extracted", note)
        self.assertEqual(winlocal.find_player(str(z))[0], exe)       # reused, not re-extracted
        (out / "player").mkdir()
        (out / "player" / "Game.exe").write_text("x")
        self.assertEqual(winlocal.find_player(str(z))[0], out / "player" / "Game.exe")
        self.assertIsNone(winlocal.find_player(str(out / "gone.zip").replace("windows", "nowhere"))[0])

    def test_record_cmd_targets_the_region(self):
        cmd = winlocal.record_cmd("ffmpeg", (960, 0, 958, 1000), Path("o.mp4"), fps=15, bit_rate="2M")
        self.assertIn("gdigrab", cmd)
        self.assertEqual(cmd[cmd.index("-offset_x") + 1], "960")
        self.assertEqual(cmd[cmd.index("-video_size") + 1], "958x1000")
        self.assertIn("+frag_keyframe+empty_moov+default_base_moof", cmd)


FAKE_PLAYER = """#!/bin/sh
# Stand-in for a Unity player: writes its args to the -logFile, then waits.
log=""
prev=""
for a in "$@"; do
  if [ "$prev" = "-logFile" ]; then log="$a"; fi
  prev="$a"
done
echo "args: $*" >> "$log"
echo "Initialize engine version: 6000.0.0f1" >> "$log"
sleep "${FAKE_SLEEP:-1}"
exit "${FAKE_RC:-3}"
"""


@unittest.skipUnless(POSIX, "uses a shell-script stand-in for the player")
class WindowsClientRuns(unittest.TestCase):
    def setUp(self):
        from app import launchruns
        self.lr = launchruns
        self.tmp = Path(tempfile.mkdtemp(prefix="ubs-wrun-"))
        out = self.tmp / "out" / "windows"
        self.zip = _make_zip(out / "Game-1-win64.zip")
        player = out / "player"
        player.mkdir()
        exe = player / "Game.exe"
        exe.write_text(FAKE_PLAYER)
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        ctx = launchruns.Ctx()
        ctx.adb = lambda: "/nonexistent/adb"
        ctx.held_awake = lambda: []
        ctx.transport = lambda dev: "local"
        ctx.build_script = str(ROOT / "scripts" / "build.sh")
        ctx.runner = str(ROOT / "app" / "runner.py")
        ctx.win_window_wait_s = 2
        self.runs = launchruns.LaunchRuns(self.tmp / "runs", ctx)

    def _entry(self, n: int, args: str) -> dict:
        return {"device": f"win:{n}", "device_name": f"PC · client {n}", "kind": "win-local",
                "kind_label": "Windows client", "platform": "windows", "transport": "local", "online": True,
                "project_id": "p1", "project_name": "vm_win", "project_dir": "", "bundle_id": "",
                "build": "", "build_id": "b1", "version_label": "1.0 (1)", "artifact": str(self.zip),
                "app_name": "", "install": None, "profile": "", "args": args, "keep_awake_minutes": 0,
                "state": "pending", "note": ""}

    async def _until_done(self, rid: str, timeout: float = 30) -> dict:
        t_end = time.time() + timeout
        while rid in self.runs.active and time.time() < t_end:
            await asyncio.sleep(0.2)
        self.assertNotIn(rid, self.runs.active, "run didn't end")
        return self.runs.get(rid)

    def test_two_clients_each_get_their_own_log_and_args_and_exit_is_seen(self):
        async def go():
            with mock.patch.dict(os.environ, {"FAKE_SLEEP": "1", "FAKE_RC": "3"}):
                run = self.runs.start("host + client", "", self.lr.clean_settings({}),
                                      [self._entry(1, '-host -name "Big Host"'), self._entry(2, "-client 127.0.0.1")])
                return await self._until_done(run["id"])
        run = asyncio.run(go())
        for e, want in zip(run["entries"], ("-host -name Big Host", "-client 127.0.0.1")):
            self.assertEqual(e["state"], "exited", e)
            self.assertIn("exit code 3", e["note"])
            log = self.runs.log_path(run["id"], e["idx"], "device").read_text()
            self.assertIn(want, log)
            self.assertIn(f"-logFile {self.runs.log_path(run['id'], e['idx'], 'device')}", log)
        self.assertEqual(run["stop_reason"], "all apps exited")

    def test_stop_ends_a_running_client(self):
        async def go():
            with mock.patch.dict(os.environ, {"FAKE_SLEEP": "60"}):
                run = self.runs.start("long", "", self.lr.clean_settings({}), [self._entry(1, "")])
                t_end = time.time() + 15
                while time.time() < t_end and run["entries"][0]["state"] != "running":
                    await asyncio.sleep(0.1)
                self.assertEqual(run["entries"][0]["state"], "running")
                pid = run["entries"][0]["app_pid"]
                self.runs.request_stop(run["id"])
                done = await self._until_done(run["id"])
                return done, pid
        run, pid = asyncio.run(go())
        e = run["entries"][0]
        self.assertEqual(e["state"], "stopped")
        self.assertIn("app ended", e["note"])
        self.assertFalse(self.lr._pid_alive(pid, "Game.exe"))

    def test_missing_build_fails_the_entry_not_the_run(self):
        async def go():
            bad = self._entry(1, "")
            bad["artifact"] = str(self.tmp / "nowhere" / "x.zip")
            run = self.runs.start("bad", "", self.lr.clean_settings({}), [bad])
            return await self._until_done(run["id"])
        e = asyncio.run(go())["entries"][0]
        self.assertEqual(e["state"], "failed")
        self.assertIn("rebuild", e["note"])

    def test_launch_args_keep_windows_paths(self):
        self.assertEqual(self.lr.LaunchRuns._win_args(r'-path C:\Games\x -name "Two Words"'),
                         ["-path", r"C:\Games\x", "-name", "Two Words"])


if __name__ == "__main__":
    unittest.main()


class WindowsClientStore(unittest.TestCase):
    """Windows clients are created / removed like simulators (winlocal.ClientStore)."""

    def setUp(self):
        import tempfile
        self.path = Path(tempfile.mkdtemp(prefix="ubs-wc-")) / "win_clients.json"

    def test_first_run_is_seeded_from_the_old_slot_count(self):
        st = winlocal.ClientStore(self.path, seed=2)
        self.assertEqual([c["id"] for c in st.list()], ["win:1", "win:2"])
        self.assertFalse(self.path.exists())          # nothing written until a change

    def test_add_takes_the_first_free_id_and_keeps_the_name(self):
        st = winlocal.ClientStore(self.path, seed=3)
        self.assertTrue(st.remove("win:2"))
        rec = st.add("  Host   one ")
        self.assertEqual(rec, {"id": "win:2", "name": "Host one"})
        self.assertEqual(st.add("")["id"], "win:4")
        self.assertEqual(len(winlocal.ClientStore(self.path, seed=0).list()), 4)   # persisted

    def test_remove_all_stays_empty(self):
        st = winlocal.ClientStore(self.path, seed=1)
        st.remove("win:1")
        self.assertEqual(winlocal.ClientStore(self.path, seed=4).list(), [])
        self.assertFalse(st.remove("win:9"))

    def test_cap(self):
        st = winlocal.ClientStore(self.path, seed=winlocal.MAX_CLIENTS)
        with self.assertRaises(ValueError):
            st.add("one too many")

    def test_devices_use_the_names(self):
        with mock.patch.object(winlocal, "IS_WINDOWS", True), mock.patch.object(winlocal, "has_desktop", return_value=True):
            ds = winlocal.devices([{"id": "win:3", "name": "Host"}, {"id": "win:5", "name": ""}], "PC")
        self.assertEqual([(d["id"], d["name_hint"]) for d in ds], [("win:3", "Host"), ("win:5", "PC · client 5")])
