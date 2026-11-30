#!/bin/bash
# One-time setup for Android Emulators on the build Mac: a standalone Android
# SDK with the emulator + one ARM64 system image + a first AVD, all on the
# drive you point it at (the USB drive), not the internal disk.
#
#   ./dev/setup-android-emulator.sh                 # SDK next to output_root (config.json)
#   ./dev/setup-android-emulator.sh /Volumes/GameDev/android-sdk
#   IMAGE="system-images;android-35;google_apis;arm64-v8a" ./dev/setup-android-emulator.sh
#
# Then set (or keep the default for) "android_emulator_sdk" in config.json and
# restart the server. More AVDs: Devices → + Sim / Emu in the UI.
#
# Java: sdkmanager / avdmanager need a JDK. The OpenJDK inside a Unity editor's
# Android module is used if JAVA_HOME isn't set — nothing else to install.
# adb: the server keeps using the adb it already has; this SDK's own
# platform-tools are not installed (two adb versions fight over the server).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
CONFIG="${UBS_CONFIG:-$ROOT/config/config.json}"
IMAGE="${IMAGE:-system-images;android-34;google_apis;arm64-v8a}"
AVD_NAME="${AVD_NAME:-Pixel_7_API_34}"
AVD_DEVICE="${AVD_DEVICE:-pixel_7}"

log() { printf '\n\033[1m>>> %s\033[0m\n' "$*"; }

# --- where ------------------------------------------------------------------ #
SDK="${1:-}"
if [[ -z "$SDK" && -f "$CONFIG" ]]; then
  SDK="$(python3 -I - "$CONFIG" <<'PY'
import json, os, sys
c = json.load(open(sys.argv[1]))
if c.get("android_emulator_sdk"):
    print(os.path.expanduser(c["android_emulator_sdk"]))
else:
    out = os.path.expanduser(c.get("output_root") or os.path.join(c.get("builds_root", "~/builds"), "output"))
    print(os.path.join(os.path.dirname(out.rstrip("/")), "android-sdk"))
PY
)"
fi
[[ -n "$SDK" ]] || { echo "usage: $0 <sdk dir>   (or set output_root in config.json)" >&2; exit 1; }
AVD_HOME="${ANDROID_AVD_HOME:-$SDK/avd}"
log "Android SDK for emulators: $SDK"
echo "    AVDs: $AVD_HOME"
mkdir -p "$SDK" "$AVD_HOME"
df -h "$SDK" | sed 's/^/    /'

# --- Java ------------------------------------------------------------------- #
if [[ -z "${JAVA_HOME:-}" ]]; then
  JAVA_HOME="$(ls -1d /Applications/Unity/Hub/Editor/*/PlaybackEngines/AndroidPlayer/OpenJDK \
                       "$HOME"/Applications/Unity/Hub/Editor/*/PlaybackEngines/AndroidPlayer/OpenJDK \
                       2>/dev/null | sort -r | head -n1 || true)"
fi
[[ -n "${JAVA_HOME:-}" && -x "$JAVA_HOME/bin/java" ]] || {
  echo "No JDK found. Install a Unity editor with Android Build Support, or set JAVA_HOME." >&2; exit 1; }
export JAVA_HOME PATH="$JAVA_HOME/bin:$PATH"
log "Java: $JAVA_HOME"

# Keep the tools' own settings (~/.android) on the SDK drive too.
export ANDROID_SDK_ROOT="$SDK" ANDROID_HOME="$SDK" ANDROID_AVD_HOME="$AVD_HOME"
export ANDROID_USER_HOME="$(dirname "$AVD_HOME")/.android-user"
mkdir -p "$ANDROID_USER_HOME"

# --- command-line tools (sdkmanager / avdmanager) --------------------------- #
SDKMANAGER="$SDK/cmdline-tools/latest/bin/sdkmanager"
if [[ ! -x "$SDKMANAGER" ]]; then
  log "Downloading the Android command-line tools"
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  ok=""
  # Google names the zip after a build number that changes; try recent ones
  # (override with CMDLINE_TOOLS_BUILD=<n> from developer.android.com/studio).
  for b in ${CMDLINE_TOOLS_BUILD:-} 15859902 14742923 13114758 11076708; do
    url="https://dl.google.com/android/repository/commandlinetools-mac-${b}_latest.zip"
    if curl -fsSL -o "$TMP/clt.zip" "$url"; then ok="$url"; break; fi
  done
  [[ -n "$ok" ]] || { echo "Couldn't download the command-line tools; set CMDLINE_TOOLS_BUILD." >&2; exit 1; }
  echo "    $ok"
  unzip -q "$TMP/clt.zip" -d "$TMP/x"
  mkdir -p "$SDK/cmdline-tools"
  rm -rf "$SDK/cmdline-tools/latest"
  mv "$TMP/x/cmdline-tools" "$SDK/cmdline-tools/latest"
fi

log "Accepting SDK licenses"
yes | "$SDKMANAGER" --sdk_root="$SDK" --licenses >/dev/null 2>&1 || true

log "Installing the emulator and $IMAGE (a few GB, once)"
"$SDKMANAGER" --sdk_root="$SDK" --install "emulator" "$IMAGE"

# --- platform-tools ------------------------------------------------------------ #
# The emulator refuses an SDK folder without platform-tools/ ("guessed sdk root
# … does not seem to be valid" and it quits). Link the adb the server already
# uses (Unity's bundled SDK, or brew's) instead of installing a second adb.
if [[ ! -e "$SDK/platform-tools/adb" ]]; then
  ADB_SRC="$(command -v adb 2>/dev/null || true)"
  [[ -n "$ADB_SRC" ]] || ADB_SRC="$(ls -1d /Applications/Unity/Hub/Editor/*/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb \
                                         "$HOME"/Applications/Unity/Hub/Editor/*/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb \
                                         2>/dev/null | sort -r | head -n1 || true)"
  if [[ -n "$ADB_SRC" ]]; then
    ADB_SRC="$(cd "$(dirname "$ADB_SRC")" && pwd -P)/adb"
    rm -rf "$SDK/platform-tools"
    if [[ "$(basename "$(dirname "$ADB_SRC")")" == "platform-tools" ]]; then
      ln -s "$(dirname "$ADB_SRC")" "$SDK/platform-tools"
    else
      mkdir -p "$SDK/platform-tools" && ln -s "$ADB_SRC" "$SDK/platform-tools/adb"
    fi
    log "platform-tools → $(dirname "$ADB_SRC") (the server's adb)"
  else
    log "No adb found — installing platform-tools into the SDK"
    "$SDKMANAGER" --sdk_root="$SDK" --install "platform-tools"
  fi
fi

# --- a first AVD ------------------------------------------------------------- #
if [[ -f "$AVD_HOME/$AVD_NAME.ini" ]]; then
  log "AVD $AVD_NAME already exists"
else
  log "Creating AVD $AVD_NAME ($AVD_DEVICE, $IMAGE)"
  echo "no" | "$SDK/cmdline-tools/latest/bin/avdmanager" create avd \
    -n "$AVD_NAME" -k "$IMAGE" -d "$AVD_DEVICE" -p "$AVD_HOME/$AVD_NAME.avd"
  # Older avdmanagers put the .ini in ~/.android/avd regardless.
  for alt in "$ANDROID_USER_HOME/avd" "$HOME/.android/avd"; do
    [[ -f "$alt/$AVD_NAME.ini" && ! -f "$AVD_HOME/$AVD_NAME.ini" ]] && mv "$alt/$AVD_NAME.ini" "$AVD_HOME/"
  done
  CFG_INI="$AVD_HOME/$AVD_NAME.avd/config.ini"
  if [[ -f "$CFG_INI" ]]; then
    sed -i '' -e 's/^hw.keyboard *=.*/hw.keyboard=yes/' -e 's/^hw.gpu.enabled *=.*/hw.gpu.enabled=yes/' "$CFG_INI" || true
    grep -q '^hw.keyboard=' "$CFG_INI" || echo "hw.keyboard=yes" >> "$CFG_INI"
    grep -q '^hw.gpu.enabled=' "$CFG_INI" || echo "hw.gpu.enabled=yes" >> "$CFG_INI"
  fi
fi

# --- smoke test --------------------------------------------------------------- #
log "Checking the emulator starts (headless, ~1 min)"
"$SDK/emulator/emulator" -accel-check 2>&1 | sed 's/^/    /' || true

log "Done"
cat <<EOF
    du: $(du -sh "$SDK" 2>/dev/null | cut -f1) in $SDK

    In config/config.json (only if it differs from the default next to output_root):
      "android_emulator_sdk": "$SDK"

    Restart the server (./dev/restart.sh). The AVD appears under Devices as an
    Android Emulator; allow "Android Emulator" in a project's device kinds to
    target it. More: Devices → + Sim / Emu.
EOF
