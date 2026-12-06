"""
The server running on Windows: the bash-free build entry (`build.py run`),
the host helpers that replace POSIX-only calls, and the supervisor
(app/winservice.py) that keeps the server running in place of launchd.

    python3 -m unittest discover -s tests -v

These run on any OS. The parts that only differ on Windows are exercised by
asking for the Windows behaviour directly (windows=True, a stubbed Popen, a
missing os.getloadavg), so a Mac or Linux run checks them too.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BUILD_PY = ROOT / "scripts" / "build.py"
FAKE_ADB = ROOT / "tests" / "fake_adb.py"
sys.path.insert(0, str(ROOT))

from app import hostos, winservice                          # noqa: E402
from app.hostos import procs as hprocs                      # noqa: E402

try:
    from app import hoststats, hostdisk                     # noqa: E402
except Exception:                                           # pragma: no cover - no psutil
    hoststats = hostdisk = None


class BuildCommand(unittest.TestCase):
    PY = hostos.python_argv()

    def test_bash_where_there_is_bash(self):
        self.assertEqual(hostos.build_command("/s/scripts/build.sh", windows=False),
                         ["/bin/bash", "/s/scripts/build.sh"])

    def test_windows_runs_build_py_next_to_build_sh(self):
        cmd = hostos.build_command(str(Path("C:/srv/scripts/build.sh")), windows=True)
        self.assertEqual(cmd, self.PY + [str(Path("C:/srv/scripts/build.py")), "run"])

    def test_a_py_build_script_runs_anywhere(self):
        for win in (False, True):
            self.assertEqual(hostos.build_command("/s/scripts/build.py", windows=win),
                             self.PY + ["/s/scripts/build.py", "run"])

    def test_python_is_isolated_and_utf8(self):
        self.assertEqual(self.PY[0], sys.executable)
        self.assertIn("-I", self.PY)
        self.assertEqual(self.PY[self.PY.index("-X") + 1], "utf8")

    def test_default_build_script_per_os(self):
        name = hostos.default_build_script(Path("/r")).name
        self.assertEqual(name, "build.py" if hostos.IS_WINDOWS else "build.sh")


class HostHelpers(unittest.TestCase):
    def test_disk_usage_of_a_path_not_there_yet(self):
        d = Path(tempfile.mkdtemp(prefix="ubs-du-"))
        u = hostos.disk_usage(d / "not" / "yet")
        self.assertIsNotNone(u)
        self.assertGreater(u["total"], 0)
        self.assertEqual(u["used"], u["total"] - u["free"])

    def test_load_average_without_getloadavg(self):
        with mock.patch.object(hostos.os, "getloadavg", create=True, side_effect=AttributeError):
            self.assertIsNone(hostos.load_average())

    @unittest.skipIf(hoststats is None, "needs psutil")
    def test_host_stats_sample_without_getloadavg(self):
        # Windows' os module has no getloadavg at all.
        saved = getattr(os, "getloadavg", None)
        hoststats.VOLUMES[:] = [Path(tempfile.gettempdir())]
        try:
            if saved:
                del os.getloadavg
            s = hoststats.sample()
        finally:
            if saved:
                os.getloadavg = saved
        self.assertIsNone(s["load"])
        self.assertTrue(s["disks"] and s["disks"][0]["total"] > 0)

    @unittest.skipIf(hostdisk is None, "needs psutil")
    def test_allocated_bytes_without_st_blocks(self):
        class WinStat:
            st_size = 1234
        self.assertEqual(hostdisk._alloc(WinStat()), 1234)
        f = Path(tempfile.mkdtemp(prefix="ubs-alloc-")) / "f"
        f.write_bytes(b"x" * 10000)
        self.assertGreater(hostdisk._walk_bytes(f.parent), 0)


class DetachedRunner(unittest.TestCase):
    """A build runner leaves Task Scheduler's job where Windows allows it."""

    def test_breakaway_then_fallback(self):
        wpc = hprocs.WindowsProcessControl()
        seen = []

        def fake_popen(cmd, **kw):
            seen.append(kw["creationflags"])
            if kw["creationflags"] & wpc.CREATE_BREAKAWAY_FROM_JOB:
                raise PermissionError(13, "Access is denied")
            return "proc"

        with mock.patch.object(hprocs.subprocess, "Popen", fake_popen):
            self.assertEqual(wpc.popen_detached(["x"], stdin=None), "proc")
        self.assertEqual(len(seen), 2)
        self.assertTrue(seen[0] & wpc.CREATE_BREAKAWAY_FROM_JOB)
        self.assertFalse(seen[1] & wpc.CREATE_BREAKAWAY_FROM_JOB)
        self.assertTrue(seen[1] & wpc.CREATE_NEW_PROCESS_GROUP)

    def test_posix_detach_is_a_new_session(self):
        self.assertEqual(hprocs.PosixProcessControl().detach_kwargs(), {"start_new_session": True})


class BuildPyRun(unittest.TestCase):
    """`build.py run`: build.sh's top level without bash."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="ubs-run-"))
        (self.d / "out").mkdir()
        (self.d / "sc.json").write_text("{}")

    def run_py(self, **env_extra):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.d), "TMPDIR": str(self.d),
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
               "UBS_OUTPUT_DIR": str(self.d / "out"), "UBS_PROJECT_DIR": str(self.d / "proj"),
               "UBS_ADB": str(FAKE_ADB), "FAKE_ADB_SCENARIO": str(self.d / "sc.json"),
               "FAKE_ADB_STATE": str(self.d / "st.json"), "FAKE_ADB_LOG": str(self.d / "adb.log"),
               "UBS_BUNDLE_ID": "com.example.app", "UBS_BUILD_ID": "b1"}
        env.update(env_extra)
        p = subprocess.run(hostos.python_argv() + [str(BUILD_PY), "run"], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        self.out = p.stdout.decode("utf-8")
        return p.returncode

    def test_ios_needs_build_sh(self):
        self.assertEqual(self.run_py(UBS_PLATFORM="ios"), 1)
        self.assertIn("iOS builds and installs need scripts/build.sh", self.out)

    def test_unknown_platform(self):
        self.assertEqual(self.run_py(UBS_PLATFORM="ps5"), 1)
        self.assertIn("unknown UBS_PLATFORM", self.out)

    def test_distribute_is_testflight_only(self):
        self.assertEqual(self.run_py(UBS_PLATFORM="android", UBS_DISTRIBUTE="1"), 1)
        self.assertIn("Distribute is TestFlight-only; not supported for android", self.out)

    def test_install_with_no_device_online(self):
        self.assertEqual(self.run_py(UBS_PLATFORM="android", UBS_INSTALL_ONLY="1"), 1)
        self.assertIn("no target device is online", self.out)

    def test_install_missing_artifact(self):
        rc = self.run_py(UBS_PLATFORM="android", UBS_INSTALL_ONLY="1", UBS_DEVICES="R58M1",
                         UBS_INSTALL_ARTIFACT=str(self.d / "gone.apk"))
        self.assertEqual(rc, 1)
        self.assertIn("artifact not found", self.out)

    def test_android_install_only(self):
        apk = self.d / "app.apk"
        apk.write_text("x")
        rc = self.run_py(UBS_PLATFORM="android", UBS_INSTALL_ONLY="1", UBS_DEVICES="R58M1",
                         UBS_INSTALL_ARTIFACT=str(apk))
        self.assertEqual(rc, 0, self.out)
        self.assertIn(">>> Install-only: pushing existing artifact to 1 device(s)", self.out)
        self.assertTrue(self.out.rstrip().endswith(">>> DONE\x1b[0m"), self.out[-200:])
        self.assertEqual((self.d / "out" / "installed.txt").read_text().split(), ["R58M1"])

    def test_android_launch_only(self):
        rc = self.run_py(UBS_PLATFORM="android", UBS_INSTALL_ONLY="1", UBS_SKIP_INSTALL="1",
                         UBS_DEVICES="R58M1")
        self.assertEqual(rc, 0, self.out)
        self.assertIn(">>> Launch-only: starting the installed app on 1 device(s)", self.out)
        calls = [json.loads(x) for x in (self.d / "adb.log").read_text().splitlines()]
        self.assertTrue(any("monkey" in c for c in calls), calls)

    def test_windows_has_no_devices(self):
        z = self.d / "game.zip"
        z.write_text("x")
        rc = self.run_py(UBS_PLATFORM="windows", UBS_INSTALL_ONLY="1", UBS_DEVICES="X",
                         UBS_INSTALL_ARTIFACT=str(z))
        self.assertEqual(rc, 1)
        self.assertIn("windows builds have no devices to install to", self.out)

    @unittest.skipIf(os.name == "nt", "checks the refusal on a machine that isn't Windows")
    def test_a_build_goes_through_to_the_pipeline(self):
        # The pipeline's own first check: proves `run` hands a build to build().
        self.assertEqual(self.run_py(UBS_PLATFORM="windows"), 1)
        self.assertIn("this build machine isn't Windows", self.out)


class Supervisor(unittest.TestCase):
    """app/winservice.py: restart rules, single instance, the watchdog."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="ubs-sup-"))
        self.args = argparse.Namespace(
            host="127.0.0.1", port=1, config="", log=str(self.d / "server.log"),
            pid_dir=str(self.d), once=False, child=0)

    def supervise_with(self, codes, max_sleeps):
        """Run supervise() with children that exit with `codes` in turn; stop
        it (as Ctrl-C would) at the max_sleeps-th wait between restarts."""
        codes = list(codes)
        sleeps = []

        def fake_child_argv(args, pid):
            rc = codes.pop(0) if codes else 0
            return [sys.executable, "-c", f"import sys; sys.exit({rc})"]

        def fake_sleep(s):
            sleeps.append(s)
            if len(sleeps) >= max_sleeps:
                raise KeyboardInterrupt

        with mock.patch.object(winservice, "child_argv", fake_child_argv), \
                mock.patch.object(winservice.time, "sleep", fake_sleep):
            rc = winservice.supervise(self.args)
        return rc, sleeps, (self.d / "server.log").read_text()

    def test_restart_request_is_immediate_crash_is_throttled(self):
        rc, sleeps, log = self.supervise_with([winservice.RESTART_EXIT_CODE, 3], max_sleeps=2)
        self.assertEqual(rc, 0)
        self.assertEqual(sleeps, [0.5, winservice.THROTTLE_S])
        self.assertIn("server asked to be restarted", log)
        self.assertIn("server exited with status 3", log)
        self.assertTrue((self.d / "supervisor.pid").exists())
        self.assertTrue((self.d / "server.pid").exists())

    def test_one_supervisor_at_a_time(self):
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(other.kill)
        (self.d / "supervisor.pid").write_text(str(other.pid))

        def must_not_start(*a):
            raise AssertionError("started a second server")
        with mock.patch.object(winservice, "_cmdline", lambda pid: "python app/winservice.py"), \
                mock.patch.object(winservice, "child_argv", must_not_start):
            self.assertEqual(winservice.supervise(self.args), 0)
        self.assertIn("another supervisor is already running", (self.d / "server.log").read_text())

    def test_child_env(self):
        self.args.config = str(self.d / "c.json")
        env = winservice.child_env(self.args)
        self.assertEqual(env["UBS_SUPERVISED"], "1")
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(env["GCM_INTERACTIVE"], "never")
        self.assertEqual(env["UBS_CONFIG"], str((self.d / "c.json").resolve()))

    def test_console_python_for_the_server(self):
        bindir = self.d / "Scripts"
        bindir.mkdir()
        (bindir / "python.exe").write_text("")
        self.assertEqual(winservice.console_python(str(bindir / "pythonw.exe")), str(bindir / "python.exe"))
        self.assertEqual(winservice.console_python("/usr/bin/python3"), "/usr/bin/python3")

    def test_log_rotation(self):
        log = self.d / "server.log"
        log.write_bytes(b"x" * (winservice.LOG_MAX_BYTES + 1))
        winservice._rotate(log)
        self.assertFalse(log.exists())
        self.assertTrue((self.d / "server.log.1").exists())

    def test_server_stops_when_the_supervisor_is_gone(self):
        # What stopping the scheduled task does: the supervisor just vanishes.
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from app import winservice; "
                f"winservice.WATCH_PARENT_S = 0.2; winservice._watch_parent({gone.pid}); "
                "sys.exit(9)")
        t = time.time()
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("supervisor gone", p.stdout)
        self.assertLess(time.time() - t, 20)


if __name__ == "__main__":
    unittest.main()
