"""
Other build machines ("peers"): the Mac and the PC see each other's builds.

Every server is an equal peer. Each keeps its own projects; pairing lets one
server's page show the other's targets and devices, start or cancel their
builds, and read their launch runs (logs, videos). For anything else the page
links to the other machine's own page.

How they find each other
  Each server advertises itself on the LAN over mDNS / Bonjour as
  `_ubsbuild._tcp` with its machine id, name and OS, and browses for the others
  (the `zeroconf` package; without it, discovery is off and machines are added
  by address). macOS can block Bonjour for launchd services (Local Network
  privacy), so discovery may only work in one direction. That is enough:

How they pair
  Pairing needs the other machine's access token. Pairing from A to B sends
  B a "hello" signed with B's token that carries A's own token, so B pairs
  back with A in the same step. Either side can start it, and once paired, all
  traffic is plain unicast HTTP. Forgetting a machine forgets it on both sides.
  If a server's token changes, it sends a new hello to each paired machine.

What is stored
  peers.json next to the project registry: this machine's id and, per paired
  machine, its name, address and token. It holds secrets (tokens), so it is
  written owner-only where the OS supports that.

The browser only ever talks to its own server, which forwards to the peer with
the token it has saved for it (see the /api/peers routes in server.py).
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

SERVICE_TYPE = "_ubsbuild._tcp.local."
API_VERSION = 1
DEFAULT_PORT = 8712
OVERVIEW_TTL_S = 2.0        # several open pages share one fetch per peer
DISCOVERY_STALE_S = 600     # a machine not heard of for this long drops off the "found" list
DEVICES_TIMEOUT_S = 15.0    # a peer's device scan (adb mdns + devices) can take ~10 s
# What the device picker needs of a peer's devices (ids are that machine's own).
DEVICE_KEYS = ("id", "name", "platform", "kind", "kind_label", "online", "state",
               "model", "os_version", "virtual", "booted", "connection", "last_seen")


class PeerError(Exception):
    """A peer request that failed in a way the user should read."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def normalize_address(addr: str, default_port: int = DEFAULT_PORT) -> str:
    """'pc', 'pc:8712', 'http://192.168.1.20:8712/' -> 'http://host:port'."""
    a = (addr or "").strip()
    if not a:
        raise ValueError("enter the other machine's address, like 192.168.1.20 or pc.local:8712")
    if "://" not in a:
        a = "http://" + a
    u = urllib.parse.urlsplit(a)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(f"not an address: {addr}")
    host = u.hostname
    if ":" in host:                         # IPv6 literal
        host = f"[{host}]"
    try:
        port = u.port or default_port
    except ValueError:
        raise ValueError(f"bad port in {addr}")
    return f"{u.scheme}://{host}:{port}"


def url_for(host: str, port: int) -> str:
    try:
        if ipaddress.ip_address(host).version == 6:
            host = f"[{host}]"
    except ValueError:
        pass
    return f"http://{host}:{int(port)}"


def lan_ipv4s() -> list[str]:
    """This machine's IPv4 addresses that other machines could reach."""
    out: list[str] = []
    try:
        import ifaddr                       # comes with zeroconf
        for ad in ifaddr.get_adapters():
            for ip in ad.ips:
                if isinstance(ip.ip, str):
                    out.append(ip.ip)
    except Exception:
        try:
            out = [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            out = []
    keep = []
    for a in out:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
            continue
        if a not in keep:
            keep.append(a)
    return keep


def _http(method: str, url: str, token: str = "", body: Any = None, timeout: float = 5.0) -> tuple[int, Any]:
    """Blocking JSON request (run it in a thread). Returns (status, parsed body).
    Network failures raise PeerError; HTTP errors come back as their status."""
    data = None
    headers = {"accept": "application/json"}
    if token:
        headers["x-build-token"] = token
    if body is not None:
        data = json.dumps(body).encode()
        headers["content-type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    # LAN only: never route a peer request through an HTTP proxy from the environment.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            raw = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        raw = e.read() if hasattr(e, "read") else b""
        status = e.code
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        raise PeerError(f"can't reach it ({reason})", 504)
    try:
        parsed = json.loads(raw) if raw else {}
    except ValueError:
        parsed = {"detail": raw[:200].decode(errors="replace")}
    return status, parsed


def _open(method: str, url: str, token: str = "", headers: Optional[dict] = None, timeout: float = 10.0):
    """Blocking request whose body the caller reads itself (run it in a thread):
    logs, videos, event streams. Returns the open response (an HTTP error is
    returned too; .getcode() and .headers work on both). Network failures raise PeerError."""
    h = dict(headers or {})
    if token:
        h["x-build-token"] = token
    req = urllib.request.Request(url, method=method, headers=h)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        return e
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        raise PeerError(f"can't reach it ({reason})", 504)


def _detail(body: Any, status: int) -> str:
    if isinstance(body, dict) and body.get("detail"):
        d = body["detail"]
        return d if isinstance(d, str) else json.dumps(d)
    return f"HTTP {status}"


class PeerHub:
    """Paired machines, machines found on the LAN, and requests to them."""

    def __init__(self, path: Path, *, name: Callable[[], str], port: Callable[[], int],
                 os_name: str, platforms: Callable[[], list], token: Callable[[], str]):
        self.path = Path(path)
        self._name, self._port, self._token, self._platforms = name, port, token, platforms
        self.os_name = os_name
        self.node_id = ""
        self.peers: dict[str, dict] = {}         # node id -> {name, url, token, os, paired_at}
        self.found: dict[str, dict] = {}         # node id -> {name, url, os, seen_at}
        self.health: dict[str, dict] = {}        # node id -> {online, error, checked_at}
        self._cache: dict[str, tuple[float, dict]] = {}
        self._inflight: dict[str, asyncio.Future] = {}
        self._zc = None
        self._browser = None
        self._info = None
        self.discovery = "off"                   # off | on | unavailable: <why>
        self._load()

    # ---- storage --------------------------------------------------------- #
    def _load(self) -> None:
        data = {}
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            print(f"[peers] couldn't read {self.path}: {e!r}; starting with no paired machines", flush=True)
        self.node_id = str(data.get("node_id") or "")
        self.peers = {k: dict(v) for k, v in (data.get("peers") or {}).items() if isinstance(v, dict)}
        if not self.node_id:
            self.node_id = uuid.uuid4().hex[:12]
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"node_id": self.node_id, "peers": self.peers}, indent=2))
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    # ---- who we are ------------------------------------------------------ #
    @property
    def name(self) -> str:
        return (self._name() or socket.gethostname().split(".")[0] or "build machine").strip()

    def info(self) -> dict:
        return {"service": "unity-build-server", "api": API_VERSION, "node_id": self.node_id,
                "name": self.name, "os": self.os_name, "port": self._port(),
                "build_platforms": list(self._platforms()),
                # Wall clock, so a paired machine can measure the offset between
                # the two clocks and line up logs and videos (cross-machine playback).
                "time": time.time()}

    # ---- the list the page shows ----------------------------------------- #
    def listing(self) -> dict:
        now = time.time()
        paired = []
        for pid, p in self.peers.items():
            h = self.health.get(pid, {})
            paired.append({"node_id": pid, "name": p.get("name") or pid, "url": p.get("url", ""),
                           "os": p.get("os", ""), "paired_at": p.get("paired_at"),
                           "online": h.get("online"), "error": h.get("error", ""),
                           "checked_at": h.get("checked_at"),
                           "found_on_lan": pid in self.found})
        found = [{"node_id": fid, "name": f.get("name") or fid, "url": f.get("url", ""), "os": f.get("os", "")}
                 for fid, f in self.found.items()
                 if fid not in self.peers and fid != self.node_id and now - f.get("seen_at", 0) < DISCOVERY_STALE_S]
        return {"self": self.info(), "discovery": self.discovery,
                "paired": sorted(paired, key=lambda x: x["name"].lower()),
                "found": sorted(found, key=lambda x: x["name"].lower())}

    def get(self, node_id: str) -> dict:
        p = self.peers.get(node_id)
        if not p:
            raise PeerError("no paired machine with that id", 404)
        return p

    # ---- requests to a peer ---------------------------------------------- #
    async def call(self, node_id: str, method: str, path: str, body: Any = None,
                   timeout: float = 5.0, auth: bool = True) -> Any:
        """Request to a paired machine; returns its JSON, or raises PeerError
        with a sentence for the user."""
        p = self.get(node_id)
        name = p.get("name") or node_id
        try:
            status, data = await asyncio.to_thread(
                _http, method, p["url"] + path, p.get("token", "") if auth else "", body, timeout)
        except PeerError as e:
            self._mark(node_id, False, f"{name}: {e}")
            raise PeerError(f"{name}: {e}", e.status)
        if status == 401:
            self._mark(node_id, True, f"{name} no longer accepts the token saved for it; pair again")
            raise PeerError(f"{name} no longer accepts the token saved for it. Pair the machines again "
                            f"(Settings → Other build machines).", 502)
        self._mark(node_id, True, "")
        if status >= 400:
            # The peer's own message (no such project, can't build that here…).
            raise PeerError(f"{name}: {_detail(data, status)}", status if status < 500 else 502)
        return data

    async def open(self, node_id: str, path: str, headers: Optional[dict] = None, timeout: float = 10.0):
        """GET from a paired machine for a body to pass on as it comes (logs,
        videos, event streams). Returns the open response (2xx, 206, 304);
        the caller reads and closes it. Errors raise PeerError like call()."""
        p = self.get(node_id)
        name = p.get("name") or node_id
        try:
            resp = await asyncio.to_thread(_open, "GET", p["url"] + path, p.get("token", ""), headers, timeout)
        except PeerError as e:
            self._mark(node_id, False, f"{name}: {e}")
            raise PeerError(f"{name}: {e}", e.status)
        status = resp.getcode()
        if status < 400:
            self._mark(node_id, True, "")
            return resp
        try:
            raw = await asyncio.to_thread(resp.read, 65536)
        except OSError:
            raw = b""
        finally:
            resp.close()
        if status == 401:
            self._mark(node_id, True, f"{name} no longer accepts the token saved for it; pair again")
            raise PeerError(f"{name} no longer accepts the token saved for it. Pair the machines again "
                            f"(Settings → Other build machines).", 502)
        self._mark(node_id, True, "")
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = {"detail": raw[:200].decode(errors="replace")}
        raise PeerError(f"{name}: {_detail(body, status)}", status if status < 500 else 502)

    def _mark(self, node_id: str, online: bool, error: str) -> None:
        self.health[node_id] = {"online": online, "error": error, "checked_at": time.time()}

    async def overview(self, node_id: str) -> dict:
        """The peer's targets, their build status, and its running / queued
        builds, in one answer. Shared by every page open within OVERVIEW_TTL_S."""
        hit = self._cache.get(node_id)
        if hit and time.time() - hit[0] < OVERVIEW_TTL_S:
            return hit[1]
        fut = self._inflight.get(node_id)
        if fut:
            return await asyncio.shield(fut)
        fut = asyncio.get_running_loop().create_future()
        self._inflight[node_id] = fut
        try:
            res = await self._fetch_overview(node_id)
            self._cache[node_id] = (time.time(), res)
            fut.set_result(res)
            return res
        except BaseException as e:
            fut.set_exception(e)
            fut.exception()                     # retrieved: no "never retrieved" warning
            raise
        finally:
            self._inflight.pop(node_id, None)

    async def _fetch_overview(self, node_id: str) -> dict:
        p = self.get(node_id)
        out = {"node_id": node_id, "name": p.get("name") or node_id, "url": p.get("url", ""),
               "os": p.get("os", ""), "online": False, "error": "", "projects": [], "groups": [],
               "current": None, "queued": [], "waits": [], "now": None, "devices": [], "devices_error": "",
               "launch_profiles": [],
               "fetched_at": time.time()}

        async def devices():
            # A device scan (adb, devicectl) can be slow or fail on its own;
            # that mustn't make the whole machine look offline.
            try:
                return await self.call(node_id, "GET", "/api/devices", timeout=DEVICES_TIMEOUT_S)
            except PeerError as e:
                return e
        async def profiles():
            # Its launch profiles, so a plan here can copy one. Optional: a
            # failure here leaves the list empty rather than the machine offline.
            try:
                return await self.call(node_id, "GET", "/api/launch-profiles")
            except PeerError as e:
                return e
        try:
            info, projs, status, live, groups, devs, lps = await asyncio.gather(
                self.call(node_id, "GET", "/api/node/info", auth=False),
                self.call(node_id, "GET", "/api/projects"),
                self.call(node_id, "GET", "/api/projects/status"),
                self.call(node_id, "GET", "/status"),
                self.call(node_id, "GET", "/api/groups"),
                devices(),
                profiles(),
            )
        except PeerError as e:
            out["error"] = str(e)
            out["online"] = e.status not in (504,)
            return out
        out["online"] = True
        # Keep the saved name / OS in step with the machine (renamed in its Settings).
        if isinstance(info, dict) and info.get("node_id") == node_id:
            changed = False
            for k in ("name", "os"):
                if info.get(k) and p.get(k) != info[k]:
                    p[k] = info[k]; changed = True
            if changed:
                self._save()
            out["name"], out["os"] = p.get("name", out["name"]), p.get("os", "")
            out["build_platforms"] = info.get("build_platforms", [])
        status = status if isinstance(status, dict) else {}
        keep = ("id", "name", "platform", "branch", "group", "channel", "onboard_state",
                "host_block", "merge_from", "auto_build", "repo_url",
                "target_kinds", "deploy_devices")
        for pr in projs if isinstance(projs, list) else []:
            d = {k: pr.get(k) for k in keep}
            d["status"] = status.get(pr.get("id"))
            out["projects"].append(d)
        # /api/groups answers {"groups": [...], "inheritable": [...]}.
        if isinstance(groups, dict):
            groups = groups.get("groups")
        out["groups"] = [{"id": g.get("id"), "name": g.get("name"), "repo_url": g.get("repo_url")}
                         for g in (groups if isinstance(groups, list) else []) if isinstance(g, dict)]
        live = live if isinstance(live, dict) else {}
        out["current"] = live.get("current")
        out["queued"] = live.get("queued") or []
        # Its unlock countdowns, so this machine's page shows them too. Their
        # times are on its clock; "now" lets the page convert.
        out["waits"] = [w for w in (live.get("waits") or []) if isinstance(w, dict)]
        out["now"] = live.get("now")
        if isinstance(lps, dict):
            out["launch_profiles"] = [
                {"name": str(x.get("name") or ""), "args": str(x.get("args") or ""),
                 "keep_awake_minutes": x.get("keep_awake_minutes") or 0}
                for x in lps.get("profiles") or [] if isinstance(x, dict) and x.get("name")]
        if isinstance(devs, PeerError):
            out["devices_error"] = str(devs)
        elif isinstance(devs, dict):
            out["devices"] = [{k: d.get(k) for k in DEVICE_KEYS if k in d}
                              for d in devs.get("devices") or [] if isinstance(d, dict) and d.get("id")]
            if devs.get("errors"):
                out["devices_error"] = "; ".join(str(x) for x in devs["errors"])[:500]
        return out

    async def clock_offset(self, node_id: str, samples: int = 3) -> dict:
        """How far the peer's wall clock is ahead of this one, in seconds
        (their time - ours), for lining up its logs and videos with ours.
        Of a few round trips the quickest is kept: its mid-point is the best
        guess of when the peer read its clock. Raises PeerError."""
        best = None
        for _ in range(max(1, samples)):
            t0 = time.time()
            info = await self.call(node_id, "GET", "/api/node/info", auth=False, timeout=5)
            t1 = time.time()
            their = info.get("time") if isinstance(info, dict) else None
            if not isinstance(their, (int, float)):
                raise PeerError(f"{self.get(node_id).get('name') or node_id} doesn't report its clock "
                                f"(update it)", 502)
            rtt = t1 - t0
            if best is None or rtt < best["rtt"]:
                best = {"offset": round(their - (t0 + t1) / 2, 4), "rtt": round(rtt, 4), "measured_at": t1}
        return best

    def forget_cache(self, node_id: str) -> None:
        self._cache.pop(node_id, None)

    # ---- pairing --------------------------------------------------------- #
    def _hello_body(self) -> dict:
        return {**self.info(), "token": self._token()}

    async def pair(self, address: str = "", node_id: str = "", token: str = "") -> dict:
        """Pair with a machine found on the LAN (node_id) or typed in (address).
        token = that machine's access token; empty tries this server's own (the
        usual case: both machines share one token)."""
        my_token = self._token()
        if not my_token:
            raise PeerError("Set this server's access token first (Settings → Access).", 400)
        if node_id and not address:
            f = self.found.get(node_id) or self.peers.get(node_id)
            if not f:
                raise PeerError("That machine isn't on the network any more. Add it by address.", 404)
            url = f["url"]
        else:
            try:
                url = normalize_address(address)
            except ValueError as e:
                raise PeerError(str(e), 400)
        try:
            status, info = await asyncio.to_thread(_http, "GET", url + "/api/node/info", "", None, 5.0)
        except PeerError as e:
            raise PeerError(f"{url}: {e}. Is the server running there, and is its port open in the "
                            f"firewall?", e.status)
        if status == 404 or not isinstance(info, dict) or info.get("service") != "unity-build-server":
            raise PeerError(f"{url} isn't a build server, or runs an older version without pairing. "
                            f"Upgrade it and try again.", 400)
        if info.get("node_id") == self.node_id:
            raise PeerError("That address is this server.", 400)
        if int(info.get("api") or 0) != API_VERSION:
            raise PeerError(f"{info.get('name') or url} speaks a different version of the pairing "
                            f"protocol ({info.get('api')}, this one {API_VERSION}). Upgrade both.", 400)
        their_token = token or my_token
        try:
            status, ack = await asyncio.to_thread(_http, "POST", url + "/api/peers/hello", their_token,
                                                  self._hello_body(), 8.0)
        except PeerError as e:
            raise PeerError(f"{info.get('name') or url}: {e}", e.status)
        if status == 401:
            raise PeerError(f"{info.get('name') or url} didn't accept that token. Enter the access token "
                            f"from its Settings → Access." if token else
                            f"{info.get('name') or url} uses a different access token from this server. "
                            f"Enter its token.", 400)
        if status >= 400:
            raise PeerError(f"{info.get('name') or url}: {_detail(ack, status)}", 502)
        pid = info["node_id"]
        self.peers[pid] = {"name": info.get("name") or pid, "url": url, "token": their_token,
                           "os": info.get("os", ""), "paired_at": time.time()}
        self._save()
        self._mark(pid, True, "")
        self.forget_cache(pid)
        return {"node_id": pid, "name": self.peers[pid]["name"], "url": url,
                "paired_back": bool(isinstance(ack, dict) and ack.get("paired"))}

    def accept_hello(self, body: dict, client_host: str) -> dict:
        """The other half of pair(): a machine that holds our token introduces
        itself and hands over its own. Its address is where the request came
        from, on the port it says it listens on."""
        pid = str(body.get("node_id") or "")
        tok = str(body.get("token") or "")
        if not pid or not tok:
            raise PeerError("hello without a machine id or token", 400)
        if pid == self.node_id:
            raise PeerError("That's this server.", 400)
        try:
            port = int(body.get("port") or DEFAULT_PORT)
        except (TypeError, ValueError):
            raise PeerError("bad port", 400)
        old = self.peers.get(pid, {})
        url = url_for(client_host, port) if client_host else old.get("url", "")
        self.peers[pid] = {"name": str(body.get("name") or pid)[:80], "url": url, "token": tok,
                           "os": str(body.get("os") or "")[:20],
                           "paired_at": old.get("paired_at") or time.time()}
        self._save()
        self._mark(pid, True, "")
        self.forget_cache(pid)
        print(f"[peers] paired with {self.peers[pid]['name']} at {url}", flush=True)
        return {"paired": True, **self.info()}

    async def forget(self, node_id: str, tell_peer: bool = True) -> dict:
        p = self.get(node_id)
        told = False
        if tell_peer:
            try:
                await asyncio.to_thread(_http, "POST", p["url"] + "/api/peers/bye", p.get("token", ""),
                                        {"node_id": self.node_id}, 4.0)
                told = True
            except PeerError:
                pass
        self.peers.pop(node_id, None)
        self.health.pop(node_id, None)
        self.forget_cache(node_id)
        self._save()
        return {"forgotten": node_id, "told_peer": told}

    def accept_bye(self, node_id: str) -> dict:
        gone = self.peers.pop(node_id, None) is not None
        self.health.pop(node_id, None)
        self.forget_cache(node_id)
        if gone:
            self._save()
        return {"forgotten": gone}

    async def announce_token(self) -> list[str]:
        """After this server's token changes: give each paired machine the new
        one (signed with the token we hold for it). Returns the names that
        couldn't be told."""
        missed = []
        for pid, p in list(self.peers.items()):
            try:
                st, _ = await asyncio.to_thread(_http, "POST", p["url"] + "/api/peers/hello",
                                                p.get("token", ""), self._hello_body(), 5.0)
                if st >= 400:
                    missed.append(p.get("name") or pid)
            except PeerError:
                missed.append(p.get("name") or pid)
        return missed

    # ---- LAN discovery (mDNS) -------------------------------------------- #
    async def start_discovery(self, enabled: bool = True) -> None:
        if not enabled:
            self.discovery = "off"
            return
        try:
            from zeroconf import IPVersion, ServiceStateChange
            from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf
        except ImportError:
            self.discovery = "unavailable: the zeroconf package isn't installed (pip install zeroconf)"
            print(f"[peers] discovery {self.discovery}", flush=True)
            return
        addrs = lan_ipv4s()
        if not addrs:
            self.discovery = "unavailable: no LAN address"
            return
        try:
            self._zc = AsyncZeroconf(ip_version=IPVersion.V4Only)
            label = "".join(c if c.isalnum() or c in "-_ " else "-" for c in self.name)[:40] or "ubs"
            self._info = AsyncServiceInfo(
                SERVICE_TYPE, f"{label} {self.node_id}.{SERVICE_TYPE}",
                addresses=[socket.inet_aton(a) for a in addrs], port=self._port(),
                properties={"node_id": self.node_id, "name": self.name, "os": self.os_name,
                            "api": str(API_VERSION)},
                server=f"ubs-{self.node_id}.local.")
            await self._zc.async_register_service(self._info, allow_name_change=True)

            def on_change(zeroconf, service_type, name, state_change):
                if state_change is ServiceStateChange.Removed:
                    return              # keep it listed until it goes stale; it may be a blip
                asyncio.ensure_future(self._resolve(service_type, name))

            self._browser = AsyncServiceBrowser(self._zc.zeroconf, [SERVICE_TYPE], handlers=[on_change])
            self.discovery = "on"
            print(f"[peers] advertising {self.name} ({self.node_id}) on {', '.join(addrs)}:{self._port()}",
                  flush=True)
        except Exception as e:                   # multicast blocked, port in use…
            self.discovery = f"unavailable: {e}"
            print(f"[peers] discovery {self.discovery}", flush=True)
            await self.stop_discovery()

    async def _resolve(self, service_type: str, name: str) -> None:
        from zeroconf import IPVersion
        from zeroconf.asyncio import AsyncServiceInfo
        if not self._zc:
            return
        info = AsyncServiceInfo(service_type, name)
        try:
            if not await info.async_request(self._zc.zeroconf, 3000):
                return
        except Exception:
            return
        props = {k.decode(errors="replace"): (v or b"").decode(errors="replace")
                 for k, v in (info.properties or {}).items()}
        pid = props.get("node_id", "")
        if not pid or pid == self.node_id:
            return
        addrs = info.parsed_addresses(IPVersion.V4Only)
        if not addrs or not info.port:
            return
        self.note_found(pid, props.get("name", ""), props.get("os", ""), addrs, info.port)

    def note_found(self, pid: str, name: str, os_name: str, addrs: list, port: int) -> None:
        """A machine answered on the LAN. Also follows a paired machine whose
        address changed (DHCP), so its link keeps working."""
        prev = self.found.get(pid) or self.peers.get(pid) or {}
        # Keep the address we already use if it's still one of its addresses.
        cur = prev.get("url", "")
        url = next((url_for(a, port) for a in addrs if url_for(a, port) == cur), url_for(addrs[0], port))
        self.found[pid] = {"name": name or pid, "os": os_name, "url": url, "seen_at": time.time()}
        p = self.peers.get(pid)
        if p and p.get("url") != url:
            print(f"[peers] {p.get('name')} moved: {p.get('url')} -> {url}", flush=True)
            p["url"] = url
            self.forget_cache(pid)
            self._save()

    async def stop_discovery(self) -> None:
        try:
            if self._browser:
                await self._browser.async_cancel()
            if self._zc:
                if self._info:
                    await self._zc.async_unregister_service(self._info)
                await self._zc.async_close()
        except Exception:
            pass
        self._browser = self._zc = self._info = None
