"""
Git stage: sync the clone to exactly origin/<branch>, optionally merge
another branch in (clean-only), and record the commit being built.

Ported from build.sh steps 1 and 1a (git_net, lfs_prefetch, the sync and the
merge), with the same messages, retries and exit statuses: a merge conflict
or a merge that fails for another reason stops the build with status 2.

Nobody is at the keyboard during a build, so git must never prompt
(GIT_TERMINAL_PROMPT=0, GCM_INTERACTIVE=never): a credential helper waiting
for a login would hang the build. The NAS's Gitea also tends to reject the
first auth after idling, so network steps are timed out and retried.
"""

from __future__ import annotations

import fnmatch
import json
import os
import time
from pathlib import Path

from .common import env, err, indent, log
from .procs import Exit, call, capture, check, with_timeout


def _int_env(name: str, default: int) -> int:
    v = env(name, str(default))
    return int(v) if v.isdigit() else default


def net_timeout() -> int:
    return _int_env("UBS_GIT_TIMEOUT", 900)    # seconds per attempt (LFS can be big)


def net_tries() -> int:
    return _int_env("UBS_GIT_TRIES", 3)        # total attempts


def no_prompts() -> None:
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    os.environ["GCM_INTERACTIVE"] = "never"


def git_net(label: str, cmd: list, project_dir: str) -> int:
    """A git command that talks to origin — timed out and retried. Only for
    steps that are safe to simply run again. Its exit status."""
    n = 1
    while True:
        rc = with_timeout(net_timeout(), cmd)
        if rc == 0:
            return 0
        if n >= net_tries():
            log(f"ERROR: {label} failed after {n} attempts (exit {rc})")
            if rc != 124:
                err("  If every attempt says 'Authentication failed', the saved login may")
                err("  have been dropped: run 'git fetch' / 'git lfs fetch' once by hand in")
                err(f"  {project_dir} and sign in (a Gitea access token works as the password).")
            return rc
        if rc == 124:
            log(f"{label} timed out after {net_timeout()}s — retrying ({n + 1}/{net_tries()})")
        else:
            log(f"{label} failed (exit {rc}) — retrying in {n * 5}s ({n + 1}/{net_tries()})")
        time.sleep(n * 5)
        n += 1


def git_net_or_exit(label: str, cmd: list, project_dir: str) -> None:
    rc = git_net(label, cmd, project_dir)
    if rc != 0:
        raise Exit(rc)


def lfs_prefetch(ref: str, project_dir: str) -> None:
    """Pre-download the LFS objects a ref needs, so the checkout / merge that
    follows smudges from the local cache instead of hitting the network (and
    the credential helper) mid-checkout, where a failure can't be retried."""
    if call(["git", "lfs", "version"], quiet_stdout=True, quiet_stderr=True) != 0:
        return
    try:
        if "filter=lfs" not in Path(".gitattributes").read_text(errors="replace"):
            return
    except OSError:
        return
    git_net_or_exit(f"LFS fetch for {ref}", ["git", "lfs", "fetch", "origin", ref], project_dir)


def _ref_exists(ref: str) -> bool:
    return call(["git", "rev-parse", "--verify", "--quiet", ref], quiet_stdout=True) == 0


def sync(project_dir: str, branch: str) -> None:
    """Step 1: reset the clone to exactly origin/<branch>. The branch is
    chosen per target, so "match the remote exactly" is intended: commits that
    exist only locally are discarded (the status card warns about them)."""
    log(f"Syncing {project_dir} to origin/{branch}")
    try:
        os.chdir(project_dir)
    except OSError:
        err(f"cd: {project_dir}: No such file or directory")
        raise Exit(1)
    git_net_or_exit("git fetch", ["git", "fetch", "--prune", "origin"], project_dir)
    if not _ref_exists(f"origin/{branch}"):
        log(f"ERROR: branch '{branch}' does not exist on origin.")
        err("  Push it first, or pick an existing branch in the project's settings.")
        err("  Remote branches:")
        call(["git", "branch", "-r", "--format=    %(refname:short)"], stdout_to_stderr=True)
        raise Exit(1)
    # -f: this dir is a disposable mirror, so discard local edits / untracked
    # files "in the way" instead of refusing (a file Unity modified that
    # upstream deleted would otherwise block the checkout).
    call(["git", "merge", "--abort"], quiet_stderr=True)
    lfs_prefetch(f"origin/{branch}", project_dir)
    # Timed out + retried in case the prefetch missed an object and the smudge
    # goes to the network anyway; checkout -f -B is safe to repeat.
    git_net_or_exit("git checkout", ["git", "checkout", "-f", "-B", branch, f"origin/{branch}"], project_dir)
    check(["git", "reset", "--hard", f"origin/{branch}"])
    if env("UBS_CLEAN_IGNORED", "0") == "1":
        check(["git", "clean", "-fdx"])   # removes Library/ too — slow next build
    else:
        check(["git", "clean", "-fd"])    # keep ignored files (Library/ survives) — fast
    check(["git", "log", "-1", "--oneline"])


def _conflicts() -> str:
    return capture(["git", "diff", "--name-only", "--diff-filter=U"])[1]


def _ahead(branch: str) -> bool:
    return bool(capture(["git", "rev-list", f"origin/{branch}..HEAD"])[1])


def _resolve_rules() -> list:
    """UBS_MERGE_RESOLVE: [{"path": glob, "take": "ours"|"theirs"}] (the
    target's merge_auto_resolve, saved from the web page's merge resolver)."""
    try:
        rules = json.loads(env("UBS_MERGE_RESOLVE") or "[]")
    except ValueError:
        return []
    return [r for r in rules if isinstance(r, dict) and r.get("path") and r.get("take") in ("ours", "theirs")]


def auto_resolve(conflicts: str, branch: str, mf: str) -> bool:
    """Resolve the in-progress merge's conflicts by the target's rules, if
    EVERY conflicted file has one; then commit the merge. False = leave it
    (the caller aborts as before)."""
    rules = _resolve_rules()
    paths = [p for p in conflicts.splitlines() if p.strip()]
    if not rules or not paths:
        return False
    picks = {}
    for path in paths:
        take = next((r["take"] for r in rules if fnmatch.fnmatchcase(path, r["path"])), None)
        if not take:
            return False
        picks[path] = take
    log(f"Merge conflict in {len(paths)} file(s), all covered by this target's auto-resolve rules:")
    for path, take in picks.items():
        side = branch if take == "ours" else mf
        out_ok = call(["git", "checkout", f"--{take}", "--", path], quiet_stderr=True) == 0
        if not out_ok:
            # Deleted on that side: resolving to "that side" means removing it.
            out_ok = call(["git", "rm", "-q", "--", path], quiet_stderr=True) == 0
        else:
            out_ok = call(["git", "add", "--", path]) == 0
        log(f"    {path}: took {side}'s" + ("" if out_ok else "  (FAILED)"))
        if not out_ok:
            return False
    if _conflicts():
        return False
    ident = []
    if not capture(["git", "config", "user.email"])[1]:
        ident = ["-c", "user.name=Unity build server", "-c", "user.email=build-server@localhost"]
    return call(["git", *ident, "commit", "--no-edit", "-q"]) == 0


def merge(project_dir: str, branch: str, merge_from: str, output_dir: Path) -> None:
    """Step 1a: merge origin/<merge_from> into <branch>, e.g. the 'ios' branch
    takes in 'main' so a push to main is built on ios. CLEAN only: a conflict
    aborts the merge AND the build, leaving origin untouched. A merge that
    adds commits is pushed back to origin/<branch> (unless the target says not
    to), since the build dir is reset every run."""
    mf = merge_from
    if not mf or mf == branch:
        return
    log(f"Merging origin/{mf} into {branch} (clean-only; conflict will abort)")
    if not _ref_exists(f"origin/{mf}"):
        log(f"ERROR: merge source 'origin/{mf}' does not exist.")
        raise Exit(1)
    # What is being merged (before merging, so a conflict still says): line 1
    # origin/<mf>'s head, line 2 origin/<branch>'s own tip. The server shows the
    # merged-in branch's head and the commits it brings.
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        heads = [capture(["git", "rev-parse", f"origin/{mf}"])[1],
                 capture(["git", "rev-parse", f"origin/{branch}"])[1]]
        (output_dir / "merge-from.txt").write_text("".join(h + "\n" for h in heads if h))
    except OSError:
        pass
    rc, head = capture(["git", "log", "-1", "--format=%h %s", f"origin/{mf}"])
    log(f"origin/{mf} is at {head if rc == 0 else '?'}")
    lfs_prefetch(f"origin/{mf}", project_dir)
    # Already up to date = a no-op that succeeds. A failure that is NOT a
    # conflict (network / auth during the LFS smudge, a timeout) is retried
    # from a clean reset; a real conflict is not.
    merge_ok = False
    merge_rc = 0
    tries = 1
    while True:
        merge_rc = with_timeout(net_timeout(), ["git", "merge", "--no-edit", "--no-ff", f"origin/{mf}"])
        if merge_rc == 0:
            merge_ok = True
            break
        if _conflicts():
            if auto_resolve(_conflicts(), branch, mf):
                log("Conflicts resolved by the auto-resolve rules — continuing with the merged tree")
                merge_ok = True
            break
        if tries >= net_tries():
            break
        log(f"Merge failed (exit {merge_rc}, not a conflict) — retrying ({tries + 1}/{net_tries()})")
        call(["git", "merge", "--abort"], quiet_stderr=True)
        check(["git", "reset", "--hard", f"origin/{branch}"])
        time.sleep(tries * 5)
        tries += 1
    if merge_ok:
        if _ahead(branch) and env("UBS_MERGE_PUSH", "1") != "1":
            log("Merge clean — building the merged tree; not pushing it (push after merge is off for this target)")
        elif _ahead(branch):
            log(f"Merge clean — pushing updated {branch} back to origin")
            if git_net("git push", ["git", "push", "origin", branch], project_dir) != 0:
                log(f"WARNING: merge succeeded locally but push to origin/{branch} failed.")
                err("  Building the merged tree anyway, but origin was NOT updated.")
        else:
            log(f"{branch} already contains origin/{mf} — nothing to merge.")
        check(["git", "log", "-1", "--oneline"])
        return
    # Conflict (or another merge failure): abort cleanly and stop. Never build
    # a half-merged tree, never touch origin.
    conflicts = _conflicts()
    call(["git", "merge", "--abort"], quiet_stderr=True)
    if conflicts:
        log(f"MERGE CONFLICT: origin/{mf} does not merge cleanly into {branch}.")
        err(f"  The build is aborted and origin/{branch} is untouched.")
        err("  Resolve it from the web page: the target's ⤵ Resolve merge… (pick a side per")
        err("  file or per hunk; it commits and pushes the merge), then rebuild. Or by hand:")
        err(f"    git checkout {branch} && git merge origin/{mf}  …fix, commit, push, rebuild.")
        indent(conflicts, captured=True, to_stderr=True)
    else:
        why = f"timed out after {net_timeout()}s" if merge_rc == 124 else f"exit {merge_rc}"
        log(f"ERROR: merging origin/{mf} into {branch} failed ({why}) — NOT a conflict.")
        err("  Usually network/auth to origin while git-lfs fetched files (see git's")
        err(f"  error above). origin/{branch} is untouched; rebuild to try again.")
    raise Exit(2)


def record_commit(output_dir: Path) -> str:
    """The commit actually being built (after any merge): its short sha for
    build-info.json, and the full sha in commit.txt now, so a build that
    fails later still tells the server which commit it attempted."""
    short = capture(["git", "rev-parse", "--short", "HEAD"])[1]
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        full = capture(["git", "rev-parse", "HEAD"])[1]
        (output_dir / "commit.txt").write_text(full + "\n" if full else "")
    except OSError:
        pass
    return short
