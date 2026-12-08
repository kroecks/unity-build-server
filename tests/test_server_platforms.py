"""
Server rules for the Windows (desktop) platform: which machine may build a
target, and that a Windows build is a download, never a device install.

    python3 -m unittest discover -s tests -v

Runs the real FastAPI app against a throwaway config and project folders.
"""

import asyncio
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

TMP = Path(tempfile.mkdtemp(prefix="ubs-server-"))
HOME = TMP / "home"


def _config() -> Path:
    raw = re.sub(r'^\s*"_comment[^\n]*\n', "", (ROOT / "config/config.example.json").read_text(), flags=re.M)
    cfg = json.loads(raw)
    for k in ("log_dir", "builds_root", "output_root", "ios_sim_device_set", "android_emulator_sdk"):
        cfg[k] = str(TMP / k)
    cfg.update(registry_path=str(TMP / "projects.json"), browse_root=str(HOME), build_token="tok",
               adb_path="/nonexistent/adb")
    p = TMP / "config.json"
    p.write_text(json.dumps(cfg))
    return p


os.environ["UBS_CONFIG"] = str(_config())
try:
    from fastapi.testclient import TestClient
    import app.server as server
except Exception as e:                    # pragma: no cover - missing deps
    server = None
    IMPORT_ERROR = e

MAC = {"os": "macos", "process_control": "posix", "build_platforms": ["ios", "android", "macos"]}
WIN = {"os": "windows", "process_control": "windows", "build_platforms": ["android", "windows"]}
H = {"x-build-token": "tok"}


@unittest.skipIf(server is None, "server deps missing")
class Platforms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(server.app, headers=H)
        cls.ids = {}
        for plat in ("ios", "android", "windows"):
            d = HOME / f"game_{plat}"
            (d / "ProjectSettings").mkdir(parents=True)
            (d / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.40f1\n")
            subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
            r = cls.c.post("/api/projects/adopt", headers=H,
                           json={"name": f"game_{plat}", "local_path": str(d), "platform": plat})
            assert r.status_code == 200, r.text
            cls.ids[plat] = r.json()["id"]

    def tearDown(self):
        server.QUEUE.clear()

    def projects(self):
        return {p["platform"]: p for p in self.c.get("/api/projects").json()}

    def test_a_mac_refuses_windows_targets(self):
        with mock.patch.object(server.hostos, "host_info", return_value=MAC):
            ps = self.projects()
            self.assertEqual(ps["ios"]["host_block"], "")
            self.assertEqual(ps["android"]["host_block"], "")
            self.assertIn("only on Windows", ps["windows"]["host_block"])
            r = self.c.post(f"/build/{self.ids['windows']}", headers=H)
            self.assertEqual(r.status_code, 400)
            self.assertIn("this build machine is a Mac", r.json()["detail"])
            self.assertEqual(len(server.QUEUE), 0)

    def test_a_windows_pc_refuses_ios_and_builds_windows_without_deploying(self):
        with mock.patch.object(server.hostos, "host_info", return_value=WIN):
            self.assertIn("Xcode", self.projects()["ios"]["host_block"])
            self.assertEqual(self.c.post(f"/build/{self.ids['ios']}", headers=H).status_code, 400)
            r = self.c.post(f"/build/{self.ids['windows']}", headers=H, json={"devices": []})
            self.assertEqual(r.status_code, 200, r.text)
            b = server.QUEUE[-1]
            self.assertEqual(b.platform, "windows")
            self.assertFalse(b.deploy)
            self.assertEqual(b.devices, [])

    def test_webhook_skips_a_target_this_machine_cant_build(self):
        proj = server.reg.get(self.ids["windows"])
        with mock.patch.object(server.hostos, "host_info", return_value=MAC):
            r = server._webhook_for_project(proj, proj.branch)
        self.assertTrue(r.get("skipped"))
        self.assertIn("only on Windows", r["reason"])

    def test_windows_builds_are_downloads(self):
        out = TMP / "out-win"
        (out / "windows").mkdir(parents=True)
        z = out / "windows" / "Game-7-win64.zip"
        z.write_bytes(b"PK")
        self.assertEqual(server._find_artifact(out, "windows"), str(z))
        b = server.Build(id="w1", project_id=self.ids["windows"], project_name="game_windows",
                         source="phone", deploy=False, platform="windows", state="success")
        b.artifact = str(z)
        # Launchable on this PC's Windows client slots (Launch tab) …
        self.assertTrue(server._is_installable(b, "windows"))
        # … but never "installed": Install / Distribute still refuse it.
        server.HISTORY.appendleft(b)
        try:
            r = self.c.post(f"/build/{self.ids['windows']}/install/w1", headers=H, json={})
            self.assertEqual(r.status_code, 400)
            self.assertIn("download the zip", r.json()["detail"])
            r = self.c.post(f"/build/{self.ids['windows']}/distribute/w1", headers=H)
            self.assertEqual(r.status_code, 400)
        finally:
            server.HISTORY.remove(b)

    def test_output_folders_are_named_after_the_target(self):
        proj = server.reg.get(self.ids["windows"])
        b = server.Build(id="abcdefabcdef", project_id=proj.id, project_name=proj.name, source="phone",
                         deploy=False, platform="windows", build_number="12", branch="main",
                         started_at=time.mktime((2026, 12, 6, 9, 5, 0, 0, 0, -1)))
        d = server.build_output_dir(b, proj)
        self.assertEqual(d.parent.name, f"game_windows--{proj.id}")
        self.assertEqual(d.name, "2026-12-06_0905_b12_main--abcdefabcdef")
        self.assertEqual(d.parent.parent, server.OUTPUT_ROOT)

    def test_steam_upload_needs_setup_then_queues_a_steam_run(self):
        pid = self.ids["windows"]
        out = TMP / "out-steam" / "windows"
        out.mkdir(parents=True)
        z = out / "Game-9-win64.zip"
        z.write_bytes(b"PK")
        b = server.Build(id="s1", project_id=pid, project_name="game_windows", source="phone",
                         deploy=False, platform="windows", state="success", build_number="9")
        b.artifact = str(z)
        server.HISTORY.appendleft(b)
        try:
            r = self.c.post(f"/build/{pid}/steam/s1", headers=H)
            self.assertEqual(r.status_code, 400)
            self.assertIn("Edit panel", r.json()["detail"])
            content = TMP / "steam" / "ContentBuilder" / "content"
            content.mkdir(parents=True)
            script = content.parent / "run_build.bat"
            script.write_text("@echo off\n")
            r = self.c.patch(f"/api/projects/{pid}", headers=H, json={
                "steam_content_dir": f'"{content}"', "steam_upload_script": str(script),
                "steam_clean_content": False})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["steam_content_dir"], str(content))      # quotes from Explorer dropped
            r = self.c.post(f"/build/{pid}/steam/s1", headers=H)
            self.assertEqual(r.status_code, 200, r.text)
            nb = server.QUEUE[-1]
            self.assertEqual((nb.source, nb.from_build, nb.artifact, nb.build_number), ("steam", "s1", str(z), "9"))
            self.assertTrue(server.is_derived(nb))
            r = self.c.post(f"/build/{pid}/steam/{nb.id}", headers=H)      # not from a steam run
            self.assertEqual(r.status_code, 400)
            self.assertIn("steam run, not a build", r.json()["detail"])
            r = self.c.post(f"/build/{self.ids['android']}/steam/s1", headers=H)
            self.assertEqual(r.status_code, 404)
        finally:
            server.HISTORY.remove(b)

    def _win_build(self, bid, number, version, source="phone", **kw):
        out = TMP / "out-guard" / bid
        out.mkdir(parents=True, exist_ok=True)
        z = out / f"Game-{number}-win64.zip"
        z.write_bytes(b"PK")
        b = server.Build(id=bid, project_id=self.ids["windows"], project_name="game_windows", source=source,
                         deploy=False, platform="windows", state="success", build_number=number,
                         version=version, **kw)
        b.artifact = str(z)
        server.HISTORY.appendleft(b)
        return b

    def test_steam_ship_guard_uses_this_servers_uploads_and_steams_builds(self):
        pid = self.ids["windows"]
        content = TMP / "steam-guard" / "content"
        content.mkdir(parents=True)
        script = content.parent / "run_build.bat"
        script.write_text("@echo off\n")
        added = []
        old_key, old_api = server.STEAM_WEBAPI_KEY, server.STEAM_API
        try:
            r = self.c.patch(f"/api/projects/{pid}", headers=H, json={
                "steam_content_dir": str(content), "steam_upload_script": str(script), "steam_app_id": "480"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(self.c.patch(f"/api/projects/{pid}", headers=H,
                                          json={"steam_app_id": "abc"}).status_code, 400)
            added.append(self._win_build("g9", "9", "1.0.0"))
            added.append(self._win_build("st9", "9", "1.0.0", source="steam", from_build="g9",
                                         steam_build_id="900"))
            # The same build again: refused, with why; forcing it queues.
            r = self.c.post(f"/build/{pid}/steam/g9", headers=H)
            self.assertEqual(r.status_code, 409, r.text)
            self.assertEqual(r.headers.get("x-ubs-ship-guard"), "1")
            self.assertIn("Build 9 is already on Steam", r.json()["detail"])
            self.assertIn("BuildID 900", r.json()["detail"])
            self.assertEqual(self.c.post(f"/build/{pid}/steam/g9", headers=H, json={"force": True}).status_code, 200)
            server.QUEUE.clear()
            added.append(self._win_build("g10", "10", "1.0.1"))
            r = self.c.post(f"/build/{pid}/steam/g10", headers=H)
            self.assertEqual(r.status_code, 200, r.text)
            # …and the queued upload now counts: the same build can't be queued twice.
            r = self.c.post(f"/build/{pid}/steam/g10", headers=H)
            self.assertEqual(r.status_code, 409)
            self.assertIn("queued / uploading now", r.json()["detail"])
            server.QUEUE.clear()

            # With a Web API key, builds Steam knows about (uploaded elsewhere) count too.
            def fake(url, params):
                if "GetAppBetas" in url:
                    return {"response": {"betas": {"public": {"BuildID": 950, "TimeUpdated": 1700000000}}}}
                return {"response": {"builds": {
                    "950": {"BuildID": 950, "Description": "game_windows b12 v1.1.0 abcd1234"},
                    "900": {"BuildID": 900, "Description": "game_windows b9 v1.0.0 00000000"}}}}
            server.STEAM_WEBAPI_KEY = "K"
            server.STEAM_API = server.shipping.SteamWebApi(fetch=fake)
            server.STEAM_STATE.clear()
            r = self.c.post(f"/build/{pid}/steam/g10", headers=H)
            self.assertEqual(r.status_code, 409, r.text)
            self.assertIn("older than build 12", r.json()["detail"])
            self.assertIn("seen on Steam", r.json()["detail"])

            st = self.c.get(f"/api/projects/status?project_id={pid}").json()[pid]
            self.assertEqual(st["version"]["built"]["label"], "1.0.1 (10)")
            ship = st["ship"]
            self.assertEqual((ship["channel"], ship["app_id"], ship["branch"]), ("steam", "480", "public"))
            self.assertEqual(ship["live"]["build_id"], "950")
            self.assertEqual(ship["live"]["label"], "1.1.0 (12)")
            self.assertEqual(ship["latest"]["build_number"], "12")
            self.assertFalse(ship["built_check"]["ok"])

            dbg = self.c.get(f"/api/projects/{pid}/shipping", headers=H).json()
            self.assertEqual(len(dbg["steam"]["builds"]), 2)

            # The guard can be switched off per target.
            self.c.patch(f"/api/projects/{pid}", headers=H, json={"ship_guard": False})
            self.assertEqual(self.c.post(f"/build/{pid}/steam/g10", headers=H).status_code, 200)
        finally:
            server.QUEUE.clear()
            server.STEAM_WEBAPI_KEY, server.STEAM_API = old_key, old_api
            server.STEAM_STATE.clear()
            for b in added:
                server.HISTORY.remove(b)
            self.c.patch(f"/api/projects/{pid}", headers=H, json={
                "steam_content_dir": "", "steam_upload_script": "", "steam_app_id": "", "ship_guard": True})

    def test_testflight_ship_guard(self):
        pid = self.ids["ios"]
        out = TMP / "out-guard-ios"
        (out / "Game.xcarchive").mkdir(parents=True, exist_ok=True)
        b = server.Build(id="i5", project_id=pid, project_name="game_ios", source="phone", deploy=False,
                         platform="ios", state="success", build_number="5", version="2.0")
        d = server.Build(id="d5", project_id=pid, project_name="game_ios", source="distribute", deploy=False,
                         platform="ios", state="success", build_number="5", version="2.0", from_build="i5")
        server.HISTORY.appendleft(b)
        server.HISTORY.appendleft(d)
        try:
            with mock.patch.multiple(server, ASC_KEY_ID="k", ASC_ISSUER_ID="i", ASC_KEY_PATH="/k.p8"), \
                    mock.patch.object(server, "_find_archive", return_value=str(out / "Game.xcarchive")):
                r = self.c.post(f"/build/{pid}/distribute/i5", headers=H)
                self.assertEqual(r.status_code, 409, r.text)
                self.assertIn("already on TestFlight", r.json()["detail"])
                r = self.c.post(f"/build/{pid}/distribute/i5?force=1", headers=H)
                self.assertEqual(r.status_code, 200, r.text)
                st = self.c.get(f"/api/projects/status?project_id={pid}").json()[pid]["ship"]
                self.assertEqual(st["channel"], "testflight")
                self.assertTrue(st["latest"]["pending"])
                # An auto-distribute of a build that wouldn't ship is skipped, with a note in its log.
                self.c.patch(f"/api/projects/{pid}", headers=H, json={"auto_distribute": True})
                server.QUEUE.clear()
                p = server.reg.get(pid)
                g = server.Build(id="g4", project_id=pid, project_name="game_ios", source="gitea", deploy=False,
                                 platform="ios", state="running", build_number="4", version="2.0",
                                 started_at=time.time())
                with mock.patch.object(server, "_find_artifact", return_value=""), \
                        mock.patch.object(server, "prune_outputs"), mock.patch.object(server, "save_history"):
                    server.finalize_build(g, p, 0)
                self.assertEqual(len(server.QUEUE), 0)
                self.assertIn("not auto-distributed: Build 4 is older than build 5", g.log_path.read_text())
        finally:
            server.QUEUE.clear()
            for x in [b, d] + [x for x in server.HISTORY if x.id == "g4"]:
                server.HISTORY.remove(x)
            self.c.patch(f"/api/projects/{pid}", headers=H, json={"auto_distribute": False})

    def test_windows_clients_are_launch_targets_of_windows_targets_only(self):
        win = server.reg.get(self.ids["windows"])
        andr = server.reg.get(self.ids["android"])
        slot = {"id": "win:1", "platform": "windows", "kind": "win-local"}
        self.assertTrue(server.is_compatible(win, slot))
        self.assertFalse(server.is_compatible(andr, slot))
        self.assertEqual(server.allowed_kinds(win), ["win-local"])




@unittest.skipIf(server is None, "server deps missing")
class Wishlist(unittest.TestCase):
    """Device "behind" in commits, retrying missed deploy targets, notifications."""

    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(server.app, headers=H)
        d = HOME / "game_quest"
        (d / "ProjectSettings").mkdir(parents=True)
        (d / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.40f1\n")
        subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
        r = cls.c.post("/api/projects/adopt", headers=H,
                       json={"name": "game_quest", "local_path": str(d), "platform": "android"})
        assert r.status_code == 200, r.text
        cls.pid = r.json()["id"]
        cls.p = server.reg.get(cls.pid)

    def tearDown(self):
        server.QUEUE.clear()
        for b in [b for b in server.HISTORY if b.project_id == self.pid]:
            server.HISTORY.remove(b)

    def build(self, n, sha, state="success", **kw):
        b = server.Build(id=f"b{n}{sha}", project_id=self.pid, project_name="game_quest", source="phone",
                         deploy=True, state=state, build_number=str(n), commit_sha=sha, **kw)
        server.HISTORY.appendleft(b)
        return b

    def test_behind_counts_commits_not_builds(self):
        # Builds 10..14: a rebuild of the installed commit and two builds of one newer commit.
        self.build(10, "aaaa"); self.build(11, "aaaa"); self.build(12, "bbbb")
        self.build(13, "cccc"); self.build(14, "cccc")
        dev = {"id": "Q1", "kind": "quest", "platform": "android"}
        res = server._compare_builds(dev, [self.p], {"installed": True, "build": "10"})
        self.assertEqual(res["status"], "behind")
        self.assertEqual(res["behind"], 4)              # builds
        self.assertEqual(res["behind_commits"], 2)      # bbbb, cccc
        self.assertFalse(res["behind_commits_exact"])   # no git history here: estimated

    def test_recent_success_counts(self):
        self.build(1, "a1", "success"); self.build(2, "a2", "failed"); self.build(3, "a3", "success")
        st = self.c.get(f"/api/projects/status?project_id={self.pid}").json()[self.pid]
        self.assertEqual(st["recent"], {"success": 2, "total": 3})

    def test_missed_targets_get_one_install(self):
        b = self.build(20, "dddd", devices=["Q1", "Q2"])
        b.deployed_to, b.deploy_transports = ["Q1"], ["t1"]
        b.output_dir = str(TMP / "out20"); Path(b.output_dir).mkdir(exist_ok=True)
        (Path(b.output_dir) / "installed.txt").write_text("t1\n")
        b.artifact = str(Path(b.output_dir) / "a.apk"); Path(b.artifact).write_text("x")
        b.log_path.parent.mkdir(parents=True, exist_ok=True)
        devs = {"Q1": {"id": "Q1", "kind": "quest", "platform": "android", "online": True},
                "Q2": {"id": "Q2", "kind": "quest", "platform": "android", "online": True}}

        async def scan(**_kw):
            return None
        with mock.patch.object(server.DEVICES, "get", side_effect=devs.get), \
                mock.patch.object(server.DEVICES, "scan", side_effect=scan), \
                mock.patch.object(server, "is_compatible", return_value=True):
            self.assertEqual(server.missed_targets(b, self.p), ["Q2"])
            import asyncio
            asyncio.run(server.retry_missed_targets(b, self.p))
        q = [x for x in server.QUEUE if x.project_id == self.pid]
        self.assertEqual(len(q), 1)
        self.assertEqual((q[0].source, q[0].devices, q[0].from_build), ("install", ["Q2"], b.id))
        self.assertIn("missed this deploy", b.log_path.read_text())

    def test_merge_endpoints_need_merge_from(self):
        r = self.c.get(f"/api/projects/{self.pid}/merge", headers=H)
        self.assertEqual(r.status_code, 400)
        r = self.c.patch(f"/api/projects/{self.pid}", headers=H,
                         json={"merge_auto_resolve": [{"path": "ProjectSettings/*", "take": "sideways"}]})
        self.assertEqual(r.status_code, 400)
        r = self.c.patch(f"/api/projects/{self.pid}", headers=H,
                         json={"merge_auto_resolve": [{"path": "ProjectSettings/*", "take": "theirs"}]})
        self.assertEqual(r.json()["merge_auto_resolve"], [{"path": "ProjectSettings/*", "take": "theirs"}])

    def test_notify_test_needs_a_channel(self):
        r = self.c.post("/api/notify/test", headers=H)
        self.assertEqual(r.status_code, 400)

    def test_unlock_notifier_sends_once_per_wait(self):
        from app import notify
        sent = []
        waits = [{"key": "k1", "device": "udid", "device_name": "Ken's iPhone", "what": "Game",
                  "build_id": "b1", "deadline": 1120, "started": 1000, "link": "#build=b1", "reason": "Unlock"}]
        n = notify.UnlockNotifier(cfg=lambda: {"notify_url": "https://ntfy.example/t", "public_url": "http://mac:8712"},
                                  waits=lambda: waits, node_name=lambda: "mac")

        async def fake_send(cfg, title, body, link="", urgent=True):
            sent.append((title, body, link)); return []
        import asyncio
        with mock.patch.object(notify, "send", side_effect=fake_send):
            asyncio.run(n.tick(1000)); asyncio.run(n.tick(1002))
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], "Unlock Ken's iPhone (mac)")
            self.assertIn("2:00", sent[0][1])
            self.assertEqual(sent[0][2], "http://mac:8712/#build=b1")
            waits.clear(); asyncio.run(n.tick(1004))
            waits.append({"key": "k1", "build_id": "b2", "deadline": 2000, "link": "#build=b2"})
            asyncio.run(n.tick(1006))
            self.assertEqual(len(sent), 2)

@unittest.skipIf(server is None, "server deps missing")
class CrossMachinePlayback(unittest.TestCase):
    """_merge_peer_timelines: a peer's part of a run, moved onto this clock."""

    def _merge(self, remote, peer_tl, measured=None):
        calls = []

        async def call(node, method, path, body=None, timeout=5.0, auth=True):
            calls.append(path)
            if node == "down":
                raise server.peersmod.PeerError("down: unreachable", 504)
            return json.loads(json.dumps(peer_tl))

        async def clock_offset(node, samples=3):
            return measured

        tl = {"t0": 1000.0, "t1": 1100.0, "live": False, "record_screens": False,
              "entries": [{"idx": 0, "device_name": "Quest", "node": "me", "src_idx": 0}]}
        old = server.PEERS.call, server.PEERS.clock_offset
        server.PEERS.call, server.PEERS.clock_offset = call, clock_offset
        try:
            asyncio.run(server._merge_peer_timelines(tl, remote))
        finally:
            server.PEERS.call, server.PEERS.clock_offset = old
        return tl, calls

    PEER_TL = {"t0": 1010.0, "t1": 1200.0, "live": True, "record_screens": True, "entries": [
        {"idx": 0, "device_name": "PC client", "launched_at": 1012.0, "ended_at": None,
         "recordings": [{"n": 0, "started_at": 1012.5, "ended_at": 1150.0}],
         "markers": [{"t": 1020.0, "t_end": 1021.0, "kind": "error"}],
         "clock": [[1012.0, 0], [1100.0, 5000]]}]}

    def test_peer_entries_are_shifted_and_renumbered(self):
        remote = [{"node": "pc", "name": "PC", "run_id": "r1", "clock": {"offset": 2.0, "rtt": 0.01}}]
        tl, calls = self._merge(remote, self.PEER_TL)
        self.assertEqual(calls, ["/api/launch-runs/r1/timeline"])
        self.assertEqual(len(tl["entries"]), 2)
        e = tl["entries"][1]
        self.assertEqual((e["idx"], e["src_idx"], e["node"], e["node_name"], e["run_id"]), (1000, 0, "pc", "PC", "r1"))
        self.assertEqual(e["launched_at"], 1010.0)            # PC clock 2 s ahead
        self.assertIsNone(e["ended_at"])
        self.assertEqual((e["recordings"][0]["started_at"], e["recordings"][0]["ended_at"]), (1010.5, 1148.0))
        self.assertEqual((e["markers"][0]["t"], e["markers"][0]["t_end"]), (1018.0, 1019.0))
        self.assertEqual(e["clock"], [[1010.0, 0], [1098.0, 5000]])
        self.assertEqual((tl["t0"], tl["t1"]), (1000.0, 1198.0))
        self.assertTrue(tl["live"] and tl["record_screens"])
        self.assertEqual([m["name"] for m in tl["machines"]][1:], ["PC"])
        self.assertNotIn("remote_problems", tl)

    def test_older_run_measures_the_clock_now(self):
        remote = [{"node": "pc", "name": "PC", "run_id": "r1"}]
        tl, _ = self._merge(remote, self.PEER_TL, measured={"offset": -1.0, "rtt": 0.02})
        e = tl["entries"][1]
        self.assertEqual(e["launched_at"], 1013.0)
        self.assertTrue(e["clock_late"])

    def test_unreachable_machine_is_reported_not_fatal(self):
        remote = [{"node": "down", "name": "PC", "run_id": "r1", "clock": {"offset": 0}},
                  {"node": "pc", "name": "Other", "run_id": "", "clock": {"offset": 0}}]   # never started
        tl, _ = self._merge(remote, self.PEER_TL)
        self.assertEqual(len(tl["entries"]), 1)
        self.assertEqual(len(tl["remote_problems"]), 1)
        self.assertIn("PC", tl["remote_problems"][0])


@unittest.skipIf(server is None, "server deps missing")
class AccessGate(unittest.TestCase):
    """Reads need the token too: the header, or the session cookie a browser
    gets once it has shown it. The sign-in page is all a stranger sees."""

    def setUp(self):
        self.anon = TestClient(server.app)

    def test_reads_refused_without_token(self):
        for path in ("/api/projects", "/status", "/api/devices", "/api/builds", "/api/peers", "/api/jobs",
                     "/api/groups", "/api/projects/status", "/api/hostdisk"):
            r = self.anon.get(path)
            self.assertEqual(r.status_code, 401, path)
            self.assertEqual(r.headers.get("X-UBS-Auth"), "session", path)

    def test_public_paths(self):
        self.assertEqual(self.anon.get("/api/server/status").status_code, 200)
        self.assertEqual(self.anon.get("/api/node/info").status_code, 200)
        self.assertEqual(self.anon.get("/api/session").json()["authed"], False)

    def test_index_is_sign_in_page_until_signed_in(self):
        page = self.anon.get("/").text
        self.assertIn("Sign in", page)
        self.assertNotIn("peerProjects", page)       # none of the app
        self.assertEqual(self.anon.post("/api/session", headers={"x-build-token": "nope"}).status_code, 401)
        r = self.anon.post("/api/session", headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertIn(server.SESSION_COOKIE, r.cookies)
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        # Now the cookie alone opens the app and its reads…
        self.assertIn("peerProjects", self.anon.get("/").text)
        self.assertEqual(self.anon.get("/api/projects").status_code, 200)
        # …but never a write: those still want the header.
        self.assertEqual(self.anon.post("/api/builds/delete", json={"ids": []}).status_code, 401)
        self.anon.delete("/api/session")
        self.anon.cookies.clear()
        self.assertEqual(self.anon.get("/api/projects").status_code, 401)

    def test_header_sets_cookie(self):
        r = self.anon.get("/api/projects", headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertIn(server.SESSION_COOKIE, r.cookies)

    def test_changed_token_signs_cookies_out(self):
        self.anon.post("/api/session", headers=H)
        old = server.BUILD_TOKEN
        try:
            server.BUILD_TOKEN = "another"
            self.assertEqual(self.anon.get("/api/projects").status_code, 401)
        finally:
            server.BUILD_TOKEN = old

    def test_setup_mode(self):
        old = server.BUILD_TOKEN
        try:
            server.BUILD_TOKEN = ""
            self.assertIn("window.UBS_SETUP = true", self.anon.get("/").text)
            self.assertEqual(self.anon.get("/api/projects").status_code, 401)
            self.assertEqual(self.anon.get("/api/projects").headers.get("X-UBS-Auth"), "setup")
            self.assertEqual(self.anon.get("/api/settings").status_code, 200)
        finally:
            server.BUILD_TOKEN = old


@unittest.skipIf(server is None, "server deps missing")
class BackgroundDeletes(unittest.TestCase):
    """Trim / delete answer at once; the files go in a job (GET /api/jobs)."""

    def setUp(self):
        self.c = TestClient(server.app, headers=H)
        self.c.__enter__()

    def tearDown(self):
        self.c.__exit__(None, None, None)

    def make(self, bid, state, age):
        out = server.OUTPUT_ROOT / bid
        out.mkdir(parents=True, exist_ok=True)
        (out / "big.bin").write_bytes(b"x" * 1024)
        b = server.Build(id=bid, project_id="pj_bg", project_name="bg", source="phone", deploy=False,
                         state=state, output_dir=str(out))
        b.created_at = time.time() - age
        server.HISTORY.appendleft(b)
        return b, out

    def wait(self, job_id):
        for _ in range(100):
            j = self.c.get(f"/api/jobs/{job_id}").json()
            if j["state"] != "running":
                return j
            time.sleep(0.05)
        self.fail("job never finished")

    def test_trim_runs_as_job(self):
        _, old = self.make("bg_old", "success", 300)
        _, bad = self.make("bg_bad", "failed", 100)
        _, cur = self.make("bg_cur", "success", 10)
        r = self.c.post("/api/builds/delete", json={"keep_current": True, "project_id": "pj_bg", "background": True})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["removed"], 2)
        self.assertEqual(d["job"]["kind"], "trim")
        # Gone from the history straight away…
        ids = {b.id for b in server.HISTORY}
        self.assertNotIn("bg_old", ids); self.assertNotIn("bg_bad", ids); self.assertIn("bg_cur", ids)
        j = self.wait(d["job"]["id"])
        self.assertEqual(j["state"], "success", j)
        self.assertEqual(j["result"]["removed"], 2)
        # …and the files once the job is done.
        self.assertFalse(old.exists()); self.assertFalse(bad.exists()); self.assertTrue(cur.exists())
        self.assertTrue(any(x["id"] == j["id"] for x in self.c.get("/api/jobs").json()["jobs"]))
        server.HISTORY.remove(server.find_build("bg_cur"))

    def test_single_delete_background(self):
        _, out = self.make("bg_one", "success", 5)
        r = self.c.delete("/api/builds/bg_one?background=1")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(server.find_build("bg_one"))
        self.assertEqual(self.wait(r.json()["job"]["id"])["state"], "success")
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
