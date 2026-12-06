#!/bin/bash
# Unity build + iOS deploy, invoked by the server once per build (one at a time).
# ALL inputs come from the environment, set per-project by the server from the
# registry. There is no per-project env.sh to hand-edit anymore.
#
#   UBS_PROJECT_DIR      the cloned project on disk
#   UBS_BRANCH           branch to build
#   UBS_DEPLOY           "1" to install to the device, "0" to just archive
#   UBS_BUILD_METHOD     C# static method (BuildScript.PerformiOSBuild)
#   UBS_DEVELOPMENT_TEAM Apple Team ID
#   UBS_BUNDLE_ID        bundle identifier
#   UBS_DEVICES          space-separated deploy targets (iOS UDIDs / adb serials),
#                        already filtered by the server to online, compatible
#                        devices. Each one gets the install. Empty -> archive only.
#   UBS_DEVICE_UDID      the first of UBS_DEVICES (legacy single-device name)
#   UBS_RECLAIM_DISK     "1" to uninstall other editor versions when installing
#   UBS_CLEAN_IGNORED    "1" for git clean -fdx (nukes Library/)
#   UBS_GIT_TIMEOUT      seconds before a git network step is killed (default 900)
#   UBS_GIT_TRIES        attempts for git network steps (default 3)
#   UBS_XCODE_BUILD_DIR  where Unity writes the Xcode project
#
# Platform (set by the server from the project's `platform` field):
#   UBS_PLATFORM         "ios" | "android"   (Quest = android)
#   UBS_BUILD_TARGET     Unity -buildTarget: iOS | Android
#   UBS_ANDROID_AAB      "1" = .aab (Play), else .apk (adb / Quest)
#   UBS_KEYSTORE_PATH / UBS_KEYSTORE_ALIAS / UBS_KEYSTORE_PASS / UBS_KEY_ALIAS_PASS
#                        release signing; blank path = Unity debug keystore
#   UBS_ADB              adb binary (server resolves it); UBS_DEVICE_UDID is the
#                        adb serial on Android (host:port = ADB-over-WiFi)
#   UBS_LAUNCH_PLAN      TSV file, "<adb serial / iOS UDID>\t<keep-awake min>\t<args>"
#                        (Android always; iOS when build.sh launches it itself)
#                        per line — how each device's app is started after install:
#                        args go to `am start -e unity "<args>"`; keep-awake > 0
#                        holds the device awake that long. A serial with no line
#                        (or no file) gets a plain launch.
#   UBS_QUEST_SERIALS    Android: the targets that are Quests (keep-awake differs)
#   UBS_HELD_AWAKE       Android: targets held awake from the device panel; their
#                        keep-awake is left to the server
#   UBS_SKIP_LAUNCH      "1" = install only, don't start the app: the server
#                        launches it right after the build so the device log is
#                        captured (see installed.txt, written by install_summary)
#   UBS_IOS_SDK          iOS: "simulator" = build for the iOS Simulator (unsigned
#                        .app copied to $UBS_OUTPUT_DIR/simulator/; no install —
#                        the server boots, installs and launches simulators
#                        itself). Anything else = a device build.
#   UBS_IOS_SIM_ARCH     simulator architecture for Unity (arm64 | x86_64 | universal)
#   UBS_SIM_PATCH_FRAMEWORKS  "0" = don't relabel device-only plugin frameworks
#                        for the Simulator (default on; see patch_device_frameworks_for_sim)

set -euo pipefail

PROJECT_DIR="$UBS_PROJECT_DIR"
BRANCH="${UBS_BRANCH:-main}"
DEPLOY="${UBS_DEPLOY:-0}"
OUTPUT_DIR="${UBS_OUTPUT_DIR:-$HOME/builds/output}"
XCODE_BUILD_DIR="${UBS_XCODE_BUILD_DIR:-$OUTPUT_DIR/xcode}"
PLATFORM="${UBS_PLATFORM:-ios}"
case "$PLATFORM" in
  ios)     BUILD_TARGET="${UBS_BUILD_TARGET:-iOS}" ;;
  android) BUILD_TARGET="${UBS_BUILD_TARGET:-Android}" ;;
  *) printf 'ERROR: unknown UBS_PLATFORM %q\n' "$PLATFORM" >&2; exit 1 ;;
esac
ANDROID_OUT_DIR="$OUTPUT_DIR/android"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# launchd gives a minimal PATH; make sure brew + unity + xcode tools are found.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

log() { printf '\n\033[1m>>> %s\033[0m\n' "$*"; }
mkdir -p "$OUTPUT_DIR"

# --- Git against origin: never prompt, time out, retry --------------------- #
# Nobody is at the keyboard during a build, so a credential helper that wants
# to ask for a login (Git Credential Manager's sign-in window, a terminal
# prompt) would wait forever — e.g. git-lfs fetching objects during a merge
# hung a build for 45 min in `git-credential-manager get`. Make it fail instead.
# The Gitea on the NAS also tends to reject the FIRST auth after idling and
# accept the next, so network git steps are retried a couple of times.
export GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=never
GIT_NET_TIMEOUT="${UBS_GIT_TIMEOUT:-900}"   # seconds per attempt (LFS can be big)
GIT_NET_TRIES="${UBS_GIT_TRIES:-3}"         # total attempts

# with_timeout <secs> <cmd...>: run cmd in its own process group and, if it is
# still running after <secs>, kill the whole group (git AND its git-lfs /
# credential-helper children, which killing git alone would orphan).
# Returns cmd's exit status, or 124 on timeout.
with_timeout() {
  local secs="$1"; shift
  local pid wd rc=0 fired
  fired="$(mktemp -t ubs-timeout.XXXXXX)"; rm -f "$fired"
  set -m                    # job control: each background job gets its own pgid
  "$@" &
  pid=$!
  ( sleep "$secs"; : > "$fired"; kill -TERM -- "-$pid" 2>/dev/null; sleep 5
    kill -KILL -- "-$pid" 2>/dev/null ) &
  wd=$!
  set +m
  wait "$pid" || rc=$?
  kill -TERM -- "-$wd" 2>/dev/null || true     # stop the watchdog (and its sleep)
  wait "$wd" 2>/dev/null || true
  if [[ -e "$fired" ]]; then rc=124; rm -f "$fired"; fi
  return "$rc"
}

# git_net <label> <cmd...>: a git command that talks to origin — timed out and
# retried. Only use for steps that are safe to simply run again.
git_net() {
  local label="$1"; shift
  local n=1 rc
  while :; do
    rc=0
    with_timeout "$GIT_NET_TIMEOUT" "$@" || rc=$?
    [[ $rc -eq 0 ]] && return 0
    if (( n >= GIT_NET_TRIES )); then
      log "ERROR: $label failed after $n attempts (exit $rc)"
      if [[ $rc -ne 124 ]]; then
        echo "  If every attempt says 'Authentication failed', the saved login may" >&2
        echo "  have been dropped: run 'git fetch' / 'git lfs fetch' once by hand in" >&2
        echo "  $PROJECT_DIR and sign in (a Gitea access token works as the password)." >&2
      fi
      return "$rc"
    fi
    if [[ $rc -eq 124 ]]; then
      log "$label timed out after ${GIT_NET_TIMEOUT}s — retrying ($((n + 1))/$GIT_NET_TRIES)"
    else
      log "$label failed (exit $rc) — retrying in $((n * 5))s ($((n + 1))/$GIT_NET_TRIES)"
    fi
    sleep $((n * 5))
    n=$((n + 1))
  done
}

# Pre-download the LFS objects a ref needs, so the checkout/merge that follows
# smudges from the local cache instead of hitting the network (and the
# credential helper) mid-checkout, where a failure can't be retried cleanly.
lfs_prefetch() {   # <ref>
  git lfs version >/dev/null 2>&1 || return 0
  grep -qs 'filter=lfs' .gitattributes || return 0
  git_net "LFS fetch for $1" git lfs fetch origin "$1"
}

# Deploy targets. NOTE: macOS /bin/bash is 3.2, where "${arr[@]}" on an EMPTY
# array trips `set -u` — always guard with ${#DEVICES[@]} first.
DEVICES=()
read -r -a DEVICES <<< "${UBS_DEVICES:-${UBS_DEVICE_UDID:-}}" || true
INSTALLED=(); INSTALL_FAILED=()
install_summary() {
  # 0 if every target got the build.
  log "Install summary: ${#INSTALLED[@]} ok, ${#INSTALL_FAILED[@]} failed"
  # The server reads this to know which devices to launch + capture logs on
  # (UBS_SKIP_LAUNCH=1: it launches the app itself so the log is saved).
  { [[ ${#INSTALLED[@]} -gt 0 ]] && printf '%s\n' "${INSTALLED[@]}"; } > "$OUTPUT_DIR/installed.txt" 2>/dev/null || true
  [[ ${#INSTALLED[@]} -gt 0 ]] && printf '    ok:     %s\n' "${INSTALLED[@]}"
  [[ ${#INSTALL_FAILED[@]} -gt 0 ]] && printf '    FAILED: %s\n' "${INSTALL_FAILED[@]}"
  [[ ${#INSTALL_FAILED[@]} -eq 0 ]]
}

# --- Android / Quest helpers (adb) ------------------------------------------ #
ADB="${UBS_ADB:-}"
resolve_adb() {
  [[ -n "$ADB" && -x "$ADB" ]] && return 0
  ADB="$(command -v adb 2>/dev/null || true)"
  [[ -n "$ADB" ]] && return 0
  # Fall back to the SDK bundled with a Hub editor's Android module.
  ADB="$(ls -1d "$HOME"/Applications/Unity/Hub/Editor/*/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb \
                 /Applications/Unity/Hub/Editor/*/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb \
                 2>/dev/null | sort -r | head -n1 || true)"
  [[ -n "$ADB" ]]
}

# 0 if the adb serial is connected and authorized. Connects first for host:port.
android_device_ready() {
  local serial="$1" state
  resolve_adb || { log "adb not found (brew install android-platform-tools, or set adb_path)."; return 1; }
  if [[ "$serial" == *:* ]]; then
    log "ADB-over-WiFi: adb connect $serial"
    "$ADB" connect "$serial" 2>&1 | sed 's/^/    /' || true
  fi
  "$ADB" devices -l 2>&1 | sed 's/^/    /' || true
  state="$("$ADB" -s "$serial" get-state 2>&1 || true)"
  case "$state" in
    device) return 0 ;;
    *unauthorized*)
      log "Device $serial is UNAUTHORIZED."
      echo "  Put on the headset / unlock the phone and accept 'Allow USB debugging'" >&2
      echo "  (tick 'Always allow from this computer')." >&2 ;;
    *)
      log "Device $serial not reachable (state: ${state:-none})."
      echo "  USB: cable in, Developer Mode on (Quest: via the Meta Horizon app)." >&2
      echo "  WiFi: headset awake and on the same network; pair it once from the UI's" >&2
      echo "  Devices → + WiFi device (Wireless debugging), or 'adb tcpip 5555' over USB." >&2 ;;
  esac
  return 1
}

# Opt-in (project setting "Uninstall & reinstall", UBS_UNINSTALL_ON_CONFLICT=1):
# remove the installed app so a conflicting build can go on. WIPES its data.
# Uses the caller's `uninstalled` flag so it happens at most once per install.
uninstall_for_reinstall() {
  local serial="$1" why="$2" out
  [[ "${UBS_UNINSTALL_ON_CONFLICT:-0}" == "1" ]] || return 1
  [[ "${uninstalled:-0}" == "0" ]] || return 1
  [[ -n "${UBS_BUNDLE_ID:-}" ]] || { log "Can't uninstall: no package name set on the project."; return 1; }
  log "Installed ${UBS_BUNDLE_ID} on $serial $why — uninstalling (app data is wiped) and reinstalling"
  out="$("$ADB" -s "$serial" uninstall "$UBS_BUNDLE_ID" 2>&1)" || true
  printf '%s\n' "$out" | sed 's/^/    /'
  printf '%s' "$out" | grep -q "Success" || { log "Uninstall failed — see above."; return 1; }
  return 0
}

# Install an APK via adb, classifying failures so only transient ones retry.
install_apk_to_device() {
  local apk="$1" serial="$2" attempt out rc uninstalled=0 flags="-r"
  if [[ "$apk" == *.aab ]]; then
    log "INSTALL SKIPPED: $apk is an App Bundle (.aab) — adb can't install it."
    echo "  Untick 'Build AAB' to get an installable .apk, or use bundletool." >&2
    return 1
  fi
  android_device_ready "$serial" || return 1
  log "Installing $apk to $serial"
  # Only transient failures count against the 3 tries; the downgrade (-d) and
  # uninstall fallbacks each happen at most once, so the loop stays bounded.
  attempt=0
  while (( attempt < 3 )); do
    set +e
    out="$("$ADB" -s "$serial" install $flags "$apk" 2>&1)"; rc=$?
    set -e
    printf '%s\n' "$out"
    # adb sometimes exits 0 while printing Failure — check the text too.
    if [[ $rc -eq 0 ]] && ! printf '%s' "$out" | grep -q "Failure"; then
      return 0
    fi
    if printf '%s' "$out" | grep -qE "INSTALL_FAILED_UPDATE_INCOMPATIBLE|signatures do not match"; then
      if uninstall_for_reinstall "$serial" "signed with a different key"; then
        uninstalled=1; continue
      fi
      log "INSTALL FAILED: the installed app is signed with a DIFFERENT key."
      echo "  (e.g. a debug-keystore build over a release-signed one, or vice versa.)" >&2
      echo "  Uninstall it first — this WIPES the app's data on the device:" >&2
      echo "    $ADB -s $serial uninstall ${UBS_BUNDLE_ID:-<package>}" >&2
      echo "  then tap Install on this build — or tick 'Uninstall & reinstall' in the" >&2
      echo "  project settings to have it done automatically (off by default to protect saves)." >&2
      return 1
    fi
    if printf '%s' "$out" | grep -qE "INSTALL_FAILED_VERSION_DOWNGRADE"; then
      # Non-destructive first: -d allows a downgrade for debuggable (dev) builds
      # and keeps the app's data. Release builds refuse it, so fall through.
      if [[ "$flags" != *-d* ]]; then
        log "Device has a newer versionCode — retrying as a downgrade (adb install -d, keeps data)"
        flags="-r -d"; continue
      fi
      if uninstall_for_reinstall "$serial" "has a HIGHER versionCode"; then
        uninstalled=1; continue
      fi
      log "INSTALL FAILED: device has a HIGHER versionCode than this build."
      echo "  Uninstall the app on the device, or tick 'Uninstall & reinstall' in the" >&2
      echo "  project settings (wipes app data). New builds bump past the device's" >&2
      echo "  versionCode automatically when 'Bump the build number' is ticked." >&2
      return 1
    fi
    if printf '%s' "$out" | grep -qE "INSTALL_FAILED_INSUFFICIENT_STORAGE|not enough space"; then
      log "INSTALL FAILED: the DEVICE is out of storage. Free space, then tap Install."
      return 1
    fi
    if printf '%s' "$out" | grep -qE "INSTALL_FAILED_NO_MATCHING_ABIS|INSTALL_PARSE_FAILED|INSTALL_FAILED_OLDER_SDK"; then
      log "INSTALL FAILED: APK incompatible with this device (ABI / minSdk / bad package)."
      echo "  Quest needs ARM64 + IL2CPP. Fix Player Settings and rebuild." >&2
      return 1
    fi
    attempt=$((attempt + 1))
    (( attempt < 3 )) || break
    log "Install attempt $attempt failed (transient?). Retrying in 5s…"
    sleep 5
    android_device_ready "$serial" >/dev/null 2>&1 || true
  done
  log "INSTALL FAILED after 3 tries."
  return 1
}

# Wake the screen and dismiss a swipe-only lock screen before launching: a
# Unity app started behind the keyguard stays paused (black screen, no
# progress) until someone swipes. A PIN / pattern lock can't be dismissed over
# adb — use swipe or None on build-farm devices. Never fails the build.
wake_android() {
  local serial="$1"
  "$ADB" -s "$serial" shell 'input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard' >/dev/null 2>&1 || true
}

# Is this serial in a space-separated list?
_in_list() { [[ " ${2:-} " == *" $1 "* ]]; }

# --- Waiting for someone to unlock a device -------------------------------- #
# A deploy that needs the device unlocked waits up to UBS_UNLOCK_WAIT_SECS
# (default 120; 0 = don't wait) for someone to unlock it. While it waits it
# prints "@@ubs-wait {json}" / "@@ubs-wait-end {json}" lines: the runner turns
# them into <id>.waits.json and the UI shows a banner with a draining countdown.
# Keys / devices / reasons are plain ASCII (UDIDs, serials, our own text), so
# printf is enough to build the JSON.
UNLOCK_WAIT_SECS="${UBS_UNLOCK_WAIT_SECS:-120}"
[[ "$UNLOCK_WAIT_SECS" =~ ^[0-9]+$ ]] || UNLOCK_WAIT_SECS=120

wait_begin() {   # <key> <device> <reason> <deadline epoch>
  printf '@@ubs-wait {"key":"%s","device":"%s","reason":"%s","deadline":%s}\n' "$1" "$2" "$3" "$4"
}
wait_end() { printf '@@ubs-wait-end {"key":"%s"}\n' "$1"; }

# locked / unlocked / unknown. "unknown" (old Xcode, device unreachable, an
# output format we don't recognise) never blocks a deploy.
ios_lock_state() {
  local udid="$1" tmp
  tmp="$(mktemp "${TMPDIR:-/tmp}/lockstate.XXXXXX")"
  xcrun devicectl device info lockState --device "$udid" --json-output "$tmp" >/dev/null 2>&1 || true
  python3 -I - "$tmp" <<'PY' || echo unknown
import json, sys
try:
    data = json.load(open(sys.argv[1]))
except Exception:
    print("unknown"); sys.exit(0)
def find(x):
    # passcodeRequired: true while the device is locked (needs the passcode).
    if isinstance(x, dict):
        if isinstance(x.get("passcodeRequired"), bool):
            return x["passcodeRequired"]
        for v in x.values():
            r = find(v)
            if r is not None:
                return r
    elif isinstance(x, list):
        for v in x:
            r = find(v)
            if r is not None:
                return r
    return None
r = find(data.get("result", data) if isinstance(data, dict) else data)
print("unknown" if r is None else ("locked" if r else "unlocked"))
PY
  rm -f "$tmp"
}

# Android: is the keyguard (lock screen) showing? Run after wake_android, which
# already dismissed a swipe-only lock, so "locked" here means PIN / pattern.
android_lock_state() {
  local out
  out="$("$ADB" -s "$1" shell "dumpsys window policy 2>/dev/null | grep -m1 -oE 'isKeyguardShowing=(true|false)|mShowingLockscreen=(true|false)'; dumpsys activity activities 2>/dev/null | grep -m1 -oE 'mKeyguardShowing=(true|false)'" 2>/dev/null || true)"
  case "$out" in
    *=true*)  echo locked ;;
    *=false*) echo unlocked ;;
    *)        echo unknown ;;
  esac
}

# Wait (up to UNLOCK_WAIT_SECS) for a device to be unlocked.
#   wait_for_unlock <ios|android> <udid/serial> <what, e.g. "install">
# 0 = unlocked (or the state can't be read: don't hold the deploy up),
# 1 = still locked when time ran out.
wait_for_unlock() {
  local plat="$1" dev="$2" what="$3" state deadline key
  state="$("${plat}_lock_state" "$dev")"
  [[ "$state" == "locked" ]] || return 0
  if (( UNLOCK_WAIT_SECS == 0 )); then
    echo "  $dev is locked (UBS_UNLOCK_WAIT_SECS=0: not waiting)." >&2
    return 1
  fi
  deadline=$(( $(date +%s) + UNLOCK_WAIT_SECS ))
  key="unlock-$dev"
  log "Waiting for unlock: $dev is locked — unlock it within ${UNLOCK_WAIT_SECS}s to $what"
  wait_begin "$key" "$dev" "Unlock to $what" "$deadline"
  while (( $(date +%s) < deadline )); do
    sleep 2
    state="$("${plat}_lock_state" "$dev")"
    if [[ "$state" != "locked" ]]; then
      wait_end "$key"
      log "Unlocked — continuing ($what on $dev)"
      return 0
    fi
  done
  wait_end "$key"
  log "LOCKED OUT: $dev stayed locked for ${UNLOCK_WAIT_SECS}s"
  return 1
}

# Launch setting "keep awake N min" (from the launch plan; 0 = off):
#   Quest   act as if it's on someone's head for N minutes, so the display
#           stays on and the app isn't paused while the headset sits on the
#           desk (e.g. to finish a first-launch download). Same broadcast
#           MQDH's "disable proximity sensor" toggle sends.
#   other   Android's "Stay awake while charging" for N minutes (holds only
#           while the device has power — USB counts).
# A detached timer undoes it afterwards; it holds none of build.sh's output, so
# the build finishes right away. A newer deploy to the same device takes over
# the timer (per-serial token file), so an older timer never cuts a newer one
# short. Devices held awake from the UI's device panel (UBS_HELD_AWAKE) are
# left alone: the server owns their hold and its end time. Never fails the build.
keep_awake_android() {
  local serial="$1" mins="${2:-0}" secs state_dir token_file token on off what
  [[ "$mins" =~ ^[0-9]+$ ]] && (( mins >= 1 )) || return 0
  if _in_list "$serial" "${UBS_HELD_AWAKE:-}"; then
    echo "  Keep-awake: $serial is held awake from the device panel — leaving its hold as is." >&2
    return 0
  fi
  secs=$(( mins * 60 ))
  if _in_list "$serial" "${UBS_QUEST_SERIALS:-}"; then
    on="am broadcast -a com.oculus.vrpowermanager.prox_close"
    off="am broadcast -a com.oculus.vrpowermanager.automation_disable"
    what="will act as worn"
  else
    on="svc power stayon true"; off="svc power stayon false"
    what="will stay awake while charging"
  fi
  if ! "$ADB" -s "$serial" shell "$on" >/dev/null 2>&1; then
    log "  (keep-awake: couldn't reach $serial — adb dropped?)"
    return 0
  fi
  state_dir="${TMPDIR:-/tmp}/ubs-keep-awake"
  mkdir -p "$state_dir" 2>/dev/null || true
  token_file="$state_dir/${serial//[^A-Za-z0-9._-]/_}"
  token="${UBS_BUILD_ID:-build}-$$-$RANDOM"
  printf '%s' "$token" > "$token_file" 2>/dev/null || true
  (
    trap '' HUP
    sleep "$secs"
    # Only revert if no newer deploy to this device has taken over.
    if [[ "$(cat "$token_file" 2>/dev/null)" == "$token" ]]; then
      "$ADB" -s "$serial" shell "$off" >/dev/null 2>&1 || true
      rm -f "$token_file"
    fi
  ) </dev/null >/dev/null 2>&1 &
  disown $! 2>/dev/null || true
  log "  Keep-awake: $serial $what for ${mins} min."
  echo "    End it early: $ADB -s $serial shell $off" >&2
}

# This serial's launch settings from the plan -> PLAN_AWAKE (minutes, 0 = off)
# and PLAN_ARGS ("" = none). Both empty/0 when the serial has no line.
read_launch_plan() {
  local serial="$1" s m a
  PLAN_AWAKE=0; PLAN_ARGS=""
  [[ -n "${UBS_LAUNCH_PLAN:-}" && -f "$UBS_LAUNCH_PLAN" ]] || return 0
  while IFS=$'\t' read -r s m a || [[ -n "$s" ]]; do
    if [[ "$s" == "$serial" ]]; then PLAN_AWAKE="${m:-0}"; PLAN_ARGS="$a"; return 0; fi
  done < "$UBS_LAUNCH_PLAN"
  return 0
}

# devicectl's refusal to launch on a locked device (SpringBoard "Locked").
# Keep in step with IOS_LOCKED_RE in app/launchruns.py.
IOS_LOCKED_RE='could not be,? unlocked|BSErrorCodeDescription *= *Locked|reason: *Locked|device (is|was) locked|make sure (that )?the device is unlocked'

# Launch the app on an iPhone / iPad with its launch-plan args (the server
# normally launches iOS itself; this is the path when it doesn't). Waits for a
# passcode unlock first, then — since a phone on its lock screen inside the
# passcode grace period still refuses launches — retries a "Locked" refusal
# until it's unlocked, with the same countdown banner. Never fails the deploy.
ios_launch_app() {
  local udid="$1" out rc deadline key="unlock-$1" waiting=0 a
  local -a args=()
  [[ -n "${UBS_BUNDLE_ID:-}" ]] || { log "No bundle id set — not launching."; return 0; }
  read_launch_plan "$udid"
  if [[ -n "$PLAN_ARGS" ]]; then
    while IFS= read -r -d '' a; do args+=("$a"); done < <(python3 -I -c '
import shlex, sys
try:
    parts = shlex.split(sys.argv[1])
except ValueError:
    parts = sys.argv[1].split()
sys.stdout.write("".join(p + "\0" for p in parts))' "$PLAN_ARGS")
    echo "  launch args: $PLAN_ARGS" >&2
  fi
  if ! wait_for_unlock ios "$udid" "launch"; then
    deadline=0                      # already waited the whole time: one try
  else
    deadline=$(( $(date +%s) + UNLOCK_WAIT_SECS ))
  fi
  while :; do
    # "--" ends devicectl's options: dash-prefixed app args aren't read as its flags.
    rc=0
    out="$(xcrun devicectl device process launch --terminate-existing --device "$udid" \
             -- "$UBS_BUNDLE_ID" ${args[@]+"${args[@]}"} 2>&1)" || rc=$?
    printf '%s\n' "$out" | sed 's/^/    /' >&2
    if (( rc == 0 )); then
      (( waiting )) && { wait_end "$key"; log "Unlocked — launched on $udid"; }
      return 0
    fi
    if printf '%s' "$out" | grep -qiE "$IOS_LOCKED_RE" && (( $(date +%s) < deadline )); then
      if (( ! waiting )); then
        waiting=1
        log "Waiting for unlock: $udid refused the launch (on its lock screen) — retrying until it's unlocked"
        wait_begin "$key" "$udid" "Unlock to launch" "$deadline"
      fi
      sleep 3
      continue
    fi
    (( waiting )) && wait_end "$key"
    log "  (launch on $udid failed — start the app from the device)"
    return 0
  done
}

# Launch with the given args as Unity's command line: `am start -e unity "<args>"`
# (Unity reads the "unity" intent extra as player command-line arguments). Needs
# the launcher activity's name, so ask the package manager for it.
launch_android_app_with_args() {
  local serial="$1" args="$2" comp q out
  comp="$("$ADB" -s "$serial" shell cmd package resolve-activity --brief \
            -c android.intent.category.LAUNCHER "$UBS_BUNDLE_ID" 2>/dev/null \
          | tr -d '\r' | grep '/' | tail -n 1 || true)"
  if [[ -z "$comp" ]]; then
    comp="$UBS_BUNDLE_ID/com.unity3d.player.UnityPlayerActivity"
    log "  (couldn't resolve the launcher activity; trying $comp)"
  fi
  # adb shell joins its arguments into ONE command line for the device's sh, so
  # single-quote the args for it (and escape any single quotes inside).
  q="$(printf '%s' "$args" | sed "s/'/'\\\\''/g")"
  log "  Launching $comp with args: $args"
  # -S: force-stop first, so the args always reach a fresh start.
  out="$("$ADB" -s "$serial" shell am start -S -n "$comp" -e unity "'$q'" 2>&1 || true)"
  if printf '%s' "$out" | grep -qiE "^Error|Exception"; then
    printf '%s\n' "$out" | sed 's/^/    /' >&2
    log "  (launch failed — start it from the device; on Quest: Library → Unknown Sources)"
  fi
}

launch_android_app() {
  local serial="$1"
  read_launch_plan "$serial"
  wake_android "$serial"
  # A PIN / pattern lock can't be dismissed over adb: give someone time to
  # unlock it. Launching anyway after a lockout is fine (the app just waits
  # behind the lock screen). Quest's keyguard state means nothing off-head.
  if ! _in_list "$serial" "${UBS_QUEST_SERIALS:-}"; then
    wait_for_unlock android "$serial" "launch"       || echo "  Launching anyway — the app stays paused behind the lock screen until it's unlocked." >&2
  fi
  keep_awake_android "$serial" "$PLAN_AWAKE"
  [[ -n "${UBS_BUNDLE_ID:-}" ]] || { log "No package name set — not launching."; return 0; }
  if [[ -n "$PLAN_ARGS" ]]; then
    launch_android_app_with_args "$serial" "$PLAN_ARGS"
    return 0
  fi
  # Force-stop first so this is always a fresh start, never a resume of a
  # session already running (same as `am start -S` in the args path).
  "$ADB" -s "$serial" shell am force-stop "$UBS_BUNDLE_ID" >/dev/null 2>&1 || true
  "$ADB" -s "$serial" shell monkey -p "$UBS_BUNDLE_ID" \
    -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1 \
    || log "  (launch failed — start it from the device; on Quest: Library → Unknown Sources)"
}

# What the device itself reports about being ready for development, plus the
# usual fixes. Used when CoreDevice refuses a capability (install / launch).
ios_device_diagnosis() {
  local udid="$1" tmp sdk
  tmp="$(mktemp "${TMPDIR:-/tmp}/devinfo.XXXXXX")"
  xcrun devicectl device info details --device "$udid" --json-output "$tmp" >/dev/null 2>&1 || true
  sdk="$(xcrun --sdk iphoneos --show-sdk-version 2>/dev/null || echo "?")"
  python3 -I - "$tmp" "$sdk" <<'PY' || true
import json, sys
try:
    data = json.load(open(sys.argv[1]))
except Exception:
    data = {}
want = ("reality", "visibilityClass", "developerModeStatus", "ddiServicesAvailable", "osVersionNumber", "osBuildUpdate",
        "pairingState", "tunnelState", "transportType", "bootState", "name", "marketingName")
found = {}
def walk(x):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in want and not isinstance(v, (dict, list)) and k not in found:
                found[k] = v
            walk(v)
    elif isinstance(x, list):
        for v in x:
            walk(v)
walk(data.get("result", data))
print("  Device reports:" if found else "  (devicectl gave no device details — it may not be reachable at all)", file=sys.stderr)
for k in want:
    if k in found:
        print(f"    {k}: {found[k]}", file=sys.stderr)
print(f"    (this Mac's Xcode iOS SDK: {sys.argv[2]})", file=sys.stderr)
if str(found.get("reality", "")).lower() == "simulated" or str(found.get("visibilityClass", "")).lower() == "simulators" \
        or str(found.get("transportType", "")).lower() == "samemachine":
    print("  → This is an Xcode SIMULATOR (devicectl lists them too), not a phone. Device builds can't "
          "install on it: pick the real phone, or use a server simulator with a Simulator build.",
          file=sys.stderr)
    sys.exit(0)
dm = str(found.get("developerModeStatus", "")).lower()
if dm and dm != "enabled":
    print("  → Developer Mode is OFF: on the phone, Settings → Privacy & Security → Developer Mode → On "
          "(it restarts), then confirm after the restart.", file=sys.stderr)
if found.get("ddiServicesAvailable") is False:
    print("  → Developer services (the developer disk image) aren't mounted. Usually fixed by connecting "
          "the phone over USB once, unlocked, with Xcode → Window → Devices and Simulators open until it "
          "finishes \"Preparing\". Common after an iOS update.", file=sys.stderr)
try:
    dev = tuple(int(x) for x in str(found.get("osVersionNumber", "")).split(".")[:2])
    mac = tuple(int(x) for x in sys.argv[2].split(".")[:2])
    if dev and mac and dev > mac:
        print(f"  → The phone runs iOS {found['osVersionNumber']}, newer than this Xcode supports "
              f"(SDK {sys.argv[2]}). Update Xcode on the Mac.", file=sys.stderr)
except ValueError:
    pass
if str(found.get("transportType", "")).lower() not in ("", "wired"):
    print("  → It's connected over the network only. If the above looks fine, plug it in over USB once "
          "and retry — some services only come up after a wired connection.", file=sys.stderr)
PY
  rm -f "$tmp"
  echo "  Then tap Install on this build again — no rebuild needed." >&2
}

# Install a .app to the device, classifying failures so we retry only the
# transient ones. Returns 0 on success, 1 on give-up.
install_app_to_device() {
  local app="$1" udid="$2" attempt=0 out uninstalled=0
  log "Installing $app to $udid"
  while (( attempt < 3 )); do
    attempt=$((attempt + 1))
    if ! wait_for_unlock ios "$udid" "install"; then
      log "INSTALL FAILED: $udid stayed locked (waited ${UNLOCK_WAIT_SECS}s)."
      echo "  Unlock the phone (keep it awake) and tap Install on this build in the UI." >&2
      return 1
    fi
    # Capture output so we can read the REAL reason (devicectl buries it inside
    # a generic 3002). tee keeps it visible in the live log too.
    out="$(xcrun devicectl device install app --device "$udid" "$app" 2>&1)"
    local rc=$?
    printf '%s\n' "$out"
    if [[ $rc -eq 0 ]]; then
      return 0
    fi
    # Disk-full never succeeds on retry — stop immediately with the real numbers.
    if printf '%s' "$out" | grep -qiE "Insufficient storage|not enough space"; then
      log "INSTALL FAILED: the PHONE is out of storage."
      printf '%s\n' "$out" | grep -iE "bytes needed|available|DiskSpaceRequired" | sed 's/^/    /' >&2
      echo "  Free up space on the iPhone (the app needs well over 700 MB to stage)," >&2
      echo "  then tap Install on this build in the UI. No rebuild needed." >&2
      return 1
    fi
    # Packaging errors never succeed on retry either — stop and name the real cause.
    if printf '%s' "$out" | grep -qiE "DuplicateIdentifier|same identifier"; then
      log "INSTALL FAILED: bundle identifier collision (a framework shares the app's id)."
      printf '%s\n' "$out" | grep -iE "same identifier|DuplicateIdentifier" | sed 's/^/    /' >&2
      echo "  This is a build-packaging bug, not a device issue. Rebuild is required." >&2
      return 1
    fi
    # The copy already on the phone blocks this one (signed by another team /
    # different entitlements, or iOS refuses the replacement). Uninstalling
    # fixes that; opt-in (UBS_UNINSTALL_ON_CONFLICT, always on for launch runs)
    # because it wipes the app's data. At most once per install.
    if [[ "$uninstalled" == "0" && "${UBS_UNINSTALL_ON_CONFLICT:-0}" == "1" && -n "${UBS_BUNDLE_ID:-}" ]] \
       && printf '%s' "$out" | grep -qiE "installed application|already installed|MismatchedApplicationIdentifierEntitlement|upgrade|downgrade"; then
      log "Installed ${UBS_BUNDLE_ID} on $udid blocks this build — uninstalling (app data is wiped) and reinstalling"
      xcrun devicectl device uninstall app --device "$udid" "$UBS_BUNDLE_ID" 2>&1 | sed 's/^/    /' || true
      uninstalled=1; attempt=$((attempt - 1))
      continue
    fi
    # CoreDevice says the device can't install apps at all right now
    # ("capability Install Application is not supported", CoreDeviceError
    # 1001). Not transient: the device isn't ready for development from this
    # Mac. Show what the device reports instead of retrying.
    if printf '%s' "$out" | grep -qiE "capability .* is not supported|CoreDeviceError error 1001|com\.apple\.coredevice\.feature\.installapp"; then
      log "INSTALL FAILED: $udid isn't ready for app installs from this Mac (not a lock/sleep problem)."
      ios_device_diagnosis "$udid"
      return 1
    fi
    if printf '%s' "$out" | grep -qiE "This application's application-identifier entitlement|does not match|provisioning profile"; then
      log "INSTALL FAILED: signing/provisioning mismatch — rebuild required."
      printf '%s\n' "$out" | grep -iE "entitlement|provisioning|identifier" | head -4 | sed 's/^/    /' >&2
      echo "  If this device was never built for, run a Build with it selected so Xcode" >&2
      echo "  registers it in the provisioning profile; Install can then reuse that build." >&2
      return 1
    fi
    # Otherwise treat as transient (sleep/lock/network) and retry.
    (( attempt < 3 )) || break
    log "Install attempt $attempt failed (transient). Make sure the phone is unlocked & awake. Retrying in 5s…"
    sleep 5
  done
  log "INSTALL FAILED after 3 tries — phone locked, asleep, or off-network during transfer."
  echo "  Unlock the phone (keep it awake) and tap Install on this build in the UI." >&2
  return 1
}

# --- Install-only short-circuit -------------------------------------------- #
# The UI "Install" button re-pushes an already-built artifact to the phone
# without rebuilding. We skip straight to the install, with the same retries.
# Launch runs (the UI's Launch tab) reuse this path with two extra switches:
#   UBS_SKIP_INSTALL=1  don't install, just (re)launch what's on the device
#   UBS_SKIP_LAUNCH=1   install only; the server launches the app itself (iOS,
#                       so it can attach the console and pass launch args)
if [[ "${UBS_INSTALL_ONLY:-0}" == "1" ]]; then
  ART="${UBS_INSTALL_ARTIFACT:-}"
  SKIP_INSTALL="${UBS_SKIP_INSTALL:-0}"
  SKIP_LAUNCH="${UBS_SKIP_LAUNCH:-0}"
  [[ ${#DEVICES[@]} -gt 0 ]] || { log "ERROR: no target device is online (see deploy targets above)."; exit 1; }
  if [[ "$SKIP_INSTALL" == "1" ]]; then
    log "Launch-only: starting the installed app on ${#DEVICES[@]} device(s)"
    if [[ "$PLATFORM" == "android" ]]; then
      for serial in "${DEVICES[@]}"; do
        android_device_ready "$serial" || { INSTALL_FAILED+=("$serial"); continue; }
        if [[ "$SKIP_LAUNCH" != "1" ]]; then
          # Fresh start even when the app is already open (monkey would only
          # bring it to the front, keeping the old process and its args).
          [[ -n "${UBS_BUNDLE_ID:-}" ]] && "$ADB" -s "$serial" shell am force-stop "$UBS_BUNDLE_ID" >/dev/null 2>&1 || true
          launch_android_app "$serial"
        fi
        INSTALLED+=("$serial")
      done
      install_summary && { log "DONE"; exit 0; }
      exit 1
    fi
    # iOS launch-only: nothing to do here; the server launches the app.
    log "DONE"; exit 0
  fi
  log "Install-only: pushing existing artifact to ${#DEVICES[@]} device(s)"
  [[ -n "$ART" && -e "$ART" ]] || { log "ERROR: artifact not found: $ART"; exit 1; }
  if [[ "$PLATFORM" == "android" ]]; then
    for serial in "${DEVICES[@]}"; do
      if install_apk_to_device "$ART" "$serial"; then
        INSTALLED+=("$serial")
        if [[ "$SKIP_LAUNCH" != "1" ]]; then log "Installed on $serial. Launching…"; launch_android_app "$serial"; fi
      else
        INSTALL_FAILED+=("$serial")
      fi
    done
    install_summary && { log "DONE"; exit 0; }
    exit 1
  fi
  # If the artifact is an .xcarchive or .ipa we need the .app inside; devicectl
  # installs a .app bundle. Find one if we were handed a container.
  if [[ "$ART" == *.app ]]; then
    APP_PATH="$ART"
  else
    APP_PATH="$(/usr/bin/find "$(dirname "$ART")" -name '*.app' -type d -maxdepth 5 2>/dev/null | head -n1)"
  fi
  [[ -n "$APP_PATH" && -d "$APP_PATH" ]] || { log "ERROR: no .app found to install from $ART"; exit 1; }
  for udid in "${DEVICES[@]}"; do
    if install_app_to_device "$APP_PATH" "$udid"; then
      INSTALLED+=("$udid")
      if [[ "$SKIP_LAUNCH" != "1" ]]; then
        log "Installed on $udid. Launching…"
        ios_launch_app "$udid"
      fi
    else
      INSTALL_FAILED+=("$udid")
    fi
  done
  install_summary && { log "DONE"; exit 0; }
  exit 1
fi

# --- Distribute-only short-circuit ----------------------------------------- #
# The UI "Distribute" button re-exports an existing .xcarchive for App Store
# distribution and uploads it to TestFlight via the ASC API key. No rebuild.
if [[ "${UBS_DISTRIBUTE:-0}" == "1" ]]; then
  if [[ "$PLATFORM" != "ios" ]]; then
    log "ERROR: Distribute is TestFlight-only; not supported for $PLATFORM yet."; exit 1
  fi
  ARCH="${UBS_DISTRIBUTE_ARCHIVE:-}"
  log "Distribute: exporting archive for App Store and uploading to TestFlight"
  [[ -n "$ARCH" && -d "$ARCH" ]] || { log "ERROR: no .xcarchive at: $ARCH"; exit 1; }
  for v in UBS_ASC_KEY_ID UBS_ASC_ISSUER_ID UBS_ASC_KEY_PATH UBS_DEVELOPMENT_TEAM; do
    [[ -n "${!v:-}" ]] || { log "ERROR: $v is not set (App Store Connect key / team)."; exit 1; }
  done
  [[ -f "$UBS_ASC_KEY_PATH" ]] || { log "ERROR: ASC key file not found: $UBS_ASC_KEY_PATH"; exit 1; }

  EXPORT_DIR="${UBS_OUTPUT_DIR:-$(dirname "$ARCH")}/export"
  rm -rf "$EXPORT_DIR"; mkdir -p "$EXPORT_DIR"
  PLIST="$EXPORT_DIR/ExportOptions.plist"
  cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>teamID</key><string>$UBS_DEVELOPMENT_TEAM</string>
  <key>signingStyle</key><string>automatic</string>
  <key>destination</key><string>export</string>
  <key>uploadSymbols</key><true/>
</dict></plist>
PL

  log "xcodebuild -exportArchive (App Store distribution signing)"
  if ! xcodebuild -exportArchive \
      -archivePath "$ARCH" \
      -exportOptionsPlist "$PLIST" \
      -exportPath "$EXPORT_DIR" \
      -allowProvisioningUpdates \
      -authenticationKeyID "$UBS_ASC_KEY_ID" \
      -authenticationKeyIssuerID "$UBS_ASC_ISSUER_ID" \
      -authenticationKeyPath "$UBS_ASC_KEY_PATH"; then
    log "ERROR: exportArchive failed. If it says 'No Accounts with App Store Connect"
    echo "  Access' or auth -26000, your API key must be a TEAM key, not Individual." >&2
    exit 1
  fi

  IPA="$(/usr/bin/find "$EXPORT_DIR" -name '*.ipa' -maxdepth 2 | head -n1)"
  [[ -n "$IPA" && -f "$IPA" ]] || { log "ERROR: no .ipa produced by exportArchive."; exit 1; }
  # altool looks for AuthKey_<id>.p8 in a private_keys dir; point it at ours.
  export API_PRIVATE_KEYS_DIR="$(dirname "$UBS_ASC_KEY_PATH")"
  log "Uploading $IPA to App Store Connect / TestFlight"
  if ! xcrun altool --upload-app -t ios -f "$IPA" \
      --apiKey "$UBS_ASC_KEY_ID" --apiIssuer "$UBS_ASC_ISSUER_ID"; then
    log "ERROR: upload failed. Check the API key is a TEAM key with App Manager role,"
    echo "  and that the build version/bundle id are valid for this app in ASC." >&2
    exit 1
  fi
  log "DONE — uploaded to TestFlight. Processing on Apple's side takes a few minutes."
  exit 0
fi

# --- 1. Sync repo to exactly origin/<branch> ------------------------------- #
# The branch is chosen per project in the UI, so a hard reset to origin/<branch>
# is the intended "match the remote exactly" — it will NOT silently clobber your
# iOS delta as long as that delta lives on the branch you selected. If you build
# a branch whose iOS commits are only local and unpushed, reset discards them;
# push them to the branch first. We guard against building a branch that does
# not exist on the remote at all.
log "Syncing $PROJECT_DIR to origin/$BRANCH"
cd "$PROJECT_DIR"
git_net "git fetch" git fetch --prune origin
if ! git rev-parse --verify --quiet "origin/$BRANCH" >/dev/null; then
  log "ERROR: branch '$BRANCH' does not exist on origin."
  echo "  Push it first, or pick an existing branch in the project's settings." >&2
  echo "  Remote branches:" >&2
  git branch -r --format='    %(refname:short)' >&2 || true
  exit 1
fi
# -f: this dir is a disposable mirror, so discard local edits / untracked files
# that are "in the way" instead of refusing. Without it, a file Unity modified
# that upstream later deleted (or untracked + gitignored) blocks the checkout
# with "would be overwritten", and the reset below never gets to run.
git merge --abort 2>/dev/null || true
lfs_prefetch "origin/$BRANCH"
# Timed out + retried in case the prefetch missed an object and the smudge goes
# to the network anyway; checkout -f -B is safe to repeat.
git_net "git checkout" git checkout -f -B "$BRANCH" "origin/$BRANCH"
git reset --hard "origin/$BRANCH"
if [[ "${UBS_CLEAN_IGNORED:-0}" == "1" ]]; then
  git clean -fdx   # removes Library/ too — slow next build
else
  git clean -fd    # keep ignored files (Library/ survives) — fast
fi
git log -1 --oneline

# --- 1a. Optional merge of another branch into this one -------------------- #
# e.g. the 'ios' branch merges in 'main' so a push to main gets built on ios.
# CLEAN/fast-forward ONLY: a conflict aborts the merge AND the build, leaving
# origin untouched, so you resolve it by hand. A successful merge is pushed back
# to origin/<branch> so it persists (the build dir is reset each run).
if [[ -n "${UBS_MERGE_FROM:-}" && "$UBS_MERGE_FROM" != "$BRANCH" ]]; then
  MF="$UBS_MERGE_FROM"
  log "Merging origin/$MF into $BRANCH (clean-only; conflict will abort)"
  if ! git rev-parse --verify --quiet "origin/$MF" >/dev/null; then
    log "ERROR: merge source 'origin/$MF' does not exist."; exit 1
  fi
  # Record what is being merged (before merging, so a conflict still says):
  # line 1 = origin/$MF's head, line 2 = origin/$BRANCH's own tip. The server
  # shows the merged-in branch's head and the commits it brings.
  mkdir -p "$OUTPUT_DIR" && { git rev-parse "origin/$MF"; git rev-parse "origin/$BRANCH"; } \
    > "$OUTPUT_DIR/merge-from.txt" 2>/dev/null || true
  log "origin/$MF is at $(git log -1 --format='%h %s' "origin/$MF" 2>/dev/null || echo '?')"
  # The merge checks out main's new LFS files; fetch them first, with retries.
  lfs_prefetch "origin/$MF"
  # If already up to date (nothing to merge), this is a no-op and succeeds.
  # A failure that is NOT a conflict (network/auth during the LFS smudge, a
  # timeout) is retried from a clean reset; a real conflict is not.
  merge_ok=0; merge_try=1
  while :; do
    merge_rc=0
    with_timeout "$GIT_NET_TIMEOUT" git merge --no-edit --no-ff "origin/$MF" || merge_rc=$?
    [[ $merge_rc -eq 0 ]] && { merge_ok=1; break; }
    [[ -n "$(git diff --name-only --diff-filter=U 2>/dev/null)" ]] && break   # conflict
    (( merge_try >= GIT_NET_TRIES )) && break
    log "Merge failed (exit $merge_rc, not a conflict) — retrying ($((merge_try + 1))/$GIT_NET_TRIES)"
    git merge --abort 2>/dev/null || true
    git reset --hard "origin/$BRANCH"
    sleep $((merge_try * 5)); merge_try=$((merge_try + 1))
  done
  if [[ $merge_ok -eq 1 ]]; then
    # Did the merge actually add commits? If so, push it back so it persists
    # (unless the target says not to: then this build uses the merge locally).
    if [[ -n "$(git rev-list "origin/$BRANCH..HEAD" 2>/dev/null)" && "${UBS_MERGE_PUSH:-1}" != "1" ]]; then
      log "Merge clean — building the merged tree; not pushing it (push after merge is off for this target)"
    elif [[ -n "$(git rev-list "origin/$BRANCH..HEAD" 2>/dev/null)" ]]; then
      log "Merge clean — pushing updated $BRANCH back to origin"
      if ! git_net "git push" git push origin "$BRANCH"; then
        log "WARNING: merge succeeded locally but push to origin/$BRANCH failed."
        echo "  Building the merged tree anyway, but origin was NOT updated." >&2
      fi
    else
      log "$BRANCH already contains origin/$MF — nothing to merge."
    fi
  else
    # Conflict (or other merge failure): abort cleanly and stop. Do NOT build a
    # half-merged tree, and do NOT touch origin.
    conflicts="$(git diff --name-only --diff-filter=U 2>/dev/null || true)"
    git merge --abort 2>/dev/null || true
    if [[ -n "$conflicts" ]]; then
      log "MERGE CONFLICT: origin/$MF does not merge cleanly into $BRANCH."
      echo "  The build is aborted and origin/$BRANCH is untouched." >&2
      echo "  Resolve by hand:  git checkout $BRANCH && git merge origin/$MF" >&2
      echo "  …fix conflicts, commit, push, then rebuild." >&2
      printf '%s\n' "$conflicts" | sed 's/^/    /' >&2
    else
      [[ $merge_rc -eq 124 ]] && why="timed out after ${GIT_NET_TIMEOUT}s" || why="exit $merge_rc"
      log "ERROR: merging origin/$MF into $BRANCH failed ($why) — NOT a conflict."
      echo "  Usually network/auth to origin while git-lfs fetched files (see git's" >&2
      echo "  error above). origin/$BRANCH is untouched; rebuild to try again." >&2
    fi
    exit 2
  fi
  git log -1 --oneline
fi

# Capture the commit actually being built (AFTER any merge), for build-info.json.
BUILD_COMMIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo "")"
# Also record it NOW (full sha), so a build that fails later in Unity/Xcode still
# tells the server which commit it attempted — the repo-status panel uses this to
# tell "built and failed" apart from "never attempted" (e.g. a missed webhook).
mkdir -p "$OUTPUT_DIR" && git rev-parse HEAD > "$OUTPUT_DIR/commit.txt" 2>/dev/null || true

# --- 1b. Install the build entry point AFTER the clean --------------------- #
# The clean above wipes untracked files, so BuildScript.cs must be (re)written
# here on every build rather than relying on it being committed. The service
# owns this file; the repo need not contain it.
EDITOR_DIR="$PROJECT_DIR/Assets/Editor"
mkdir -p "$EDITOR_DIR"
if [[ -f "$HERE/BuildScript.cs" ]]; then
  cp "$HERE/BuildScript.cs" "$EDITOR_DIR/BuildScript.cs"
  log "Installed BuildScript.cs into Assets/Editor/"
else
  log "ERROR: $HERE/BuildScript.cs not found — cannot install build entry point"
  exit 1
fi

# --- 2. Ensure correct editor (fast path: already installed = do nothing) -- #
TARGET_VERSION="$(awk -F': ' '/m_EditorVersion:/ {print $2; exit}' \
  "$PROJECT_DIR/ProjectSettings/ProjectVersion.txt" | tr -d '[:space:]')"
log "Project targets Unity $TARGET_VERSION"

# Confirm the CLI is authenticated before we rely on it; an unauthenticated
# CLI returns an error string, not a JSON list, which used to crash the parser.
if ! unity auth status >/dev/null 2>&1; then
  log "ERROR: Unity CLI is not signed in."
  echo "  'unity auth status' failed. For unattended builds set a service account:" >&2
  echo "    export UNITY_SERVICE_ACCOUNT_ID=...    export UNITY_SERVICE_ACCOUNT_SECRET=..." >&2
  echo "  (these live in the launchd plist; a hand-run shell won't have them unless you export them)" >&2
  echo "  Or sign in interactively once with: unity auth login" >&2
  exit 1
fi

# Parse the editor list via the shared helper, which normalizes the CLI's
# envelope (data.items, "location" path key) into [{version,path}]. A non-zero
# exit means the output wasn't the expected shape, so we never run uninstalls
# against something we couldn't read. ($HERE set at the top of the script.)
_editors_raw="$(unity editors -i --json 2>/dev/null || true)"
editors_parsed="$(printf '%s' "$_editors_raw" | python3 -I "$HERE/parse_editors.py" 2>/dev/null)" && list_ok=1 || list_ok=0

if [[ "$list_ok" != "1" ]]; then
  log "WARNING: could not parse 'unity editors -i --json' output."
  echo "  Raw output was:" >&2
  printf '  %s\n' "$_editors_raw" >&2
  echo "  Skipping version management and attempting install of $TARGET_VERSION directly." >&2
  editors_parsed="[]"
fi

# Platform build-support modules. Android needs the SDK/NDK and OpenJDK child
# modules too, or the Gradle step fails. Override with UBS_UNITY_MODULES
# (space-separated) if your CLI uses different module ids.
if [[ -n "${UBS_UNITY_MODULES:-}" ]]; then
  read -r -a UNITY_MODULES <<< "$UBS_UNITY_MODULES"
elif [[ "$PLATFORM" == "android" ]]; then
  UNITY_MODULES=(android android-sdk-ndk-tools android-open-jdk)
else
  UNITY_MODULES=(ios)
fi

has_version() { printf '%s' "$editors_parsed" | python3 -I -c '
import sys, json
want = sys.argv[1]
sys.exit(0 if any(e["version"]==want for e in json.load(sys.stdin)) else 1)
' "$1"; }

if has_version "$TARGET_VERSION"; then
  log "Unity $TARGET_VERSION already installed — fast path"
else
  log "Unity $TARGET_VERSION not installed"
  # Only reclaim disk when we could actually READ the list — never guess.
  if [[ "${UBS_RECLAIM_DISK:-1}" == "1" && "$list_ok" == "1" ]]; then
    log "Reclaiming disk: removing other editor versions"
    printf '%s' "$editors_parsed" | python3 -I -c '
import sys, json, subprocess
target = sys.argv[1]
for e in json.load(sys.stdin):
    v = e["version"]
    if v != target:
        print("uninstalling", v); subprocess.run(["unity","uninstall","-e",v], check=False)
' "$TARGET_VERSION"
  fi
  log "Installing Unity $TARGET_VERSION with modules: ${UNITY_MODULES[*]}"
  unity install "$TARGET_VERSION" -m "${UNITY_MODULES[@]}"
  # Re-read so we can resolve the path below (same normalizing helper).
  editors_parsed="$(unity editors -i --json 2>/dev/null | python3 -I "$HERE/parse_editors.py" 2>/dev/null || echo '[]')"
fi

UNITY_BIN="$(printf '%s' "$editors_parsed" | python3 -I -c '
import sys, json
want = sys.argv[1]
for e in json.load(sys.stdin):
    if e["version"]==want: print(e.get("path","")); break
' "$TARGET_VERSION" 2>/dev/null)"
UNITY_EXEC="$UNITY_BIN/Contents/MacOS/Unity"
[[ -x "$UNITY_EXEC" ]] || UNITY_EXEC="$HOME/Applications/Unity/Hub/Editor/$TARGET_VERSION/Unity.app/Contents/MacOS/Unity"
if [[ ! -x "$UNITY_EXEC" ]]; then
  log "ERROR: could not locate the Unity executable for $TARGET_VERSION"
  echo "  Looked at: $UNITY_EXEC" >&2
  exit 1
fi
log "Unity executable: $UNITY_EXEC"

# --- 2a. Verify the platform build-support module, not just the version ---- #
# An editor can be installed (fast path above) yet lack this platform's module,
# e.g. installed earlier for iOS only. Module presence = its PlaybackEngines dir,
# which sits next to Unity.app (Hub layout) or inside it (older layouts).
EDITOR_ROOT="$(cd "$(dirname "$UNITY_EXEC")/../../.." && pwd)"   # dir containing Unity.app
module_missing() {
  local pe
  for pe in "$EDITOR_ROOT/PlaybackEngines" "$EDITOR_ROOT/Unity.app/Contents/PlaybackEngines"; do
    if [[ "$PLATFORM" == "android" ]]; then
      [[ -d "$pe/AndroidPlayer" && -d "$pe/AndroidPlayer/SDK" && -d "$pe/AndroidPlayer/NDK" \
         && -d "$pe/AndroidPlayer/OpenJDK" ]] && { echo ""; return 1; }
    else
      [[ -d "$pe/iOSSupport" ]] && { echo ""; return 1; }
    fi
  done
  if [[ "$PLATFORM" == "android" ]]; then
    echo "Android Build Support (+ Android SDK & NDK Tools + OpenJDK)"
  else
    echo "iOS Build Support"
  fi
  return 0
}
if MISSING="$(module_missing)"; then
  log "Unity $TARGET_VERSION is missing: $MISSING — installing module(s) ${UNITY_MODULES[*]}"
  unity install "$TARGET_VERSION" -m "${UNITY_MODULES[@]}" || true
  if MISSING="$(module_missing)"; then
    log "ERROR: $MISSING is still not installed for Unity $TARGET_VERSION."
    echo "  Looked under: $EDITOR_ROOT/PlaybackEngines" >&2
    echo "  Add it in Unity Hub → Installs → $TARGET_VERSION → Add modules, then rebuild." >&2
    exit 1
  fi
fi
log "$BUILD_TARGET build support present"

# Run a Unity batchmode -executeMethod call, streaming its log live. Unity on
# macOS can't log to /dev/stdout, so we log to a file and tail it. Returns
# Unity's exit code. Args: <method> <logfile>
run_unity_method() {
  local method="$1" ulog="$2"; shift 2
  mkdir -p "$(dirname "$ulog")"; : > "$ulog"
  tail -n +1 -f "$ulog" & local tpid=$!
  local prev_trap; prev_trap="$(trap -p EXIT || true)"
  trap "kill $tpid 2>/dev/null || true" EXIT
  set +e
  "$UNITY_EXEC" -batchmode -nographics -quit \
    -projectPath "$PROJECT_DIR" \
    -executeMethod "$method" \
    -buildTarget "$BUILD_TARGET" -logFile "$ulog" "$@"
  local rc=$?
  set -e
  sleep 1; kill "$tpid" 2>/dev/null || true
  eval "${prev_trap:-trap - EXIT}"
  return $rc
}

# --- 2b. Optional, project-defined pre-build steps ------------------------- #
# These come from the project's config as a JSON array of {name,type,value}.
# type "executeMethod" runs a Unity batchmode method; type "shell" runs a
# command in the project dir. They run IN ORDER and the FIRST failure aborts
# the whole build (e.g. blob build -> CCD upload must both succeed before the
# player build, or the client would ship wrong content). The service knows
# nothing about what these steps do; they're entirely yours.
PRE_STEPS_JSON="${UBS_PRE_BUILD_STEPS:-[]}"
step_count="$(printf '%s' "$PRE_STEPS_JSON" | python3 -I -c 'import sys,json; print(len(json.load(sys.stdin)))' 2>/dev/null || echo 0)"
if [[ "$step_count" != "0" ]]; then
  log "Running $step_count pre-build step(s)"
  for i in $(seq 0 $((step_count-1))); do
    s_name="$(printf '%s' "$PRE_STEPS_JSON" | python3 -I -c "import sys,json;print(json.load(sys.stdin)[$i].get('name',''))")"
    s_type="$(printf '%s' "$PRE_STEPS_JSON" | python3 -I -c "import sys,json;print(json.load(sys.stdin)[$i].get('type',''))")"
    s_value="$(printf '%s' "$PRE_STEPS_JSON" | python3 -I -c "import sys,json;print(json.load(sys.stdin)[$i].get('value',''))")"
    log "Pre-build step $((i+1))/$step_count: ${s_name:-$s_value} [$s_type]"
    if [[ "$s_type" == "executeMethod" ]]; then
      if ! run_unity_method "$s_value" "$OUTPUT_DIR/prestep-$((i+1)).unity.log"; then
        log "ERROR: pre-build step '$s_name' (executeMethod $s_value) failed — aborting build."
        tail -n 40 "$OUTPUT_DIR/prestep-$((i+1)).unity.log" 2>/dev/null || true
        exit 1
      fi
    elif [[ "$s_type" == "shell" ]]; then
      # Run in the project dir with the same UBS_* env already exported.
      ( cd "$PROJECT_DIR" && bash -lc "$s_value" ) || {
        log "ERROR: pre-build step '$s_name' (shell) failed — aborting build."; exit 1; }
    else
      log "ERROR: unknown pre-build step type '$s_type' — aborting build."; exit 1
    fi
    log "Pre-build step $((i+1)) OK"
  done
  log "All pre-build steps succeeded"
fi

# --- 2c. Release guard: no debug-only defines in a release target ---------- #
# UBS_FORBIDDEN_DEFINES is set only for release targets (the project's
# debug-only list). Checked after the pre-build steps, so it sees what Unity
# will compile with: the target's own defines AND whatever ProjectSettings
# holds for this platform (a debug define committed to the repo counts too).
if [[ -n "${UBS_FORBIDDEN_DEFINES:-}" ]]; then
  bad_defines="$(python3 -I - "$PROJECT_DIR/ProjectSettings/ProjectSettings.asset" "$PLATFORM" <<'PY'
import os, re, sys
path, plat = sys.argv[1], sys.argv[2]
split = lambda v: {t for t in re.split(r"[;,\s]+", v or "") if t}
forbidden = split(os.environ.get("UBS_FORBIDDEN_DEFINES"))
found = split(os.environ.get("UBS_SCRIPTING_DEFINES"))
# scriptingDefineSymbols keys: build target group names (newer Unity) or numbers.
keys = {"android": {"Android", "7"}, "ios": {"iPhone", "iOS", "4"}}.get(plat, set())
try:
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
except OSError:
    lines = []
inside, indent = False, None
for ln in lines:
    if re.match(r"^\s*scriptingDefineSymbols:\s*$", ln):
        inside, indent = True, None
        continue
    if inside:
        m = re.match(r"^(\s+)([^:]+):\s*(.*)$", ln)
        if not m or (indent is not None and len(m.group(1)) != indent):
            inside = False
            continue
        indent = len(m.group(1))
        if m.group(2).strip() in keys:
            found |= split(m.group(3))
print(" ".join(sorted(found & forbidden)))
PY
)"
  if [[ -n "$bad_defines" ]]; then
    log "ERROR: release target would ship debug-only define(s): $bad_defines"
    echo "  Remove them from the target's scripting defines, or from ProjectSettings in the repo." >&2
    echo "  (The project's debug-only defines are listed in its ⚙ Project settings.)" >&2
    exit 1
  fi
  log "Release guard: none of the debug-only defines (${UBS_FORBIDDEN_DEFINES}) are set"
fi

# --- 3. Unity batchmode build -> Xcode project (iOS) / APK|AAB (Android) --- #
log "Running Unity batchmode build ($BUILD_TARGET)"
if [[ "$PLATFORM" == "android" ]]; then
  # Release signing: if a keystore is configured it MUST be complete — never
  # silently fall back to the debug key for a build you meant to sign.
  if [[ -n "${UBS_KEYSTORE_PATH:-}" ]]; then
    [[ -f "$UBS_KEYSTORE_PATH" ]] || { log "ERROR: keystore not found: $UBS_KEYSTORE_PATH"; exit 1; }
    [[ -n "${UBS_KEYSTORE_ALIAS:-}" ]] || { log "ERROR: keystore set but no key alias."; exit 1; }
    if [[ -z "${UBS_KEYSTORE_PASS:-}" ]]; then
      log "ERROR: no password for keystore $UBS_KEYSTORE_PATH."
      echo "  Add it to config.json under \"android_keystores\" (keyed by that path, or" >&2
      echo "  \"default\"), then restart the server." >&2
      exit 1
    fi
    log "Signing with release keystore $(basename "$UBS_KEYSTORE_PATH") (alias $UBS_KEYSTORE_ALIAS)"
  else
    log "No keystore configured — Unity debug keystore (fine for sideloading / Quest dev)"
  fi
  EXT="apk"; [[ "${UBS_ANDROID_AAB:-0}" == "1" ]] && EXT="aab"
  rm -rf "$ANDROID_OUT_DIR"; mkdir -p "$ANDROID_OUT_DIR"
  # Name the file after package + build number so downloads are self-describing.
  ART_NAME="$(printf '%s' "${UBS_BUNDLE_ID:-app}" | tr -c 'A-Za-z0-9._-' '_')-${UBS_BUILD_NUMBER:-local}.$EXT"
  PLAYER_OUT="$ANDROID_OUT_DIR/$ART_NAME"
  UNITY_LOG="$OUTPUT_DIR/android.unity-build.log"
else
  rm -rf "$XCODE_BUILD_DIR"
  PLAYER_OUT="$XCODE_BUILD_DIR"
  UNITY_LOG="${XCODE_BUILD_DIR%/}.unity-build.log"
fi

# Unity in batchmode wants to open and own its log file; handing it /dev/stdout
# fails on macOS ("Unable to open log file, exiting"). So we log to a real file
# and tail it into our output, which gives the live stream without the handle
# problem. We background a tailer, run Unity, then stop the tailer.
mkdir -p "$(dirname "$UNITY_LOG")"
: > "$UNITY_LOG"
tail -n +1 -f "$UNITY_LOG" & TAIL_PID=$!
# Make sure the tailer dies even if Unity crashes the script.
trap '[[ -n "${TAIL_PID:-}" ]] && kill "$TAIL_PID" 2>/dev/null || true' EXIT

set +e
"$UNITY_EXEC" -batchmode -nographics -quit \
  -projectPath "$PROJECT_DIR" \
  -executeMethod "${UBS_BUILD_METHOD:-BuildScript.PerformiOSBuild}" \
  -buildTarget "$BUILD_TARGET" -logFile "$UNITY_LOG" \
  -customBuildPath "$PLAYER_OUT"
UNITY_RC=$?
set -e

# Let the tailer flush the last lines, then stop it.
sleep 1
kill "$TAIL_PID" 2>/dev/null || true
trap - EXIT

if [[ $UNITY_RC -ne 0 ]]; then
  log "Unity build failed (exit $UNITY_RC). Last lines of the Unity log:"
  tail -n 40 "$UNITY_LOG" || true
  exit $UNITY_RC
fi

# Record version/build-number/commit for the server to read back and display.
# bundleVersion lives in ProjectSettings.asset (YAML: "  bundleVersion: 1.4.2").
BUILD_VERSION="$(grep -m1 '  bundleVersion:' "$PROJECT_DIR/ProjectSettings/ProjectSettings.asset" 2>/dev/null \
  | sed 's/.*bundleVersion:[[:space:]]*//' | tr -d '\r' || echo "")"
python3 -I - "$OUTPUT_DIR/build-info.json" <<PYEOF || true
import json, sys
json.dump({
    "version": "${BUILD_VERSION}".strip(),
    "build_number": "${UBS_BUILD_NUMBER:-}".strip(),
    "commit_sha": "${BUILD_COMMIT_SHA:-}".strip(),
}, open(sys.argv[1], "w"), indent=2)
PYEOF
log "Recorded build-info.json: version=${BUILD_VERSION} build=${UBS_BUILD_NUMBER:-} commit=${BUILD_COMMIT_SHA:-}"

# --- 4a. Android: Unity already produced the APK/AAB; optionally adb install - #
if [[ "$PLATFORM" == "android" ]]; then
  if [[ ! -f "$PLAYER_OUT" ]]; then
    # Unity occasionally adjusts the name; take whatever it wrote.
    PLAYER_OUT="$(ls -1t "$ANDROID_OUT_DIR"/*.apk "$ANDROID_OUT_DIR"/*.aab 2>/dev/null | head -n1 || true)"
  fi
  [[ -n "$PLAYER_OUT" && -f "$PLAYER_OUT" ]] || {
    log "ERROR: Unity reported success but no .apk/.aab is in $ANDROID_OUT_DIR"; exit 1; }
  log "Artifact: $PLAYER_OUT ($(du -h "$PLAYER_OUT" | cut -f1))"
  if [[ "$DEPLOY" == "1" ]]; then
    if [[ ${#DEVICES[@]} -eq 0 ]]; then
      log "Deploy requested but no target device is online (see deploy targets at the top)."
      resolve_adb && { echo "  Connected devices right now:" >&2; "$ADB" devices -l 2>&1 | sed 's/^/    /' >&2; } || true
    else
      for serial in "${DEVICES[@]}"; do
        if install_apk_to_device "$PLAYER_OUT" "$serial"; then
          INSTALLED+=("$serial")
          if [[ "${UBS_SKIP_LAUNCH:-0}" == "1" ]]; then log "Installed on $serial (the server launches it and saves its log)."
          else log "Installed on $serial. Launching…"; launch_android_app "$serial"; fi
        else
          INSTALL_FAILED+=("$serial")
        fi
      done
      # Same as iOS: the build is good even if an install didn't land; Install
      # can push it later.
      install_summary || { log "DONE (build succeeded, some installs pending — see above)"; exit 0; }
    fi
  fi
  log "DONE"; exit 0
fi

# --- 4. Xcode compile/sign + optional device install ----------------------- #
log "Building Xcode project"
cd "$XCODE_BUILD_DIR"
if [[ -d "Unity-iPhone.xcworkspace" ]]; then
  SCHEME_FLAG=(-workspace "Unity-iPhone.xcworkspace")
else
  SCHEME_FLAG=(-project "Unity-iPhone.xcodeproj")
fi

# Device detection — made explicit and loud so a missed device is visible in the
# log instead of silently falling through to "archive only". The server already
# picked online targets, but a Unity build takes a while: re-check each one.
AVAIL=()
if [[ "$DEPLOY" == "1" ]]; then
  if [[ ${#DEVICES[@]} -eq 0 ]]; then
    log "Deploy requested but no target device is online (see deploy targets at the top)."
    echo "  Connected devices right now:" >&2
    xcrun devicectl list devices 2>&1 | sed 's/^/    /' >&2 || true
  else
    log "Deploy requested — checking ${#DEVICES[@]} device(s): ${DEVICES[*]}"
    # devicectl JSON, matched exactly on UDID. The pretty table appends
    # " (UDID)" and lists unreachable devices, so JSON is far more reliable.
    DEV_JSON_FILE="$(mktemp -t devicectl)"
    xcrun devicectl list devices --json-output "$DEV_JSON_FILE" >/dev/null 2>&1 || true
    xcrun devicectl list devices 2>/dev/null | sed 's/^/    /' || true
    FOUND="$(python3 -I -c '
import sys, json
try: data = json.load(open(sys.argv[1]))
except Exception: sys.exit(0)
seen = {}
for d in (data.get("result") or {}).get("devices") or []:
    udid = (d.get("hardwareProperties") or {}).get("udid") or d.get("identifier") or ""
    state = ((d.get("connectionProperties") or {}).get("tunnelState") or "").lower()
    seen[udid] = state
for want in sys.argv[2:]:
    if want in seen and seen[want] != "unavailable":
        print(want)
' "$DEV_JSON_FILE" "${DEVICES[@]}" 2>/dev/null || true)"
    rm -f "$DEV_JSON_FILE"
    for udid in "${DEVICES[@]}"; do
      if printf '%s\n' "$FOUND" | grep -qx "$udid" \
         || xcrun devicectl list devices 2>/dev/null | grep -q "$udid"; then
        AVAIL+=("$udid"); log "Device $udid found — will install after build."
      else
        log "Device $udid NOT reachable now — skipping it (Install it later)."
        echo "  Check: plugged in or on the same WiFi, unlocked, trusted, Developer Mode on." >&2
        INSTALL_FAILED+=("$udid")
      fi
    done
  fi
fi

# Automatic signing — this is the command-line equivalent of opening Xcode,
# picking your team, and letting it manage the provisioning profile for you.
# The Unity-generated project defaults to MANUAL signing (which demands a named
# profile and fails with "requires a provisioning profile"); CODE_SIGN_STYLE=
# Automatic + DEVELOPMENT_TEAM + -allowProvisioningUpdates makes xcodebuild
# create/download the managed profile and sign with it, no GUI step.
SIGN_SETTINGS=(
  -allowProvisioningUpdates
  CODE_SIGN_STYLE=Automatic
  DEVELOPMENT_TEAM="$UBS_DEVELOPMENT_TEAM"
)
# NOTE: we deliberately do NOT pass PRODUCT_BUNDLE_IDENTIFIER here. A build
# setting on the xcodebuild command line applies to EVERY target, which stamps
# the app's bundle id onto UnityFramework.framework too — iOS then rejects the
# install with "DuplicateIdentifier: parent bundle has the same identifier as
# sub-bundle". Unity already sets the correct per-target bundle ids in the
# project, so we leave them alone and only drive signing.

# --- 4s. iOS Simulator build: no signing, no device ----------------------- #
# The Simulator runs unsigned apps, so no Team ID or provisioning is needed.
# The .app is copied out of DerivedData (then deleted: it's several GB) to
# $OUTPUT_DIR/simulator/, where the server finds it; the server installs it on
# simulators with `simctl install` after the build.
# Some plugins ship frameworks built for iPhones only (Unity's WebRTC package
# doesn't support the Simulator at all), which fails the link with "building
# for 'iOS-simulator', but linking in dylib ... built for 'iOS'". On Apple
# silicon the Simulator runs the same arm64 code as a phone, so such a
# framework is relabelled as a Simulator binary (vtool) and ad-hoc re-signed.
# Only this build's copy of the Xcode project is touched; device builds never
# see it. Code that needs real hardware (camera, hardware video encoders) may
# still fail at runtime in the Simulator. UBS_SIM_PATCH_FRAMEWORKS=0 turns it off.
patch_device_frameworks_for_sim() {
  local root="$1" fw name bin info archs minos sdk n=0 src tmp
  sdk="$(xcrun --sdk iphonesimulator --show-sdk-version 2>/dev/null || echo "")"
  while IFS= read -r -d '' fw; do
    name="$(basename "$fw" .framework)"
    bin="$fw/$name"
    [[ -f "$bin" ]] || continue
    info="$(xcrun vtool -show-build "$bin" 2>/dev/null || true)"
    # Already has a Simulator build, or isn't an iOS device binary: leave it.
    if grep -qiE "platform +IOSSIMULATOR|LC_VERSION_MIN_.*SIMULATOR" <<<"$info"; then continue; fi
    if ! grep -qiE "platform +IOS([[:space:]]|$)|LC_VERSION_MIN_IPHONEOS" <<<"$info"; then continue; fi
    archs="$(lipo -archs "$bin" 2>/dev/null || true)"
    if [[ " $archs " != *" arm64 "* ]]; then
      log "  $name.framework: device-only and no arm64 slice ($archs) — can't patch it for the Simulator"
      continue
    fi
    minos="$(awk '/minos/ {print $2; exit}' <<<"$info")"
    minos="${minos:-15.0}"
    src="$bin"; tmp="$bin.ubs-sim"
    if [[ "$archs" != "arm64" ]]; then
      lipo -thin arm64 "$bin" -output "$tmp.thin" && src="$tmp.thin"
    fi
    if xcrun vtool -arch arm64 -set-build-version iossim "$minos" "${sdk:-$minos}" -replace \
         -output "$tmp" "$src" >/dev/null 2>&1; then
      mv -f "$tmp" "$bin"
      codesign -f -s - "$bin" >/dev/null 2>&1 || true
      log "  Patched $name.framework for the Simulator (device arm64 → iOS Simulator, minOS $minos)"
      n=$((n + 1))
    else
      log "  $name.framework: vtool couldn't relabel it — the link will likely fail on it"
    fi
    rm -f "$tmp" "$tmp.thin"
  done < <(/usr/bin/find "$root/Frameworks" "$root/Libraries" -type d -name '*.framework' \
             -not -path '*.xcframework/*' -print0 2>/dev/null)
  [[ $n -gt 0 ]] && echo "  ($n device-only framework(s) patched; they may not work fully in the Simulator)" >&2
  return 0
}

if [[ "${UBS_IOS_SDK:-device}" == "simulator" ]]; then
  DERIVED_DATA="$XCODE_BUILD_DIR/DerivedData"
  mkdir -p "$DERIVED_DATA"
  if [[ "${UBS_SIM_PATCH_FRAMEWORKS:-1}" == "1" ]]; then
    log "Checking plugin frameworks for Simulator support"
    patch_device_frameworks_for_sim "$XCODE_BUILD_DIR"
  fi
  log "Building for the iOS Simulator (unsigned)"
  xcodebuild "${SCHEME_FLAG[@]}" -scheme Unity-iPhone -configuration Release \
    -sdk iphonesimulator -destination 'generic/platform=iOS Simulator' \
    -derivedDataPath "$DERIVED_DATA" \
    CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build
  SIM_APP="$(/usr/bin/find "$DERIVED_DATA/Build/Products" -maxdepth 2 -type d \
               -path '*-iphonesimulator/*.app' 2>/dev/null | head -n1)"
  if [[ -z "$SIM_APP" || ! -d "$SIM_APP" ]]; then
    log "ERROR: xcodebuild succeeded but no Simulator .app is in $DERIVED_DATA/Build/Products"
    exit 1
  fi
  rm -rf "$OUTPUT_DIR/simulator"; mkdir -p "$OUTPUT_DIR/simulator"
  ditto "$SIM_APP" "$OUTPUT_DIR/simulator/$(basename "$SIM_APP")"
  rm -rf "$DERIVED_DATA"
  ARCHS_BUILT="$(lipo -archs "$OUTPUT_DIR/simulator/$(basename "$SIM_APP")/Frameworks/UnityFramework.framework/UnityFramework" 2>/dev/null || true)"
  log "Simulator app: $OUTPUT_DIR/simulator/$(basename "$SIM_APP")${ARCHS_BUILT:+ ($ARCHS_BUILT)}"
  if [[ ${#DEVICES[@]} -gt 0 ]]; then
    echo "  (Simulator build: real devices can't run it — skipped ${DEVICES[*]})" >&2
  fi
  log "DONE"
  exit 0
fi

if [[ -z "${UBS_DEVELOPMENT_TEAM:-}" ]]; then
  log "ERROR: no Apple Team ID set for this project — signing will fail."
  echo "  Set the Team ID in the project's settings in the UI." >&2
  exit 1
fi

# Keep ALL Xcode intermediates on the (roomy) output volume, not the mini's
# small internal drive. For an IL2CPP Unity build, DerivedData is several GB per
# build; without this it defaults to ~/Library/Developer/Xcode/DerivedData on
# the internal disk and fills it. Both build and archive use this path, and it
# lives under the per-build output dir so retention cleans it up too.
DERIVED_DATA="$XCODE_BUILD_DIR/DerivedData"
mkdir -p "$DERIVED_DATA"

if [[ "$DEPLOY" == "1" && ${#AVAIL[@]} -gt 0 ]]; then
  FIRST="${AVAIL[0]}"
  log "Building for device $FIRST and installing to ${#AVAIL[@]} device(s) (automatic signing)"
  xcodebuild "${SCHEME_FLAG[@]}" -scheme Unity-iPhone -configuration Release \
    -destination "id=$FIRST" "${SIGN_SETTINGS[@]}" \
    -derivedDataPath "$DERIVED_DATA" build
  APP_PATH="$(/usr/bin/find "$DERIVED_DATA" -name '*.app' -maxdepth 5 -type d | head -n1)"
  # Also archive, so a successful device build is still promotable to TestFlight
  # and downloadable even if the phone install step can't land right now.
  log "Archiving the signed build for distribution/download"
  xcodebuild "${SCHEME_FLAG[@]}" -scheme Unity-iPhone -configuration Release -sdk iphoneos \
    "${SIGN_SETTINGS[@]}" -derivedDataPath "$DERIVED_DATA" \
    -archivePath "$XCODE_BUILD_DIR/build.xcarchive" archive \
    >/dev/null 2>&1 || log "  (archive step skipped/failed — device build still OK)"

  for udid in "${AVAIL[@]}"; do
    if [[ "$udid" != "$FIRST" ]]; then
      # Incremental re-build against THIS device: near-instant (same arch, same
      # DerivedData), but it makes automatic signing register the device and
      # refresh the profile — e.g. an iPad that's never been built for.
      log "Refreshing signing for $udid"
      xcodebuild "${SCHEME_FLAG[@]}" -scheme Unity-iPhone -configuration Release \
        -destination "id=$udid" "${SIGN_SETTINGS[@]}" \
        -derivedDataPath "$DERIVED_DATA" build >/dev/null 2>&1 \
        || log "  (signing refresh for $udid failed — trying the install anyway)"
    fi
    if install_app_to_device "$APP_PATH" "$udid"; then
      INSTALLED+=("$udid")
      if [[ "${UBS_SKIP_LAUNCH:-0}" == "1" ]]; then
        log "Installed on $udid (the server launches it and saves its console log)."
      else
        log "Installed on $udid. Launching…"
        ios_launch_app "$udid"
      fi
    else
      INSTALL_FAILED+=("$udid")
    fi
  done
  # Build succeeded; an install that didn't land doesn't fail the build — the
  # artifact is good, and the UI's Install button can push it later.
  install_summary && log "DONE" || log "DONE (build succeeded, some installs pending — see above)"
  exit 0
else
  [[ "$DEPLOY" == "1" ]] && log "Deploy requested but no device reachable — archiving" || log "Archiving only"
  xcodebuild "${SCHEME_FLAG[@]}" -scheme Unity-iPhone -configuration Release -sdk iphoneos \
    "${SIGN_SETTINGS[@]}" -derivedDataPath "$DERIVED_DATA" \
    -archivePath "$XCODE_BUILD_DIR/build.xcarchive" archive
  log "Archive at $XCODE_BUILD_DIR/build.xcarchive"
fi
log "DONE"