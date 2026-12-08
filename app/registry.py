"""
Project registry — the service owns this. A JSON file on disk, one record per
Unity project, read and written by the server. No hand-edited env.sh anymore;
everything the build needs lives here and is managed through the web UI.
"""

import json
import os
import re
import threading
import uuid
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path
from typing import Optional


class RegistryWriteError(Exception):
    """Raised when the registry can't be persisted (e.g. disk full)."""


@dataclass
class PreBuildStep:
    """One optional, project-defined step run before the Unity player build.

    type:
      "executeMethod" -> runs `<unity> -batchmode -executeMethod <value>` in the
                         project (a separate Unity pass). value is the fully
                         qualified static C# method, e.g.
                         VoxelMage.EditorTools.DefinitionBlobBuilderWindow.BuildHeadless
      "shell"         -> runs `value` as a shell command in the project dir, with
                         the same UBS_* env the build has. For CCD CLI uploads etc.
    The service knows nothing about blobs or CCD; these are just steps you list.
    Steps run in order; the first failure aborts the whole build.
    """
    name: str = ""
    type: str = "executeMethod"         # "executeMethod" | "shell"
    value: str = ""
    enabled: bool = True


@dataclass
class Project:
    id: str
    name: str
    repo_url: str                       # e.g. http://terronas:3000/etc/game.git
    branch: str = "main"
    local_path: str = ""                # where it's cloned on the mini
    unity_version: str = ""             # auto-detected from ProjectVersion.txt
    # Build target. "ios" (default, so existing records are unchanged) or
    # "android" (also Quest — an Android APK with Meta's runtime). One project
    # per platform: an android project is a separate record on the same repo,
    # building the `android` branch with merge_from: main.
    platform: str = "ios"               # "ios" | "android" | "windows" (a zip, no devices)
    # Apple bits — the only things a human provides, once, via the form:
    development_team: str = ""          # 10-char Apple Team ID (iOS only)
    bundle_id: str = ""                 # iOS bundle id / Android package name
    device_udid: str = ""               # LEGACY single target (iOS UDID / adb serial
                                        # / host:port). Still honoured when
                                        # deploy_devices is empty; the UI now edits
                                        # deploy_devices instead.
    # Device targeting (ids from the device inventory, app/devices.py):
    # target_kinds limits which kinds of device this project may deploy to —
    # e.g. ["quest"] so a Quest build never lands on an Android phone. Empty =
    # every kind of the project's platform (ios: iphone+ipad; android: quest+android).
    target_kinds: list = field(default_factory=list)
    # Default deploy targets for Build / webhook deploys (several = install to
    # each one that's online). Install and "Build to…" can pick others per run.
    deploy_devices: list = field(default_factory=list)
    # Android-only. Keystore path + alias live here; the PASSWORDS do not — they
    # come from host config (config.json "android_keystores"), like the ASC key.
    # Blank keystore_path = Unity's debug keystore (fine for sideloading/Quest dev).
    android_build_aab: bool = False     # True = .aab (Play Store), False = .apk (adb / Quest)
    # Keep the build's debug symbols (Android symbols.zip, iOS dSYMs, Windows
    # PDBs) in <output>/symbols/ and offer them with the download.
    debug_symbols: bool = True
    keystore_path: str = ""             # absolute path on the mini, e.g. ~/keys/game.keystore
    keystore_alias: str = ""
    # Version-code conflicts with what's already on a device (Android refuses
    # INSTALL_FAILED_VERSION_DOWNGRADE when the installed versionCode is higher):
    # bump_version_from_devices: before a deploying build, read the installed
    #   versionCode from each target and raise next_build_number past it, so the
    #   build can always install. No data loss; the number just jumps ahead.
    # uninstall_on_conflict: if an install STILL conflicts (an older artifact
    #   re-pushed with Install, a newer build landed mid-build, or a different
    #   signing key), uninstall the app and reinstall. WIPES the app's data.
    bump_version_from_devices: bool = True
    uninstall_on_conflict: bool = False
    # LEGACY: the per-project keep-awake switch. Keep-awake is now part of the
    # launch config (a launch profile / launch plan entry); these are folded in
    # at startup by LaunchProfiles.migrate_from and then switched off.
    keep_awake_after_deploy: bool = False
    keep_awake_minutes: int = 10
    # Android launch arguments. After an install the app is started with
    # `am start -e unity "<args>"`, which Unity hands to the player as its
    # command line. The saved argument sets ("launch profiles") are SHARED by
    # every project (LaunchProfiles below); a project only picks its default:
    # the profile name used by Build, git-push deploys and preselected in the
    # Install dialog ("" = launch with no args).
    default_launch_profile: str = ""
    # Per-target overrides of that default, {device id: profile name} ("" =
    # launch that target plainly). Keyed by target id so other target kinds
    # (simulators, local processes) can slot in later.
    default_launches: dict = field(default_factory=dict)
    # LEGACY: per-project profiles from before they were shared. Moved into the
    # shared list at startup (LaunchProfiles.migrate_from) and then cleared.
    launch_profiles: list = field(default_factory=list)
    # behaviour
    webhook_deploys: bool = False       # does a git push also install to phone?
    record_deploys: bool = False        # record the screens of the run after a deploy
    reclaim_disk: bool = True           # uninstall other editor versions when installing
    clean_ignored: bool = False         # git clean -fdx (nukes Library/) if true
    build_script_installed: bool = False  # has BuildScript.cs been dropped in?
    # Per-project CCD / content settings. The service account auth is shared
    # (host env: UGS_CLI_SERVICE_KEY_ID/SECRET); these differ per project and are
    # exposed to pre-build steps as $UBS_CCD_* so one shared step scales to all.
    ccd_project_id: str = ""            # Unity project id (per game)
    ccd_environment: str = ""           # environment name, e.g. "production"
    ccd_bucket: str = ""                # CCD bucket name
    addressables_profile: str = ""      # Addressables profile to build (e.g. "Development")
    remote_build_path: str = ""         # where Addressables writes bundles (e.g. "ServerData/iOS")
    scripting_defines: str = ""         # extra scripting define symbols for the build,
                                        # e.g. "TK_IOS_DEV" — needed so the CCD auth
                                        # header code is compiled in (else content = 401)
    merge_from: str = ""                # before building <branch>, merge this branch
                                        # into it (e.g. "main" when branch is "ios").
                                        # CLEAN/fast-forward only; a conflict ABORTS the
                                        # build and leaves the branch untouched. Empty = off.
    # When the merge_from merge conflicts ONLY in files matching these patterns,
    # resolve them this way and go on building instead of aborting:
    # [{"path": "ProjectSettings/ProjectSettings.asset", "take": "theirs"}]
    # (ours = <branch>, theirs = <merge_from>). Set from the merge resolver.
    merge_auto_resolve: list = field(default_factory=list)
    auto_distribute: bool = False       # upload successful webhook builds to TestFlight
                                        # automatically (uses shared ASC key in config)
    next_build_number: int = 1          # monotonic build number the server injects +
                                        # increments each build, so stores never reject
                                        # a duplicate (iOS buildNumber / Android bundleVersionCode)
    # Optional ordered pre-build steps (blob build, CCD upload, …) — see above.
    pre_build_steps: list = field(default_factory=list)
    # Onboarding lifecycle. Clone-onboarding writes the record BEFORE the
    # (possibly hours-long) download starts, so a page refresh or a server
    # restart never loses it:
    #   ""        -> ready (the default, so existing records are unchanged)
    #   "cloning" -> git download / checkout / verify in progress; resumed
    #                automatically when the server starts
    #   "failed"  -> stopped with onboard_error; Retry resumes from what's on disk
    onboard_state: str = ""
    onboard_error: str = ""
    onboard_started_at: float = 0.0
    # Group (one per repo, see GroupStore) and which settings come from it:
    # every field named in `inherit` takes the group's value (the project's
    # own value is kept underneath, unused, until the field is overridden).
    group: str = ""
    inherit: list = field(default_factory=list)
    # Target behaviour (a "target" in the UI is one of these records: a build
    # configuration of a branch — dev / release / quest …):
    # auto_build  -- a git push to the trigger branch builds this target. Off =
    #                manual builds only (e.g. a release target).
    # push_merge  -- after a clean merge_from merge, push the merged branch back
    #                to origin. Off = merge locally for this build only.
    # channel     -- "dev" | "release" | "" (just a label). A release target
    #                refuses to build with any of its project's debug-only
    #                defines (GroupStore "debug_defines"), both in its own
    #                scripting defines and in the final ProjectSettings.
    auto_build: bool = True
    push_merge: bool = True
    channel: str = ""
    # Steam (Windows targets): the server hands a finished build to your own
    # SteamPipe ContentBuilder setup instead of owning the Steam integration —
    # it fills steam_content_dir with the player (emptying it first when
    # steam_clean_content) and runs steam_upload_script (your batch file, which
    # logs in and runs steamcmd +run_app_build). The Steam account is whatever
    # that script logs in as, so a different account per project is a
    # different script. See scripts/ubsbuild/steam.py.
    steam_content_dir: str = ""
    steam_upload_script: str = ""
    steam_clean_content: bool = True
    # Optional: with a Steamworks Web API publisher key (⚙ Settings → Steam),
    # the card shows which build is live on steam_branch ("" / "default" =
    # the default branch) and the guard also checks uploads Steam knows about.
    # Targets with the same App ID count each other's uploads.
    steam_app_id: str = ""
    steam_branch: str = ""
    # Ship guard (☁ Steam and 🚀 Distribute): refuse to upload a build whose
    # build number isn't above everything already shipped on that channel, or
    # whose version is older. ship_require_new_version also refuses the same
    # version twice. The upload dialog can override it.
    ship_guard: bool = True
    ship_require_new_version: bool = False
    # When someone last saved this target's settings (PATCH /api/projects/…
    # or a ⚙ Project save that changed what it inherits). An editor sends the
    # value it opened with as if_edited_at and gets 409 if it moved since —
    # two pages (this machine's and a paired one's) editing the same target.
    # Builds, onboarding and counters don't touch it.
    edited_at: float = 0.0

    @property
    def ready(self) -> bool:
        return not self.onboard_state

    def __post_init__(self):
        # Normalize steps to dicts (they arrive as dicts from JSON or the API).
        norm = []
        for s in self.pre_build_steps or []:
            if isinstance(s, PreBuildStep):
                norm.append(asdict(s))
            elif isinstance(s, dict):
                norm.append({
                    "name": s.get("name", ""),
                    "type": s.get("type", "executeMethod"),
                    "value": s.get("value", ""),
                    "enabled": bool(s.get("enabled", True)),
                })
        self.pre_build_steps = norm
        self.launch_profiles = [
            {"name": str(lp.get("name", "")).strip(), "args": str(lp.get("args", ""))}
            for lp in (self.launch_profiles or []) if isinstance(lp, dict)
        ]


    def public(self) -> dict:
        return asdict(self)

    @classmethod
    def from_record(cls, rec: dict) -> "Project":
        """Build from a stored record, ignoring unknown keys and filling defaults
        for keys added in later versions (so old projects.json files still load)."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in rec.items() if k in known})


# --------------------------------------------------------------------------- #
# Groups: projects of one repo (ios / android / quest branches …) share
# settings and a device list. A project field listed in its `inherit` takes the
# group's value; INHERITABLE are the fields that can. Branch, platform, device
# kinds / targets, scripting defines and Addressables profile / path stay per
# project — they're what differs between branches.
# --------------------------------------------------------------------------- #

INHERITABLE = [
    # key, label, type (text | bool | steps | profile), platform ("" = all)
    ("development_team", "Apple Team ID", "text", "ios"),
    ("bundle_id", "Bundle ID / package name", "text", ""),
    ("pre_build_steps", "Pre-build steps", "steps", ""),
    ("merge_from", "Auto-merge from", "text", ""),
    ("ccd_project_id", "CCD project id", "text", ""),
    ("ccd_bucket", "CCD bucket", "text", ""),
    ("keystore_path", "Keystore path", "text", "android"),
    ("keystore_alias", "Key alias", "text", "android"),
    ("android_build_aab", "Build AAB instead of APK", "bool", "android"),
    ("bump_version_from_devices", "Bump build number past the devices' versionCode", "bool", "android"),
    ("uninstall_on_conflict", "Uninstall & reinstall on conflict (wipes app data)", "bool", "android"),
    ("default_launch_profile", "Default launch profile", "profile", ""),
    ("webhook_deploys", "Install to default devices after git-push builds", "bool", ""),
    ("record_deploys", "Record device screens after a deploy", "bool", ""),
    ("debug_symbols", "Keep debug symbols with the download", "bool", ""),
    ("reclaim_disk", "Uninstall other Unity versions to save space", "bool", ""),
    ("clean_ignored", "git clean -fdx (nukes Library/)", "bool", ""),
    ("auto_distribute", "Auto-upload webhook builds to TestFlight", "bool", "ios"),
    ("steam_content_dir", "Steam content folder (ContentBuilder)", "text", "windows"),
    ("steam_upload_script", "Steam upload batch file", "text", "windows"),
    ("steam_clean_content", "Empty the Steam content folder before each upload", "bool", "windows"),
    ("steam_app_id", "Steam App ID", "text", "windows"),
    ("steam_branch", "Steam branch to watch", "text", "windows"),
    ("ship_guard", "Block uploads that don't move the version forward", "bool", ""),
    ("ship_require_new_version", "…and require a new version (bundleVersion) for every upload", "bool", ""),
]
INHERITABLE_KEYS = [k for k, *_ in INHERITABLE]
# Settings that used to be shareable and are now per target (a dev and a
# release target of one branch differ in exactly these). On startup a project
# that inherited one gets the group's value as its own.
NO_LONGER_INHERITABLE = ["ccd_environment"]
CHANNELS = ("", "dev", "release")


def split_defines(s: str) -> list:
    """'A; B,C' -> ['A', 'B', 'C'] (the separators CIBuild.SetScriptingDefines accepts)."""
    return [t for t in (x.strip() for x in re.split(r"[;,\s]+", s or "")) if t]


def norm_repo_url(u: str) -> str:
    return (u or "").strip().rstrip("/").removesuffix(".git").lower()


def repo_display_name(u: str) -> str:
    base = norm_repo_url(u).rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return base or "Ungrouped"


def clean_group_settings(x: dict) -> dict:
    """Only inheritable keys, with the right types."""
    out = {}
    for k, _label, typ, _plat in INHERITABLE:
        if k not in (x or {}):
            continue
        v = x[k]
        if typ == "bool":
            out[k] = bool(v)
        elif typ == "steps":
            out[k] = Project.from_record({"id": "", "name": "", "repo_url": "",
                                          "pre_build_steps": v or []}).pre_build_steps
        else:
            out[k] = str(v or "").strip()
    return out


class GroupStore:
    """groups.json next to projects.json: id -> {id, name, repo_url, settings,
    devices, debug_defines}. settings holds INHERITABLE values; devices is the
    group's device list (shown with a badge and sorted first; nothing is
    hidden); debug_defines lists symbols a release target may never ship.
    (The UI calls a group a "project" and a project record a "target".)"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            with open(self.path) as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        try:
            with open(tmp, "w") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except OSError as e:
            raise RegistryWriteError(f"couldn't save groups to {self.path}: {e}") from e

    def all(self) -> list:
        return sorted(self._read().values(), key=lambda g: (g.get("name") or "").lower())

    def get(self, gid: str) -> Optional[dict]:
        return self._read().get(gid) if gid else None

    def by_repo(self, repo_url: str) -> Optional[dict]:
        n = norm_repo_url(repo_url)
        if not n:
            return None
        return next((g for g in self._read().values() if norm_repo_url(g.get("repo_url", "")) == n), None)

    def add(self, name: str, repo_url: str, settings: Optional[dict] = None,
            devices: Optional[list] = None) -> dict:
        with self._lock:
            data = self._read()
            g = {"id": uuid.uuid4().hex[:12], "name": name.strip()[:60] or repo_display_name(repo_url),
                 "repo_url": repo_url.strip(), "settings": clean_group_settings(settings or {}),
                 "devices": list(devices or []), "debug_defines": ""}
            data[g["id"]] = g
            self._write(data)
        return g

    def update(self, gid: str, **fields) -> Optional[dict]:
        with self._lock:
            data = self._read()
            if gid not in data:
                return None
            g = data[gid]
            if "name" in fields:
                g["name"] = str(fields["name"] or "").strip()[:60] or g["name"]
            if "settings" in fields:
                g["settings"] = clean_group_settings(fields["settings"])
            if "devices" in fields:
                g["devices"] = [str(x) for x in fields["devices"] or []]
            if "debug_defines" in fields:
                g["debug_defines"] = ";".join(split_defines(str(fields["debug_defines"] or "")))
            if "edited_at" in fields:
                g["edited_at"] = float(fields["edited_at"] or 0.0)
            self._write(data)
            return g

    def remove(self, gid: str) -> bool:
        with self._lock:
            data = self._read()
            if gid not in data:
                return False
            del data[gid]
            self._write(data)
        return True

    def drop_device(self, dev_id: str) -> None:
        with self._lock:
            data = self._read()
            changed = False
            for g in data.values():
                if dev_id in g.get("devices", []):
                    g["devices"] = [x for x in g["devices"] if x != dev_id]
                    changed = True
            if changed:
                self._write(data)

    def migrate(self, registry: "Registry") -> list:
        """Give every project a group: the group of its repo, made on first
        sight. A group made here takes the settings that are the same in all
        its projects, and those projects inherit them (so nothing changes for
        the builds, and the duplicates now live in one place). Devices: the
        union of the projects' default targets. Returns notes for the log."""
        notes = []
        projects = registry.list_raw()
        todo: dict = {}
        for p in projects:
            if p.get("group") and self.get(p["group"]):
                continue
            if not norm_repo_url(p.get("repo_url", "")):
                continue                      # adopted without a remote: stays ungrouped
            todo.setdefault(norm_repo_url(p["repo_url"]), []).append(p)
        for n, members in todo.items():
            g = self.by_repo(members[0]["repo_url"])
            created = g is None
            if created:
                common = {}
                for k in INHERITABLE_KEYS:
                    vals = [json.dumps(m.get(k), sort_keys=True) for m in members if k in m]
                    if len(vals) == len(members) and len(set(vals)) == 1:
                        v = members[0].get(k)
                        if v not in ("", None, []):
                            common[k] = v
                devs = []
                for m in members:
                    for d in m.get("deploy_devices") or []:
                        if d not in devs:
                            devs.append(d)
                g = self.add(repo_display_name(members[0]["repo_url"]), members[0]["repo_url"],
                             common, devs)
                notes.append(f"group '{g['name']}' made for {len(members)} project(s) of "
                             f"{members[0]['repo_url']}; shared: {', '.join(sorted(g['settings'])) or 'nothing yet'}")
            for m in members:
                inh = [k for k in INHERITABLE_KEYS if k in g["settings"]
                       and json.dumps(m.get(k), sort_keys=True) == json.dumps(g["settings"][k], sort_keys=True)]
                registry.update(m["id"], group=g["id"], inherit=inh)
        return notes


def migrate_per_target(groups: "GroupStore", registry: "Registry") -> list:
    """Settings in NO_LONGER_INHERITABLE: every project that inherited one gets
    the group's value as its own, and the group stops holding it."""
    notes = []
    data = groups._read()
    changed = False
    for g in data.values():
        st = g.get("settings") or {}
        for k in NO_LONGER_INHERITABLE:
            if k not in st:
                continue
            val = st.pop(k)
            changed = True
            for p in registry.list_raw():
                if p.get("group") != g["id"]:
                    continue
                inh = list(p.get("inherit") or [])
                if k in inh:
                    inh.remove(k)
                    registry.update(p["id"], **{k: val, "inherit": inh})
                    notes.append(f"{p.get('name')}: {k} is per target now (kept {val!r} from group '{g.get('name')}')")
    if changed:
        with groups._lock:
            groups._write(data)
    return notes


def clean_profile(x: dict) -> dict:
    """A launch profile: how to START the app on a target — not how it's built.
      name                the label projects and launch plans refer to
      args                command-line args (Android: `am start -e unity "<args>"`)
      keep_awake_minutes  0 = off; else keep the device awake that long after
                          launch (Quest: proximity override; varies by device)
      source              optional: the paired machine's profile this one was
                          copied from (clean_profile_source)
    New launch settings belong here, so every target kind (devices today,
    simulators / local processes later) gets them the same way."""
    try:
        mins = max(0, int(x.get("keep_awake_minutes") or 0))
    except (TypeError, ValueError):
        mins = 0
    out = {"name": str(x.get("name", "")), "args": str(x.get("args", "")),
           "keep_awake_minutes": mins}
    src = clean_profile_source(x.get("source"))
    if src:
        out["source"] = src
    return out


def clean_profile_source(src) -> Optional[dict]:
    """Where a profile was copied from (another build machine's profile), so
    the page can tell when the original has changed there:
      node_id / node   that machine's id and name
      name             the profile's name there
      args / keep_awake_minutes   its settings when copied (or last updated)
      copied_at        epoch seconds
    None if absent or unusable."""
    if not isinstance(src, dict) or not src.get("node_id") or not src.get("name"):
        return None
    try:
        mins = max(0, int(src.get("keep_awake_minutes") or 0))
    except (TypeError, ValueError):
        mins = 0
    try:
        at = float(src.get("copied_at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    return {"node_id": str(src["node_id"])[:120], "node": str(src.get("node") or "")[:120],
            "name": str(src["name"])[:80], "args": str(src.get("args") or ""),
            "keep_awake_minutes": mins, "copied_at": at}


class LaunchProfiles:
    """The shared launch-profile library (see clean_profile), one JSON file next
    to projects.json. Every project picks its default from this list."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def all(self) -> list:
        try:
            with open(self.path) as f:
                data = json.load(f)
        except (OSError, ValueError):
            return []
        return [clean_profile(x) for x in data if isinstance(x, dict)] if isinstance(data, list) else []

    def get(self, name: str) -> Optional[dict]:
        return next((x for x in self.all() if x["name"] == name), None)

    def replace(self, profiles: list) -> list:
        with self._lock:
            self._write(profiles)
        return profiles

    def _write(self, profiles: list) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        try:
            with open(tmp, "w") as f:
                json.dump(profiles, f, indent=2)
            os.replace(tmp, self.path)
        except OSError as e:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            raise RegistryWriteError(f"couldn't save launch profiles to {self.path}: {e}") from e

    def migrate_from(self, registry: "Registry") -> list:
        """Move any per-project profiles (older records) into the shared list.
        Same name + same args = one profile; same name + different args keeps
        both, the second renamed "<name> (<project>)" (and that project's
        default follows the rename). Returns notes for the server log."""
        notes = []
        with self._lock:
            shared = self.all()
            changed = False
            for proj in registry.list():
                if not proj.launch_profiles:
                    continue
                dflt = proj.default_launch_profile
                for lp in proj.launch_profiles:
                    name = lp["name"]
                    if not name:
                        continue
                    have = next((x for x in shared if x["name"] == name), None)
                    if have and have["args"] == lp["args"]:
                        continue
                    if have:
                        new = f"{name} ({proj.name})"
                        notes.append(f"launch profile '{name}' of {proj.name} differs from the shared one; kept as '{new}'")
                        if dflt == name:
                            dflt = new
                        name = new
                    shared.append(clean_profile({"name": name, "args": lp["args"]}))
                    changed = True
                if changed:
                    self._write(shared)
                registry.update(proj.id, launch_profiles=[], default_launch_profile=dflt)
                notes.append(f"moved {proj.name}'s launch profiles into the shared list")
            # Per-project keep-awake -> launch config. The project's default
            # profile gets the keep-awake time (if it had none); with no default
            # profile, a shared "Keep awake" profile (no args) becomes its default.
            for proj in registry.list():
                if not proj.keep_awake_after_deploy:
                    continue
                mins = max(1, int(proj.keep_awake_minutes or 10))
                dflt = proj.default_launch_profile
                prof = next((x for x in shared if x["name"] == dflt), None) if dflt else None
                if prof is None:
                    dflt = "Keep awake"
                    prof = next((x for x in shared if x["name"] == dflt), None)
                    if prof is None:
                        prof = clean_profile({"name": dflt, "args": ""})
                        shared.append(prof)
                if not prof["keep_awake_minutes"]:
                    prof["keep_awake_minutes"] = mins
                self._write(shared)
                registry.update(proj.id, keep_awake_after_deploy=False, default_launch_profile=dflt)
                notes.append(f"{proj.name}: keep-awake is now part of launch profile '{dflt}' "
                             f"({prof['keep_awake_minutes']} min)")
        return notes


class Registry:
    """Projects. get / list / list_by_repo / update return the EFFECTIVE
    project: fields the project inherits are filled in from its group, so
    builds and everything else read one set of values. list_raw / get_raw
    give the stored records (what the project itself holds)."""

    def __init__(self, path: Path, groups: Optional[GroupStore] = None):
        self.path = Path(path)
        self.groups = groups
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write({})

    def _read(self) -> dict:
        with open(self.path) as f:
            return json.load(f)

    def _write(self, data: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        try:
            with open(tmp, "w") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except OSError as e:
            # Clean up the partial temp file so it doesn't linger, and raise a
            # clear error the API layer turns into a readable message instead of
            # a raw 500 traceback. The real projects.json is untouched (we only
            # os.replace after a fully-written temp), so nothing is corrupted.
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            import errno
            if e.errno == errno.ENOSPC:
                raise RegistryWriteError(
                    "No space left on the build machine's disk — the change "
                    "could not be saved. Free up space (old build outputs under "
                    "output_root are the usual cause) and try again."
                ) from e
            raise RegistryWriteError(f"Could not save registry: {e}") from e

    def _effective(self, rec: dict) -> Project:
        g = self.groups.get(rec.get("group", "")) if (self.groups and rec.get("group")) else None
        if g:
            st = g.get("settings") or {}
            rec = {**rec, **{k: st[k] for k in rec.get("inherit") or [] if k in st}}
        return Project.from_record(rec)

    def list(self) -> list[Project]:
        return [self._effective(r) for r in self._read().values()]

    def get(self, project_id: str) -> Optional[Project]:
        r = self._read().get(project_id)
        return self._effective(r) if r else None

    def list_raw(self) -> list:
        return [dict(r) for r in self._read().values()]

    def get_raw(self, project_id: str) -> Optional[dict]:
        r = self._read().get(project_id)
        return dict(r) if r else None

    @staticmethod
    def _norm_url(u: str) -> str:
        return (u or "").rstrip("/").removesuffix(".git").lower()

    def get_by_repo(self, repo_url: str) -> Optional[Project]:
        """First project matching a repo URL. Normalizes trailing .git and slashes.
        Prefer list_by_repo for webhooks: one repo can now back several projects
        (e.g. an ios project and an android project)."""
        hits = self.list_by_repo(repo_url)
        return hits[0] if hits else None

    def list_by_repo(self, repo_url: str) -> "list[Project]":
        """Every project whose repo URL matches (ios + android on the same repo)."""
        target = self._norm_url(repo_url)
        return [self._effective(r) for r in self._read().values()
                if self._norm_url(r.get("repo_url", "")) == target]

    def add(self, project: Project) -> Project:
        with self._lock:
            data = self._read()
            data[project.id] = project.public()
            self._write(data)
        return project

    def update(self, project_id: str, **fields) -> Optional[Project]:
        with self._lock:
            data = self._read()
            if project_id not in data:
                return None
            data[project_id].update(fields)
            self._write(data)
            return self._effective(data[project_id])

    def _counter_peers(self, data: dict, project_id: str) -> list:
        """Targets sharing one build-number counter: same platform + bundle id."""
        me = self._effective(data[project_id])
        peers = [project_id]
        if me.bundle_id:
            peers += [pid for pid, r in data.items() if pid != project_id
                      and (r.get("platform") or "ios") == (me.platform or "ios")
                      and self._effective(r).bundle_id == me.bundle_id]
        return peers

    def peek_build_number(self, project_id: str) -> int:
        """The number the next build of this target will get (0 = unknown),
        without claiming it."""
        data = self._read()
        if project_id not in data:
            return 0
        return max(int(data[pid].get("next_build_number", 1) or 1)
                   for pid in self._counter_peers(data, project_id))

    def claim_build_number(self, project_id: str, at_least: int = 0) -> int:
        """Atomically return this project's next build number and increment the
        stored counter, so each build gets a unique, monotonically-increasing
        number (stores reject duplicates). Under the lock so two builds can't
        claim the same one. `at_least` raises the floor (e.g. past a versionCode
        already installed on a device); the counter never goes backwards."""
        with self._lock:
            data = self._read()
            if project_id not in data:
                return 0
            # Targets that ship the same app (same platform + bundle id, e.g. a
            # dev and a release target) share one counter: the store / device
            # sees one app, so two targets must never hand out the same number.
            peers = self._counter_peers(data, project_id)
            n = max(int(data[pid].get("next_build_number", 1) or 1) for pid in peers)
            n = max(n, int(at_least or 0))
            for pid in peers:
                data[pid]["next_build_number"] = n + 1
            self._write(data)
            return n

    def remove(self, project_id: str) -> bool:
        with self._lock:
            data = self._read()
            if project_id not in data:
                return False
            del data[project_id]
            self._write(data)
            return True

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex[:12]