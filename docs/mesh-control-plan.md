# Mesh control: one page that runs every machine

Goal: any machine's page can see **and change** everything on every paired
machine — target settings, project (group) settings, ⚙ Settings, devices,
onboarding — so you never need to open the other machine's page.

## What's already there (this change)

- **Peer API proxy** — `/api/peers/{node}/api/{path}` (server.py,
  `api_peer_proxy`). Forwards GET / POST / PATCH / DELETE to the paired
  machine with the token saved at pairing. Reads need no local token, changes
  need this machine's token. Allowed families: `PEER_PROXY_PREFIXES =
  ("devices", "virtual")`. Every step below is mostly "add a family to that
  list, then point the existing UI at `devApi()`-style URLs".
- **Devices host dropdown** (ui.py: `DEV_HOST`, `devApi()`,
  `loadRemoteDevices`, `renderDevices`): list / rename / forget, WiFi pair /
  connect, + Sim / Emu (incl. Windows clients) on the other machine.
- **Floating bar + project glance** include paired machines' builds / targets.

## Next steps, in order

### 1. Remote device panel (small)
Tapping a remote device opens that machine's page today. Instead, open the
same device panel here:
- Allow `launch-runs` POST through the proxy (or reuse the existing
  `/api/peers/{node}/launch-runs/*` routes), plus `devices/{id}/apps`,
  `devices/{id}/power`, `devices/{id}/virtual`, `build/{id}/install/{build}`.
  `/build/…` isn't under `/api/`, so either add a second proxy route for
  `build/{id}/install/*` or a dedicated `/api/peers/{node}/install/...`.
- In the UI, `openDevicePanel(id)` reads `devById(id)` and calls
  `/api/devices/…` directly. Give the panel a `DP.node` and route every fetch
  through a `dpApi(path)` like `devApi`. `devInstallProjects` must use the
  peer's projects (`PEER.ov[node].projects`) and their builds
  (`GET /api/builds?project_id=` — add `builds` to the proxy).
- Screenshots already have `/api/peers/{node}/devices/{id}/screenshot`.

### 2. Edit another machine's targets and projects — DONE
Done: the peer section is Project → Branch → Target (`peerSection` /
`peerProjectSection`); target cards have Edit / Duplicate…, projects ⚙ Project /
+ Target. The editors take a context (`LOCAL_CTX` / `peerCtx(node)` in ui.py)
with `projects, groups, inheritable, devices, profiles, platformKinds,
url(path), reload()`. The proxy has `PEER_PROXY_ROUTES` (method + path) for
projects / groups / launch-profiles / settings/keystore, plus PUT. Concurrent
edits: `edited_at` on targets and groups, `if_edited_at` on PATCH → 409.
Also fixed: the overview read `/api/groups` as a list (it's `{"groups": …}`),
so peer targets never had their projects. Not done: the folder browser
(`/api/browse`) for paths on the peer.

Original notes:
- Proxy `projects` and `groups` (GET + PATCH; POST for `groups/{id}/projects`
  = + Target; DELETE for removing a target).
- The editor (`projectCard` → Edit form, `renderGroupPanel`,
  `renderTargetPanel`) is built from a local `Project` record plus local
  globals (`PROJS`, `GROUPS`, `DEVS`, `INHERITABLE`, launch profiles,
  keystore status). Refactor it to take a context object:
  `{node, projects, groups, devices, inheritable, profiles, api(path)}`.
  Local = today's globals; remote = the peer's (fetched on open through the
  proxy, not the 5 s overview).
- On the peer's target card (`peerCard`) add **Edit** and **⚙ Project** that
  open the same editor with the remote context. Saving does `PATCH` through
  the proxy and then `PEERS.forget_cache(node)` (already done by the proxy).
- Secrets stay on their machine: the keystore-password and ASC-key fields
  write to the *peer's* config through its own API, never to this one.
- Folder paths (keystore, Steam content folder, batch file) are paths on the
  peer; the editor should say "on <machine>" next to them. The folder browser
  (`/api/browse`) would need proxying too, with the token.

### 3. ⚙ Settings of another machine (small once 2 is done)
- Proxy `settings` (GET / PUT). The Settings tab is generated from the
  server's schema (`app/settings.py`), so a machine picker at the top that
  swaps the base URL is nearly enough.
- Don't proxy `build_token` changes: a token change re-pairs; keep that on
  the machine itself (or reuse the existing hand-over path).

### 4. Onboard a project on another machine (medium)
- Proxy `projects/clone`, `projects/adopt`, onboarding status/retry, and
  `browse` (token-gated). The + New project form gets a "on machine" select.
- Unity version detection, clone progress and retries already run on the
  machine that owns the project; the UI only needs to poll through the proxy.
- Nice: "+ Target on <other machine>" from a local project — the same repo
  URL, cloned there, with the platform that machine can build (e.g. Windows
  on the PC for an iOS project on the Mac). `host_block` already says which
  machine can build what; offer the machines whose `build_platforms` include
  the platform.

### 5. Optional: true mesh, not hub-and-spoke
Right now every page talks only to its own server, which forwards one hop.
That's fine for 2–3 machines. If it grows: each server could publish its
paired list so pages can reach machines two hops away, but pairing every
machine with every other is simpler and is what discovery already nudges you
to do.

## Risks / decisions to make
- **Concurrent edits:** two pages editing the same target. Done:
  `edited_at` + `if_edited_at` → 409 (step 2).
- **Token scope:** the proxy uses the token saved at pairing, i.e. full
  control of the peer from any browser that has *this* machine's token.
  That's the intent ("full control"), but worth stating in the README.
- **Allow-list, not a blanket proxy:** keep `PEER_PROXY_PREFIXES` explicit so
  new endpoints don't become remotely reachable by accident.
