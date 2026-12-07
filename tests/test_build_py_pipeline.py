"""
Tests for `scripts/build.py build` (scripts/ubsbuild/pipeline.py): a whole
build against a real git repo, tests/fake_unity.py as the unity CLI and the
editor, and tests/fake_adb.py. No bash: these run `build.py` directly, the way
a Windows build machine will.

    python3 -m unittest discover -s tests -v

(When this was ported, 44 scenarios were run through the old build.sh and the
new build.py side by side; output, outputs on disk, git state and installed
editors matched. These tests pin that behaviour.)
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_PY = ROOT / "scripts" / "build.py"
FAKE_UNITY = ROOT / "tests" / "fake_unity.py"
FAKE_ADB = ROOT / "tests" / "fake_adb.py"
sys.path.insert(0, str(ROOT / "scripts"))

from ubsbuild import pipeline, procs                    # noqa: E402

VER = "2022.3.40f1"
GITENV = {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "T",
          "GIT_COMMITTER_EMAIL": "t@x", "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
          "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z", "GIT_CONFIG_NOSYSTEM": "1"}
SETTINGS = """PlayerSettings:
  bundleVersion: 1.4.2
  scriptingDefineSymbols:
    Android: DEBUG_MENU;FOO
    iPhone: BAR
  someOther: 1
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GITENV, "HOME": str(cwd)},
                          check=True, capture_output=True, text=True).stdout.strip()


@unittest.skipIf(os.name == "nt", "the fake editors are shell scripts")
class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = Path(tempfile.mkdtemp(prefix="ubs-tmpl-"))
        w = t / "seed"
        w.mkdir()
        git(w, "init", "-q", "-b", "main")
        (w / "ProjectSettings").mkdir()
        (w / "ProjectSettings/ProjectVersion.txt").write_text(f"m_EditorVersion: {VER}\n")
        (w / "ProjectSettings/ProjectSettings.asset").write_text(SETTINGS)
        (w / "README.md").write_text("hello\n")
        (w / ".gitignore").write_text("Library/\n")
        git(w, "add", "-A"); git(w, "commit", "-qm", "init")
        git(w, "checkout", "-qb", "quest"); (w / "q.txt").write_text("q\n")
        git(w, "add", "-A"); git(w, "commit", "-qm", "quest tweak")
        git(w, "checkout", "-qb", "conflicty", "main"); (w / "README.md").write_text("b\n")
        git(w, "commit", "-qam", "readme b")
        git(w, "checkout", "-q", "main"); (w / "README.md").write_text("main\n")
        git(w, "commit", "-qam", "main moves on")
        git(t, "clone", "-q", "--bare", str(w), "origin.git")
        shutil.rmtree(w)
        cls.template = t

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="ubs-build-"))
        self.origin = self.d / "origin.git"
        shutil.copytree(self.template / "origin.git", self.origin)
        git(self.d, "clone", "-q", str(self.origin), "proj")
        self.proj = self.d / "proj"
        (self.proj / "Library").mkdir()
        (self.proj / "Library/cache").write_text("keep")
        (self.proj / "junk.txt").write_text("untracked")
        self.home = self.d / "home"
        (self.home / "bin").mkdir(parents=True)
        os.symlink(FAKE_UNITY, self.home / "bin" / "unity")
        self.hub = self.home / "Applications/Unity/Hub/Editor"
        self.out = self.d / "out"
        self.out.mkdir()

    def env(self, **extra):
        e = {"PATH": f"{self.home / 'bin'}:{os.environ.get('PATH', '')}", "HOME": str(self.home),
             "TMPDIR": str(self.d), **GITENV, "UBS_TEST_HOST_OS": "darwin",
             "FAKE_UNITY_HUB": str(self.hub), "FAKE_ADB_LOG": str(self.d / "adb.log"),
             "FAKE_ADB_STATE": str(self.d / "adb.st"),
             "UBS_PROJECT_DIR": str(self.proj), "UBS_BRANCH": "quest", "UBS_PLATFORM": "android",
             "UBS_BUILD_METHOD": "BuildScript.PerformAndroidBuild", "UBS_BUNDLE_ID": "com.example.app",
             "UBS_BUILD_NUMBER": "42", "UBS_OUTPUT_DIR": str(self.out), "UBS_ADB": str(FAKE_ADB),
             "UBS_DEPLOY": "0"}
        e.update({k: str(v) for k, v in extra.items()})
        return e

    def install_editor(self, env, mods=("android", "ios")):
        subprocess.run([sys.executable, str(FAKE_UNITY), "install", VER, "-m", *mods],
                       env=env, check=True, capture_output=True)

    def build(self, editor=True, **extra):
        env = self.env(**extra)
        if editor:
            self.install_editor(env)
        p = subprocess.run([sys.executable, "-I", str(BUILD_PY), "build"], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        self.output = p.stdout.decode("utf-8")
        return p.returncode

    # --- whole builds ------------------------------------------------------

    def test_android_build(self):
        self.assertEqual(self.build(), 0, self.output)
        apk = self.out / "android" / "com.example.app-42.apk"
        self.assertTrue(apk.is_file())
        info = json.loads((self.out / "build-info.json").read_text())
        self.assertEqual(info, {"version": "1.4.2", "build_number": "42",
                                "commit_sha": git(self.proj, "rev-parse", "--short", "HEAD")})
        self.assertEqual((self.out / "commit.txt").read_text().strip(), git(self.proj, "rev-parse", "HEAD"))
        # synced to origin/quest, untracked junk gone, ignored Library kept
        self.assertEqual(git(self.proj, "rev-parse", "HEAD"), git(self.origin, "rev-parse", "quest"))
        self.assertFalse((self.proj / "junk.txt").exists())
        self.assertTrue((self.proj / "Library/cache").exists())
        self.assertTrue((self.proj / "Assets/Editor/BuildScript.cs").is_file())
        # Unity's log is streamed into the build log, phases are ">>> " lines
        self.assertIn("\tImportOutOfDateAssets: 123.456ms", self.output)
        self.assertIn(">>> Artifact: ", self.output)
        self.assertTrue(self.output.rstrip().endswith(">>> DONE\x1b[0m"))

    def test_build_info_reports_the_players_real_build_number(self):
        # The UI shows build-info.json; it must say what the APK has, not what
        # the server asked for, or a store upload fails on a duplicate code.
        self.assertEqual(self.build(FAKE_UNITY_VERSION_CODE="12"), 0, self.output)
        info = json.loads((self.out / "build-info.json").read_text())
        self.assertEqual(info["build_number"], "12")
        self.assertIn("asked for build number 42 but the player was built with 12", self.output)

    def test_clean_ignored(self):
        self.assertEqual(self.build(UBS_CLEAN_IGNORED="1"), 0)
        self.assertFalse((self.proj / "Library").exists())

    def test_merge_is_pushed_back(self):
        self.assertEqual(self.build(UBS_MERGE_FROM="main"), 0, self.output)
        self.assertIn("Merge clean — pushing updated quest back to origin", self.output)
        head = git(self.proj, "rev-parse", "HEAD")
        self.assertEqual(git(self.origin, "rev-parse", "quest"), head)
        mf = (self.out / "merge-from.txt").read_text().split()
        self.assertEqual(mf[0], git(self.origin, "rev-parse", "main"))

    def test_merge_without_push(self):
        before = git(self.origin, "rev-parse", "quest")
        self.assertEqual(self.build(UBS_MERGE_FROM="main", UBS_MERGE_PUSH="0"), 0)
        self.assertEqual(git(self.origin, "rev-parse", "quest"), before)
        self.assertIn("not pushing it", self.output)

    def test_merge_conflict_stops_with_2(self):
        before = git(self.origin, "rev-parse", "conflicty")
        self.assertEqual(self.build(UBS_BRANCH="conflicty", UBS_MERGE_FROM="main"), 2)
        self.assertIn("MERGE CONFLICT", self.output)
        self.assertIn("    README.md", self.output)
        self.assertEqual(git(self.origin, "rev-parse", "conflicty"), before)
        self.assertFalse((self.out / "build-info.json").exists())

    def test_merge_conflict_auto_resolved_by_rule(self):
        rules = json.dumps([{"path": "README*", "take": "theirs"}])
        self.assertEqual(self.build(UBS_BRANCH="conflicty", UBS_MERGE_FROM="main", UBS_MERGE_RESOLVE=rules),
                         0, self.output)
        self.assertIn("README.md: took main's", self.output)
        self.assertEqual((self.proj / "README.md").read_text(), "main\n")
        head = git(self.proj, "rev-parse", "HEAD")
        self.assertEqual(git(self.origin, "rev-parse", "conflicty"), head)      # pushed back
        self.assertEqual(len(git(self.proj, "rev-list", "--parents", "-1", "HEAD").split()), 3)

    def test_merge_conflict_not_covered_by_rules_still_stops(self):
        rules = json.dumps([{"path": "ProjectSettings/*", "take": "theirs"}])
        self.assertEqual(self.build(UBS_BRANCH="conflicty", UBS_MERGE_FROM="main", UBS_MERGE_RESOLVE=rules), 2)
        self.assertIn("MERGE CONFLICT", self.output)

    def test_missing_branch(self):
        self.assertEqual(self.build(UBS_BRANCH="nope"), 1)
        self.assertIn("branch 'nope' does not exist on origin", self.output)
        self.assertIn("    origin/main", self.output)

    def test_fetch_retries_then_fails(self):
        git(self.proj, "remote", "set-url", "origin", str(self.d / "gone.git"))
        t = time.time()
        self.assertEqual(self.build(UBS_GIT_TRIES="2"), 128)
        self.assertIn("git fetch failed (exit 128) — retrying in 5s (2/2)", self.output)
        self.assertIn("ERROR: git fetch failed after 2 attempts (exit 128)", self.output)
        self.assertGreaterEqual(time.time() - t, 5)

    def test_editor_installed_on_demand_reclaiming_others(self):
        env = self.env()
        subprocess.run([sys.executable, str(FAKE_UNITY), "install", "2021.3.1f1", "-m", "android"],
                       env=env, check=True, capture_output=True)
        self.assertEqual(self.build(editor=False), 0, self.output)
        self.assertIn("uninstalling 2021.3.1f1", self.output)
        self.assertEqual(sorted(x.name for x in self.hub.iterdir()), [VER])

    def test_module_missing_and_not_installable(self):
        env = self.env(FAKE_UNITY_NO_MODULES="1")
        self.install_editor(env, mods=())
        rc = subprocess.run([sys.executable, "-I", str(BUILD_PY), "build"], env=env,
                            capture_output=True, text=True).returncode
        self.assertEqual(rc, 1)

    def test_pre_build_steps_run_in_order_and_stop_at_failure(self):
        steps = [{"name": "Content", "type": "executeMethod", "value": "Ccd.Build"},
                 {"name": "Upload", "type": "shell", "value": "echo step-two $UBS_BUILD_NUMBER; exit 3"},
                 {"name": "never", "type": "shell", "value": "touch should-not-exist"}]
        self.assertEqual(self.build(UBS_PRE_BUILD_STEPS=json.dumps(steps)), 1)
        self.assertIn("Pre-build step 1 OK", self.output)
        self.assertIn("step-two 42", self.output)
        self.assertIn("ERROR: pre-build step 'Upload' (shell) failed — aborting build.", self.output)
        self.assertFalse((self.proj / "should-not-exist").exists())
        self.assertTrue((self.out / "prestep-1.unity.log").is_file())

    def test_release_guard(self):
        self.assertEqual(self.build(UBS_FORBIDDEN_DEFINES="DEBUG_MENU;CHEATS"), 1)
        self.assertIn("would ship debug-only define(s): DEBUG_MENU", self.output)

    def test_unity_failure_status_is_unitys(self):
        self.assertEqual(self.build(FAKE_UNITY_RC="3"), 3)
        self.assertIn("Unity build failed (exit 3). Last lines of the Unity log:", self.output)
        self.assertIn("Exiting batchmode with code 3", self.output)

    def test_keystore_must_be_complete(self):
        ks = self.d / "release.keystore"
        ks.write_text("k")
        self.assertEqual(self.build(UBS_KEYSTORE_PATH=ks, UBS_KEYSTORE_ALIAS="k"), 1)
        self.assertIn(f"no password for keystore {ks}", self.output)

    def test_deploy_after_build(self):
        self.assertEqual(self.build(UBS_DEPLOY="1", UBS_DEVICES="R58M12345"), 0, self.output)
        self.assertEqual((self.out / "installed.txt").read_text(), "R58M12345\n")

    def test_ios_hands_over_after_unity(self):
        self.assertEqual(self.build(UBS_PLATFORM="ios", UBS_BRANCH="main",
                                    UBS_BUILD_METHOD="BuildScript.PerformiOSBuild"), 0, self.output)
        self.assertTrue((self.out / "xcode" / "Unity-iPhone.xcodeproj").is_dir())
        self.assertTrue((self.out / "xcode.unity-build.log").is_file())
        self.assertNotIn(">>> DONE", self.output)          # build.sh's Xcode stage continues

    def test_windows_player_is_zipped_without_the_do_not_ship_folders(self):
        env = self.env(UBS_TEST_HOST_OS="win32", FAKE_UNITY_LAYOUT="windows", UBS_PLATFORM="windows",
                       UBS_BUILD_METHOD="BuildScript.PerformWindowsBuild", UBS_BRANCH="main")
        subprocess.run([sys.executable, str(FAKE_UNITY), "install", VER, "-m", "windows-il2cpp"],
                       env=env, check=True, capture_output=True)
        p = subprocess.run([sys.executable, "-I", str(BUILD_PY), "build"], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        out = p.stdout.decode()
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("Win64 build support present", out)
        z = self.out / "windows" / "My_Game-42-win64.zip"
        self.assertTrue(z.is_file(), out)
        import zipfile
        names = sorted(zipfile.ZipFile(z).namelist())
        self.assertIn("My_Game/My Game.exe", names)
        self.assertIn("My_Game/My Game_Data/il2cpp_data/x.dat", names)
        self.assertIn("My_Game/UnityCrashHandler64.exe", names)
        self.assertFalse([n for n in names if "DoNotShip" in n or "DontShip" in n], names)
        self.assertIn("Not in the zip (keep them for crash symbols / debugging)", out)
        self.assertTrue(out.rstrip().endswith(">>> DONE\x1b[0m"))
        self.assertTrue((self.out / "build-info.json").is_file())

    def test_windows_module_missing(self):
        env = self.env(UBS_TEST_HOST_OS="win32", FAKE_UNITY_LAYOUT="windows", UBS_PLATFORM="windows",
                       UBS_BRANCH="main", FAKE_UNITY_NO_MODULES="1")
        subprocess.run([sys.executable, str(FAKE_UNITY), "install", VER, "-m"],
                       env=env, check=True, capture_output=True)
        p = subprocess.run([sys.executable, "-I", str(BUILD_PY), "build"], env=env,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 1)
        self.assertIn("Windows Build Support (IL2CPP) is still not installed", p.stdout + p.stderr)

    def test_windows_refused_on_a_mac_before_touching_git(self):
        head = git(self.proj, "rev-parse", "HEAD")
        self.assertEqual(self.build(UBS_PLATFORM="windows", UBS_BRANCH="quest"), 1)
        self.assertIn("isn't Windows", self.output)
        self.assertNotIn("Syncing", self.output)
        self.assertEqual(git(self.proj, "rev-parse", "HEAD"), head)
        self.assertTrue((self.proj / "junk.txt").exists())

    def test_windows_editor_layout(self):
        """The Hub layout of a Windows machine: <ver>/Editor/Unity.exe and
        <ver>/Editor/Data/PlaybackEngines."""
        self.assertEqual(self.build(UBS_TEST_HOST_OS="win32", FAKE_UNITY_LAYOUT="windows"), 0, self.output)
        self.assertIn(f"Unity executable: {self.hub}/{VER}/Editor/Unity.exe", self.output)
        self.assertIn("Android build support present", self.output)


class Helpers(unittest.TestCase):
    def test_with_timeout_stops_the_whole_group(self):
        if os.name == "nt":
            self.skipTest("POSIX process groups")
        d = Path(tempfile.mkdtemp())
        marker = d / "grandchild-survived"
        grandchild = d / "grandchild.py"
        grandchild.write_text(f"import time\ntime.sleep(3)\nopen({str(marker)!r}, 'w').close()\n")
        leader = d / "leader.py"
        leader.write_text("import subprocess, sys, time\n"
                          f"subprocess.Popen([sys.executable, {str(grandchild)!r}])\n"
                          "time.sleep(60)\n")
        cmd = [sys.executable, str(leader)]
        t = time.time()
        self.assertEqual(procs.with_timeout(1, cmd), 124)
        self.assertLess(time.time() - t, 15)
        time.sleep(3.5)
        self.assertFalse(marker.exists(), "a grandchild outlived the timeout")

    def test_with_timeout_passes_the_status_through(self):
        self.assertEqual(procs.with_timeout(30, [sys.executable, "-c", "raise SystemExit(7)"]), 7)

    def test_debug_defines(self):
        d = Path(tempfile.mkdtemp())
        f = d / "ProjectSettings.asset"
        f.write_text(SETTINGS)
        old = dict(os.environ)
        try:
            os.environ["UBS_FORBIDDEN_DEFINES"] = "DEBUG_MENU;BAR;CHEATS"
            os.environ["UBS_SCRIPTING_DEFINES"] = "CHEATS"
            self.assertEqual(pipeline.debug_defines_found(f, "android"), ["CHEATS", "DEBUG_MENU"])
            self.assertEqual(pipeline.debug_defines_found(f, "ios"), ["BAR", "CHEATS"])
            f.write_text(SETTINGS.replace("    iPhone: BAR\n", "    iPhone: BAR\n    Standalone: DEBUG_MENU\n"))
            self.assertEqual(pipeline.debug_defines_found(f, "windows"), ["CHEATS", "DEBUG_MENU"])
        finally:
            os.environ.clear()
            os.environ.update(old)


if __name__ == "__main__":
    unittest.main()
