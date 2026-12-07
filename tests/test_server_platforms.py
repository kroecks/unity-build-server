"""
Server rules for the Windows (desktop) platform: which machine may build a
target, and that a Windows build is a download, never a device install.

    python3 -m unittest discover -s tests -v

Runs the real FastAPI app against a throwaway config and project folders.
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
        cls.c = TestClient(server.app)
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

    def test_windows_clients_are_launch_targets_of_windows_targets_only(self):
        win = server.reg.get(self.ids["windows"])
        andr = server.reg.get(self.ids["android"])
        slot = {"id": "win:1", "platform": "windows", "kind": "win-local"}
        self.assertTrue(server.is_compatible(win, slot))
        self.assertFalse(server.is_compatible(andr, slot))
        self.assertEqual(server.allowed_kinds(win), ["win-local"])


if __name__ == "__main__":
    unittest.main()
