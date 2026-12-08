"""
Steam setup check (app/steamcheck.py): reading the upload batch file and the
ContentBuilder .vdfs, the steamcmd login test, and ↻ check running it through
/api/projects/status.

    python3 -m unittest discover -s tests -v

The steamcmd test runs a stand-in steamcmd (a shell script printing what the
real one prints), so it needs POSIX; the file checks run everywhere.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import steamcheck                                    # noqa: E402

POSIX = os.name != "nt"
PASSWORD = "hunter2secret"

APP_INFO = '''AppID : 1000, change number : 2222/0, last change : Sun Dec  6 10:00:00 2026
"1000"
{
	"common"
	{
		"name"		"My Game"
		"type"		"Game"
	}
	"depots"
	{
		"1001" { "name" "win" }
		"branches"
		{
			"public"
			{
				"buildid"		"15000001"
				"timeupdated"		"1764000000"
			}
			"beta"
			{
				"buildid"		"15000077"
				"pwdrequired"		"1"
				"timeupdated"		"1765000000"
			}
		}
	}
}
'''
SIMPLE_APP_BUILD = r'''"appbuild"
{
	"appid"	"4909790"
	"desc" "Your build description here" // description for this build
	"buildoutput" "..\output\" // build output folder for .log, .csm & .csd files, relative to location of this file
	"contentroot" "..\content\" // root content folder, relative to location of this file
	"setlive"	"" // branch to set live after successful build, non if empty
	"preview" "0" // to enable preview builds
	"local"	""	// set to flie path of local content server
	"depots"
	{
		"4909791" // your DepotID
		{
			"FileMapping"
			{
				"LocalPath" "*" // all files from contentroot folder
				"DepotPath" "." // mapped into the root of the depot
				"recursive" "1" // include all subfolders
			}
		}
	}
}
'''
LOGIN_OK = ("Loading Steam API...OK\n"
            "Logging in user 'mybuilder' [U:1:12345] to Steam Public...OK\n"
            "Waiting for user info...OK\n")


def content_builder(app_build_extra: str = "", local_path: str = "windows/*",
                    cached_login: bool = True, script: str = "") -> Path:
    """Valve's ContentBuilder layout: builder_linux/steamcmd.sh, scripts/,
    content/windows, and a run_build.sh that logs in and runs the build."""
    root = Path(tempfile.mkdtemp(prefix="ubs-cb-")) / "sdk" / "tools" / "ContentBuilder"
    for d in ("builder_linux/config", "content/windows", "scripts", "output"):
        (root / d).mkdir(parents=True)
    (root / "scripts/app_build_1000.vdf").write_text(f'''"AppBuild"
{{
	"AppID" "1000" // your AppID
	"Desc" "Your build description here"
	"ContentRoot" "../content/" // relative to this file
	"BuildOutput" "../output/"
	{app_build_extra}
	"Depots"
	{{
		"1001" "depot_build_1001.vdf"
	}}
}}
''')
    (root / "scripts/depot_build_1001.vdf").write_text(f'''"DepotBuildConfig"
{{
	"DepotID" "1001"
	"FileMapping"
	{{
		"LocalPath" "{local_path}"
		"DepotPath" "."
		"recursive" "1"
	}}
	"FileExclusion" "*.pdb"
}}
''')
    sc = root / "builder_linux/steamcmd.sh"
    sc.write_text("#!/bin/bash\necho \"args: $*\"\n" + "printf '%s' " + json.dumps(LOGIN_OK)
                  + "\ncat <<'V'\n" + APP_INFO + "V\n")
    sc.chmod(0o755)
    if cached_login:
        (root / "builder_linux/config/config.vdf").write_text(
            '"InstallConfigStore"\n{\n "Software" { "Valve" { "Steam" { "Accounts" '
            '{ "mybuilder" { "SteamID" "765" } } } } }\n}\n')
    (root / "run_build.sh").write_text(script or f'''#!/bin/bash
STEAM_USER=mybuilder
STEAM_PASS='{PASSWORD}'
./builder_linux/steamcmd.sh +login $STEAM_USER $STEAM_PASS \\
   +run_app_build -desc "$UBS_STEAM_DESC" ../scripts/app_build_1000.vdf +quit
''')
    return root


def levels(rep: dict) -> dict:
    """{"what": [levels…]}"""
    out: dict = {}
    for i in rep["items"]:
        out.setdefault(i["what"], []).append(i["level"])
    return out


def detail(rep: dict, what: str) -> str:
    return " | ".join(i["detail"] for i in rep["items"] if i["what"] == what)


class Vdf(unittest.TestCase):
    def test_nested_blocks_comments_conditionals_and_repeated_keys(self):
        t = steamcheck.parse_vdf('''
            "DepotBuildConfig" {
              "DepotID" "1001" // comment
              "FileMapping" { "LocalPath" "a\\*" "DepotPath" "." }
              "FileMapping" { "LocalPath" "b/*" "DepotPath" "b" }
              "Only" "win" [$WIN32]
              unquoted value
            }''')
        body = steamcheck._unwrap(t, "DepotBuildConfig")
        self.assertEqual(steamcheck.kv_get(body, "depotid"), "1001")
        maps = steamcheck.kv_all(body, "FileMapping")
        self.assertEqual([steamcheck.kv_get(m, "LocalPath") for m in maps], ["a\\*", "b/*"])
        self.assertEqual(steamcheck.kv_get(body, "Only"), "win")
        self.assertEqual(steamcheck.kv_get(body, "unquoted"), "value")

    def test_trailing_backslash_paths_are_not_escapes(self):
        # Valve's simple_app_build.vdf: "..\output\" ends in a backslash.
        t = steamcheck.parse_vdf(SIMPLE_APP_BUILD)
        body = steamcheck._unwrap(t, "AppBuild")
        self.assertEqual(steamcheck.kv_get(body, "contentroot"), "..\\content\\")
        self.assertEqual(steamcheck.kv_get(body, "buildoutput"), "..\\output\\")
        self.assertEqual([k for k, _ in steamcheck.kv_get(body, "depots")], ["4909791"])
        # steamcmd's printouts do escape quotes
        e = steamcheck.parse_vdf('"a" { "d" "say \\"hi\\"" }', escapes=True)
        self.assertEqual(steamcheck.kv_get(e, "a", "d"), 'say "hi"')

    def test_strip_wildcards_from_local_path(self):
        self.assertEqual(steamcheck._strip_wild("*"), "")
        self.assertEqual(steamcheck._strip_wild("./windows/*"), "windows")
        self.assertEqual(steamcheck._strip_wild("game/sub/*.dll"), os.path.join("game", "sub"))
        self.assertEqual(steamcheck._strip_wild("readme.txt"), "")


class SimpleAppBuild(unittest.TestCase):
    """The single-file layout (depot inline in simple_app_build.vdf), with
    Windows paths, and the content folder being ContentBuilder\\content."""

    def test_inline_depot_reading_contentroot_matches(self):
        root = content_builder(script="#!/bin/bash\n./builder_linux/steamcmd.sh +login mybuilder pw "
                                      "+run_app_build ..\\scripts\\simple_app_build.vdf +quit\n")
        (root / "scripts/simple_app_build.vdf").write_text(SIMPLE_APP_BUILD)
        rep = steamcheck.inspect(str(root / "content"), str(root / "run_build.sh"), "4909790")
        lv = levels(rep)
        self.assertNotIn("Depots", lv, rep["items"])
        self.assertEqual(lv["Depot content"], ["ok"], rep["items"])
        self.assertEqual(lv["AppID"], ["ok"])
        self.assertNotIn("bad", sum(lv.values(), []), rep["items"])


class Script(unittest.TestCase):
    def test_windows_batch_with_set_caret_and_dp0(self):
        d = Path(tempfile.mkdtemp())
        text = ('@echo off\r\nREM upload\r\nset STEAM_USER=mybuilder\r\nset "STEAM_PASS=' + PASSWORD + '"\r\n'
                'call "%~dp0builder\\steamcmd.exe" +login %STEAM_USER% %STEAM_PASS% ^\r\n'
                '  +run_app_build -desc "%UBS_STEAM_DESC%" ..\\scripts\\app_build_1000.vdf +quit\r\npause\r\n')
        r = steamcheck.parse_script(text, d)
        self.assertEqual(r["user"], "mybuilder")
        self.assertEqual(r["password"], PASSWORD)
        self.assertTrue(r["steamcmd"].endswith("builder\\steamcmd.exe"))
        self.assertTrue(r["steamcmd"].startswith(str(d)))
        self.assertEqual(r["app_build"], "..\\scripts\\app_build_1000.vdf")
        self.assertTrue(r["uses_desc"])
        self.assertNotIn(PASSWORD, r["line"])
        self.assertIn("+login mybuilder", r["line"])

    def test_cached_login_without_password_and_preview_flag(self):
        r = steamcheck.parse_script("steamcmd +login builder +run_app_build -preview app.vdf +quit\n",
                                    Path("."))
        self.assertEqual((r["user"], r["password"], r["app_build"]), ("builder", "", "app.vdf"))
        self.assertTrue(r["preview_flag"])
        self.assertFalse(r["uses_desc"])


class Inspect(unittest.TestCase):
    def test_a_correct_setup_has_no_problems(self):
        root = content_builder()
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "1000")
        lv = levels(rep)
        self.assertNotIn("bad", sum(lv.values(), []), rep["items"])
        self.assertNotIn("warn", sum(lv.values(), []), rep["items"])
        self.assertEqual(lv["Depot content"], ["ok"])
        self.assertEqual(lv["Steam Guard"], ["ok"])
        self.assertEqual(rep["plan"]["user"], "mybuilder")
        self.assertEqual(rep["plan"]["password"], PASSWORD)
        self.assertEqual(rep["plan"]["app_id"], "1000")
        self.assertNotIn(PASSWORD, json.dumps(rep["items"]))

    def test_appid_taken_from_the_vdf_when_the_target_has_none(self):
        root = content_builder()
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "")
        self.assertEqual(levels(rep)["AppID"], ["info"])
        self.assertEqual(rep["plan"]["app_id"], "1000")

    def test_appid_mismatch(self):
        root = content_builder()
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "2000")
        self.assertEqual(levels(rep)["AppID"], ["bad"])
        self.assertIn("1000", detail(rep, "AppID"))

    def test_server_fills_a_different_folder_than_the_depot_reads(self):
        root = content_builder()
        (root / "elsewhere").mkdir()
        rep = steamcheck.inspect(str(root / "elsewhere"), str(root / "run_build.sh"), "1000")
        self.assertEqual(levels(rep)["Depot content"], ["bad"])
        self.assertIn("content/windows", detail(rep, "Depot content"))

    def test_depot_reads_a_subfolder_of_the_content_folder(self):
        root = content_builder()
        rep = steamcheck.inspect(str(root / "content"), str(root / "run_build.sh"), "1000")
        self.assertIn("bad", levels(rep)["Depot content"])
        self.assertIn("subfolder", detail(rep, "Depot content"))

    def test_preview_and_setlive_default_are_flagged(self):
        root = content_builder('"Preview" "1"\n\t"SetLive" "default"')
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "1000")
        self.assertEqual(levels(rep)["Preview"], ["bad"])
        self.assertEqual(levels(rep)["SetLive"], ["bad"])

    def test_no_saved_login_warns_about_steam_guard(self):
        root = content_builder(cached_login=False)
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "1000")
        self.assertEqual(levels(rep)["Steam Guard"], ["warn"])

    def test_missing_steamcmd_and_vdf(self):
        root = content_builder(script="#!/bin/bash\n./nope/steamcmd.sh +login me pw "
                                      "+run_app_build ../scripts/missing.vdf +quit\n")
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "1000")
        self.assertEqual(levels(rep)["steamcmd"], ["bad"])
        self.assertEqual(levels(rep)["app_build .vdf"], ["bad"])

    def test_unsafe_content_folder_and_not_configured(self):
        root = content_builder()
        rep = steamcheck.inspect(str(Path.home()), str(root / "run_build.sh"), "1000")
        self.assertEqual(levels(rep)["Content folder"], ["bad"])
        self.assertEqual(steamcheck.inspect("", "")["level"], "info")


class Probe(unittest.TestCase):
    PLAN = {"steamcmd": "/x/steamcmd", "user": "mybuilder", "password": PASSWORD,
            "app_id": "1000", "branch": "beta"}

    def fake(self, text, rc=0, timed_out=False):
        self.argv = None

        def run(argv, cwd, timeout):
            self.argv = argv
            return (None if timed_out else rc), text, timed_out
        return run

    def test_login_and_app_info(self):
        res = steamcheck.probe(self.PLAN, runner=self.fake(LOGIN_OK + f"args {PASSWORD}\n" + APP_INFO))
        lv = levels(res)
        self.assertEqual(lv["Steam login"], ["ok"])
        self.assertEqual(lv["App on Steam"], ["ok"])
        self.assertEqual(lv["Branch beta"], ["ok"])          # the target's branch
        self.assertEqual(lv["Branch default"], ["info"])
        self.assertEqual(res["app"]["name"], "My Game")
        self.assertEqual([b["build_id"] for b in res["app"]["branches"]], ["15000001", "15000077"])
        self.assertNotIn(PASSWORD, res["log"])
        self.assertIn("+@NoPromptForPassword", self.argv)
        self.assertEqual(self.argv[self.argv.index("+login") + 1:self.argv.index("+login") + 3],
                         ["mybuilder", PASSWORD])

    def test_steam_guard(self):
        res = steamcheck.probe(self.PLAN, runner=self.fake(
            "Logging in user 'mybuilder' to Steam Public...\nThis computer has not been authenticated "
            "for your account using Steam Guard.\nFAILED (Account Logon Denied)\n", rc=5))
        self.assertEqual(res["level"], "bad")
        self.assertIn("Steam Guard", detail(res, "Steam login"))

    def test_mobile_confirmation_timeout(self):
        res = steamcheck.probe(self.PLAN, timeout=1, runner=self.fake(
            "Logging in user 'mybuilder' to Steam Public...\nPlease confirm the login in the Steam "
            "Mobile app on your phone.\n", timed_out=True))
        self.assertIn("Steam Guard", detail(res, "Steam login"))

    def test_wrong_password(self):
        res = steamcheck.probe(self.PLAN, runner=self.fake(
            "Logging in user 'mybuilder' to Steam Public...FAILED (Invalid Password)\n", rc=5))
        self.assertIn("password in the batch file is wrong", detail(res, "Steam login"))

    def test_app_not_visible_to_account(self):
        res = steamcheck.probe(self.PLAN, runner=self.fake(LOGIN_OK + "No app info for AppID 1000 found\n"))
        self.assertEqual(levels(res)["App on Steam"], ["warn"])

    def test_target_branch_missing_on_steam(self):
        res = steamcheck.probe({**self.PLAN, "branch": "qa"}, runner=self.fake(LOGIN_OK + APP_INFO))
        self.assertEqual(levels(res)["Branch"], ["warn"])

    def test_skipped_without_account(self):
        res = steamcheck.probe({"steamcmd": "", "user": ""}, runner=self.fake(""))
        self.assertIsNone(self.argv)
        self.assertEqual(res["level"], "info")

    @unittest.skipUnless(POSIX, "stand-in steamcmd is a shell script")
    def test_real_subprocess_end_to_end(self):
        root = content_builder()
        rep = steamcheck.inspect(str(root / "content/windows"), str(root / "run_build.sh"), "1000", "beta")
        res = steamcheck.probe(rep["plan"], timeout=20)
        self.assertEqual(levels(res)["Steam login"], ["ok"], res)
        self.assertIn("args:", res["log"])
        self.assertNotIn(PASSWORD, res["log"])


# --------------------------------------------------------------------------- #
# Through the server: ↻ check (/api/projects/status?refresh=1)
# --------------------------------------------------------------------------- #

TMP = Path(tempfile.mkdtemp(prefix="ubs-steamcheck-"))


def _config() -> Path:
    raw = re.sub(r'^\s*"_comment[^\n]*\n', "", (ROOT / "config/config.example.json").read_text(), flags=re.M)
    cfg = json.loads(raw)
    for k in ("log_dir", "builds_root", "output_root", "ios_sim_device_set", "android_emulator_sdk"):
        cfg[k] = str(TMP / k)
    cfg.update(registry_path=str(TMP / "projects.json"), browse_root=str(TMP / "home"), build_token="tok",
               adb_path="/nonexistent/adb")
    p = TMP / "config.json"
    p.write_text(json.dumps(cfg))
    return p


try:
    os.environ.setdefault("UBS_CONFIG", str(_config()))
    from fastapi.testclient import TestClient
    import app.server as server
except Exception:                                  # pragma: no cover - missing deps
    server = None


@unittest.skipIf(server is None or not POSIX, "server deps missing / stand-in steamcmd needs POSIX")
class ServerCheck(unittest.TestCase):
    H = {"x-build-token": "tok"}

    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(server.app, headers=cls.H)
        cls.c.__enter__()
        home = Path(os.environ["UBS_CONFIG"]).parent / "home"
        d = home / "steamgame"
        (d / "ProjectSettings").mkdir(parents=True)
        (d / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.40f1\n")
        subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
        r = cls.c.post("/api/projects/adopt", headers=cls.H,
                       json={"name": "steamgame", "local_path": str(d), "platform": "windows"})
        assert r.status_code == 200, r.text
        cls.pid = r.json()["id"]
        cls.root = content_builder()
        r = cls.c.patch(f"/api/projects/{cls.pid}", headers=cls.H, json={
            "steam_content_dir": str(cls.root / "content/windows"),
            "steam_upload_script": str(cls.root / "run_build.sh"), "steam_branch": "beta"})
        assert r.status_code == 200, r.text

    @classmethod
    def tearDownClass(cls):
        cls.c.__exit__(None, None, None)

    def setUp(self):
        server.STEAM_SETUP.clear()

    def wait(self, refresh=False) -> dict:
        s = self.c.get("/api/projects/status" + ("?refresh=1" if refresh else "")).json()[self.pid]
        for _ in range(80):
            if not s["steam_setup"]["checking"]:
                break
            time.sleep(0.1)
            s = self.c.get("/api/projects/status").json()[self.pid]
        return s

    def test_check_runs_steamcmd_and_shows_whats_live(self):
        s = self.wait(refresh=True)
        sc = s["steam_setup"]
        self.assertTrue(sc["configured"])
        self.assertTrue(sc["probed_at"])
        self.assertNotEqual(sc["level"], "bad", sc["items"])
        whats = {i["what"] for i in sc["items"]}
        self.assertTrue({"Steam login", "App on Steam", "Depot content"} <= whats, whats)
        self.assertNotIn(PASSWORD, json.dumps(s))
        # No Web API key: the card's "live" comes from steamcmd's branches.
        self.assertEqual(s["ship"]["remote"], "steamcmd")
        self.assertEqual(s["ship"]["live"]["build_id"], "15000077")

    def test_plain_poll_reads_files_but_never_runs_steamcmd(self):
        with mock.patch.object(server.steamcheck, "probe", side_effect=AssertionError("ran steamcmd")):
            sc = self.wait()["steam_setup"]
        self.assertIsNone(sc["probed_at"])
        self.assertTrue(sc["items"])

    def test_no_steamcmd_while_an_upload_runs(self):
        with mock.patch.object(server, "_steam_upload_active", return_value=True), \
             mock.patch.object(server.steamcheck, "probe", side_effect=AssertionError("ran steamcmd")):
            sc = self.wait(refresh=True)["steam_setup"]
        self.assertIn("skipped", json.dumps(sc["items"]))

    def test_repeated_checks_dont_hammer_steam(self):
        self.wait(refresh=True)
        with mock.patch.object(server.steamcheck, "probe", side_effect=AssertionError("ran steamcmd")):
            sc = self.wait(refresh=True)["steam_setup"]
        self.assertTrue(sc["probed_at"])                      # the earlier result is kept


if __name__ == "__main__":
    unittest.main()
