"""
Versions and the ship guard (app/shipping.py): version ordering, Steam build
descriptions, the guard's rules, and reading the Steamworks Web API replies.

    python3 -m unittest discover -s tests -v
"""

import asyncio
import io
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import shipping, repostatus                          # noqa: E402
from app.registry import Registry, Project                    # noqa: E402


class Versions(unittest.TestCase):
    def test_numeric_parts_compare_as_numbers(self):
        self.assertEqual(shipping.compare_versions("1.10.0", "1.9.3"), 1)
        self.assertEqual(shipping.compare_versions("1.4", "1.4.0"), 0)
        self.assertEqual(shipping.compare_versions("0.9", "1.0"), -1)
        self.assertEqual(shipping.compare_versions("2.0.1", "2.0.1"), 0)

    def test_prerelease_sorts_below_release(self):
        self.assertEqual(shipping.compare_versions("1.4.0b2", "1.4.0"), -1)
        self.assertEqual(shipping.compare_versions("1.4.0b2", "1.4.0b3"), -1)
        self.assertEqual(shipping.compare_versions("1.4.0b2", "1.4"), -1)
        self.assertEqual(shipping.compare_versions("1.4.1", "1.4.0b2"), 1)
        self.assertEqual(max(["1.4", "1.10", "1.9.9", "1.10b1"], key=shipping.version_key), "1.10")

    def test_label(self):
        self.assertEqual(shipping.label({"version": "1.4.2", "build_number": "57"}), "1.4.2 (57)")
        self.assertEqual(shipping.label({"version": "", "build_number": "57"}), "build 57")
        self.assertEqual(shipping.label(None), "")


class Descriptions(unittest.TestCase):
    def test_round_trip(self):
        d = shipping.make_desc("vm win release", "57", "1.4.2", "abcdef1234567")
        self.assertEqual(d, "vm win release b57 v1.4.2 abcdef12")
        self.assertEqual(shipping.parse_desc(d), {"build_number": "57", "version": "1.4.2"})

    def test_old_format_without_v(self):
        self.assertEqual(shipping.parse_desc("vm_win b57 1.4.2 abcd1234"),
                         {"build_number": "57", "version": "1.4.2"})

    def test_a_sha_is_not_a_version(self):
        self.assertEqual(shipping.parse_desc("vm_win b57 12345678"), {"build_number": "57", "version": ""})

    def test_foreign_descriptions_give_nothing(self):
        self.assertEqual(shipping.parse_desc("hotfix from Dave's PC"), {"build_number": "", "version": ""})
        self.assertEqual(shipping.parse_desc(""), {"build_number": "", "version": ""})

    def test_last_build_number_wins(self):
        self.assertEqual(shipping.parse_desc("b2 target b58 v1.5")["build_number"], "58")


E = lambda v, n, **kw: {"version": v, "build_number": n, **kw}     # noqa: E731


class Guard(unittest.TestCase):
    shipped = [E("1.4.1", "50"), E("1.4.2", "57", steam_build_id="900")]

    def test_newer_build_passes(self):
        r = shipping.check("1.4.2", "58", self.shipped)
        self.assertTrue(r["ok"])
        self.assertEqual(r["against"]["build_number"], "57")

    def test_same_build_number_is_refused(self):
        r = shipping.check("1.4.2", "57", self.shipped, channel="Steam")
        self.assertFalse(r["ok"])
        self.assertIn("Build 57 is already on Steam", r["reason"])
        self.assertIn("BuildID 900", r["reason"])

    def test_older_build_number_is_refused(self):
        r = shipping.check("1.4.3", "55", self.shipped)
        self.assertFalse(r["ok"])
        self.assertIn("older than build 57", r["reason"])

    def test_older_version_is_refused_even_with_a_higher_number(self):
        r = shipping.check("1.4.0", "60", self.shipped)
        self.assertFalse(r["ok"])
        self.assertIn("Version 1.4.0 is older than 1.4.2", r["reason"])

    def test_same_version_only_when_required(self):
        self.assertTrue(shipping.check("1.4.2", "60", self.shipped)["ok"])
        r = shipping.check("1.4.2", "60", self.shipped, require_new_version=True)
        self.assertFalse(r["ok"])
        self.assertIn("requires a new version", r["reason"])
        self.assertTrue(shipping.check("1.4.3", "60", self.shipped, require_new_version=True)["ok"])

    def test_unknowns_never_block(self):
        self.assertTrue(shipping.check("", "", self.shipped)["ok"])
        self.assertTrue(shipping.check("1.5", "", self.shipped)["ok"])
        self.assertTrue(shipping.check("1.0", "1", [])["ok"])
        self.assertTrue(shipping.check("1.0", "1", [E("", "")])["ok"])

    def test_pending_uploads_count(self):
        r = shipping.check("1.4.3", "58", self.shipped + [E("1.4.3", "58", pending=True)])
        self.assertFalse(r["ok"])
        self.assertIn("queued / uploading now", r["reason"])

    def test_newest(self):
        self.assertEqual(shipping.newest(self.shipped)["build_number"], "57")
        self.assertIsNone(shipping.newest([]))


BETAS = {"response": {"result": 1, "betas": {
    "public": {"BuildID": 9001, "Description": "", "ReqPassword": False, "TimeUpdated": 1700000000},
    "qa": {"BuildID": 9005, "Description": "qa", "ReqPassword": True}}}}
BUILDS = {"response": {"result": 1, "builds": {
    "9001": {"BuildID": 9001, "Description": "vm_win b57 v1.4.2 abcd1234", "CreationTime": 1699990000},
    "9005": {"BuildID": 9005, "Description": "vm_win b58 1.4.3 deadbeef", "CreationTime": 1700001000},
    "8000": {"BuildID": 8000, "Description": "manual upload", "CreationTime": 1600000000}}}}


class SteamReplies(unittest.TestCase):
    def test_betas_dict_shape(self):
        b = shipping.normalize_betas(BETAS)
        self.assertEqual([x["name"] for x in b], ["public", "qa"])
        self.assertEqual(b[0]["build_id"], "9001")
        self.assertEqual(b[0]["updated"], 1700000000)
        self.assertTrue(b[1]["password"])

    def test_betas_list_shape_and_casing(self):
        j = {"response": {"betas": [{"betakey": "default", "buildid": "77"}, {"name": "beta", "build_id": 80}]}}
        b = shipping.normalize_betas(j)
        self.assertEqual({x["name"]: x["build_id"] for x in b}, {"public": "77", "beta": "80"})

    def test_builds_parse_descriptions_newest_first(self):
        b = shipping.normalize_builds(BUILDS)
        self.assertEqual([x["build_id"] for x in b], ["9005", "9001", "8000"])
        self.assertEqual((b[0]["build_number"], b[0]["version"]), ("58", "1.4.3"))
        self.assertEqual((b[2]["build_number"], b[2]["version"]), ("", ""))

    def test_error_result(self):
        with self.assertRaises(shipping.SteamApiError):
            shipping.normalize_betas({"response": {"result": 15, "message": "Access denied"}})

    def test_branch_names(self):
        for n in ("", "default", "Default", "public"):
            self.assertEqual(shipping.normalize_branch_name(n), "public")
        self.assertEqual(shipping.normalize_branch_name("beta"), "beta")

    def test_app_state_calls_both_endpoints(self):
        calls = []

        def fake(url, params):
            calls.append((url.rsplit("/", 3)[-3], dict(params)))
            return BETAS if "GetAppBetas" in url else BUILDS
        st = shipping.SteamWebApi(fetch=fake).app_state("KEY", "480")
        self.assertEqual([c[0] for c in calls], ["GetAppBetas", "GetAppBuilds"])
        self.assertEqual(calls[0][1], {"key": "KEY", "appid": "480"})
        self.assertEqual(st["app_id"], "480")
        self.assertEqual(len(st["builds"]), 3)

    def test_app_state_needs_key_and_app(self):
        api = shipping.SteamWebApi(fetch=lambda u, p: {})
        with self.assertRaisesRegex(shipping.SteamApiError, "Web API key"):
            api.app_state("", "480")
        with self.assertRaisesRegex(shipping.SteamApiError, "App ID"):
            api.app_state("KEY", "")

    def test_http_errors_never_echo_the_key(self):
        err = urllib.error.HTTPError("https://x/?key=SECRETKEY", 403, "Forbidden", {}, io.BytesIO(b""))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(shipping.SteamApiError) as cm:
                shipping._http_get_json("https://x/", {"key": "SECRETKEY"})
        self.assertNotIn("SECRETKEY", str(cm.exception))
        self.assertIn("publisher key", str(cm.exception))


class OriginVersion(unittest.TestCase):
    def test_bundle_version_at_a_commit_in_a_subfolder_project(self):
        repo = Path(tempfile.mkdtemp(prefix="ubs-ver-"))
        proj = repo / "Game"
        (proj / "ProjectSettings").mkdir(parents=True)
        (proj / "ProjectSettings/ProjectSettings.asset").write_text(
            "PlayerSettings:\n  productName: Game\n  bundleVersion: 1.4.3\n  AndroidBundleVersionCode: 1\n")
        g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True,  # noqa: E731
                                      text=True).stdout.strip()
        g("init", "-q", "-b", "main")
        g("-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
        g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "v")
        sha = g("rev-parse", "HEAD")
        self.assertEqual(asyncio.run(repostatus.bundle_version(str(proj), sha)), "1.4.3")
        self.assertEqual(asyncio.run(repostatus.bundle_version(str(repo), sha)), "")


class PeekBuildNumber(unittest.TestCase):
    def test_peek_matches_claim_and_does_not_advance(self):
        reg = Registry(Path(tempfile.mkdtemp(prefix="ubs-reg-")) / "projects.json")
        a = reg.add(Project(id="a", name="a", repo_url="", bundle_id="com.x.game", next_build_number=5))
        reg.add(Project(id="b", name="b", repo_url="", bundle_id="com.x.game", next_build_number=9))
        reg.add(Project(id="c", name="c", repo_url="", bundle_id="com.x.other", next_build_number=40))
        self.assertEqual(reg.peek_build_number(a.id), 9)
        self.assertEqual(reg.peek_build_number(a.id), 9)
        self.assertEqual(reg.claim_build_number(a.id), 9)
        self.assertEqual(reg.peek_build_number("b"), 10)
        self.assertEqual(reg.peek_build_number("c"), 40)
        self.assertEqual(reg.peek_build_number("nope"), 0)


if __name__ == "__main__":
    unittest.main()
