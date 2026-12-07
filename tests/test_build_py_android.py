"""
Tests for scripts/build.py's Android deploy (scripts/ubsbuild/android.py),
run against tests/fake_adb.py. No bash involved, so these run anywhere
build.py does.

    python3 -m unittest discover -s tests -v

(When this was ported, the same scenarios plus ~30 more were run through the
old bash functions and the new Python side by side; output and adb calls were
identical. These tests pin that behaviour.)
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_PY = ROOT / "scripts" / "build.py"
FAKE = ROOT / "tests" / "fake_adb.py"
sys.path.insert(0, str(ROOT))

from app import runner                                       # noqa: E402

PHONE, QUEST = "R58M12345", "1WMHH000000000"


class Deploy(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="ubs-android-"))
        (self.d / "out").mkdir()
        (self.d / "tmp").mkdir()
        self.apk = self.d / "app.apk"
        self.apk.write_text("x")
        self.spawned = []

    def tearDown(self):
        subprocess.run(["pkill", "-f", f"_revert-awake.*{self.d}"], capture_output=True) \
            if os.name == "posix" else None

    def run_py(self, args, scenario=None, plan=None, **env_extra):
        (self.d / "sc.json").write_text(json.dumps(scenario or {}))
        for f in ("st.json", "adb.log"):
            (self.d / f).unlink(missing_ok=True)
        if plan is not None:
            (self.d / "plan.tsv").write_text(plan)
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.d), "TMPDIR": str(self.d / "tmp"),
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
               "FAKE_ADB_SCENARIO": str(self.d / "sc.json"), "FAKE_ADB_STATE": str(self.d / "st.json"),
               "FAKE_ADB_LOG": str(self.d / "adb.log"), "UBS_ADB": str(FAKE),
               "UBS_OUTPUT_DIR": str(self.d / "out"), "UBS_BUNDLE_ID": "com.example.app",
               "UBS_BUILD_ID": "b1", "UBS_LAUNCH_PLAN": str(self.d / "plan.tsv") if plan is not None else ""}
        env.update(env_extra)
        p = subprocess.run([sys.executable, "-I", str(BUILD_PY), *args], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        self.raw = p.stdout
        self.out = p.stdout.decode("utf-8")
        log = self.d / "adb.log"
        self.calls = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        return p.returncode

    def installed(self):
        f = self.d / "out" / "installed.txt"
        return f.read_text().split() if f.exists() else None

    # --- install ------------------------------------------------------------

    def test_install_and_launch(self):
        rc = self.run_py(["android", "deploy", "install-only", str(self.apk)], UBS_DEVICES=PHONE)
        self.assertEqual(rc, 0)
        self.assertEqual(self.installed(), [PHONE])
        self.assertIn(">>> Installing", self.out)
        self.assertIn(["-s", PHONE, "install", "-r", str(self.apk)], self.calls)
        self.assertIn(["-s", PHONE, "shell", "am", "force-stop", "com.example.app"], self.calls)
        self.assertEqual(self.calls[-1][:4], ["-s", PHONE, "shell", "monkey"])

    def test_stale_wifi_transport_is_found_again_by_device_id(self):
        # The Quest's Wireless debugging port changed during the build: the
        # transport the server resolved at build start no longer answers.
        old, new = "192.168.1.50:37001", "192.168.1.50:41234"
        sc = {"state": {old: "none"}, "serialno": {new: QUEST},
              "devices_out": f"{new}\tdevice product:eureka model:Quest_3\n"}
        rc = self.run_py(["android", "deploy", "after-build", str(self.apk)], sc,
                         UBS_DEVICES=old, UBS_DEVICE_IDS=QUEST, UBS_QUEST_SERIALS=old, UBS_SKIP_LAUNCH="1")
        self.assertEqual(rc, 0, self.out)
        self.assertIn("transport changed during the build", self.out)
        self.assertIn(["-s", new, "install", "-r", str(self.apk)], self.calls)
        # installed.txt keeps the server's name for it, so the deploy log run pairs up.
        self.assertEqual(self.installed(), [old])

    def test_stale_transport_reconnects_over_mdns(self):
        old, new = "adb-1WMHH000000000-AbCdEf._adb-tls-connect._tcp", "192.168.1.50:41234"
        sc = {"state": {old: "none"}, "devices_out": "",
              "mdns_out": f"adb-{QUEST}-XyZ123\t_adb-tls-connect._tcp\t{new}\n"}
        rc = self.run_py(["android", "deploy", "after-build", str(self.apk)], sc,
                         UBS_DEVICES=old, UBS_DEVICE_IDS=QUEST, UBS_SKIP_LAUNCH="1")
        self.assertEqual(rc, 0, self.out)
        self.assertIn(["connect", new], self.calls)
        self.assertIn(["-s", new, "install", "-r", str(self.apk)], self.calls)

    def test_downgrade_retries_with_d(self):
        rc = self.run_py(["android", "deploy", "install-only", str(self.apk)],
                         {"install": [[1, "Failure [INSTALL_FAILED_VERSION_DOWNGRADE]"], [0, "Success"]]},
                         UBS_DEVICES=PHONE)
        self.assertEqual(rc, 0)
        self.assertIn(["-s", PHONE, "install", "-r", "-d", str(self.apk)], self.calls)
        self.assertNotIn("uninstall", [c[2] for c in self.calls if len(c) > 2])

    def test_signature_mismatch_needs_opt_in_to_uninstall(self):
        sc = {"install": [[1, "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]"], [0, "Success"]]}
        self.assertEqual(self.run_py(["android", "deploy", "install-only", str(self.apk)], sc,
                                     UBS_DEVICES=PHONE), 1)
        self.assertIn("signed with a DIFFERENT key", self.out)
        self.assertEqual(self.installed(), [])
        self.assertEqual(self.run_py(["android", "deploy", "install-only", str(self.apk)], sc,
                                     UBS_DEVICES=PHONE, UBS_UNINSTALL_ON_CONFLICT="1"), 0)
        self.assertIn(["-s", PHONE, "uninstall", "com.example.app"], self.calls)

    def test_storage_full_is_not_retried(self):
        rc = self.run_py(["android", "install", str(self.apk), PHONE],
                         {"install": [[1, "Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]"]]})
        self.assertEqual(rc, 1)
        self.assertEqual(sum(1 for c in self.calls if c[2:3] == ["install"]), 1)

    def test_aab_is_refused(self):
        aab = self.d / "app.aab"
        aab.write_text("x")
        self.assertEqual(self.run_py(["android", "install", str(aab), PHONE]), 1)
        self.assertIn("App Bundle (.aab)", self.out)
        self.assertEqual(self.calls, [])

    def test_unauthorized(self):
        rc = self.run_py(["android", "deploy", "install-only", str(self.apk)],
                         {"state": {PHONE: "unauthorized"}}, UBS_DEVICES=PHONE)
        self.assertEqual(rc, 1)
        self.assertIn(f"Device {PHONE} is UNAUTHORIZED", self.out)
        self.assertIn(f"    FAILED: {PHONE}", self.out)

    def test_wifi_serial_connects_first(self):
        self.run_py(["android", "ready", "10.0.0.5:5555"])
        self.assertEqual(self.calls[0], ["connect", "10.0.0.5:5555"])

    # --- launch -------------------------------------------------------------

    def test_launch_args_are_quoted_for_the_device_shell(self):
        self.run_py(["android", "deploy", "install-only", str(self.apk)],
                    plan=f"{PHONE}\t0\t-name 'Bob' it's\n", UBS_DEVICES=PHONE)
        am = [c for c in self.calls if c[3:5] == ["am", "start"]][0]
        self.assertEqual(am[-3:], ["-e", "unity", "'-name '\\''Bob'\\'' it'\\''s'"])

    def test_skip_launch(self):
        self.run_py(["android", "deploy", "after-build", str(self.apk)],
                    UBS_DEVICES=PHONE, UBS_SKIP_LAUNCH="1")
        self.assertIn("(the server launches it and saves its log)", self.out)
        self.assertFalse(any(c[2:3] == ["shell"] for c in self.calls))

    def test_after_build_with_no_devices_is_not_a_failure(self):
        self.assertEqual(self.run_py(["android", "deploy", "after-build", str(self.apk)], UBS_DEVICES=""), 0)
        self.assertIn("Connected devices right now:", self.out)
        self.assertIsNone(self.installed())

    def test_unlock_wait_markers_are_what_the_runner_parses(self):
        rc = self.run_py(["android", "deploy", "launch-only"],
                         {"lock": ["isKeyguardShowing=true", "isKeyguardShowing=false"]},
                         UBS_DEVICES=PHONE, UBS_UNLOCK_WAIT_SECS="30")
        self.assertEqual(rc, 0)
        marks = [runner._wait_line(ln) for ln in self.raw.split(b"\n")]
        marks = [m for m in marks if m]
        self.assertEqual([m[0] for m in marks], ["begin", "end"])
        self.assertEqual(marks[0][1]["key"], f"unlock-{PHONE}")
        self.assertEqual(marks[0][1]["reason"], "Unlock to launch")
        self.assertGreater(marks[0][1]["deadline"], time.time())

    def test_quest_skips_the_lock_check(self):
        self.run_py(["android", "deploy", "launch-only"], {"lock": ["isKeyguardShowing=true"]},
                    UBS_DEVICES=QUEST, UBS_QUEST_SERIALS=QUEST)
        self.assertFalse(any("dumpsys window policy" in " ".join(c) for c in self.calls))

    def test_output_is_utf8(self):
        self.run_py(["android", "deploy", "install-only", str(self.apk)], UBS_DEVICES=PHONE)
        self.assertIn("Launching…".encode("utf-8"), self.raw)

    # --- keep awake ---------------------------------------------------------

    def test_keep_awake_quest(self):
        self.run_py(["android", "deploy", "install-only", str(self.apk)], plan=f"{QUEST}\t5\t\n",
                    UBS_DEVICES=QUEST, UBS_QUEST_SERIALS=QUEST)
        self.assertIn(["-s", QUEST, "shell", "am broadcast -a com.oculus.vrpowermanager.prox_close"], self.calls)
        self.assertIn("will act as worn for 5 min", self.out)
        tok = self.d / "tmp" / "ubs-keep-awake" / QUEST
        self.assertTrue(tok.read_text().startswith("b1-"))

    def test_held_awake_is_left_alone(self):
        self.run_py(["android", "deploy", "install-only", str(self.apk)], plan=f"{PHONE}\t5\t\n",
                    UBS_DEVICES=PHONE, UBS_HELD_AWAKE=PHONE)
        self.assertIn("held awake from the device panel", self.out)
        self.assertFalse(any("stayon" in " ".join(c) for c in self.calls))

    def test_revert_timer(self):
        tok = self.d / "tmp" / "tok"
        tok.write_text("mine")
        self.run_py(["android", "_revert-awake", str(FAKE), PHONE, "1", "mine", str(tok), "svc power stayon false"])
        self.assertEqual(self.calls, [["-s", PHONE, "shell", "svc power stayon false"]])
        self.assertFalse(tok.exists())
        tok.write_text("newer deploy")
        self.run_py(["android", "_revert-awake", str(FAKE), PHONE, "1", "mine", str(tok), "svc power stayon false"])
        self.assertEqual(self.calls, [])
        self.assertTrue(tok.exists())

    def test_usage(self):
        self.assertEqual(self.run_py(["android", "deploy", "sideways"]), 2)


if __name__ == "__main__":
    unittest.main()
