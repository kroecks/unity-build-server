"""
Server settings: everything in config.json, editable from the UI.

SCHEMA describes every setting the Settings page shows: group, label, type,
default and whether a change applies right away ("live") or after a server
restart (paths the server opens at startup). config.json stays the store —
hand edits keep working, and keys the page doesn't know (and "_comment" keys)
are kept as they are.

A fresh clone needs no config.json: every setting has a default, and the
first save from the Settings page writes the file. Secrets (tokens, passwords)
are never sent back to the browser, only whether they're set.
"""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from .hostos import default_build_script

ROOT = Path(__file__).resolve().parent.parent

# type: text | secret | path | keyfile | int | number | bool | select | list | keystores
# live: True = applies on save; False = needs a restart of the server.
SCHEMA = [
    # ---- access -------------------------------------------------------------
    {"key": "build_token", "group": "Access", "label": "Access token", "type": "secret", "live": True,
     "help": "Every action from the web UI (and API) needs it. Each browser asks for it once. "
             "Changing it signs out every other browser.", "generate": True},
    {"key": "gitea_webhook_secret", "group": "Access", "label": "Gitea webhook secret", "type": "secret",
     "live": True, "generate": True,
     "help": "The Secret in each Gitea repo's webhook (Settings → Webhooks). Empty = webhooks aren't verified."},

    # ---- other build machines ---------------------------------------------
    {"key": "node_name", "group": "Other build machines", "label": "This machine's name", "type": "text",
     "live": True, "placeholder": "the computer's name",
     "help": "What the other build machines call this one."},
    {"key": "peer_discovery", "group": "Other build machines", "label": "Find other build machines on the network",
     "type": "bool", "default": True, "live": False,
     "help": "Bonjour / mDNS. Off: add machines by address. Pairing works either way."},

    # ---- unity --------------------------------------------------------------
    {"key": "unity_service_account_id", "group": "Unity", "label": "Unity service account ID", "type": "text",
     "live": True, "help": "Signs the Unity CLI in for unattended builds (Unity Cloud → Service accounts). "
                           "Overrides UNITY_SERVICE_ACCOUNT_ID from the service's environment."},
    {"key": "unity_service_account_secret", "group": "Unity", "label": "Unity service account secret",
     "type": "secret", "live": True},
    {"key": "ugs_cli_service_key_id", "group": "Unity", "label": "UGS CLI service key ID", "type": "text",
     "live": True, "help": "For pre-build steps that use the Unity Gaming Services CLI (CCD uploads); "
                           "passed to builds as UGS_CLI_SERVICE_KEY_ID."},
    {"key": "ugs_cli_service_key_secret", "group": "Unity", "label": "UGS CLI service key secret",
     "type": "secret", "live": True},

    # ---- apple --------------------------------------------------------------
    {"key": "asc_key_id", "group": "Apple / TestFlight", "label": "App Store Connect key ID", "type": "text",
     "live": True, "help": "A TEAM key (Users and Access → Integrations → Team Keys), not an Individual key. "
                           "The Apple Team ID is per project, in its Edit panel."},
    {"key": "asc_issuer_id", "group": "Apple / TestFlight", "label": "Issuer ID", "type": "text", "live": True},
    {"key": "asc_key_path", "group": "Apple / TestFlight", "label": "API key file (.p8)", "type": "keyfile",
     "live": True, "accept": ".p8", "help": "Upload the AuthKey_<KEYID>.p8, or give the path of one on this machine."},
    {"key": "ios_simulator_arch", "group": "Apple / TestFlight", "label": "Simulator build architecture",
     "type": "select", "options": ["arm64", "x86_64", "universal"], "default": "arm64", "live": True},
    {"key": "ios_sim_patch_frameworks", "group": "Apple / TestFlight",
     "label": "Relabel device-only plugin frameworks in Simulator builds", "type": "bool", "default": True,
     "live": True},

    # ---- steam --------------------------------------------------------------
    {"key": "steam_webapi_key", "group": "Steam", "label": "Steamworks Web API key (publisher)", "type": "secret",
     "live": True,
     "help": "Optional. Steamworks → Users & Permissions → Manage Groups → your group → Web API key. With it, "
             "Windows targets that have a Steam App ID show which build is live on Steam, and uploads are "
             "checked against what Steam already has. Uploads themselves still go through your batch file."},
    {"key": "steam_status_ttl_s", "group": "Steam", "label": "Re-check Steam after (s)", "type": "int",
     "default": 300, "min": 30, "max": 86400, "live": True},

    # ---- android ------------------------------------------------------------
    {"key": "android_keystores", "group": "Android", "label": "Keystore passwords", "type": "keystores",
     "live": True, "default": {},
     "help": "Keyed by the keystore path exactly as typed in a project's “Keystore path”. "
             "“default” applies to any keystore without its own row. Key password empty = same as the store password."},
    {"key": "adb_path", "group": "Android", "label": "adb", "type": "path", "live": True,
     "placeholder": "found automatically", "help": "Empty: Homebrew, PATH, then the SDK in a Unity editor."},
    {"key": "scrcpy_path", "group": "Android", "label": "scrcpy (screen recording)", "type": "path", "live": True,
     "placeholder": "found automatically", "help": "brew install scrcpy (2.5 or newer)."},
    {"key": "java_home", "group": "Android", "label": "Java home (for avdmanager)", "type": "path", "live": True,
     "placeholder": "Unity's bundled OpenJDK"},

    # ---- launch & deploy ----------------------------------------------------
    {"key": "deploy_capture_logs", "group": "Launch & deploy", "label": "Save each device's log after a deploy",
     "type": "bool", "default": True, "live": True,
     "help": "After a build / Install, the server launches the app itself and saves its log (a Launch-tab run)."},
    {"key": "deploy_log_minutes", "group": "Launch & deploy", "label": "…for at most (minutes)", "type": "int",
     "default": 120, "min": 1, "max": 720, "live": True},
    {"key": "deploy_record_screens", "group": "Launch & deploy",
     "label": "Record screens after every project's deploys", "type": "bool", "default": False, "live": True,
     "help": "Per project: “Record device screens after a deploy” in its Edit panel. This turns it on for all."},
    {"key": "deploy_retry_missed", "group": "Launch & deploy",
     "label": "Install to targets the build missed once it's done", "type": "bool", "default": True, "live": True,
     "help": "A target asleep when the build started, or whose install failed (a WiFi Quest's adb port moved "
             "during the build), gets an automatic Install as soon as the build succeeds and it's online."},
    {"key": "unlock_wait_s", "group": "Launch & deploy", "label": "Wait for a locked device to be unlocked (seconds)",
     "type": "int", "default": 120, "min": 0, "max": 1800, "live": True,
     "help": "Installs / launches on a locked iPhone or iPad (or an Android device with a PIN / pattern) wait "
             "this long, with a countdown banner on this page. iOS gives up after it; Android launches anyway "
             "(the app waits behind the lock screen). 0 = don't wait."},
    # ---- notifications ------------------------------------------------------
    {"key": "notify_unlock", "group": "Notifications", "label": "Tell me when a deploy waits for a locked device",
     "type": "bool", "default": True, "live": True,
     "help": "Sends to the push URL and / or email below as soon as the unlock countdown starts. "
             "“Send a test” is under this section."},
    {"key": "notify_url", "group": "Notifications", "label": "Push URL (ntfy topic or webhook)", "type": "text",
     "live": True, "placeholder": "https://ntfy.sh/my-build-server-topic",
     "help": "Plain-text POST. With ntfy, subscribe to the same topic in the ntfy phone app (pick a hard-to-guess "
             "topic name: anyone who knows it can read it). Empty = no push."},
    {"key": "notify_email_to", "group": "Notifications", "label": "Email to", "type": "text", "live": True,
     "placeholder": "me@example.com", "help": "Comma-separated. Needs the SMTP server below."},
    {"key": "smtp_host", "group": "Notifications", "label": "SMTP server", "type": "text", "live": True,
     "placeholder": "smtp.gmail.com"},
    {"key": "smtp_port", "group": "Notifications", "label": "SMTP port", "type": "int", "default": 587,
     "min": 1, "max": 65535, "live": True, "help": "465 = SSL; anything else uses STARTTLS when offered."},
    {"key": "smtp_user", "group": "Notifications", "label": "SMTP user", "type": "text", "live": True},
    {"key": "smtp_password", "group": "Notifications", "label": "SMTP password", "type": "secret", "live": True,
     "help": "For Gmail, an app password."},
    {"key": "smtp_from", "group": "Notifications", "label": "From address", "type": "text", "live": True,
     "placeholder": "the SMTP user"},
    {"key": "public_url", "group": "Notifications", "label": "This page's address (for links)", "type": "text",
     "live": True, "placeholder": "http://buildmac.local:8712",
     "help": "Tapping a notification opens the waiting build here. Empty = no link."},
    {"key": "launch_parallel_deploys", "group": "Launch & deploy", "label": "Devices installed to at once",
     "type": "int", "default": 4, "min": 1, "max": 32, "live": True},
    {"key": "launch_log_max_mb", "group": "Launch & deploy", "label": "Cap each device log at (MB)",
     "type": "number", "default": 100, "min": 1, "max": 10000, "live": True},
    {"key": "keep_launch_runs", "group": "Launch & deploy", "label": "Keep the newest runs", "type": "int",
     "default": 30, "min": 1, "max": 1000, "live": True, "help": "Older runs, their logs and videos are deleted."},

    # ---- screen recording ---------------------------------------------------
    {"key": "record_max_size", "group": "Screen recording", "label": "Android: long side at most (px)",
     "type": "int", "default": 1280, "min": 240, "max": 4096, "live": True},
    {"key": "record_max_fps", "group": "Screen recording", "label": "Android / Windows: frames per second at most",
     "type": "int", "default": 15, "min": 1, "max": 60, "live": True},
    {"key": "record_bit_rate", "group": "Screen recording", "label": "Android / Windows: bit rate", "type": "text",
     "default": "2M", "live": True, "pattern": r"^\d+(\.\d+)?[KkMm]?$", "help": "e.g. 2M, 800K"},
    {"key": "record_max_mb", "group": "Screen recording", "label": "Stop a recording segment at (MB)",
     "type": "number", "default": 2000, "min": 10, "max": 100000, "live": True},
    {"key": "ffmpeg_path", "group": "Screen recording", "label": "ffmpeg (records Windows clients)", "type": "path",
     "live": True, "placeholder": "found automatically",
     "help": "Windows build machine: winget install Gyan.FFmpeg. Uses the frames-per-second and bit-rate settings above."},
    {"key": "windows_local_clients", "group": "Launch & deploy", "label": "Windows clients on this PC",
     "type": "int", "default": 4, "min": 0, "max": 16, "live": False,
     "help": "Windows build machine: launch slots (win:1 …) for running several copies of a Windows build at once "
             "from the Launch tab, each with its own args and log. 0 hides them. Restart to apply."},

    # ---- simulators & emulators --------------------------------------------
    {"key": "virtual_max_running", "group": "Simulators & emulators", "label": "Booted at once", "type": "int",
     "default": 2, "min": 0, "max": 16, "live": True, "help": "Each holds 1.5–3 GB of memory."},
    {"key": "virtual_slots_during_build", "group": "Simulators & emulators",
     "label": "…while a Unity build runs", "type": "int", "default": 1, "min": 0, "max": 16, "live": True},
    {"key": "virtual_min_free_gb", "group": "Simulators & emulators",
     "label": "Don't boot below this much free memory (GB)", "type": "number", "default": 2.5, "min": 0,
     "max": 512, "live": True},
    {"key": "virtual_idle_minutes", "group": "Simulators & emulators",
     "label": "Shut down hand-booted ones idle for (minutes)", "type": "int", "default": 30, "min": 0,
     "max": 1440, "live": True, "help": "0 = never."},
    {"key": "virtual_boot_timeout_s", "group": "Simulators & emulators", "label": "Boot timeout (s)",
     "type": "int", "default": 300, "min": 30, "max": 3600, "live": True},
    {"key": "android_emulator_args", "group": "Simulators & emulators", "label": "Extra emulator flags",
     "type": "list", "default": ["-gpu", "auto"], "live": True,
     "help": "Space-separated. Try -gpu host or -gpu swiftshader_indirect if emulators render black."},
    {"key": "ios_sim_device_set", "group": "Simulators & emulators", "label": "Simulator folder", "type": "path",
     "live": False, "placeholder": "ubs-simulators/ next to the build output folder"},
    {"key": "android_emulator_sdk", "group": "Simulators & emulators", "label": "Android emulator SDK",
     "type": "path", "live": False, "placeholder": "android-sdk/ next to the build output folder",
     "help": "dev/setup-android-emulator.sh installs one."},
    {"key": "android_avd_home", "group": "Simulators & emulators", "label": "Emulator (AVD) folder",
     "type": "path", "live": False, "placeholder": "<SDK>/avd"},

    # ---- storage ------------------------------------------------------------
    {"key": "builds_root", "group": "Storage", "label": "Project clones", "type": "path", "live": False,
     "default": "~/builds"},
    {"key": "output_root", "group": "Storage", "label": "Build output (Xcode projects, .ipa, .apk)",
     "type": "path", "live": False, "placeholder": "<project clones>/output",
     "help": "Point it at a bigger / external disk if you like."},
    {"key": "keep_builds_per_project", "group": "Storage", "label": "Keep build outputs per project",
     "type": "int", "default": 10, "min": 0, "max": 1000, "live": True, "help": "0 = keep all."},
    {"key": "log_dir", "group": "Storage", "label": "Logs (builds and runs)", "type": "path", "live": False,
     "default": str(ROOT / "logs")},
    {"key": "browse_root", "group": "Storage", "label": "“Browse this machine” starts at", "type": "path",
     "live": True, "default": "~"},
    {"key": "registry_path", "group": "Storage", "label": "Project list file", "type": "path", "live": False,
     "default": str(ROOT / "config" / "projects.json"),
     "help": "Devices, plans and launch profiles are kept next to it."},

    # ---- advanced -----------------------------------------------------------
    {"key": "build_script", "group": "Advanced", "label": "Build script", "type": "path", "live": False,
     "default": str(default_build_script(ROOT)),
     "help": "build.sh runs under bash; on Windows (no bash) the server runs build.py next to it."},
    {"key": "repo_status_ttl_s", "group": "Advanced", "label": "Re-check git remotes after (s)", "type": "int",
     "default": 120, "min": 10, "max": 86400, "live": True},
]
BY_KEY = {f["key"]: f for f in SCHEMA}
GROUPS = list(dict.fromkeys(f["group"] for f in SCHEMA))
SECRET_TYPES = ("secret",)


class SettingsError(ValueError):
    pass


def defaults() -> dict:
    return {f["key"]: copy.deepcopy(f["default"]) for f in SCHEMA if "default" in f}


def read_file(path: Path) -> dict:
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}


def load(path: Path) -> dict:
    """The effective config: the file's values over the defaults. A missing
    file is fine (a fresh clone); a broken one is an error to fix by hand."""
    return {**defaults(), **read_file(path)}


def _secret_set(v) -> bool:
    return bool(v)


def public(cfg: dict) -> dict:
    """Values for the Settings page: secrets only say whether they're set;
    keystore passwords likewise."""
    out = {}
    for f in SCHEMA:
        k = f["key"]
        v = cfg.get(k, f.get("default"))
        if f["type"] in SECRET_TYPES:
            out[k] = {"set": _secret_set(v)}
        elif f["type"] == "keystores":
            out[k] = [{"path": p, "store_pass_set": bool((e or {}).get("store_pass")),
                       "key_pass_set": bool((e or {}).get("key_pass"))}
                      for p, e in (v or {}).items() if isinstance(e, dict)]
        else:
            out[k] = v
    return out


def _clean(f: dict, v, current):
    """Validate one incoming value. Returns the value to store, or None to
    remove the key (= back to its default)."""
    t, k = f["type"], f["key"]
    if t == "bool":
        return bool(v)
    if t in ("int", "number"):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        try:
            n = int(str(v).strip()) if t == "int" else float(str(v).strip())
        except ValueError:
            raise SettingsError(f"{f['label']}: must be a {'whole ' if t == 'int' else ''}number")
        lo, hi = f.get("min"), f.get("max")
        if (lo is not None and n < lo) or (hi is not None and n > hi):
            raise SettingsError(f"{f['label']}: must be {lo} to {hi}")
        return n
    if t == "select":
        if v not in f["options"]:
            raise SettingsError(f"{f['label']}: must be one of {', '.join(f['options'])}")
        return v
    if t == "list":
        items = v if isinstance(v, list) else str(v or "").split()
        items = [str(x) for x in items if str(x).strip()]
        return items
    if t == "secret":
        # {"set": "new value"} replaces it, {"clear": true} empties it;
        # anything else leaves it alone (the page never had the value).
        if isinstance(v, dict) and v.get("clear"):
            return ""
        if isinstance(v, dict) and isinstance(v.get("set"), str):
            s = v["set"].strip()
            if not s:
                return current
            if len(s) > 4096 or "\n" in s:
                raise SettingsError(f"{f['label']}: must be one line")
            return s
        return current
    if t == "keystores":
        if not isinstance(v, list):
            raise SettingsError("Keystore passwords: bad value")
        out, cur = {}, current if isinstance(current, dict) else {}
        for row in v:
            p = str((row or {}).get("path") or "").strip()
            if not p:
                continue
            if p in out:
                raise SettingsError(f"Keystore passwords: {p} is listed twice")
            # The row's old path (renamed rows keep their passwords).
            old = cur.get(str(row.get("was") or p)) or {}
            ent = {}
            for pk in ("store_pass", "key_pass"):
                nv = row.get(pk)
                if row.get(f"{pk}_clear"):
                    continue
                if isinstance(nv, str) and nv:
                    ent[pk] = nv
                elif old.get(pk):
                    ent[pk] = old[pk]
            out[p] = ent
        return out
    # text / path / keyfile
    s = str(v if v is not None else "").strip()
    if "\n" in s or len(s) > 4096:
        raise SettingsError(f"{f['label']}: must be one line")
    if f.get("pattern") and s and not re.match(f["pattern"], s):
        raise SettingsError(f"{f['label']}: {f.get('help') or 'bad format'}")
    if not s:
        return None
    return s


def save(path: Path, changes: dict) -> tuple[dict, list]:
    """Apply {key: value} from the Settings page to config.json (atomically,
    readable only by this user since it holds secrets). Unknown keys are
    refused; keys not mentioned and keys the page doesn't know are kept.
    Returns (the new effective config, keys that changed)."""
    if not isinstance(changes, dict):
        raise SettingsError("expected an object of settings")
    raw = read_file(path)
    before = {**defaults(), **raw}
    for k, v in changes.items():
        f = BY_KEY.get(k)
        if not f:
            raise SettingsError(f"unknown setting {k!r}")
        nv = _clean(f, v, raw.get(k, f.get("default")))
        if nv is None:
            raw.pop(k, None)
        else:
            raw[k] = nv
    if not raw.get("build_token"):
        raise SettingsError("set an access token first — without one nobody can use the server")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(raw, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    after = {**defaults(), **raw}
    changed = [k for k in BY_KEY if before.get(k) != after.get(k)]
    return after, changed


def save_keyfile(config_path: Path, name: str, data: bytes) -> Path:
    """Store an uploaded key file (.p8 / keystore) in config/keys/, private."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name or "").name).strip("._") or "key"
    if not data or len(data) > 2 * 1024 * 1024:
        raise SettingsError("the file is empty or bigger than 2 MB")
    d = config_path.parent / "keys"
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    dest = d / name
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return dest


def _keystore_entry(cfg: dict, ks_path: str):
    """(key in android_keystores, entry) for a keystore path as typed on a
    target — same matching as the build (as typed, or expanded), else
    ("default", …), else ("", None)."""
    stores = cfg.get("android_keystores") or {}
    exp = str(Path(ks_path).expanduser()) if ks_path else ""
    for k, v in stores.items():
        if k != "default" and isinstance(v, dict) and (k == ks_path or str(Path(k).expanduser()) == exp):
            return k, v
    if isinstance(stores.get("default"), dict):
        return "default", stores["default"]
    return "", None


def keystore_status(cfg: dict, ks_path: str) -> dict:
    ks_path = (ks_path or "").strip()
    k, e = _keystore_entry(cfg, ks_path) if ks_path else ("", None)
    exp = Path(ks_path).expanduser() if ks_path else None
    return {"path": ks_path, "entry": k, "own": bool(k) and k != "default",
            "store_pass_set": bool((e or {}).get("store_pass")),
            "key_pass_set": bool((e or {}).get("key_pass")),
            "file_exists": bool(exp and exp.is_file())}


def set_keystore(path: Path, body: dict) -> tuple[dict, list]:
    """Set one keystore's passwords (from a target's Edit panel). Goes through
    save(), so the same rules apply; other keystores are left as they are."""
    if not isinstance(body, dict):
        raise SettingsError("expected an object")
    ks = str(body.get("path") or "").strip()
    if not ks:
        raise SettingsError("set the target's Keystore path first")
    if "\n" in ks or len(ks) > 4096:
        raise SettingsError("bad keystore path")
    store_pass, key_pass = body.get("store_pass") or "", body.get("key_pass") or ""
    if not isinstance(store_pass, str) or not isinstance(key_pass, str):
        raise SettingsError("passwords must be text")
    cfg = load(path)
    own, _ = _keystore_entry(cfg, ks)
    own = own if own and own != "default" else ""
    if not own and not store_pass:
        raise SettingsError("enter the store password (this keystore has no entry of its own yet)")
    rows = []
    for p in (cfg.get("android_keystores") or {}):
        row = {"path": p, "was": p}
        if p == own:
            row.update(path=own, store_pass=store_pass, key_pass=key_pass,
                       key_pass_clear=bool(body.get("key_pass_clear")) and not key_pass)
        rows.append(row)
    if not own:
        rows.append({"path": ks, "store_pass": store_pass, "key_pass": key_pass})
    return save(path, {"android_keystores": rows})
