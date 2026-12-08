"""
Other build machines (app/peers.py): pairing, the overview, and build /
cancel on a paired machine.

    python3 -m unittest tests.test_peers -v

TwoServers starts two real servers (uvicorn, free ports, discovery off) with
different tokens and pairs them by address, so the HTTP between them is real.
UBS_TEST_MDNS=1 also runs the LAN discovery test (needs multicast).
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import peers                                       # noqa: E402


def _hub(tmp: Path, name="a", token="tok", port=8712) -> peers.PeerHub:
    return peers.PeerHub(tmp / "peers.json", name=lambda: name, port=lambda: port, os_name="linux",
                         platforms=lambda: ["android"], token=lambda: token)


class Addresses(unittest.TestCase):
    def test_forms(self):
        n = peers.normalize_address
        self.assertEqual(n("192.168.1.20"), "http://192.168.1.20:8712")
        self.assertEqual(n("pc.local:9000"), "http://pc.local:9000")
        self.assertEqual(n(" http://pc:8712/ "), "http://pc:8712")
        self.assertEqual(n("https://pc"), "https://pc:8712")
        self.assertEqual(n("[fe80::1]:8712"), "http://[fe80::1]:8712")

    def test_bad(self):
        for a in ("", "   ", "ftp://pc", "http://", "pc:notaport"):
            with self.assertRaises(ValueError, msg=a):
                peers.normalize_address(a)

    def test_url_for(self):
        self.assertEqual(peers.url_for("10.0.0.2", 8712), "http://10.0.0.2:8712")
        self.assertEqual(peers.url_for("::1", 8712), "http://[::1]:8712")


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ubs-peers-"))

    def test_machine_id_is_stable(self):
        a = _hub(self.tmp)
        self.assertTrue(a.node_id)
        self.assertEqual(_hub(self.tmp).node_id, a.node_id)

    def test_hello_pairs_from_the_callers_address(self):
        a = _hub(self.tmp)
        r = a.accept_hello({"node_id": "pc1", "name": "PC", "os": "windows", "port": 8800, "token": "t2"}, "10.0.0.9")
        self.assertTrue(r["paired"])
        self.assertEqual(a.peers["pc1"]["url"], "http://10.0.0.9:8800")
        self.assertEqual(a.peers["pc1"]["token"], "t2")
        # Persisted, owner-only where the OS has modes.
        saved = json.loads((self.tmp / "peers.json").read_text())
        self.assertEqual(saved["peers"]["pc1"]["token"], "t2")
        if os.name == "posix":
            self.assertEqual((self.tmp / "peers.json").stat().st_mode & 0o777, 0o600)

    def test_hello_needs_id_and_token_and_isnt_self(self):
        a = _hub(self.tmp)
        for body in ({"token": "x"}, {"node_id": "pc1"}, {"node_id": a.node_id, "token": "x"}):
            with self.assertRaises(peers.PeerError):
                a.accept_hello(body, "10.0.0.9")

    def test_listing_never_shows_tokens(self):
        a = _hub(self.tmp)
        a.accept_hello({"node_id": "pc1", "name": "PC", "port": 8800, "token": "secret-token"}, "10.0.0.9")
        a.note_found("mac2", "Mac", "macos", ["10.0.0.3"], 8712)
        L = a.listing()
        self.assertNotIn("secret-token", json.dumps(L))
        self.assertEqual([p["name"] for p in L["paired"]], ["PC"])
        self.assertEqual([f["name"] for f in L["found"]], ["Mac"])

    def test_found_machine_that_is_paired_isnt_listed_twice_and_follows_its_address(self):
        a = _hub(self.tmp)
        a.accept_hello({"node_id": "pc1", "name": "PC", "port": 8800, "token": "t"}, "10.0.0.9")
        a.note_found("pc1", "PC", "windows", ["10.0.0.50"], 8800)       # DHCP gave it a new address
        self.assertEqual(a.listing()["found"], [])
        self.assertEqual(a.peers["pc1"]["url"], "http://10.0.0.50:8800")
        # Keeps the current address while it's still one of the machine's addresses.
        a.note_found("pc1", "PC", "windows", ["10.0.0.7", "10.0.0.50"], 8800)
        self.assertEqual(a.peers["pc1"]["url"], "http://10.0.0.50:8800")

    def test_self_is_never_found(self):
        a = _hub(self.tmp)
        a.note_found(a.node_id, "me", "linux", ["10.0.0.1"], 8712)
        self.assertEqual(a.listing()["found"], [])

    def test_bye(self):
        a = _hub(self.tmp)
        a.accept_hello({"node_id": "pc1", "name": "PC", "port": 8800, "token": "t"}, "10.0.0.9")
        self.assertTrue(a.accept_bye("pc1")["forgotten"])
        self.assertFalse(a.accept_bye("pc1")["forgotten"])
        self.assertEqual(_hub(self.tmp).peers, {})

    def test_a_corrupt_file_starts_empty(self):
        (self.tmp / "peers.json").write_text("{nope")
        a = _hub(self.tmp)
        self.assertEqual(a.peers, {})
        self.assertTrue(a.node_id)

    def test_unreachable_peer_is_an_answer_not_an_error(self):
        a = _hub(self.tmp)
        a.peers["gone"] = {"name": "Gone", "url": "http://127.0.0.1:9", "token": "t"}
        ov = asyncio.run(a.overview("gone"))
        self.assertFalse(ov["online"])
        self.assertIn("Gone", ov["error"])
        self.assertFalse(a.health["gone"]["online"])

    def test_pair_needs_this_servers_token(self):
        a = _hub(self.tmp, token="")
        with self.assertRaises(peers.PeerError) as cm:
            asyncio.run(a.pair(address="127.0.0.1:9"))
        self.assertIn("access token", str(cm.exception))


def _free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    return port


# The running test servers ({"url": {name: url}, "tok": {name: token}}), so a
# request that names no token reads as that server's own (reads need it too).
_SERVERS: dict = {}


def _req(method, url, token=None, body=None):
    if token is None:
        token = next((_SERVERS["tok"][n] for n, u in _SERVERS.get("url", {}).items()
                      if url.startswith(u)), "")
    data = json.dumps(body).encode() if body is not None else None
    h = {"content-type": "application/json"}
    if token:
        h["x-build-token"] = token
    r = urllib.request.Request(url, data=data, method=method, headers=h)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


try:
    import uvicorn                                          # noqa: F401
    import fastapi                                          # noqa: F401
    HAVE_SERVER = True
except ImportError:                                         # pragma: no cover
    HAVE_SERVER = False


@unittest.skipUnless(HAVE_SERVER, "server deps missing")
class TwoServers(unittest.TestCase):
    """Two real servers, "mac" and "pc", with different tokens."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ubs-two-"))
        cls.procs, cls.logs, cls.url, cls.tok, cls.pid = [], [], {}, {"mac": "tokMac", "pc": "tokPc"}, {}
        for name in ("mac", "pc"):
            root = cls.tmp / name
            (root / "config").mkdir(parents=True)
            cfg = {k: str(root / k) for k in ("log_dir", "builds_root", "output_root",
                                              "ios_sim_device_set", "android_emulator_sdk")}
            adb = "/nonexistent/adb"
            # A deploy that takes a while (a launch run's entry stays "deploying"),
            # so a cross-machine run can be stopped / extended while it goes.
            script = root / "scripts" / "build.sh"
            script.parent.mkdir()
            script.write_text("#!/bin/bash\nsleep 60\n")
            os.chmod(script, 0o755)
            if name == "pc":
                # The PC has one Quest (tests/fake_adb.py), for cross-machine launches.
                adb = str(root / "adb")
                Path(adb).write_text(f"#!/bin/sh\nexec {sys.executable} {ROOT / 'tests' / 'fake_adb.py'} \"$@\"\n")
                os.chmod(adb, 0o755)
            cfg.update(registry_path=str(root / "config" / "projects.json"), browse_root=str(root),
                       build_token=cls.tok[name], adb_path=adb, node_name=name,
                       build_script=str(script))
            (root / "config.json").write_text(json.dumps(cfg))
            port = _free_port()
            env = dict(os.environ, UBS_CONFIG=str(root / "config.json"), UBS_NO_DISCOVERY="1",
                       NO_PROXY="*", no_proxy="*", FAKE_ADB_LOG=str(root / "adb.log"),
                       FAKE_ADB_STATE=str(root / "adb.state.json"))
            log = open(root / "server.log", "w")
            cls.logs.append(log)
            cls.procs.append(subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1", "--port", str(port)],
                cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT))
            cls.url[name] = f"http://127.0.0.1:{port}"
            _SERVERS.update(url=cls.url, tok=cls.tok)
        for name in ("mac", "pc"):
            for _ in range(150):
                try:
                    st, info = _req("GET", cls.url[name] + "/api/node/info")
                    if st == 200:
                        cls.pid[name] = info["node_id"]
                        break
                except Exception:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError(f"{name} didn't start: " + (cls.tmp / name / "server.log").read_text()[-2000:])
        # A target on the PC: an adopted folder (Android builds on every OS).
        d = cls.tmp / "pc" / "game"
        (d / "ProjectSettings").mkdir(parents=True)
        (d / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.40f1\n")
        subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
        st, p = _req("POST", cls.url["pc"] + "/api/projects/adopt", cls.tok["pc"],
                     {"name": "PcGame", "local_path": str(d), "platform": "android"})
        assert st == 200, p
        cls.project = p["id"]

    @classmethod
    def tearDownClass(cls):
        for p in cls.procs:
            p.terminate()
        for p in cls.procs:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
        for f in cls.logs:
            f.close()

    def mac(self, method, path, body=None, token=None):
        return _req(method, self.url["mac"] + path, self.tok["mac"] if token is None else token, body)

    def pair(self):
        return self.mac("POST", "/api/peers/pair", {"address": self.url["pc"], "token": self.tok["pc"]})

    def test_1_pairing_errors(self):
        st, r = self.mac("POST", "/api/peers/pair", {"address": self.url["pc"]})
        self.assertEqual(st, 400)
        self.assertIn("different access token", r["detail"])
        st, r = self.mac("POST", "/api/peers/pair", {"address": self.url["pc"], "token": "wrong"})
        self.assertEqual(st, 400)
        self.assertIn("didn't accept that token", r["detail"])
        st, r = self.mac("POST", "/api/peers/pair", {"address": self.url["mac"]})
        self.assertEqual(st, 400)
        self.assertIn("this server", r["detail"])
        st, _ = self.mac("POST", "/api/peers/pair", {"address": self.url["pc"], "token": self.tok["pc"]}, token="")
        self.assertEqual(st, 401)

    def test_2_pairing_is_both_ways(self):
        st, r = self.pair()
        self.assertEqual(st, 200, r)
        self.assertEqual(r["name"], "pc")
        self.assertTrue(r["paired_back"])
        st, L = _req("GET", self.url["pc"] + "/api/peers")
        self.assertEqual([p["node_id"] for p in L["paired"]], [self.pid["mac"]])

    def test_3_overview_build_and_cancel(self):
        self.pair()
        pc = self.pid["pc"]
        st, ov = _req("GET", f"{self.url['mac']}/api/peers/{pc}/overview")
        self.assertEqual(st, 200)
        self.assertTrue(ov["online"], ov)
        self.assertEqual([p["name"] for p in ov["projects"]], ["PcGame"])
        self.assertIn("status", ov["projects"][0])
        self.assertIn("recent", ov["projects"][0]["status"])      # X / Y successful builds
        self.assertEqual(ov["waits"], [])                         # its unlock countdowns
        self.assertIsNotNone(ov["now"])
        # Build needs this server's token, not the peer's.
        st, _ = self.mac("POST", f"/api/peers/{pc}/build/{self.project}", {}, token="")
        self.assertEqual(st, 401)
        st, r = self.mac("POST", f"/api/peers/{pc}/build/nope", {})
        self.assertEqual(st, 404)
        self.assertIn("pc:", r["detail"])
        st, b = self.mac("POST", f"/api/peers/{pc}/build/{self.project}?deploy=false", {})
        self.assertEqual(st, 200, b)
        self.assertEqual(b["project_id"], self.project)
        self.assertFalse(b["deploy"])
        # It's the PC's build: cancel it from the Mac (running or still queued).
        st, r = self.mac("POST", f"/api/peers/{pc}/cancel/{b['id']}")
        if st == 404:                       # already over (no Unity here): nothing to cancel
            self.assertIn("not running or queued", r["detail"])
        else:
            self.assertEqual(st, 200, r)

    def test_3b_devices_through_the_paired_machine(self):
        """The Devices section's host dropdown: the PC's devices, read and
        renamed from the Mac's page, through the Mac."""
        self.pair()
        pc = self.pid["pc"]
        st, r = _req("GET", f"{self.url['mac']}/api/peers/{pc}/api/devices?refresh=1")
        self.assertEqual(st, 200, r)
        quest = next(d for d in r["devices"] if d.get("kind") == "quest")
        # Changes need the Mac's token.
        st, _ = self.mac("PATCH", f"/api/peers/{pc}/api/devices/{quest['id']}", {"name": "Lab Quest"}, token="")
        self.assertEqual(st, 401)
        st, r = self.mac("PATCH", f"/api/peers/{pc}/api/devices/{quest['id']}", {"name": "Lab Quest"})
        self.assertEqual(st, 200, r)
        st, r = _req("GET", self.url["pc"] + "/api/devices")
        self.assertEqual(next(d for d in r["devices"] if d["id"] == quest["id"])["name"], "Lab Quest")
        self.mac("PATCH", f"/api/peers/{pc}/api/devices/{quest['id']}", {"name": quest["name"]})   # later tests use its name
        # What it can create (simulators / emulators / Windows clients) comes through too.
        st, r = _req("GET", f"{self.url['mac']}/api/peers/{pc}/api/virtual")
        self.assertEqual(st, 200, r)
        self.assertIn("windows", r["options"])
        # Only the listed families / routes pass.
        for method, path in (("POST", "settings"), ("GET", "settings"), ("PUT", "settings"),
                             ("POST", "projects/clone"), ("POST", "projects/adopt"),
                             ("POST", "projects/x/merge"), ("PUT", "launch-profiles"),
                             ("DELETE", "groups/x"), ("GET", "config-files")):
            st, _ = self.mac(method, f"/api/peers/{pc}/api/{path}", {} if method != "GET" else None)
            self.assertEqual(st, 404, (method, path))

    def test_3c_edit_targets_and_projects_through_the_paired_machine(self):
        """The Builds tab's editor on a paired machine's section: its targets
        and projects (groups), read and saved through the Mac."""
        self.pair()
        pc, base = self.pid["pc"], f"/api/peers/{self.pid['pc']}/api"
        # A project (group) on the PC: an adopted clone with a remote.
        d = self.tmp / "pc" / "grouped"
        (d / "ProjectSettings").mkdir(parents=True)
        (d / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 2022.3.40f1\n")
        subprocess.run(["git", "init", "-q", "-b", "main", str(d)], check=True)
        subprocess.run(["git", "-C", str(d), "remote", "add", "origin", "http://git.example/team/grouped.git"], check=True)
        st, t = _req("POST", self.url["pc"] + "/api/projects/adopt", self.tok["pc"],
                     {"name": "Grouped", "local_path": str(d), "platform": "android"})
        self.assertEqual(st, 200, t)
        self.assertTrue(t["group"], t)
        # Reads need no token here.
        st, projs = _req("GET", f"{self.url['mac']}{base}/projects")
        self.assertEqual(st, 200, projs)
        t = next(x for x in projs if x["id"] == t["id"])
        st, gr = _req("GET", f"{self.url['mac']}{base}/groups")
        self.assertEqual(st, 200, gr)
        self.assertIn(t["group"], [g["id"] for g in gr["groups"]])
        self.assertTrue(gr["inheritable"])
        # The overview names its projects, so the Builds tab can nest targets under them.
        st, ov = _req("GET", f"{self.url['mac']}/api/peers/{pc}/overview")
        self.assertIn(t["group"], [g["id"] for g in ov["groups"]])
        st, _ = _req("GET", f"{self.url['mac']}{base}/launch-profiles")
        self.assertEqual(st, 200)
        # Changes need the Mac's token, and land on the PC.
        st, _ = self.mac("PATCH", f"{base}/projects/{t['id']}", {"scripting_defines": "A"}, token="")
        self.assertEqual(st, 401)
        st, r = self.mac("PATCH", f"{base}/projects/{t['id']}",
                         {"scripting_defines": "PC_DEV", "if_edited_at": t["edited_at"]})
        self.assertEqual(st, 200, r)
        self.assertGreater(r["edited_at"], 0)
        st, r2 = _req("GET", self.url["pc"] + "/api/projects")
        self.assertEqual(next(x for x in r2 if x["id"] == t["id"])["scripting_defines"], "PC_DEV")
        # A second editor that opened before that save is refused, not overwritten.
        st, r3 = self.mac("PATCH", f"{base}/projects/{t['id']}",
                          {"scripting_defines": "STALE", "if_edited_at": t["edited_at"]})
        self.assertEqual(st, 409, r3)
        self.assertIn("changed elsewhere", r3["detail"])
        # ⚙ Project, with the same check.
        g = next(x for x in gr["groups"] if x["id"] == t["group"])
        st, g2 = self.mac("PATCH", f"{base}/groups/{g['id']}",
                          {"debug_defines": "CHEATS", "if_edited_at": g.get("edited_at", 0)})
        self.assertEqual(st, 200, g2)
        self.assertEqual(g2["debug_defines"], "CHEATS")
        st, _ = self.mac("PATCH", f"{base}/groups/{g['id']}",
                         {"debug_defines": "X", "if_edited_at": g.get("edited_at", 0)})
        self.assertEqual(st, 409)
        # Keystore status reads are token-gated here too (it is on the PC).
        st, _ = _req("GET", f"{self.url['mac']}{base}/settings/keystore?path=x", "")
        self.assertEqual(st, 401)
        st, ks = self.mac("GET", f"{base}/settings/keystore?path=x")
        self.assertEqual(st, 200, ks)
        # Remove the target through the Mac.
        st, _ = self.mac("DELETE", f"{base}/projects/{t['id']}")
        self.assertEqual(st, 200)
        st, r2 = _req("GET", self.url["pc"] + "/api/projects")
        self.assertNotIn(t["id"], [x["id"] for x in r2])

    def test_4_new_token_is_handed_over(self):
        self.pair()
        st, _ = _req("PUT", self.url["pc"] + "/api/settings", self.tok["pc"], {"build_token": {"set": "tokPc2"}})
        self.assertEqual(st, 200)
        type(self).tok["pc"] = "tokPc2"
        for _ in range(50):                 # the hello is sent in the background
            st, ov = _req("GET", f"{self.url['mac']}/api/peers/{self.pid['pc']}/overview")
            if ov.get("online") and not ov.get("error"):
                break
            time.sleep(0.2)
        st, ov = _req("GET", f"{self.url['mac']}/api/peers/{self.pid['pc']}/overview")
        self.assertTrue(ov["online"] and not ov["error"], ov)

    def _pc_run(self) -> str:
        """A finished run on the PC, written the way LaunchRuns keeps it: one
        device with a device log and a screen-recording segment."""
        run_id = "ab12cd34ef56"
        d = self.tmp / "pc" / "log_dir" / "runs" / run_id
        d.mkdir(parents=True, exist_ok=True)
        t = time.time() - 60
        (d / "run.json").write_text(json.dumps({
            "id": run_id, "name": "PC clients", "state": "done", "origin": "launch",
            "started_at": t, "finished_at": t + 30, "settings": {"record_screens": True},
            "entries": [{"idx": 0, "device": "win:1", "device_name": "pc · client 1", "kind": "windows",
                         "platform": "windows", "state": "ended", "project_id": self.project,
                         "launched_at": t + 1, "ended_at": t + 30,
                         "recordings": [{"n": 0, "file": "dev00-rec00.mp4", "started_at": t + 1,
                                         "ended_at": t + 30, "complete": True}]}]}))
        (d / "dev00-device.log").write_text("".join(f"line {i} [UBS] hello\n" for i in range(1000)))
        (d / "dev00-rec00.mp4").write_bytes(bytes(range(256)) * 400)     # 102400 bytes
        return run_id

    def _raw(self, path, headers=None):
        r = urllib.request.Request(self.url["mac"] + path, headers={"x-build-token": self.tok["mac"], **(headers or {})})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(r, timeout=20) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_6_peer_devices_in_overview(self):
        self.pair()
        st, ov = _req("GET", f"{self.url['mac']}/api/peers/{self.pid['pc']}/overview")
        self.assertEqual(st, 200)
        self.assertTrue(ov["online"], ov)
        self.assertIsInstance(ov["devices"], list)
        self.assertIn("devices_error", ov)
        st, info = _req("GET", self.url["pc"] + "/api/node/info")
        self.assertLess(abs(info["time"] - time.time()), 5)

    def test_7_peer_run_logs_and_video_through_this_server(self):
        self.pair()
        run_id, pc = self._pc_run(), self.pid["pc"]
        base = f"/api/peers/{pc}/launch-runs"
        st, L = _req("GET", self.url["mac"] + base)
        self.assertEqual(st, 200, L)
        self.assertIn(run_id, [r["id"] for r in L["recent"]])
        st, run = _req("GET", f"{self.url['mac']}{base}/{run_id}")
        self.assertEqual(st, 200, run)
        self.assertEqual(run["entries"][0]["device"], "win:1")
        st, tl = _req("GET", f"{self.url['mac']}{base}/{run_id}/timeline")
        self.assertEqual(st, 200, tl)
        self.assertEqual(len(tl["entries"][0]["recordings"]), 1)
        # Unknown run: the peer's 404 comes back as a 404 naming the machine.
        st, r = _req("GET", f"{self.url['mac']}{base}/000000000000")
        self.assertEqual(st, 404)
        self.assertIn("pc:", r["detail"])

        # Logs: the tail, a filter, and the download.
        st, h, b = self._raw(f"{base}/{run_id}/logs/0/raw")
        self.assertEqual(st, 200)
        self.assertTrue(h["content-type"].startswith("text/plain"))
        self.assertEqual(b.count(b"\n"), 1000)
        st, h, b = self._raw(f"{base}/{run_id}/logs/0/raw?show=line%20999")
        self.assertIn(b"1 of 1000 lines match", b)
        st, h, b = self._raw(f"{base}/{run_id}/logs/0/raw?download=1")
        self.assertIn("attachment", h.get("content-disposition", ""))
        # Live tail of a finished run: everything, then "done".
        st, h, b = self._raw(f"{base}/{run_id}/logs/0", {"last-event-id": "0"})
        self.assertEqual(st, 200)
        self.assertTrue(h["content-type"].startswith("text/event-stream"))
        self.assertIn(b"data: line 999 [UBS] hello", b)
        self.assertTrue(b.rstrip().endswith(b"data: done"))

        # Video: whole, and a byte range (what a player asks for to seek).
        st, h, b = self._raw(f"{base}/{run_id}/recordings/0/0")
        self.assertEqual((st, len(b), h["content-type"]), (200, 102400, "video/mp4"))
        st, h, b = self._raw(f"{base}/{run_id}/recordings/0/0", {"range": "bytes=1000-1999"})
        self.assertEqual(st, 206)
        self.assertEqual(h["content-range"], "bytes 1000-1999/102400")
        self.assertEqual(b, (bytes(range(256)) * 400)[1000:2000])
        st, h, b = self._raw(f"{base}/{run_id}/recordings/0/9")
        self.assertEqual(st, 404)

        st, h, b = self._raw(f"{base}/{run_id}/zip")
        self.assertEqual(st, 200)
        self.assertEqual(b[:2], b"PK")

    def test_7b_reads_need_the_token(self):
        # Without it, nothing about the machine or its peers is readable…
        for path in ("/api/peers", "/api/projects", f"/api/peers/{self.pid['pc']}/overview"):
            st, _ = _req("GET", self.url["mac"] + path, "")
            self.assertEqual(st, 401, path)
        # …except who it is, which pairing reads first.
        st, info = _req("GET", self.url["mac"] + "/api/node/info", "")
        self.assertEqual(st, 200)

    def test_8_peer_runs_of_an_unpaired_or_offline_machine(self):
        st, r = _req("GET", f"{self.url['mac']}/api/peers/nosuchpeer/launch-runs")
        self.assertEqual(st, 404)
        st, _, _ = self._raw("/api/peers/nosuchpeer/launch-runs/ab12cd34ef56/recordings/0/0")
        self.assertEqual(st, 404)

    def _wait(self, side, path, cond, secs=40):
        r = None
        for _ in range(int(secs / 0.5)):
            st, r = _req("GET", self.url[side] + path)
            if st == 200 and cond(r):
                return r
            time.sleep(0.5)
        self.fail(f"timed out waiting on {side} {path}: {json.dumps(r)[:800]}")

    def _quest(self) -> str:
        st, d = _req("GET", self.url["pc"] + "/api/devices?refresh=1")
        return next(x["id"] for x in d["devices"] if x["kind"] == "quest")

    def test_80_cross_machine_plan_resolve_and_save(self):
        self.pair()
        pc, quest = self.pid["pc"], self._quest()
        plan = {"name": "Mixed", "install": False, "entries": [
            {"device": "no-such-mac-device", "project_id": "nope"},
            {"node": pc, "device": quest, "project_id": self.project, "args": "-host"},
            {"node": pc, "device": "win:9", "project_id": self.project}]}
        st, r = self.mac("POST", "/api/launch-plans/resolve", {"plan": plan})
        self.assertEqual(st, 200, r)
        got = [(e.get("node", ""), e["device"], e["state"]) for e in r["entries"]]
        self.assertEqual(got, [("", "no-such-mac-device", "skipped"), (pc, quest, "pending"),
                               (pc, "win:9", "skipped")])
        self.assertEqual(r["entries"][1]["node_name"], "pc")
        self.assertEqual(r["entries"][1]["device_name"], "Quest 3")
        # The same device id on two machines is two entries.
        st, r = self.mac("POST", "/api/launch-plans/resolve", {"plan": {"entries": [
            {"node": pc, "device": "win:1", "project_id": self.project},
            {"device": "win:1", "project_id": "x"}]}})
        self.assertEqual(st, 200, r)
        # This machine's own id means this machine.
        st, r = self.mac("POST", "/api/launch-plans/resolve", {"plan": {"entries": [
            {"node": self.pid["mac"], "device": "x", "project_id": "y"}]}})
        self.assertNotIn("node", r["entries"][0])
        # Saved on the machine that made it; only paired machines' devices.
        st, r = self.mac("POST", "/api/launch-plans", {"name": "Bad", "entries": [
            {"node": "notpaired", "device": quest, "project_id": self.project}]})
        self.assertEqual(st, 400)
        self.assertIn("isn't paired", r["detail"])
        st, saved = self.mac("POST", "/api/launch-plans", {"name": "Cross", "install": False, "entries": plan["entries"][1:2]})
        self.assertEqual(st, 200, saved)
        self.assertEqual(saved["entries"][0]["node"], pc)
        # The PC's Launch tab can list the Mac's plans through its own server.
        st, L = _req("GET", f"{self.url['pc']}/api/peers/{self.pid['mac']}/launch-plans")
        self.assertIn("Cross", [p["name"] for p in L["plans"]])
        self.mac("DELETE", f"/api/launch-plans/{saved['id']}")

    def test_81_cross_machine_run_start_extend_stop(self):
        self.pair()
        pc, quest = self.pid["pc"], self._quest()
        plan = {"name": "Host on PC", "install": False, "timeout_minutes": 10, "entries": [
            {"node": pc, "device": quest, "project_id": self.project, "args": "-host"}]}
        st, run = self.mac("POST", "/api/launch-runs", {"plan": plan})
        self.assertEqual(st, 200, run)
        self.assertEqual(run["entries"], [])
        rem = run["remote"][0]
        self.assertEqual((rem["node"], rem["name"]), (pc, "pc"))
        self.assertTrue(rem["run_id"])
        # On the PC it's an ordinary run, marked as started by the Mac.
        st, prun = _req("GET", f"{self.url['pc']}/api/launch-runs/{rem['run_id']}")
        self.assertEqual(prun["origin"], "peer")
        self.assertEqual(prun["parent"], {"node_id": self.pid["mac"], "name": "mac", "run_id": run["id"]})
        self.assertEqual(prun["entries"][0]["args"], "-host")
        self.assertNotIn("node", prun["entries"][0])
        # The Mac follows it.
        self._wait("mac", f"/api/launch-runs/{run['id']}",
                   lambda r: r["remote"][0]["entries"][0]["state"] == "deploying")
        # +15 min reaches the PC's run too.
        before = prun["deadline"]
        st, r = self.mac("POST", f"/api/launch-runs/{run['id']}/extend", {"minutes": 15})
        self.assertEqual(st, 200, r)
        self.assertNotIn("remote_problems", r)
        st, prun = _req("GET", f"{self.url['pc']}/api/launch-runs/{rem['run_id']}")
        self.assertAlmostEqual(prun["deadline"] - before, 15 * 60, delta=5)
        # Stop on the Mac stops the PC's part, and the Mac's card shows how it ended.
        st, r = self.mac("POST", f"/api/launch-runs/{run['id']}/stop")
        self.assertEqual(st, 200, r)
        prun = self._wait("pc", f"/api/launch-runs/{rem['run_id']}", lambda r: r["state"] == "done")
        self.assertIn("(on mac)", prun["stop_reason"])
        done = self._wait("mac", f"/api/launch-runs/{run['id']}", lambda r: r["state"] == "done")
        self.assertEqual(done["remote"][0]["state"], "done")
        self.assertEqual(done["remote"][0]["entries"][0]["state"], "stopped")

    def test_82_cross_machine_run_ends_when_the_peers_part_ends(self):
        self.pair()
        pc, quest = self.pid["pc"], self._quest()
        st, run = self.mac("POST", "/api/launch-runs", {"plan": {"name": "PC only", "install": False, "entries": [
            {"node": pc, "device": quest, "project_id": self.project}]}})
        self.assertEqual(st, 200, run)
        rid = run["remote"][0]["run_id"]
        # Stopped on the PC itself (or every app there exited): the Mac's run ends too.
        st, _ = self.mac("POST", f"/api/peers/{pc}/launch-runs/{rid}/stop")
        self.assertEqual(st, 200)
        done = self._wait("mac", f"/api/launch-runs/{run['id']}", lambda r: r["state"] == "done")
        self.assertEqual(done["stop_reason"], "all apps exited")

    def test_83_nothing_to_launch_anywhere(self):
        self.pair()
        st, r = self.mac("POST", "/api/launch-runs", {"plan": {"name": "None", "entries": [
            {"node": self.pid["pc"], "device": "nope", "project_id": self.project}]}})
        self.assertEqual(st, 400, r)
        self.assertIn("nothing to launch", r["detail"])
        self.assertIn("pc: unknown device 'nope'", r["detail"])
        self.assertNotIn("pc: pc:", r["detail"])
        # A peer run can't reach out to a third machine.
        st, r = _req("POST", self.url["pc"] + "/api/launch-runs", self.tok["pc"], {
            "plan": {"entries": [{"node": "elsewhere", "device": "x", "project_id": "y"}]},
            "parent": {"node_id": self.pid["mac"], "run_id": "r"}})
        self.assertEqual(st, 400)

    def test_84_copy_a_peers_launch_profile(self):
        self.pair()
        pc = self.pid["pc"]
        st, _ = _req("PUT", self.url["pc"] + "/api/launch-profiles", self.tok["pc"], {"profiles": [
            {"name": "host", "args": "-host -port 7777", "keep_awake_minutes": 5},
            {"name": "client", "args": "-client"}]})
        self.assertEqual(st, 200)
        # The Mac has its own "host" (different args) and the same "client".
        st, _ = self.mac("PUT", "/api/launch-profiles", {"profiles": [
            {"name": "host", "args": "-mine"}, {"name": "client", "args": "-client"}]})
        self.assertEqual(st, 200)
        # The overview lists the PC's profiles (after its cache expires).
        for _ in range(60):
            st, ov = _req("GET", f"{self.url['mac']}/api/peers/{pc}/overview")
            if any(x["name"] == "host" for x in ov.get("launch_profiles", [])):
                break
            time.sleep(0.5)
        self.assertIn({"name": "host", "args": "-host -port 7777", "keep_awake_minutes": 5}, ov["launch_profiles"])
        # Same name, different args: copied under a new name, remembering where from.
        st, r = self.mac("POST", "/api/launch-profiles/import", {"node_id": pc, "name": "host"})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["created"])
        lp = r["profile"]
        self.assertEqual((lp["name"], lp["args"], lp["keep_awake_minutes"]), ("host (pc)", "-host -port 7777", 5))
        self.assertEqual((lp["source"]["node_id"], lp["source"]["node"], lp["source"]["name"]), (pc, "pc", "host"))
        # Again: the same copy, even after it changed on the PC (updating is the page's call).
        _req("PUT", self.url["pc"] + "/api/launch-profiles", self.tok["pc"], {"profiles": [
            {"name": "host", "args": "-host -port 8888"}, {"name": "client", "args": "-client"}]})
        st, r = self.mac("POST", "/api/launch-profiles/import", {"node_id": pc, "name": "host"})
        self.assertFalse(r["created"])
        self.assertEqual((r["profile"]["name"], r["profile"]["args"]), ("host (pc)", "-host -port 7777"))
        # Same name and args: the existing profile, now with its source.
        st, r = self.mac("POST", "/api/launch-profiles/import", {"node_id": pc, "name": "client"})
        self.assertFalse(r["created"])
        self.assertEqual(r["profile"]["name"], "client")
        self.assertEqual(r["profile"]["source"]["node_id"], pc)
        # Saving the whole list from the page keeps the sources.
        st, mine = self.mac("GET", "/api/launch-profiles")
        st, r = self.mac("PUT", "/api/launch-profiles", {"profiles": mine["profiles"]})
        self.assertEqual(st, 200, r)
        self.assertEqual({x["name"]: (x.get("source") or {}).get("name") for x in r["profiles"]},
                         {"host": None, "client": "client", "host (pc)": "host"})
        # Unknown profile / unpaired machine.
        st, r = self.mac("POST", "/api/launch-profiles/import", {"node_id": pc, "name": "nope"})
        self.assertEqual(st, 404, r)
        st, r = self.mac("POST", "/api/launch-profiles/import", {"node_id": "nobody", "name": "host"})
        self.assertEqual(st, 404, r)
        self.mac("PUT", "/api/launch-profiles", {"profiles": []})
        _req("PUT", self.url["pc"] + "/api/launch-profiles", self.tok["pc"], {"profiles": []})

    def test_85_cross_machine_playback_timeline(self):
        self.pair()
        pc, quest = self.pid["pc"], self._quest()
        st, run = self.mac("POST", "/api/launch-runs", {"plan": {"name": "Playback", "install": False, "entries": [
            {"node": pc, "device": quest, "project_id": self.project, "args": "-client"}]}})
        self.assertEqual(st, 200, run)
        rem = run["remote"][0]
        # The clocks' offset was measured when it started (same host here: ~0).
        self.assertLess(abs(rem["clock"]["offset"]), 1.0)
        self.assertGreaterEqual(rem["clock"]["rtt"], 0)
        st, tl = self.mac("GET", f"/api/launch-runs/{run['id']}/timeline")
        self.assertEqual(st, 200, tl)
        self.assertEqual(len(tl["entries"]), 1)
        e = tl["entries"][0]
        self.assertEqual((e["node"], e["run_id"], e["src_idx"], e["node_name"]), (pc, rem["run_id"], 0, "pc"))
        self.assertEqual([m["node"] for m in tl["machines"]], [self.pid["mac"], pc])
        # The PC's device screen through the Mac (an error from the fake device passes through, not a 500).
        st, _ = self.mac("GET", f"/api/peers/{pc}/devices/{quest}/screenshot")
        self.assertNotEqual(st, 500)
        self.mac("POST", f"/api/launch-runs/{run['id']}/stop")
        self._wait("mac", f"/api/launch-runs/{run['id']}", lambda r: r["state"] == "done")

    def test_99_forget_is_both_ways(self):
        self.pair()
        st, r = self.mac("DELETE", f"/api/peers/{self.pid['pc']}")
        self.assertEqual(st, 200)
        self.assertTrue(r["told_peer"])
        for side in ("mac", "pc"):
            st, L = _req("GET", self.url[side] + "/api/peers")
            self.assertEqual(L["paired"], [], side)


@unittest.skipUnless(os.environ.get("UBS_TEST_MDNS") == "1", "set UBS_TEST_MDNS=1 (needs LAN multicast)")
class Discovery(unittest.TestCase):
    def test_two_hubs_find_each_other(self):
        tmp = Path(tempfile.mkdtemp(prefix="ubs-mdns-"))
        a, b = _hub(tmp / "a", "alpha", port=18001), _hub(tmp / "b", "beta", port=18002)

        async def go():
            await a.start_discovery(); await b.start_discovery()
            try:
                for _ in range(50):
                    if a.listing()["found"] and b.listing()["found"]:
                        break
                    await asyncio.sleep(0.2)
                return a.listing()["found"], b.listing()["found"]
            finally:
                await a.stop_discovery(); await b.stop_discovery()
        fa, fb = asyncio.run(go())
        self.assertEqual([f["name"] for f in fa], ["beta"])
        self.assertEqual([f["name"] for f in fb], ["alpha"])
        self.assertTrue(fa[0]["url"].endswith(":18002"))


if __name__ == "__main__":
    unittest.main()
