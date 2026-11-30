# Unity build machine (Mac mini) — multi-project

A FastAPI service that turns a Mac mini into a Unity iOS build box for **several
projects**, triggered from your phone on the LAN or from Gitea push webhooks.
The service manages projects itself — you onboard through the web UI, and it
clones the repo, detects the Unity version, and installs the build entry point.
No hand-edited scripts per project.

## How onboarding works

Open the UI, tap **+ Onboard a project**, and pick one of two ways:

1. **Clone from Gitea** (recommended): paste a name and the repo URL
   (`http://terronas:3000/etc/game.git`). The service clones it under
   `builds_root`, reads `ProjectSettings/ProjectVersion.txt` to detect the Unity
   version, and writes `Assets/Editor/BuildScript.cs` into the project.
   The project is registered in `projects.json` as soon as the download
   starts and the clone runs in the background, so you can close or reload the
   page; the card shows live progress. If the service restarts mid-clone, it
   resumes on startup. A failed clone stays listed with its error and a
   **Retry** button, which picks up from what's already downloaded. Onboarding
   with the same name and URL as a clone already under `builds_root` reuses
   that clone instead of failing with "destination not empty".
2. **Browse the Mac**: a folder picker that walks the *mini's* filesystem
   (under `browse_root`) for a project you've already cloned. Folders that are
   Unity projects are marked ●. Select one, give it a name, onboard.

Then tap **Edit** on the project card and fill the three things the service
can't infer: **Apple Team ID**, **Bundle ID**, and optionally which **devices**
it deploys to (see [Devices](#devices); none = build/archive only). These are
saved by the service in `config/projects.json` — still no script editing.

> Why no native folder dialog? The UI is a web page shown on your phone; a
> browser can't open a macOS file dialog on the mini. The "Browse the Mac" tab
> is the equivalent — the server lists its own real directories, so you still
> get a working picker, just rendered in the page.

## Triggers

- **Phone button**: tap Build on a project card. Installs to each of the
  project's default targets that is online; otherwise archives. **Build to…**
  picks the devices for just this run.
- **Gitea webhook**: on push, the service matches the payload's repo URL to a
  project and builds it. Webhook builds deploy to the default targets only if
  you tick "Deploy to the default targets on git push" (off by default).
- **Install** on a finished build opens a device picker and re-pushes the
  artifact to the devices you tick, without rebuilding.

### Deploy logs (on by default)

Whenever a build or Install puts the app on devices, its log is saved. build.sh
installs but doesn't launch (`UBS_SKIP_LAUNCH=1`) and writes the devices it
installed to into `installed.txt`; right after the build the server launches the
app on those devices as a Launch-tab run (install off, logs on, apps left running,
the target's launch profile / args applied — on iOS too). The run ends when
the app exits, when the device disconnects (Android: unreachable for 90 s; iOS:
the console closes), or after `deploy_log_minutes` (default 120; **+15 min** /
**■ Stop** on the Launch tab work as usual). The next deploy to the same device
retires the previous deploy's run. The build's log notes the run id, and the
run links back to its build.

If a target is already in a Launch-tab run, that build launches the old way
without a saved log (the log says so). `"deploy_capture_logs": false` turns the
whole thing off.

## Project status (on each card)

Each project card shows, at a glance:
- **Last build** and **last success** — tap either to open its log (links are
  `#build=<id>`, so they can be bookmarked/shared); ⤓ downloads the artifact.
- **Last deploy log** — the device log of the newest time this project was put
  on a device (a build/Install deploy, or a Launch-tab run): one 📜 link per
  device (`#run=<id>&dev=<n>`, opens it on the Launch tab), its size, and
  whether it's still **● logging** (also shown on the collapsed card). ⤓
  downloads every log of that run.
- **origin/<branch>** tip, and for auto-sync projects (`merge_from`) whether the
  parent's tip is already in the branch's history (**in sync**) or how many of
  its commits aren't merged yet.
- **Up to date / N commits not built** — commits on origin (branch + parent)
  missing from the last *successful* build. Merge commits are ignored, so a
  branch you re-synced by hand (same content, different sha) counts as up to date.
- **Last push** — the last Gitea webhook received for the project. If origin has
  newer commits than the last webhook, the card says the hook may have failed
  and offers **Build now**.
- A warning when the clone on the mini has local commits that aren't on origin
  (the next build's `reset --hard` would discard them).

Remote tips come from `git ls-remote`; missing objects are fetched into
`refs/ubs-status/*` (never `origin/*`), skipped while that project is building.
Results are cached for `repo_status_ttl_s` (default 120 s); ↻ check forces one.
API: `GET /api/projects/status[?refresh=1]`, `GET /api/builds/{id}`.

## Devices

The **Devices** panel lists every phone, tablet and headset the mini can see,
scanned live (polled every 15 s, ↻ Scan to force):

| Kind | Found via | Id |
|------|-----------|----|
| Quest | `adb devices -l` + `adb mdns services` (manufacturer "Oculus") | `ro.serialno` |
| Android | same, any other maker | `ro.serialno` |
| iPhone / iPad | `xcrun devicectl list devices` | hardware UDID |

Ids are stable across USB/WiFi and port changes, so a headset keeps its
nickname (✎) and stays a project's default target when it's offline. Known
devices live in `devices.json` next to the project registry (`devices_path`
in config.json to override).

Per project (Edit):
- **Device kinds** — what the project may install onto. Tick only *Quest* on a
  Quest project and it can never land on an Android phone (the server rejects
  it, even via the API); iOS projects choose iPhone and/or iPad.
- **Default deploy targets** — one or more devices; Build / webhook deploys
  install to each one that's online and skip (and log) the rest.

**Device panel** (click a device): install any compatible project's build with
a launch profile, and power controls for Android / Quest:
- **Wake** — screen on + dismiss a swipe lock screen (a PIN / pattern can't be
  dismissed over adb; use swipe or none on farm devices). Every Android launch
  after an install does this too, since an app started behind the lock screen
  stays paused (black screen).
- **Stay awake** for 15 min … 8 h, or until Idle — phones: Android's "Stay awake
  while charging"; Quest: the proximity override ("act as worn"). The server
  keeps the hold in `device_power.json` (`device_power_path`), re-applies it
  every 30 s, and turns it off when it ends — a device that's offline then is
  released when it's next seen. Builds leave held devices' keep-awake alone.
- **Idle** — end the hold and turn the screen off.

iOS has no host-side wake / unlock / keep-awake: use no passcode and
Auto-Lock → Never on devices that live on a cable.

**Quest over WiFi, no cable:** on the headset, Settings → System → Developer →
Wireless debugging → *Pair device with pairing code*, then enter the address and
code under Devices → **+ WiFi device** → Pair. Pair once; afterwards every scan
finds it over mDNS and reconnects, even after a reboot (the connect port
changes; the device id doesn't). Headsets in legacy `adb tcpip 5555` mode can be
added with **Connect** instead; that mode resets on reboot and needs USB again.
Keep a cable handy for first-time setup and when Meta OS updates break wireless
debugging.

API: `GET /api/devices[?refresh=1]`, `GET /api/projects/{id}/devices`,
`PATCH`/`DELETE /api/devices/{id}`, `POST /api/devices/pair` `{address, code}`,
`POST /api/devices/connect` `{address}`. `GET /api/devices/{id}/power` (live screen / lock / battery + hold),
`POST /api/devices/{id}/power` `{action: wake | stay_awake | idle, minutes}`. `POST /build/{id}` and
`POST /build/{id}/install/{build}` take an optional `{"devices": [ids]}`; log
endpoints take `?device=<id>`.

## Launch tab: launch plans and runs

The **▶ Launch** tab (next to **🔨 Builds**) starts apps on one device or on a
whole set of them at once, and keeps their logs.

- **Manifest**: the plan on screen. **+ Add devices** opens a picker: tick
  one or several devices, then choose the **project** (only projects that
  deploy to every ticked device are listed), the **build** ("latest successful
  build when it runs", or a specific one) and the **launch configuration**
  (a shared launch profile, custom args, and keep awake). Tap a row to change
  it later. Each row shows badges for project, platform and build code, plus a
  launch-profile dropdown. "Latest" is resolved live, so the badge shows the
  build that will actually be installed. A device that's offline, has no
  build, or is busy in another run is flagged and skipped.
- **Run settings**: auto-stop timeout (required, 1 min – 12 h), install first
  or launch only, capture logs, and stop the apps at the end.
- **Plans**: **Save** keeps the manifest as a named plan. Saved plans are
  listed at the top with **▶ Run** (one tap) and **Edit**. Delete is in the
  manifest. **▶ Launch** runs the manifest as shown, even if it isn't saved.
- **Runs**: every device is deployed to in parallel (`launch_parallel_deploys`,
  default 4). Deploys use build.sh's install-only path, so you get the same
  installer, retries and version-conflict handling as Install. The app is then
  launched with that device's settings:
  - Android: `am start -e unity "<args>"`, wake and keep-awake.
  - iOS: `devicectl device process launch --terminate-existing <bundle> <args…>`.
    The args become the app's command line.

  While a run is going, each device's log is tailed into a file:
  - Android: `adb logcat` with the Unity + crash tags. The crash buffer is
    saved when the app exits or the run ends.
  - iOS: the app's console (`--console`).

  A run card shows each device's state (deploying / running / app exited /
  failed / stopped), a live **📜 Log** view, the deploy log, **+15 min**,
  **■ Stop** and **⤓ Logs**. Logs downloads a zip of every log, the
  manifest and run.json.
- **Ending**: a run ends at its timeout, on Stop, or when every app has exited
  (Android polls `pidof`; on iOS the console closes). Ending stops the log
  tails and, if the run says so, stops the apps:
  - Android: `am force-stop`.
  - iOS: `devicectl process terminate`, finding the app by its `.app` name.

  "Leave apps running" is best-effort on iOS, because ending the console may
  also end the app.
- **Limits**, so nothing logs forever:
  - every run has a timeout;
  - each device log is capped at `launch_log_max_mb` (default 100);
  - only the newest `keep_launch_runs` runs are kept (default 30).

Runs live in `<log_dir>/runs/<run id>/`. Like builds, they **survive a server
restart**: deploys run under `app/runner.py`, and log tails are detached
processes writing to files. On startup the server picks active runs up again,
and their deadlines still apply. Plans are stored in `launch_plans.json` next
to `projects.json` (`launch_plans_path` to override). Forgetting a device
removes it from every plan.

API: `GET/POST /api/launch-plans`, `PUT/DELETE /api/launch-plans/{id}`,
`POST /api/launch-plans/resolve` `{plan}` (dry run),
`POST /api/launch-plans/{id}/run`, `POST /api/launch-runs` `{plan_id}` or
`{plan}`, `GET /api/launch-runs[/{id}]`, `POST /api/launch-runs/{id}/stop`,
`POST /api/launch-runs/{id}/extend` `{minutes}`, `DELETE /api/launch-runs/{id}`,
`GET /api/launch-runs/{id}/logs/{n}[/raw]?kind=device|deploy|crash` (SSE / text),
`GET /api/launch-runs/{id}/zip`.

Launch runs don't use the build queue, so they run while a Unity build is going.

One global queue — only one Unity build runs at a time across all projects
(two builds sharing a Library/ would corrupt it).

## Builds survive server restarts

Restart, upgrade or crash the server mid-build and the build carries on; the
new server picks it up again.

- Each build runs under `app/runner.py`, a small detached process in its own
  session. It owns `build.sh`'s output and writes the log,
  `<id>.phases.jsonl` (phase timestamps) and, at the end, `<id>.exit.json`
  (exit code) into `log_dir`. The server only follows those files, so it
  doesn't need to stay alive for the build to finish.
- The running build and the queue are saved to `log_dir/active.json` on every
  change. On startup the server reloads the queue and checks the build that
  was running: if it's still running, it is picked up again (live log, timing,
  Stop all work); if it finished while the server was down, it's recorded with
  its real exit code and end time; if its process is gone (e.g. the Mac
  rebooted), it's marked **interrupted**. A build stopped before it had
  started (during the device scan) simply runs again.
- Each build runs a **snapshot** of `scripts/` copied into its output dir
  (`.ubs-scripts/`), so editing or pulling `build.sh` mid-build only affects
  the next build.
- The log stream resumes where it left off: the page reconnects on its own
  after a restart, with no repeated lines.
- `dev/upgrade.sh` no longer refuses to run during a build. Re-run
  `./dev/install-service.sh` once to pick up `AbandonProcessGroup` in the
  LaunchAgent plist.

## Host load bar

A bar pinned to the top of the page shows the mini's **CPU**, **memory** and
**disk** (the fullest of the output / builds / log volumes), each with a
10-minute sparkline. On the CPU sparkline, the dashed line is the running
build's own share. The pill reads **Headroom / Busy / Saturated** from
1-minute average CPU, memory (swapping counts against it) and a nearly-full
disk. Tap the bar for load average, swap, disk I/O, the build's process tree
(CPU in cores, RSS, top processes) and per-volume free space.

Sampled every 3 s by the server (`psutil`, in requirements.txt; without it
CPU falls back to load average and the I/O / per-build rows are hidden).
API: `GET /api/host`.

## Storage: what fills the disk, and getting it back

The **💾 Storage** tab (next to Builds and Launch; also reached from the load
bar's details → *Breakdown & cleanup*) answers what's using the mini's own disk (where macOS,
Unity, Xcode and caches live — clones and builds can sit on the USB drive) and
how much room is left. Tap **Scan**; it measures in the background (the first
scan walks Xcode and each editor, a minute or so; later scans reuse those sizes
until the folder changes — shift-click Scan to force a full re-measure).

- **Build tools** — each Unity editor and its build-support modules, every
  Xcode, simulator runtimes. Each says which projects need it (the editor
  version is read from each clone's `ProjectVersion.txt`, so a branch that
  bumps Unity counts; iOS / Android modules are matched to project platforms).
  Unused ones can be uninstalled from here: editors via `unity uninstall`,
  modules by removing the folder and unticking it in the editor's
  `modules.json` (so the next build that needs it reinstalls it), simulator
  runtimes via `xcrun simctl runtime delete` (builds go to real devices, so
  simulators are never needed). The active Xcode can't be deleted.
- **Caches** — DerivedData, Gradle, Unity package cache, Homebrew, iOS
  DeviceSupport symbol folders (matched to the OS of your known iPhones/iPads),
  manual Xcode archives (flagged: they hold dSYMs for shipped builds).
- **Logs** — **Clear logs** empties all of them at once: old build logs (keeps
  each project's newest build and newest success, and anything running),
  finished Launch-tab runs and their device logs (keeps running runs and the
  newest finished one), finished onboarding logs, the server's output log, Unity / Hub logs, crash
  reports, simulator and Gradle daemon logs. Pick "older than 7 / 30 days" to
  keep recent ones.
- **Room for more** — spare space after a safety reserve (host: max(20 GB,
  10%); other volumes: max(10 GB, 5%)), as "N more Unity versions" on the host
  and "N more projects" on each volume projects use (average clone + Library +
  kept builds).

Toolchain and cache removals wait while a build runs; something a project
still needs asks for an extra confirmation. API: `GET /api/hostdisk`,
`POST /api/hostdisk/scan[?force=1]`, `POST /api/hostdisk/clean`
`{ids, force}`, `POST /api/hostdisk/clear-logs` `{older_than_days}`.

## One-time setup on the Mac mini

```bash
xcode-select --install
# install full Xcode from the App Store, then: sudo xcodebuild -license accept
brew install --cask unity-cli
brew install python
pip3 install -r requirements.txt

cp config/config.example.json config/config.json
#   set build_token (openssl rand -hex 24) and gitea_webhook_secret
#   point builds_root / browse_root / registry_path where you want them

cp config/com.local.unitybuild.plist ~/Library/LaunchAgents/
#   edit YOURUSER, the LAN IP, port, and the Unity service-account secrets
launchctl load ~/Library/LaunchAgents/com.local.unitybuild.plist
```

Create a Unity **service account** for unattended CLI auth
(https://docs.unity.com/en-us/cloud/accounts/create-service-account) and put
its ID/secret in the plist.

Open `http://<mini-lan-ip>:8712/` on your phone, paste the build token once,
and start onboarding projects.

## Gitea webhook (per repo, same secret for all)

In each Gitea repo → Settings → Webhooks → Add → Gitea:
- URL: `http://<mini-lan-ip>:8712/webhook/gitea`
- Method POST, Content type `application/json`
- Secret: the `gitea_webhook_secret` from config.json (same for every repo)
- Trigger: Push events

The service routes each push to the matching project by repo URL, so one
endpoint handles all four of your projects.

## Config keys (config.json)

| key                   | meaning                                             |
|-----------------------|-----------------------------------------------------|
| `build_script`        | path to scripts/build.sh                            |
| `log_dir`             | per-build logs                                      |
| `registry_path`       | where the project registry JSON lives               |
| `builds_root`         | where cloned projects go                            |
| `browse_root`         | sandbox root for the "Browse the Mac" picker        |
| `build_token`         | shared secret the phone UI sends                    |
| `gitea_webhook_secret`| HMAC secret matching the Gitea webhooks             |

## Design decisions / drawbacks

- **Fast path preserved**: the editor is uninstalled/reinstalled only when the
  project's version isn't present (i.e. on a version bump), never on a normal
  build. Per-project toggle: "Uninstall other Unity versions to save space".
- **git sync** is `fetch` → `reset --hard origin/<branch>` → `clean -fd`,
  keeping `Library/` so builds stay fast. Per-project "git clean -fdx" toggle
  for a pristine tree.
- **iOS is two stages**: Unity emits an Xcode project, `xcodebuild` compiles and
  signs, `xcrun devicectl` installs to the device (Xcode 15+).
- **Security**: bind to the LAN IP, token on all mutating endpoints, HMAC on the
  webhook, the directory browser is sandboxed to `browse_root`, deletes only
  ever touch clones under `builds_root`, and no request input is passed through
  a shell string.
- **Must be logged in**: signing needs keychain access, so this runs as a
  LaunchAgent (your user); keep the mini logged in and awake.
- **Unity CLI is experimental/beta** — if `unity editors -i --json` output
  shifts, adjust the small python parsers in build.sh.

## Files

```
app/server.py        FastAPI app: projects API, browser, builds, webhook
app/registry.py      JSON-backed project store
app/onboarding.py    clone / adopt / verify / install BuildScript.cs
app/ui.py            the phone + config web UI
app/runner.py        detached build runner (lets builds outlive the server)
app/hoststats.py     CPU / memory / disk sampler for the load bar
app/launchruns.py    launch plans + runs (Launch tab): deploy, launch, log tails, auto-stop
app/hostdisk.py      storage breakdown, who-needs-what, cleanup, capacity
scripts/build.sh     the build pipeline (all inputs via env from the server)
config/config.example.json
config/com.local.unitybuild.plist
```
