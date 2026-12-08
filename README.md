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

(For another branch or build configuration of a repo that's already here, use
**+ Target** on its project instead; see [Projects, branches and
targets](#projects-branches-and-targets).)

Then tap **Edit** on the target card and fill the three things the service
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

A running build shows a progress bar (elapsed vs. that target's average) on its
target's row, and a **current build** bar stays at the bottom of the page on
every tab for as long as it runs; tap it for the live log (it switches to
Builds). The bar has one row per machine that's building: paired machines'
running builds show there too (checked every 15 s off the Builds / Launch
tabs), and their row opens the live log on that machine. A paired machine's
running build (and its queue) also shows under that machine's header in the
Builds tab, with its progress bar, even with its targets collapsed.

**A project at a glance.** Under each project's header in the Builds tab:
**✓ X/Y up to date** (targets with a successful build of what's on origin,
counting the same repo's targets on paired machines), a **▶ Build** button
for every target that isn't (never built, last build failed, or behind
origin; a Windows target on the Mac is left to the PC), and each target whose
last build failed with a link to its log. "nothing to do" when it's all green.

### Debug symbols (on by default)

Each successful build keeps its debug symbols in `<output>/symbols/`, and
**⤓ Download + symbols** gives you the app and its symbols in one zip
(**app only** and **🐞 symbols** are next to it):

- **Android / Quest:** Unity's `*.symbols.zip` (BuildScript turns on
  *Create symbols.zip* at the *Public* level, whatever the Unity version).
  Upload it in Play Console → App bundle explorer → Downloads → Native debug
  symbols, or to Meta's dashboard / your crash reporter.
- **iOS:** the `.dSYM`s inside the build's `.xcarchive`, zipped.
- **Windows:** the player's `.pdb` files (IL2CPP's `GameAssembly.pdb` is in
  the `*_BackUpThisFolder_ButDontShipItWithYourGame` folder) and the
  `*_BurstDebugInformation_DoNotShip` folder. Neither ships to Steam.

Turn it off per target (or project) with Edit → *Keep debug symbols with the
download*. API: `GET /artifact/{build}/symbols`, `GET /artifact/{build}/bundle`;
builds carry `has_symbols`, `symbols_url`, `bundle_url`.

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

**Locked devices.** If an iPhone / iPad is locked when the server needs to
install or launch on it (or an Android device has a PIN / pattern lock at
launch), the deploy waits up to `unlock_wait_s` (default 120) for someone to
unlock it. Meanwhile the web UI pins a banner to the bottom of the page with the
device name and a draining countdown bar (and counts down in the tab title).
It turns red for the last 20 s. iOS gives up when the time runs out ("locked
out"); Android launches anyway and the app waits behind the lock screen.
A phone on its lock screen but still inside its "Require passcode after…"
grace period counts too: its launch is refused as "Locked", so the launch is
retried (same banner and countdown) until it's unlocked.

The countdowns of paired machines (see [Other build machines](#other-build-machines-mac--pc))
show in the same banner, marked "(on <machine>)"; tapping one opens the log on
that machine. To be told on your phone even with no page open, set a push URL
(an [ntfy](https://ntfy.sh) topic, or any webhook that takes a plain-text POST)
and / or an email address + SMTP server in **Settings → Notifications**, and
*This page's address* for a tap-to-open link. One notification per wait;
**Send a test** checks the setup. API: `POST /api/notify/test` (token).

**Targets the build missed.** Deploy targets are picked when a build *starts*.
A headset asleep then is skipped, and a WiFi Quest whose Wireless debugging
port moved during a long build (sleep, reboot, an adb server restart) used to
fail the install while a later **Install** worked. Now the install looks the
device up again by its id when its old address stops answering, and after a
successful build any target it still missed gets one automatic Install as soon
as it's online (the build log says so). Off: `"deploy_retry_missed": false`.

**Launch arguments on Install.** Install to… / Build and install to… (and the
device panel's Install / Launch) pick how each device launches, a launch
profile or custom args, on every platform (keep-awake is Android only).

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
- **Merge conflicts ahead** — for auto-sync targets, the parent is test-merged
  in memory (`git merge-tree`, git 2.38+): if the next build's merge would
  conflict, the card says which files, with **⤵ Resolve merge…**.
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

### Resolving merge conflicts on the server

**⤵ Merge…** on an auto-sync target (or **⤵ Resolve merge…** on its conflict
alert) merges origin/<merge_from> into origin/<branch> on the build machine,
in memory: nothing is checked out, no LFS download, safe while a build runs in
that clone (it fetches into `refs/ubs-merge/*`, never `origin/*`). Each
conflicted file shows its conflict hunks side by side with a little context;
keep one branch's whole file, or pick per hunk (either side, or both in either
order). **Commit, push & build** commits the merge with both parents and pushes
it to origin/<branch> as a fast-forward; if origin moved meanwhile, nothing is
pushed and you're asked to reload.

Tick **always do this on builds** on a whole-file pick to save it as an
auto-resolve rule on the target (`merge_auto_resolve`: `[{"path": glob, "take":
"ours" | "theirs"}]`, ours = <branch>, theirs = <merge_from>). A build whose
merge conflicts *only* in files covered by rules resolves them that way, logs
it, and carries on (pushing back as usual); any other conflict still stops it.

API: `GET /api/projects/{id}/merge`, `POST /api/projects/{id}/merge`
`{ours, theirs, files: {path: {take} | {hunks: [ours|theirs|both|both_theirs_first]}}, remember: [paths], build}` (token).

## Devices

The **Devices** panel lists every phone, tablet and headset the mini can see,
scanned live (polled every 15 s, ↻ Scan to force):

| Kind | Found via | Id |
|------|-----------|----|
| Quest | `adb devices -l` + `adb mdns services` (manufacturer "Oculus") | `ro.serialno` |
| Android | same, any other maker | `ro.serialno` |
| iPhone / iPad | `xcrun devicectl list devices` | hardware UDID |
| iOS Simulator | the server's simulator set (`simctl --set`) | `sim:<UDID>` |
| Android Emulator | AVDs in `android_avd_home` | `avd:<name>` |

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

**Now / Apps from this server** (top of the device panel, refreshed every
10 s while it's open, ↻ to ask again):
- **Now** — what the server is doing with the device (a build deploying to
  it, a Launch-tab run holding it; tap to open), the app **in front**
  (Android / Quest: the resumed activity), what's **running**, and on
  iPhone / iPad whether it's locked. iOS doesn't say which app is in front,
  so iPhone / iPad / Simulator list running apps instead.
- **Apps from this server** — one card per bundle id / package name of the
  projects that can deploy to the device. It shows the **installed version**
  (`versionName (versionCode)` / `CFBundleShortVersionString (CFBundleVersion)`)
  and the build it matches, how far behind the newest successful build it is
  — in **commits** (`git rev-list` from the installed build's commit to the
  newest build's, merges ignored; "~N" when the clone can't tell and it's
  estimated from the newer builds' commits), since rebuilds and several targets
  of one bundle id make the build count overstate it — and the **last time this
  server pushed** the app here.
  If that push succeeded but the device has a different build number, the
  card warns that the install didn't take.
- **▶ Open** (Android wakes the screen first) · **■ Close** (force-stop) ·
  **⤓ Install <latest>** (when it's behind, missing, or the last push didn't
  take) · **Uninstall** (asks first; wipes the app's data). Only apps this
  server builds can be controlled. Open has no log capture; use **▶ Launch**
  in the Install section for that.
- API: `GET /api/devices/{id}/apps[?refresh=1]`,
  `POST /api/devices/{id}/apps` `{"bundle_id", "action": "open"|"close"|"uninstall"}` (token).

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

## Projects, branches and targets

The Builds tab is a hierarchy:

```
voxelmage            ← project: one repo           (⚙ Project, + Target)
  ⎇ ios  ⤵ main      ← branch
    voxelmage_ios          DEV      TK_IOS_DEV DEBUG_MENU  ☁ beta        ⚡ on push  📁 vm_ios ⇄ 1
    voxelmage_ios_release  RELEASE  TK_IOS_PROD            ☁ production  ✋ manual   📁 vm_ios ⇄ 1
  ⎇ android  ⤵ main
    voxelmage_android  …   📁 vm_android ⇄ 1
    voxelmage_quest    …   📁 vm_android ⇄ 1
```

- A **project** is one repo. Every target of it sits in its section, so it's
  obvious which builds come from the same repo.
- A **target** is one build configuration: branch + platform + its own
  scripting defines, Addressables profile / remote path, CCD environment,
  devices, launch defaults and triggers. Its badges show all of that at a
  glance; 📁 is its folder, and ⇄ N means N other targets build in it.
- Internally (API, JSON files) a project is still a *group* and a target is
  still a *project*, so existing scripts and URLs keep working.

**Adding a target.** **+ Target** on a project (or **+ Target on <branch>**,
or **Duplicate…** on a target card) opens one form:
- *Branch*: one that already has targets, another branch on origin, or typed.
- *Start as a copy of*: with “Copy all of its settings” the new target starts
  as an exact copy (defines, Addressables, environment, devices, launch,
  triggers, what it inherits), and you change what differs. Unticked, it only
  copies the settings the project can share.
- *Kind*: dev / release (see below).
- *Folder*: when a target of the same platform is already on that branch, the
  default is **its folder**: no new clone and no branch switch, only the
  changed defines / settings recompile. Otherwise: share another branch's
  folder (same build target only; iOS ⇄ Android is refused), or its own clone.
  Give targets that share a folder their own Addressables output path.

**Renaming.** A target's name is only a label: Edit → Name (**Suggest**
fills in `<project>_<branch>_<platform>_<kind>`). Builds, logs, output
folders, webhooks, launch plans and devices are keyed by the target's id, so
they all follow a rename, and its build history shows the new name. The clone
folder keeps the name it was cloned under (the 📁 badge). Rename a project in
⚙ Project.

**+ New project** is only for a repo the server doesn't have yet; typing the
URL of a known repo there points you at + Target instead.

**Triggers, per target** (Edit → Branch & triggers):
- **Build on git push** (`auto_build`, default on). Off = manual builds only,
  e.g. for a release target.
- **Push the merged branch back** (`push_merge`, default on). With
  *Auto-merge from* set, the merge is pushed to origin and only pushes to the
  merge source trigger a build (avoiding a ripple). Off = the merge is used
  for that build only, origin is never written to, and pushes to either
  branch trigger.
- Install to the default devices / upload to TestFlight after git-push builds.

**Dev and release, and debug-only defines.** List the defines that must never
ship in **⚙ Project → Debug-only defines** (e.g. `DEBUG_MENU;CHEATS`), and
set a target's **Kind** to *Release*. A release target then refuses to build
if:
- its own scripting defines contain one (checked when you tap Build or a push
  arrives; the card shows ⚠ and Build is disabled), or
- after the pre-build steps, the repo's `ProjectSettings.asset` has one for
  that platform (a debug define committed by accident). build.sh stops before
  the player build.

Debug-only defines are highlighted amber on dev targets and red on release
targets.

**Build numbers.** Targets with the same platform and bundle ID (a dev and a
release build of one app) share one counter, so they never hand out the same
build number / versionCode.

**⚙ Project** holds what its targets share:
- Team ID, bundle ID, pre-build steps, auto-merge branch, CCD project / bucket,
  keystore, default launch profile and the behaviour toggles. A target shows
  each shared field as **from project** (locked); untick it to set that field
  for this target only. **Fill from a target…** copies a target's values in.
- The debug-only defines.
- The project's devices, badged **★** and listed first everywhere (its
  targets' default devices count too). Nothing is hidden.

What makes a target a target stays per target: branch, platform, scripting
defines, Addressables profile / path, **CCD environment** (moved from the
project on upgrade: every target that used the project's value keeps it as its
own), devices and triggers.

The picker above the tabs narrows the page to one project: its targets,
builds, launch plans and runs. The queue, Storage and the host bar stay
machine-wide.

**Shared folders.** A target removed with "delete files" keeps the folder
while another target still builds in it. The background repo-status fetch
waits while *any* target of the folder builds. When sharing across branches,
the branch's Unity version is read from the repo first; a mismatch asks
before sharing.

Groups live in `groups.json` next to `projects.json` (`groups_path` to
override). API: `GET /api/groups`,
`PATCH /api/groups/{id}` `{name, settings, devices, debug_defines}`,
`POST /api/groups/{id}/projects` `{name, branch, platform, base, duplicate, share_with, force}`,
`PATCH /api/projects/{id}` takes `inherit: [setting names]`, `channel`
(`""` / `dev` / `release`), `auto_build`, `push_merge`;
`GET /api/builds?group_id=`.

## Windows targets (IL2CPP)

A target's **Platform** can be **Windows (IL2CPP)**: a 64-bit Windows player
built with IL2CPP (`BuildScript.PerformWindowsBuild` sets IL2CPP for
Standalone every time), zipped as the build's artifact. Tap ⤓ on the build to
download it. There are no devices to install it on, so Install, Build to… and
deploys don't apply, and Distribute is TestFlight-only. Instead a Windows
build can be **run on the PC itself, several copies at once** (Launch tab,
see [Windows clients](#windows-clients-on-the-build-pc)) and **uploaded to
Steam** (see [Steam](#steam-uploads)).

- **Which machine builds it.** Unity builds Windows IL2CPP players only on
  Windows: IL2CPP compiles the generated C++ with Microsoft's MSVC. A Mac
  keeps Windows targets but won't build them: their card says so, Build is
  off, and git pushes skip them. The same rule keeps iOS targets off a
  Windows machine (no Xcode). `GET /api/host/info` lists what a machine can
  build, and every target in `GET /api/projects` carries `host_block` (why
  this machine can't build it, or "").
- **A Windows build machine needs** Unity Hub with the editor version plus
  "Windows Build Support (IL2CPP)" (`windows-il2cpp`; installed on demand
  like the other modules), and Visual Studio 2022 or its Build Tools with
  **Desktop development with C++** (MSVC and a Windows SDK). The build
  checks both before Unity starts.
- **The zip** is `<exe name>-<build number>-win64.zip`, with the player in a
  folder of the same name. IL2CPP's `*_BurstDebugInformation_DoNotShip` and
  `*_BackUpThisFolder_ButDontShipItWithYourGame` folders stay out of the zip
  but are kept in the build's output folder (crash symbols, generated C++).
- **Scripting defines** go to the Standalone group (`TK_WIN_DEV`, …): the
  CIBuild template's `SetScriptingDefines` maps `UBS_PLATFORM=windows` to
  `NamedBuildTarget.Standalone`, and the release guard reads the
  `Standalone` entry of ProjectSettings. Windows has no separate build
  number; the exe's version is `bundleVersion`.
- The server runs on the Windows PC itself (see **One-time setup on a
  Windows build machine**). For now each machine is its own server with its
  own projects: add the repo there too, with a Windows target. Pair the
  machines to see and build each other's targets from either page (see
  **Other build machines**).

### Windows clients on the build PC

On a Windows build machine the device list has **Windows clients**, `win:1`,
`win:2` … Add one under **Devices → + Sim / Emu → Windows client** (just a
name, e.g. *Host*, *Client 2*), and remove it with ✕ on its row or **Remove
this client** in its panel. They're kept in `config/win_clients.json`; the
first time, it starts with `windows_local_clients` (default 4) so older plans
keep working.

**▶ Open** in a client's device panel runs a Windows target's newest
successful build there (a one-entry launch run: its log is on the Launch tab),
and **■ Close** closes it. There's no Install: the player runs from the
build's own folder. Put several in a launch plan with a Windows target and **▶ Launch**
runs that many copies of the build side by side. Each slot is its own row, so
each copy gets its own launch profile or args: `-host` on one, `-client` on
another, `-vrmode OpenXR` on a third.

- **Nothing to install.** A client runs the player straight from the build's
  `windows/player` folder. If that folder has been cleaned up, the zip is
  extracted once to `windows/extracted` and reused.
- **A log per client.** Each copy starts with
  `-logFile <run>/devNN-device.log`, so the copies don't share and overwrite
  one Player.log. Live log, filters, ⤓ Logs and Playback markers work as
  for phones. The run sees a client exit when its process ends; a crash's
  NTSTATUS shows as e.g. `exit code 0xc0000005`.
- **Windows side by side.** When the run records screens, or has more than one
  windowed client, each windowed client gets its own tile of the main screen
  (2 → halves, 3–4 → quarters, …). It starts windowed at about that size and
  is moved onto its tile, and its title gets " · <slot name>". A client whose
  args make it fullscreen (`-screen-fullscreen 1`, `-window-mode exclusive`),
  VR (`-vrmode`), borderless (`-popupwindow`) or headless (`-batchmode`,
  `-nographics`) is left alone.
- **Recording** (*Record each device's screen*): ffmpeg records each client's
  tile of the desktop (`gdigrab`), at the Android fps / bit-rate settings.
  Install it with `winget install Gyan.FFmpeg`, or set `ffmpeg_path`. The
  files are fragmented MP4, so a recorder that has to be killed still leaves
  a video that plays. While a run is going, the clients also appear in
  📺 Screens.
- **Stop** closes each client like its window's ✕ (Unity writes the end of
  its log), and ends the process if it hasn't quit within 8 s.
- **A desktop is needed for windows.** The default install (a logged-on
  session, with autologon for unattended reboots) shows and records clients.
  With `install-service.ps1 -AtStartup` the server runs in Windows'
  session 0, which has no desktop. Clients still run there, but with no
  visible window and nothing to record, so that's only useful for
  `-batchmode -nographics` instances. The slots say "no desktop (session 0)".

Running clients across machines (Android on the Mac + clients on the PC in
one plan) is planned: see `docs/coordinated-launch-plan.md`.

### Steam uploads

**☁ Steam** on a finished Windows build hands it to *your* SteamPipe setup
(ContentBuilder / SteamTools). The server doesn't log in to Steam itself.
Set it up per target (Edit → Steam), or once per project in ⚙ Project to share it:

- **Content folder:** the folder your depot `.vdf`'s ContentRoot points at,
  e.g. `…\ContentBuilder\content\windows`. It must already exist.
- **Upload batch file:** the `.bat` / `.cmd` / `.ps1` that logs in and runs
  `steamcmd +run_app_build …`. It runs from its own folder.
- **Empty the content folder first** (on by default), so files you deleted
  from the game don't stay in the depot. A drive root, your home folder or
  the server's own folder is never emptied.

The upload is queued like a build and gets its own log. The server extracts
the build's zip into the content folder (without IL2CPP's do-not-ship
folders), runs your batch file and checks steamcmd's output as well as its
exit status: steamcmd can exit 0 after `ERROR! Failed to commit build`. If
it works, the Steam **BuildID** appears on the upload and on the build
(✓ on its ☁ Steam button). Set the build live in Steamworks → Builds.

- **A different Steam account per project** is a different batch file per
  project.
- **Steam Guard:** run the batch file once by hand on the PC, as the user
  the server runs as, and enter the code. steamcmd caches the login and
  later uploads reuse it. If it asks again, the upload fails with a note
  saying so rather than hanging.
- Your batch file can use `%UBS_STEAM_DESC%` as the build's description:
  `<target> b<build number> v<version> <commit>`, e.g.
  `vm_win_release b57 v1.4.2 abcd1234`. Use it: it's how the card and the
  ship guard tell which version a Steam BuildID is (see below). Also there:
  `%UBS_BUILD_NUMBER%`, `%UBS_BRANCH%` and `%UBS_COMMIT%`. For example, in
  your `app_build_*.vdf` keep `"Desc" ""` and pass
  `+run_app_build -desc "%UBS_STEAM_DESC%" …\scripts\app_build_1000.vdf`.

API: `POST /build/{target}/steam/{build}` (token; `{"force": true}` skips
the ship guard).

**Checking the setup without uploading.** A Windows target's card has a
**☁ Steam setup** row (app/steamcheck.py). It reads, every minute, the files
only:

- the content folder: does it exist, is it safe to empty, and what's in it;
- the batch file: which steamcmd it runs, which account it logs in as, which
  `app_build_*.vdf` it passes, and whether it uses `%UBS_STEAM_DESC%`;
- the `app_build` / `depot_build` .vdfs: AppID (against the target's Steam
  App ID), `Preview "1"` (uploads nothing), `SetLive` (not allowed on the
  default branch), and whether **the folder the depot reads is the folder
  the server fills**;
- steamcmd's `config/config.vdf`: is there a saved (Steam Guard) login for
  that account on this machine.

**↻ check** also runs steamcmd once, as your batch file would
(`+login <account> [<password>] +app_info_print <appid> +quit`, with
`@NoPromptForPassword` so it can never sit waiting at a prompt), and reports
whether the login worked or wants Steam Guard, the app's name, and each
branch's live BuildID. That fills in "what's live" on the card even without
a Web API key. The password is only passed on to steamcmd and is masked in
everything shown. steamcmd isn't run while a Steam upload is queued or
running, or more than once every 30 s.

### Versions, what's live, and the ship guard

Every target card shows, collapsed:

- **🏷 1.4.2 (57)**: the version (`bundleVersion`) and build number of its
  last successful build.
- **next 1.5.0 (58)**: what the next build will be: the `bundleVersion`
  committed on origin (from the background git check; with an auto-merge
  parent, the higher of the two) and the build number it will be given
  (shared by every target with the same platform + bundle id).
- **Where the app stands on its store**: Windows targets show Steam
  (☁ default: 1.4.2 (57)), iOS targets show TestFlight (✈ TestFlight 1.4.2 (57)).
  Opening the card adds a row with the details.
- **⛔ last build can't ship** / **⚠ next build won't ship** when the
  guard below would refuse it (hover for why).

**What counts as shipped.** This server's own successful ☁ Steam uploads
(by Steam App ID: targets with the same App ID count each other's) and
🚀 Distributes (by bundle id), plus ones queued or running right now. For
Steam, optionally also what Steam itself reports:

- Put a **Steamworks Web API publisher key** in ⚙ Settings → Steam
  (Steamworks → Users & Permissions → Manage Groups → your group → Web API
  key), and the target's **Steam App ID** in Edit → Steam (and a **branch**
  if you don't ship from default).
- The server then reads `ISteamApps/GetAppBetas` (which BuildID is live on
  each branch) and `GetAppBuilds` (recent builds and their descriptions)
  every `steam_status_ttl_s` (300 s), and just before every upload. Steam's
  BuildID isn't your version, so a BuildID is matched to a version through
  this server's record of its uploads, or the `b<number> v<version>` in its
  description: uploads from another machine are recognised if their batch
  file passes `%UBS_STEAM_DESC%` too. Builds with other descriptions are
  listed but can't be compared.
- The card shows the build live on the branch, and the newest upload if
  it isn't live yet (set builds live in Steamworks → Builds; the server
  never does).
- Without a key, the card and the guard use this server's uploads only.

**The ship guard** (Edit → Ship guard, on by default, shareable in
⚙ Project). ☁ Steam and 🚀 Distribute refuse a build when:

- its build number isn't higher than every build already shipped
  (the same build twice, or an older one), or
- its version is older than one already shipped, or
- with *require a new version for every upload*, its version is the same
  as one already shipped (a new build number alone isn't enough).

The dialog says why and offers **Upload anyway** (for a deliberate
rollback). Auto-distribute skips a build the guard refuses and says so in
the build's log. If Steam can't be reached, the check uses what's known
locally rather than blocking. A build or version the server can't read
(no build-info.json) is never blocked for that reason alone.

API: `GET /api/projects/status` carries `version` and `ship` per target;
`GET /api/projects/{target}/shipping[?refresh=1]` (token) shows everything
the guard compares against, plus Steam's normalised branches and builds,
for checking the setup. The guard's refusal is HTTP 409 with
`X-UBS-Ship-Guard: 1`.

## Other build machines (Mac + PC)

Each build machine is its own server with its own projects. Pair them and each
one's page shows the other's projects too, under its own, laid out the same way
(Project → Branch → Target), with their build status (building with a live-log
link, queued, last build, last success, ⤓ artifact) and **Build** / **Cancel**
buttons.

**Editing another machine's projects.** Its targets have **Edit** and
**Duplicate…**, and its projects **⚙ Project** and **+ Target**, as on this
machine. They open the same editors, filled from that machine's own records
(its targets, its devices, its launch profiles), and save there through this
server. Saving needs this machine's token. Secrets stay on their machine: a
keystore password typed into another machine's target is written to *its*
`config.json`, and folder paths (keystore, Steam content folder, batch file)
are paths on that machine. While an editor is open, that machine's section
stops refreshing so nothing you type is lost. It catches up once you save or
close. If the target or project was saved somewhere else since you opened it
(another page, or that machine's own), **Save** refuses (409) instead of
overwriting; reopen it to see the current values. Install, device panels, the
Launch tab, full logs and Settings are still on that machine's own page:
**Open its page ↗**.
Picking one project in the project menu also shows the other machine's targets
of the same repo, so a game's iOS target on the Mac and its Windows target on
the PC appear together.

**Pairing** (Settings → Other build machines):
- Machines on the same network find each other (Bonjour / mDNS) and are listed
  there with a **Pair** button. Not listed? Type its address
  (`192.168.1.20`, `pc.local:8712`).
- Pairing needs the *other* machine's access token. Leave it blank if both
  machines use the same token. Pairing from either side pairs both, so you only
  do it once.
- **Forget** unpairs both sides. If a machine's access token changes, it gives
  the new one to the machines it's paired with.
- A paired machine whose address changes (DHCP) is followed automatically while
  discovery can see it. Otherwise pair it again by address.

**Devices of another machine.** With a machine paired, the Devices header has
a machine dropdown: pick it to list *its* devices on this page, rename or
forget them, pair a WiFi headset to it, and create its simulators /
emulators / Windows clients with + Sim / Emu. Tapping one of its devices opens
that machine's page for the full device panel. This goes through
`/api/peers/{id}/api/devices…` and `/api/peers/{id}/api/virtual…` (the page
signs in to this machine; the request to the other machine carries the token
saved when they were paired).

**What passes through.** `/api/peers/{id}/api/…` forwards only an explicit
list (`PEER_PROXY_PREFIXES` and `PEER_PROXY_ROUTES` in `app/server.py`):
devices and virtual devices; `projects` (list, edit, remove, re-verify,
branches); `groups` (list, edit, add a target); `launch-profiles` (read); and
`settings/keystore` (whose reads need the token too). Clone / adopt, merges and
⚙ Settings don't pass. The token saved at pairing means anyone with *this*
machine's token can change the paired machine's targets. That's the intent
(one page runs every machine), so give both machines a token you'd trust with
both.

Each machine's header shows **✓ X/Y succeeding** (targets whose last build
succeeded, of those with one); each target shows its last 10 builds' success
rate, and a running build has a live progress bar, as on this machine's own
target rows.

The browser only talks to its own server, which forwards to the other machine
with the token saved at pairing. That's stored in `config/peers.json` (with this
machine's id), owner-only. Name a machine in Settings → Other build machines →
*This machine's name* (default: the computer's name).

**If they don't find each other:**
- *Mac:* macOS's Local Network privacy can block Bonjour for a launchd service,
  even after `dev/allow-local-network.sh`. Pair from the PC by the Mac's
  address instead. Discovery only has to work in one direction, or neither.
- *PC:* `dev\windows\setup.ps1` (as Administrator) opens UDP 5353 for discovery
  as well as the server's TCP port. Windows must treat the network as Private.
- Turn discovery off with `"peer_discovery": false` (Settings; needs a restart).

API: `GET /api/node/info` (who this server is, no token), `GET /api/peers`,
`POST /api/peers/pair {"node_id"|"address", "token"}`, `DELETE /api/peers/{id}`,
`GET /api/peers/{id}/overview`, `POST /api/peers/{id}/build/{project_id}`
(same body and `?deploy=` as `/build/{id}`), `POST /api/peers/{id}/cancel/{build_id}`.

## Simulators and emulators

The server can create **iOS Simulators** and **Android Emulators**, boot them
headless, and shut them down again. They're devices like any other: a
project targets them, and so do Build to…, Install and Launch plans. That
means one build can go to several of them at once, each with its own launch
args.

**Creating them**: **Devices → + Sim / Emu**. Pick iOS (an installed iOS
runtime × device type) or Android (an installed system image × hardware
profile), a name, and how many. Several get numbered names ("iPhone 16 2",
"Pixel_7_2"). Then tick **iOS Simulator** / **Android Emulator** in a
project's **Device kinds** to target them.

**Where they live** (off the internal disk, apart from Apple's runtimes):
- iOS: a private CoreSimulator device set, `ios_sim_device_set`. The default
  is `ubs-simulators/` next to `output_root` (the USB drive). Xcode's own
  simulators and Simulator.app's list don't see it, and the Storage panel's
  "Xcode's simulator devices" cleanup doesn't touch it. The simulator
  *runtimes* (~8 GB each) always live on the internal disk; that's Apple's
  layout.
- Android: a standalone SDK with the emulator and system images
  (`android_emulator_sdk`, default `android-sdk/` next to `output_root`). The
  AVDs are in `android_avd_home` (default `<sdk>/avd`). Run
  **`./dev/setup-android-emulator.sh`** once: it downloads the SDK
  command-line tools, the emulator and one ARM64 system image, and creates a
  first AVD. It uses the OpenJDK inside Unity's Android module, so there's no
  Java to install. The server keeps using its own `adb`.

**iOS needs a Simulator build.** The Simulator SDK is a different build from
the device one: Unity's `PlayerSettings.iOS.sdkVersion`, then `xcodebuild
-sdk iphonesimulator`. It's unsigned, so no Team ID is needed. A build is a
Simulator build when **every** target is a simulator: Build to… simulators,
or a project whose default targets are all simulators. Simulator and device
targets can't be mixed in one iOS build: the picker drops the other kind
when you tick one, and the API refuses a mix. Simulator builds show a
**Simulator** badge, install only on simulators, and can't be distributed.
The app goes to `<output>/simulator/<App>.app`. The simulator architecture
is `ios_simulator_arch` (`arm64` by default, the native one on Apple
silicon; `x86_64` / `universal` if a plugin needs it). Older Unity versions
without that setting use their own default. Some plugins ship a framework built only for real iPhones. Unity's WebRTC
package is one: Unity doesn't support it on the Simulator. These used to
fail the link step ("building for 'iOS-simulator', but linking in dylib …
built for 'iOS'"). A Simulator build now relabels such frameworks as
Simulator binaries before linking (`vtool`, then an ad-hoc signature):
- Only that build's copy of the Xcode project is changed.
- Each framework it relabels is logged.
- Apple silicon Simulators run the same arm64 code as a phone, so this
  usually works. Features that need real hardware (camera, hardware video
  encoding) can still fail at runtime in the Simulator.
- Static libraries (`.a`) built only for devices aren't relabelled.
- Turn it off with `"ios_sim_patch_frameworks": false`.

**Android emulators take the normal APK** (it must include `arm64-v8a`).
Quest builds start but have no headset runtime.

**Lifecycle**
- Shut-down simulators and emulators still count as available for targeting:
  a run boots them first.
- Each one holds roughly 1.5–3 GB of memory, so booting is capped:
  - at most `virtual_max_running` at once (default 2);
  - `virtual_slots_during_build` (default 1) while a Unity build runs;
  - none while free memory is under `virtual_min_free_gb` (default 2.5).

  A run entry that can't boot yet shows **waiting to boot: 2/2 running** and
  starts as soon as a slot frees. The Launch tab's preview flags entries
  beyond the cap.
- When an entry ends (the app exits, or Stop), the simulator or emulator the
  run booted is **shut down right away**. That frees its slot for the next
  entry. Run setting: *Shut down the simulators / emulators it booted*. One
  that was already running before the run (booted by hand) is left on.
- In the device panel: **Boot** (refused when every slot is taken),
  **Shut down**, **📷 Screen** (a screenshot, since they run headless),
  **Erase** (factory reset), **Delete** (also removes it from project
  targets and plans).
- One booted by hand shuts down after `virtual_idle_minutes` (default 30)
  with nothing running on it. `0` keeps it on.

**📺 Screens** (Launch tab, above Runs) has a tile for every running
simulator / emulator. Each tile shows:
- its screen, refreshed every 2 / 4 / 10 s;
- the run it's in;
- its launch profile or args.

It's for side-by-side checks, e.g. whether two clients of a multiplayer test
reach the same match. Devices of one run sit together. It only refreshes
while the Launch tab is showing; **Pause** stops it, and the choice is
remembered.

Tap a tile (or its 📜 Log) for the **run view**, one window per device:
- left: the live screen;
- middle: the run, project, build, launch args, start time and the controls:
  ↻ Relaunch (fresh start, same build and args, no reinstall),
  ■ Stop this device (the rest of the run keeps going), +15 min,
  ■ Stop run, ⏻ Shut down, and Install / device… for the old device panel;
- right: the live log tail, with show / hide filters and a full download.

The view follows the device: after a relaunch it switches to the new run.
`POST /api/launch-runs/{run}/entries/{idx}/stop` is the per-device stop.

**Deploying**
- iOS Simulators: `simctl install`, then `simctl launch
  --terminate-running-process --console-pty <bundle> <args…>`. The console
  (`Debug.Log`) is the device log, and the run sees the app exit when it
  closes.
- Android emulators: build.sh's adb path with the `emulator-55xx` serial, so
  you get the same installer, launch args (`am start -e unity`) and logcat.
- After a **build** to simulators or emulators, the server boots them,
  installs the build and launches it as a deploy run (Launch tab), next to
  the real devices' log capture.
- An **Install** that targets only simulators or emulators skips build.sh.

API: `GET /api/virtual` (what can be created, boot slots),
`POST /api/virtual` `{platform: ios, name, device_type, runtime, count}` or
`{platform: android, name, image, profile, count}`,
`POST /api/devices/{id}/virtual` `{action: boot | shutdown | erase}`,
`DELETE /api/virtual/{id}`, `GET /api/devices/{id}/screenshot` (PNG). Ids are
`sim:<UDID>` and `avd:<name>`. `POST /build/{id}` takes `{"simulator": true}`
to make a Simulator build without picking a simulator.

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
- **Another machine's launch profiles**: with a machine paired, the launch
  dropdowns in a plan also list its profiles, under **From <machine>**.
  Picking one copies it into this machine's profiles (as `<name> (<machine>)`
  if a different profile here already has that name; an identical one is
  reused) and selects the copy, so the plan still works when that machine is
  off. The copy remembers where it came from: in **Launch profiles** it shows
  *changed there* with an **Update from <machine>** button when the original
  has changed (then **Save profiles**), and **Forget source** stops tracking it.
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

  The log viewer follows the live output (the last ~2000 lines). **⤓**
  downloads the whole file. **Show** / **hide** filters (`a|b`,
  case-insensitive) search the *whole* file on the server, so an early line
  buried under spam still turns up. Results are numbered with their line
  number; **✕ Live** goes back to following the log. The hide filter is
  remembered. API: `…/logs/{n}/raw?download=1`, `…/raw?show=a|b&hide=c|d`.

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

One global queue — only one Unity build (or Steam upload) runs at a time across all projects
(two builds sharing a Library/ would corrupt it).

### Screen recording

Tick **Record each device's screen** in a plan's run settings. The build machine
records each device from the outside, so the app pays nothing for it, and a
crash shows up on the video: the recorder keeps going 5 s after the app exits.

| Target | Recorder |
|---|---|
| iOS Simulator | `xcrun simctl io <udid> recordVideo --codec=h264` |
| Android device / emulator | `scrcpy --no-window --no-audio --no-control --record=…` (`brew install scrcpy`, 2.5 or newer) |
| Physical iPhone / iPad | not recorded |

- **Light on old devices.** Android video is encoded on the phone's hardware
  encoder, at most `record_max_size` px on the long side (default 1280),
  `record_max_fps` (15) and `record_bit_rate` (`2M`). A static screen costs
  almost nothing. Android 9 and older ignore the fps cap, but
  the encoder only produces frames when the screen changes. If an old encoder
  rejects the size, scrcpy retries at a lower one.
- **Files.** Videos are saved as `devNN-screen-MM.mp4` in the run's folder and
  show up as 🎥 buttons on each device in the run. They aren't in the logs zip.
  `run.json` keeps each segment's `started_at`, the wall-clock time of its
  first frame, so devices and logs can be lined up.
- **Restarts.** A recorder that dies while the app runs (for example, adb over
  WiFi dropping) is restarted as a new segment. Recorders are stopped with
  SIGINT, so the mp4 is finalized; one that has to be killed is marked ⚠.
- **Limits.** A segment stops at `record_max_mb` (2000). Recordings are pruned
  with their run (`keep_launch_runs`).
- **Deploy runs.** These record only with `"deploy_record_screens": true`.
- **Troubleshooting.** The **Rec log** button shows the recorder's output: a
  missing scrcpy, an encoder that refused the size, and so on.

### Playback

**▶ Playback** on a run (or ▶ on a recent run, or a `#play=<run id>` link)
opens every device on one timeline:

- **Tiles.** Each device's video plays in step with one master clock. Gaps
  between recording segments, devices that weren't recorded, and videos still
  being recorded say so on the tile. A tile lights up around an error.
- **Scrubber.** It has one lane per device: blue bars are video, a grey line is
  the app running, and colored marks are log markers (crash, exception, error,
  warning), with a white line where the app exited. Tap or drag to seek. Tap a
  marker to see the full entry; this seeks to 1.5 s before it.
  - ⏮ / ⏭ (or `,` / `.`) jump between markers on all devices.
  - Space plays or pauses, ← / → step 5 s (with Shift, 1 s), and ½×–8× sets
    the speed.
- **Repeated messages collapse.** The same message repeating with less than
  10 s between occurrences is one marker with a count and a time span, so
  per-frame spam is a single bar, not thousands of ticks.
- **Hiding.** "Hide entries containing…" (`a|b`) drops whole log entries
  (message + stack trace), both from the lanes and from the log.
- **Log panel.** It shows the selected device's log around the playhead: past
  lines bright, upcoming ones dimmed. Tap a line to seek there. It loads the
  log in byte ranges, so big logs are fine.

**How lines are timed.** iOS console logs have no timestamps, so while a run is
active the server notes every 0.5 s how far each device log has grown
(`devNN-device.clock`). That puts every line on the same clock as the videos.
Runs from before this change fall back to logcat's own timestamps on Android,
and to approximate times on iOS (spread between launch and the log's last
write). The log tab's tooltip says which.

**Runs across machines.** A run that includes a paired machine's devices
plays back as one: those devices get their own tiles and lanes (labelled with
the machine), their videos, logs and live screens stream through this server,
and their times are shifted onto this machine's clock. When the run starts,
the server measures how far each other machine's clock is off (a few
`/api/node/info` round trips, the quickest kept); the header shows it, e.g.
"lined up: pc clock +0.12 s (±0.01)". Runs from before this measure it when
opened. Playback works from either machine's page; a machine that can't be
reached is named in the header and its devices are left out.

## Builds survive server restarts

Restart, upgrade or crash the server mid-build and the build carries on; the
new server picks it up again.

- Build output folders are readable:
  `<output_root>/<target name>--<target id>/<YYYY-MM-DD_HHMM>_b<number>_<branch>--<build id>/`
  (Install / Distribute / Steam runs say `install` / `distribute` / `steam`
  instead of a number). The ids stay at the end, so lookups never depend on
  the name. A renamed target keeps the folder it was created under, and
  targets from before this change keep their id-only folder.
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
- **On Windows** the same holds for **Restart now** and for a server crash:
  the supervisor restarts only the server process, and a runner outlives its
  parent there anyway. Stopping the whole scheduled task (`service.ps1 stop`
  / `restart`, `upgrade.ps1`) is different: Task Scheduler can end every
  process the task started. Runners ask Windows to leave the task's job
  (`CREATE_BREAKAWAY_FROM_JOB`) and fall back to staying in it where that's
  refused, so whether a build survives a full task stop depends on the
  machine. Use Restart now when a build is running.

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
  runtimes via `xcrun simctl runtime delete`. The active Xcode can't be deleted.
  - A runtime is **needed** when one of the server's simulators uses it. The
    newest iOS runtime is also kept while there's an iOS project, so
    Simulator builds always have one to run on.
  - An older download of the same iOS version (left behind by Xcode updates)
    is flagged as a leftover.
  - Android system images in the emulator SDK are listed with the AVDs that
    use them.
  - **🧹 Remove unused** (on Build tools and Caches) removes everything in
    the group that nothing uses and that comes back on demand. Each item
    and its size is listed for confirmation first. Items marked careful
    (another Xcode, hand-made archives) are left for one-by-one removal.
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

./dev/install-service.sh          # from the Mac's desktop, not plain SSH
```

No config file to write. Open `http://<mini-lan-ip>:8712/` and the first
visit asks you to choose an **access token** (Generate makes one). Other
browsers enter it once at the top of the **⚙ Settings** tab (“This browser's
access token”); until they do, a banner leads there. Then set the
rest on the **⚙ Settings** tab:

- **Unity service account.** The ID and secret, for unattended CLI sign-in
  (https://docs.unity.com/en-us/cloud/accounts/create-service-account).
- **App Store Connect.** The key ID, the issuer ID, and the .p8 (upload it).
- **Android.** Keystore passwords (upload the keystore too). A target's
  **Edit** panel can also set the passwords for its own keystore path.
- **The Gitea webhook secret.**
- **Where clones, build output and logs go,** plus every other limit and
  default.

Each project's Apple Team ID, bundle ID and so on are in its **Edit** panel.

**Config files** (bottom of ⚙ Settings, shown once this browser's token is
accepted) lists the server's files (`config.json`, `projects.json`,
`groups.json`, `devices.json`, launch profiles / plans …) and opens one in a
text editor, for fixes from a browser without a shell on the Mac. Saves apply
at once; `.json` must parse; a file changed on the server since you opened it
isn't overwritten; the previous version is kept in `config/.backups/` (newest
10). `config.json` shows its secrets in plain text there, which is why it
always needs the token.

Settings are saved to `config/config.json`, which is readable only by your
user. Hand edits still work, and keys the page doesn't know are kept. Most
settings apply as soon as you save. Those marked *restart* (storage paths, the
simulator and emulator folders) apply after **Restart now** on the banner;
builds and launch runs carry on through the restart. Uploaded key files are
kept in `config/keys/`, which git ignores and `dev/upgrade.sh` preserves.

The host and port are the service's own (`HOST=… PORT=… ./dev/install-service.sh`).

## One-time setup on a Windows build machine

A Windows PC builds the **Windows (IL2CPP)** and **Android / Quest** targets
(not iOS). It needs:

- **Python 3.10+** from python.org (tick *Add python.exe to PATH*).
- **Git for Windows.**
- **Unity Hub**, signed in, with a license. Builds install the editor
  version a project needs, and its modules, through the Hub.
- **Visual Studio 2022** (Community is fine) or its **Build Tools**, with the
  **Desktop development with C++** workload. IL2CPP compiles the player with it.

Then, in PowerShell in the server folder (scripts aren't allowed to run by
default on Windows, hence `-ExecutionPolicy Bypass`):

```powershell
powershell -ExecutionPolicy Bypass -File dev\windows\setup.ps1            # venv, packages, checks the tools above
powershell -ExecutionPolicy Bypass -File dev\windows\start.ps1            # try it in this window (Ctrl-C stops)
powershell -ExecutionPolicy Bypass -File dev\windows\install-service.ps1  # run it at every logon
```

`setup.ps1` says what's missing, and adds a firewall rule for the port when
run as Administrator (otherwise it prints the command). Then open
`http://<pc-lan-ip>:8712/` and continue as on the Mac: choose the access
token, fill in ⚙ Settings, add projects.

**How it runs.** `install-service.ps1` registers a Task Scheduler task,
`UnityBuildServer`, that runs `app\winservice.py` as you when you log on: the
counterpart of the Mac's LaunchAgent. It runs as you rather than as a
LocalSystem service because builds need your Unity license and Hub sign-in,
your git credentials (Git Credential Manager) and your editor installs.
`app\winservice.py` is the supervisor: it runs the server, restarts it if it
crashes (30 s apart if it keeps crashing, like launchd's ThrottleInterval) and
starts it again at once when ⚙ Settings → **Restart now** asks (Windows has no
exec, so the server exits with status 75 and the supervisor replaces it). The
server's output goes to `dev\server.log` (rotated at 20 MB).

- To survive a reboot unattended, turn on automatic logon (Sysinternals
  Autologon is the simplest way) and stop the PC sleeping
  (`powercfg /change standby-timeout-ac 0`). Or install with
  `install-service.ps1 -AtStartup` (Administrator): the task then starts at
  boot without a logon, and Task Scheduler keeps your Windows password to run
  it as you.
- Manage it with `dev\windows\service.ps1 start|stop|restart|status|logs`,
  remove it with `uninstall-service.ps1`, and upgrade a git clone with
  `upgrade.ps1` (pull, packages, restart).
- Git never prompts: the server sets `GIT_TERMINAL_PROMPT=0` and
  `GCM_INTERACTIVE=never`, so a repo whose credentials aren't stored fails
  with git's message instead of hanging on a sign-in window. Sign in once by
  cloning or fetching it yourself.
- Builds run `scripts\build.py run` instead of `build.sh` (there's no bash):
  the same pipeline, messages and outputs.

Not on Windows yet: Android emulators (the emulator SDK setup is a bash
script), and the Mac-only parts (Xcode, iOS devices and Simulators) stay
off: their tools aren't found, so those panels show nothing to manage.

## Gitea webhook (per repo, same secret for all)

In each Gitea repo → Settings → Webhooks → Add → Gitea:
- URL: `http://<mini-lan-ip>:8712/webhook/gitea`
- Method POST, Content type `application/json`
- Secret: the `gitea_webhook_secret` from config.json (same for every repo)
- Trigger: Push events

The service routes each push to the matching project by repo URL, so one
endpoint handles all four of your projects.

## Config keys (config.json)

All of these are on the ⚙ Settings tab (the full list, with defaults, is
`SCHEMA` in `app/settings.py`); this table is for hand edits.

| key                   | meaning                                             |
|-----------------------|-----------------------------------------------------|
| `build_script`        | path to scripts/build.sh                            |
| `log_dir`             | per-build logs                                      |
| `registry_path`       | where the project registry JSON lives               |
| `builds_root`         | where cloned projects go                            |
| `browse_root`         | sandbox root for the "Browse the Mac" picker        |
| `build_token`         | shared secret the phone UI sends                    |
| `gitea_webhook_secret`| HMAC secret matching the Gitea webhooks             |
| `ios_sim_device_set`  | server's simulators (default `ubs-simulators/` next to `output_root`) |
| `android_emulator_sdk`| SDK with emulator + system images (default `android-sdk/` next to `output_root`) |
| `android_avd_home`    | AVDs (default `<sdk>/avd`)                          |
| `android_emulator_args` | extra emulator flags (default `["-gpu", "auto"]`; try `host` or `swiftshader_indirect`) |
| `ios_simulator_arch`  | `arm64` (default) / `x86_64` / `universal`          |
| `ios_sim_patch_frameworks` | relabel device-only plugin frameworks in Simulator builds (default true) |
| `virtual_max_running` | simulators + emulators booted at once (default 2)   |
| `virtual_slots_during_build` | …while a Unity build runs (default 1)        |
| `virtual_min_free_gb` | don't boot another below this much free memory (2.5) |
| `virtual_idle_minutes`| shut down hand-booted ones idle this long (30; 0 = never) |
| `java_home`           | JDK for avdmanager (default: Unity's bundled OpenJDK) |
| `windows_local_clients` | Windows PC: client slots for running copies of a Windows build (default 4; 0 = none) |
| `ffmpeg_path`         | Windows PC: ffmpeg for recording clients (default: found automatically) |

## Design decisions / drawbacks

- **Fast path preserved**: the editor is uninstalled/reinstalled only when the
  project's version isn't present (i.e. on a version bump), never on a normal
  build. Per-project toggle: "Uninstall other Unity versions to save space".
- **git sync** is `fetch` → `reset --hard origin/<branch>` → `clean -fd`,
  keeping `Library/` so builds stay fast. Per-project "git clean -fdx" toggle
  for a pristine tree.
- **iOS is two stages**: Unity emits an Xcode project, `xcodebuild` compiles and
  signs, `xcrun devicectl` installs to the device (Xcode 15+).
- **Security**: bind to the LAN IP, the token on every endpoint (reads too:
  the `x-build-token` header, or the HttpOnly session cookie a browser gets
  when it signs in — a browser without one only sees the sign-in page), only
  the header for anything that changes state, HMAC on the webhook, the directory browser is sandboxed to `browse_root`, deletes only
  ever touch clones under `builds_root`, and no request input is passed through
  a shell string.
- **Must be logged in**: signing needs keychain access, so this runs as a
  LaunchAgent (your user); keep the mini logged in and awake.
- **Unity CLI is experimental/beta** — if `unity editors -i --json` output
  shifts, adjust the small python parsers in build.sh.

## Host OS layer

Everything that differs between the OSes the server runs on lives in
`app/hostos/`, one class per OS, picked at startup. macOS is the reference
implementation: on a Mac each one does exactly what the code it replaced did.

- **Process control** (`procs.py`). Helpers (build runner, log tails, screen
  recorders, emulators, git) start in their own process group with
  `proc.group_kwargs()` and are stopped with `proc.signal_group(pid, Sig.…)`.
  Signals are named for what they ask: `INTERRUPT` (^C), `TERMINATE`, `KILL`.
  POSIX uses process groups and `ps`. Windows uses psutil and stops the whole
  process tree, since Windows can't send ^C to a console program in another
  group: there, INTERRUPT and TERMINATE stop it like KILL.
- **Unity editor layout** (`unity.py`). Where Unity Hub puts editors (on Windows
  including Hub's secondary install path), the editor executable, its
  PlaybackEngines, the Android module's bundled adb / OpenJDK, Unity Hub itself.
- **`tool_path()`**: where to look for adb / scrcpy (Homebrew first on a Mac).
- **`build_command()`**: how a build script is run: `/bin/bash build.sh`, or
  `python -X utf8 -I build.py run` on Windows (or when the build script is
  `build.py`). UTF-8 mode, because the log's em dashes and arrows aren't in a
  Windows code page.
- **`disk_usage()` / `load_average()`**: in place of `os.statvfs` and
  `os.getloadavg`, which Windows doesn't have (no load average there).
- **`proc.popen_detached()`**: starts a build runner so it outlives the
  server; on Windows it also leaves Task Scheduler's job where allowed.
- **`host_info()`** (`GET /api/host/info`): the OS and the platforms this
  machine can build. IL2CPP players build only on their own OS (Linux is the
  exception), and iOS needs Xcode, so a Mac builds ios / android / macos and a
  Windows PC android / windows.

### The build pipeline in Python (in progress)

`scripts/build.sh` is moving to Python one piece at a time, so the pipeline
can run on Windows without bash. The new code is `scripts/build.py` plus the
`scripts/ubsbuild/` package: standard library only, Python 3.9+, run with the
server's own interpreter (`UBS_PYTHON`, which the server sets for build.sh)
and travelling with build.sh in each build's scripts snapshot.

Ported so far:

- **The build itself** (`build.py build`, `ubsbuild/pipeline.py`): git sync
  to origin/<branch> and the clean-only merge with push-back
  (`gitsync.py`: timeouts that stop git's whole process group, retries, LFS
  prefetch), BuildScript.cs, the Unity editor version and build-support
  module via the `unity` CLI (`editor.py`, with the macOS and Windows Hub
  layouts), pre-build steps, the release guard, the Unity player build with
  its log streamed live, `commit.txt` / `merge-from.txt` / `build-info.json`.
  For iOS it hands over to build.sh after Unity; build.sh does the Xcode stage.
- **Android / Quest deploy** (`ubsbuild/android.py`): device readiness,
  install with its failure triage (downgrade → `-d`, signature / versionCode
  conflicts → opt-in uninstall, storage, ABI, transient retries), wake,
  waiting for an unlock (same banner markers), keep-awake and launching with
  arguments, for all three Android deploys.

```
build.py run
build.py build
build.py android deploy <launch-only|install-only|after-build> [artifact]
build.py android install <apk> <serial>   |  launch <serial>  |  ready <serial>
```

Both were checked against the old bash side by side: 37 deploy scenarios and
45 whole-build scenarios with real git repos (merges, conflicts, pushes,
fetch failures and timeouts), a fake `unity` CLI and editor, and a fake adb.
Output, files written, git state and installed editors matched.
`tests/test_build_py_*.py` pin that against `tests/fake_unity.py` and
`tests/fake_adb.py`, running `build.py` directly (no bash). Intended
differences:
- The keep-awake timer runs in its own session, so cancelling a build no
  longer kills it before it ends the hold.
- If the `unity` CLI prints something other than JSON right after installing
  an editor, the build now says so and falls back to the default editor
  path; the bash version exited with status 1 and no message.
- A "shell" pre-build step runs with `bash -lc` as before; on Windows with
  Git Bash if it's on PATH, else `cmd /c`.

- **build.sh's top level** (`build.py run`): the Install / launch-only
  short-circuit and Distribute's refusal for Android, then `build`. It is
  build.sh for every platform but iOS, and what a Windows build machine runs
  in its place: the server runs `python build.py run` when there's no bash
  (`hostos.build_command()`), or anywhere if ⚙ Settings → Build script points
  at `build.py`.

Still in bash (macOS only): the Install / Distribute short-circuits for iOS
and the Xcode stage (compile, sign, archive, install, TestFlight).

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
app/virtual.py       iOS Simulators / Android Emulators: create, boot (capped), shut down, idle reaper
app/hostos/          what differs per host OS: process control (procs.py), Unity editor layout (unity.py), host_info
app/winservice.py    Windows supervisor: keeps the server running, restarts it on request
app/winlocal.py      Windows clients on the build PC: slots, finding the player, tiling, recording
app/outputdirs.py    readable build output folder names
app/peers.py         other build machines: LAN discovery, pairing, requests to them
tests/               python3 -m unittest discover -s tests
dev/windows/*.ps1    Windows: setup, start, install-service / uninstall-service, service, upgrade
.github/workflows/windows.yml   tests + supervisor smoke test on a Windows runner
dev/setup-android-emulator.sh   one-time Android emulator SDK + first AVD (on the USB drive)
scripts/build.sh     the build pipeline (all inputs via env from the server)
scripts/build.py     its Python half (scripts/ubsbuild/); `build.py run` replaces build.sh on Windows;
                     `build.py steam` is the Steam upload (ubsbuild/steam.py)
docs/coordinated-launch-plan.md   plan: launch plans that span the Mac and the PC
config/config.example.json
config/com.local.unitybuild.plist
```
