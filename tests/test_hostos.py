"""
Tests for app/hostos (process control + Unity editor layouts).

    python3 -m unittest discover -s tests -v

The POSIX tests start real process groups. The Windows process-control class
only uses psutil, so its tree-stopping logic runs here too (the Windows-only
part, the creationflags, is checked as data).
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import hostos                                         # noqa: E402
from app.hostos import (Sig, PosixProcessControl, WindowsProcessControl,   # noqa: E402
                        MacLayout, WindowsLayout, LinuxLayout)

POSIX = os.name == "posix"

# A leader that starts two grandchildren and waits: the "group" to stop.
FAMILY = [sys.executable, "-c",
          "import subprocess, sys, time\n"
          "kids = [subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])"
          " for _ in range(2)]\n"
          "print(' '.join(str(k.pid) for k in kids), flush=True)\n"
          "time.sleep(60)\n"]


def _wait_gone(pc, pids, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if not any(pc.pid_alive(p) for p in pids):
            return True
        time.sleep(0.1)
    return False


def _start_family(pc):
    p = subprocess.Popen(FAMILY, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                         text=True, **pc.group_kwargs())
    kids = [int(x) for x in p.stdout.readline().split()]
    return p, kids


class CommonProcessTests:
    """Run against both implementations."""
    pc = None

    def test_zero_and_dead_pids_are_safe(self):
        for pid in (0, -1):
            self.assertFalse(self.pc.pid_alive(pid))
            self.assertFalse(self.pc.signal(pid, Sig.KILL))
            self.assertFalse(self.pc.signal_group(pid, Sig.KILL))
            self.assertEqual(self.pc.cmdline(pid), "")
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.assertFalse(self.pc.pid_alive(p.pid))
        self.assertFalse(self.pc.signal(p.pid, Sig.TERMINATE))
        self.assertFalse(self.pc.signal_group(p.pid, Sig.TERMINATE))

    def test_alive_and_cmdline(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "ubs-needle"])
        try:
            self.assertTrue(self.pc.pid_alive(p.pid))
            self.assertIn("ubs-needle", self.pc.cmdline(p.pid))
        finally:
            p.kill(); p.wait()

    def test_signal_one_process(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.assertTrue(self.pc.signal(p.pid, Sig.KILL))
        p.wait(timeout=10)
        self.assertFalse(self.pc.pid_alive(p.pid))


@unittest.skipUnless(POSIX, "POSIX only")
class PosixTests(CommonProcessTests, unittest.TestCase):
    pc = PosixProcessControl()

    def test_group_kwargs_is_the_old_flag(self):
        self.assertEqual(self.pc.group_kwargs(), {"start_new_session": True})

    def test_terminate_group_reaches_grandchildren(self):
        p, kids = _start_family(self.pc)
        self.assertEqual(os.getpgid(p.pid), p.pid)          # session leader = group id
        self.assertTrue(self.pc.signal_group(p.pid, Sig.TERMINATE))
        p.wait(timeout=10)
        self.assertTrue(_wait_gone(self.pc, kids), "grandchildren survived the group signal")

    def test_interrupt_is_sigint(self):
        p = subprocess.Popen([sys.executable, "-c",
                              "import time\ntry:\n    time.sleep(30)\nexcept KeyboardInterrupt:\n    raise SystemExit(42)"],
                             **self.pc.group_kwargs())
        time.sleep(0.5)
        self.assertTrue(self.pc.signal(p.pid, Sig.INTERRUPT))
        self.assertEqual(p.wait(timeout=10), 42)

    def test_foreign_pid(self):
        if os.geteuid() == 0:
            self.skipTest("root may signal anything")
        self.assertFalse(self.pc.pid_alive(1))
        self.assertTrue(self.pc.pid_alive(1, foreign_alive=True))

    def test_asyncio_subprocess_accepts_kwargs(self):
        async def run():
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-c", "import time; time.sleep(30)",
                stdout=asyncio.subprocess.PIPE, limit=1024, **self.pc.group_kwargs())
            self.pc.signal_group(proc.pid, Sig.TERMINATE)
            return await asyncio.wait_for(proc.wait(), 10)
        self.assertNotEqual(asyncio.run(run()), 0)


class WindowsLogicTests(CommonProcessTests, unittest.TestCase):
    """WindowsProcessControl's psutil logic, run on this machine."""
    pc = WindowsProcessControl()

    def test_creationflags(self):
        flags = self.pc.group_kwargs()["creationflags"]
        self.assertTrue(flags & 0x00000200)   # CREATE_NEW_PROCESS_GROUP
        self.assertTrue(flags & 0x08000000)   # CREATE_NO_WINDOW

    def test_group_is_the_process_tree(self):
        p = subprocess.Popen(FAMILY, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)
        kids = [int(x) for x in p.stdout.readline().split()]
        for sig in (Sig.INTERRUPT,):         # even the "gentle" one stops the tree on Windows
            self.assertTrue(self.pc.signal_group(p.pid, sig))
        p.wait(timeout=10)
        self.assertTrue(_wait_gone(self.pc, kids), "children survived the tree stop")


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def mk(self, *parts):
        p = self.tmp.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
        return p

    def test_mac_matches_old_paths(self):
        lay = MacLayout()
        with mock.patch.object(Path, "home", return_value=self.tmp / "home"):
            self.assertEqual(lay.roots(), [Path("/Applications/Unity/Hub/Editor"),
                                           self.tmp / "home/Applications/Unity/Hub/Editor"])
            self.assertEqual(lay.roots(user_first=True)[0], self.tmp / "home/Applications/Unity/Hub/Editor")
        ed = self.tmp / "2022.3.1f1"
        (ed / "Unity.app").mkdir(parents=True)
        self.assertTrue(lay.is_editor_dir(ed))
        self.assertEqual(lay.executable(ed), ed / "Unity.app/Contents/MacOS/Unity")
        self.assertEqual(lay.editor_dir_from_location(str(ed / "Unity.app")), ed)
        self.assertEqual(lay.editor_dir_from_location(str(ed)), ed)
        self.assertEqual(lay.playback_engines(ed), [(ed / "PlaybackEngines", True),
                                                    (ed / "Unity.app/Contents/PlaybackEngines", False)])
        self.assertEqual(lay.exe("adb"), "adb")
        self.assertEqual(lay.hub_app(), Path("/Applications/Unity Hub.app"))

    def test_mac_bundled_adb_same_as_old_glob(self):
        """bundled_android() must pick what the old per-root glob picked."""
        user, system = self.tmp / "user", self.tmp / "system"
        for root, vers in ((user, ["2021.3.1f1"]), (system, ["2022.3.1f1", "6000.0.1f1"])):
            for v in vers:
                self.mk(root.name, v, "PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb")
        lay = MacLayout()
        with mock.patch.object(MacLayout, "roots",
                               lambda self, user_first=False: [user, system] if user_first else [system, user]):
            new = next(iter(lay.bundled_android("SDK", "platform-tools", "adb", user_first=True)))
        old = None
        for root in (user, system):
            hits = sorted(root.glob("*/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb"), reverse=True)
            if hits:
                old = hits[0]
                break
        self.assertEqual(new, old)

    def test_windows_layout(self):
        pf, appdata, second = self.tmp / "PF", self.tmp / "AppData", self.tmp / "D_Unity"
        (appdata / "UnityHub").mkdir(parents=True)
        (appdata / "UnityHub/secondaryInstallPath.json").write_text('"%s"' % str(second).replace("\\", "\\\\"))
        exe = self.mk("PF", "Unity", "Hub", "Editor", "6000.0.1f1", "Editor", "Unity.exe")
        self.mk("D_Unity", "2022.3.1f1", "Editor", "Data", "PlaybackEngines", "AndroidPlayer",
                "SDK", "platform-tools", "adb.exe")
        lay = WindowsLayout()
        with mock.patch.dict(os.environ, {"ProgramFiles": str(pf), "APPDATA": str(appdata)}):
            self.assertEqual(lay.roots(), [pf / "Unity/Hub/Editor", second])
            ed = exe.parent.parent
            self.assertTrue(lay.is_editor_dir(ed))
            self.assertEqual(lay.executable(ed), exe)
            self.assertEqual(lay.editor_dir_from_location(str(exe)), ed)
            self.assertEqual(lay.editor_dir_from_location(str(exe.parent)), ed)
            adb = list(lay.bundled_android("SDK", "platform-tools", lay.exe("adb")))
            self.assertEqual(len(adb), 1)
            self.assertTrue(str(adb[0]).endswith("adb.exe"))
            self.assertEqual(lay.hub_app(), pf / "Unity Hub")
        with mock.patch.dict(os.environ, {"ProgramFiles": str(pf), "APPDATA": str(self.tmp / "none")}):
            self.assertEqual(lay.roots(), [pf / "Unity/Hub/Editor"])

    def test_linux_layout(self):
        exe = self.mk("x", "6000.0.1f1", "Editor", "Unity")
        lay = LinuxLayout()
        self.assertEqual(lay.editor_dir_from_location(str(exe)), exe.parent.parent)
        self.assertTrue(lay.is_editor_dir(exe.parent.parent))


class HostInfoTests(unittest.TestCase):
    def test_host_info(self):
        info = hostos.host_info()
        self.assertIn(info["os"], ("macos", "windows", "linux", sys.platform))
        self.assertIn("android", info["build_platforms"])
        if hostos.IS_MAC:
            self.assertEqual(info["build_platforms"], ["ios", "android", "macos"])
            self.assertEqual(hostos.tool_path().split(":")[:2], ["/opt/homebrew/bin", "/usr/local/bin"])


class RunnerTests(unittest.TestCase):
    def test_runner_end_to_end(self):
        """app/runner.py (stdlib only, run with -I) still runs a build command,
        records phases and the exit code."""
        d = Path(tempfile.mkdtemp())
        log, phases, exitp = d / "b.log", d / "b.phases.jsonl", d / "b.exit.json"
        script = "print('>>> Phase one', flush=True); print('hello'); raise SystemExit(3)"
        rc = subprocess.run([sys.executable, "-I", str(ROOT / "app/runner.py"), "b1", str(log),
                             str(phases), str(exitp), "--", sys.executable, "-c", script],
                            timeout=30).returncode
        self.assertEqual(rc, 0)
        self.assertIn("hello", log.read_text())
        self.assertIn("Phase one", phases.read_text())
        self.assertIn('"rc": 3', exitp.read_text())


if __name__ == "__main__":
    unittest.main()
