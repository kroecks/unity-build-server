"""
On-server merge conflict resolution for auto-merging targets (merge_from).

A target that merges origin/<merge_from> into <branch> before building stops
with "MERGE CONFLICT" when the two don't merge cleanly. Usually it's one small
thing — ProjectSettings.asset with a bundleVersion / versionCode bumped on both
sides — and fixing it meant a trip to a desk. This does it from the page:

  1. prepare()  fetches both branch tips into a private ref namespace
     (refs/ubs-merge/*, never origin/*), merges them IN MEMORY with
     `git merge-tree --write-tree` (git 2.38+), and lists each conflicted
     file with its conflict hunks (ours = <branch>, theirs = <merge_from>).
     No working tree is touched, so it's safe while a build runs in the clone,
     and nothing is checked out (no LFS downloads).
  2. resolve()  takes a choice per file (whole file: ours / theirs) or per
     hunk (ours / theirs / both), re-runs the same merge, writes the resolved
     blobs into a temporary index, commits the merge with both parents, and
     pushes it to origin/<branch> as a fast-forward. If origin moved in the
     meantime the push is refused and nothing changes.

Rules for next time: a target can list path patterns to resolve the same way
automatically during builds ("merge_auto_resolve", applied by
scripts/ubsbuild/gitsync.py) — e.g. ProjectSettings/ProjectSettings.asset →
take <merge_from>'s.
"""

from __future__ import annotations

import fnmatch
import os
import re
import tempfile
from typing import Optional

from .repostatus import _git, _env

NS = "refs/ubs-merge"
MAX_TEXT = 2 * 1024 * 1024          # bigger files: whole-file choice only
CONTEXT = 3                         # lines shown around each hunk
TAKES = ("ours", "theirs")
HUNK_CHOICES = ("ours", "theirs", "both", "both_theirs_first")


class MergeError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def valid_rules(rules) -> list[dict]:
    """[{"path": glob, "take": "ours"|"theirs"}], cleaned; raises ValueError."""
    if rules in (None, ""):
        return []
    if not isinstance(rules, list):
        raise ValueError("merge_auto_resolve must be a list of {path, take}")
    out = []
    for r in rules[:50]:
        if not isinstance(r, dict):
            raise ValueError("each rule is {path, take}")
        path = str(r.get("path") or "").strip().lstrip("/")
        take = str(r.get("take") or "").strip()
        if not path or take not in TAKES or len(path) > 300:
            raise ValueError("a rule needs a path pattern and take = ours | theirs")
        out.append({"path": path, "take": take})
    return out


def rule_for(path: str, rules: list[dict]) -> Optional[str]:
    for r in rules:
        if fnmatch.fnmatchcase(path, r["path"]):
            return r["take"]
    return None


# --------------------------------------------------------------------------- #
# Conflict marker parsing
# --------------------------------------------------------------------------- #

_START, _BASE, _SEP, _END = "<<<<<<< ", "||||||| ", "=======", ">>>>>>> "


def parse(text: str) -> list[dict]:
    """Segments of a file with conflict markers: {"text"} for merged lines,
    {"ours", "theirs", "base"} for each conflict. Line endings are kept."""
    segs: list[dict] = []
    plain: list[str] = []
    cur: Optional[dict] = None
    part = ""
    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\r\n")
        if cur is None and line.startswith(_START):
            if plain:
                segs.append({"text": "".join(plain)}); plain = []
            cur, part = {"ours": [], "theirs": [], "base": None}, "ours"
        elif cur is not None and line.startswith(_BASE) and part == "ours":
            cur["base"], part = [], "base"
        elif cur is not None and bare == _SEP and part in ("ours", "base"):
            part = "theirs"
        elif cur is not None and line.startswith(_END) and part == "theirs":
            segs.append({"ours": "".join(cur["ours"]), "theirs": "".join(cur["theirs"]),
                         "base": "".join(cur["base"]) if cur["base"] is not None else None})
            cur = None
        elif cur is not None:
            cur[part].append(line)
        else:
            plain.append(line)
    if cur is not None:                       # unterminated: not really markers
        raise MergeError("couldn't read the conflict markers in this file; pick a whole side")
    if plain:
        segs.append({"text": "".join(plain)})
    return segs


def hunks(segs: list[dict]) -> list[dict]:
    """The conflicts with a little context, for the page."""
    out = []
    for i, s in enumerate(segs):
        if "text" in s:
            continue
        before = segs[i - 1]["text"].splitlines(keepends=True)[-CONTEXT:] if i and "text" in segs[i - 1] else []
        after = (segs[i + 1]["text"].splitlines(keepends=True)[:CONTEXT]
                 if i + 1 < len(segs) and "text" in segs[i + 1] else [])
        out.append({"ours": s["ours"], "theirs": s["theirs"], "base": s["base"],
                    "before": "".join(before), "after": "".join(after)})
    return out


def apply(segs: list[dict], choices: list) -> str:
    conflicts = [s for s in segs if "text" not in s]
    if len(choices) != len(conflicts):
        raise MergeError(f"expected {len(conflicts)} hunk choices, got {len(choices)}")
    out, k = [], 0
    for s in segs:
        if "text" in s:
            out.append(s["text"]); continue
        c = choices[k]; k += 1
        if isinstance(c, dict) and "text" in c:       # edited by hand
            t = str(c["text"])
            out.append(t if not t or t.endswith("\n") else t + "\n")
        elif c == "ours":
            out.append(s["ours"])
        elif c == "theirs":
            out.append(s["theirs"])
        elif c == "both":
            out.append(s["ours"] + s["theirs"])
        elif c == "both_theirs_first":
            out.append(s["theirs"] + s["ours"])
        else:
            raise MergeError(f"hunk choice must be one of {', '.join(HUNK_CHOICES)}")
    text = "".join(out)
    if re.search(r"(?m)^(<<<<<<< |>>>>>>> )", text):
        raise MergeError("the result still has conflict markers")
    return text


# --------------------------------------------------------------------------- #
# git
# --------------------------------------------------------------------------- #

async def _run(cwd: str, *args: str, timeout: float = 60, env: Optional[dict] = None,
               stdin: Optional[bytes] = None) -> tuple[int, str]:
    if env is None and stdin is None:
        return await _git(cwd, *args, timeout=timeout)
    import asyncio
    from .hostos import proc as hproc, Sig
    e = _env()
    e.update(env or {})
    p = await asyncio.create_subprocess_exec(
        "git", *args, cwd=cwd, env=e, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        **hproc.group_kwargs())
    try:
        out, _ = await asyncio.wait_for(p.communicate(stdin), timeout=timeout)
    except asyncio.TimeoutError:
        hproc.signal_group(p.pid, Sig.KILL)
        await p.wait()
        return 124, f"timed out after {timeout:.0f}s"
    return p.returncode, out.decode(errors="replace").strip()


async def _blob(cwd: str, spec: str) -> Optional[bytes]:
    import asyncio
    p = await asyncio.create_subprocess_exec(
        "git", "cat-file", "blob", spec, cwd=cwd, env=_env(),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, stdin=asyncio.subprocess.DEVNULL)
    out, _ = await asyncio.wait_for(p.communicate(), timeout=60)
    return out if p.returncode == 0 else None


async def _entry(cwd: str, tree: str, path: str) -> Optional[tuple[str, str]]:
    """(mode, blob sha) of path in tree, or None."""
    rc, out = await _git(cwd, "ls-tree", tree, "--", path, timeout=20)
    if rc != 0 or not out:
        return None
    meta = out.split("\t", 1)[0].split()
    return (meta[0], meta[2]) if len(meta) >= 3 else None


async def fetch(cwd: str, branch: str, merge_from: str) -> tuple[str, str]:
    """Both tips, fetched into refs/ubs-merge/* (origin/* belongs to builds)."""
    rc, out = await _git(cwd, "fetch", "--no-tags", "--quiet", "--refmap=", "origin",
                         f"+refs/heads/{branch}:{NS}/{branch}", f"+refs/heads/{merge_from}:{NS}/{merge_from}",
                         timeout=600)
    if rc != 0:
        raise MergeError("git fetch failed: " + (out.splitlines()[-1] if out else f"rc={rc}"), 502)
    shas = []
    for nm in (branch, merge_from):
        rc, sha = await _git(cwd, "rev-parse", "--verify", "--quiet", f"{NS}/{nm}^{{commit}}", timeout=10)
        if rc != 0 or not sha:
            raise MergeError(f"origin has no branch '{nm}'", 404)
        shas.append(sha.strip())
    return shas[0], shas[1]


async def merge_tree(cwd: str, ours: str, theirs: str) -> tuple[bool, str, list[str], str]:
    """(clean, tree, conflicted paths, git's messages)."""
    rc, out = await _git(cwd, "merge-tree", "--write-tree", "--name-only", "--messages", ours, theirs, timeout=300)
    if rc not in (0, 1):
        if "usage:" in out or "unknown option" in out:
            raise MergeError("this needs git 2.38 or newer on the build machine (git merge-tree --write-tree)", 501)
        raise MergeError("git merge-tree failed: " + (out.splitlines()[-1] if out else f"rc={rc}"), 500)
    head, _, msgs = out.partition("\n\n")
    lines = head.splitlines()
    tree = lines[0].strip() if lines else ""
    paths = list(dict.fromkeys(ln for ln in lines[1:] if ln)) if rc == 1 else []
    return rc == 0, tree, paths, msgs.strip()


async def conflicts(cwd: str, ours: str, theirs: str) -> Optional[list[str]]:
    """Conflicted paths if theirs were merged into ours now; None if git can't tell."""
    try:
        clean, _t, paths, _m = await merge_tree(cwd, ours, theirs)
    except MergeError:
        return None
    return [] if clean else paths


async def _describe(cwd: str, sha: str) -> dict:
    rc, out = await _git(cwd, "log", "-1", "--format=%h%x00%s%x00%an%x00%ct", sha, timeout=10)
    parts = out.split("\x00") if rc == 0 else []
    parts += [""] * (4 - len(parts))
    return {"sha": sha, "short": parts[0] or sha[:8], "subject": parts[1][:140], "author": parts[2],
            "time": int(parts[3] or 0)}


async def _file_view(cwd: str, tree: str, ours: str, theirs: str, path: str, rules: list[dict]) -> dict:
    o, t = await _entry(cwd, ours, path), await _entry(cwd, theirs, path)
    f: dict = {"path": path, "ours_exists": bool(o), "theirs_exists": bool(t),
               "rule": rule_for(path, rules), "hunks": []}
    m = await _entry(cwd, tree, path)
    data = await _blob(cwd, m[1]) if m else None
    if not o or not t:
        f["kind"] = "deleted"           # changed on one side, deleted on the other
    elif data is None or b"\0" in data[:8000] or len(data) > MAX_TEXT:
        f["kind"] = "binary" if data is not None and b"\0" in data[:8000] else "whole"
    else:
        try:
            segs = parse(data.decode("utf-8", errors="surrogateescape"))
            f["hunks"] = hunks(segs)
            f["kind"] = "text" if f["hunks"] else "whole"
        except MergeError:
            f["kind"] = "whole"
    return f


async def prepare(cwd: str, branch: str, merge_from: str, rules: Optional[list] = None) -> dict:
    ours, theirs = await fetch(cwd, branch, merge_from)
    res = {"branch": branch, "merge_from": merge_from, "ours": await _describe(cwd, ours),
           "theirs": await _describe(cwd, theirs), "files": [], "messages": ""}
    rc, _ = await _git(cwd, "merge-base", "--is-ancestor", theirs, ours, timeout=30)
    if rc == 0:
        res["state"] = "up_to_date"
        return res
    clean, tree, paths, msgs = await merge_tree(cwd, ours, theirs)
    res["tree"], res["messages"] = tree, msgs[:4000]
    if clean:
        res["state"] = "clean"
        return res
    res["state"] = "conflicts"
    rules = rules or []
    res["files"] = [await _file_view(cwd, tree, ours, theirs, p, rules) for p in paths]
    return res


async def _identity(cwd: str) -> dict:
    env = {}
    for var, key, dflt in (("NAME", "user.name", "Unity build server"),
                           ("EMAIL", "user.email", "build-server@localhost")):
        rc, v = await _git(cwd, "config", key, timeout=10)
        v = v.strip() if rc == 0 and v.strip() else dflt
        env[f"GIT_AUTHOR_{var}"] = env[f"GIT_COMMITTER_{var}"] = v
    return env


async def resolve(cwd: str, branch: str, merge_from: str, ours: str, theirs: str,
                  choices: dict, push: bool = True) -> dict:
    """choices: {path: {"take": "ours"|"theirs"} | {"hunks": [choice, ...]}}.
    Commits the merge (parents: ours, theirs) and pushes it to origin/<branch>."""
    cur_ours, cur_theirs = await fetch(cwd, branch, merge_from)
    if cur_ours != ours or cur_theirs != theirs:
        raise MergeError(f"origin/{branch} or origin/{merge_from} moved since this was loaded. Reload and "
                         "resolve again.", 409)
    clean, tree, paths, _m = await merge_tree(cwd, ours, theirs)
    if clean:
        raise MergeError("it merges cleanly now; just build", 409)
    missing = [p for p in paths if p not in choices]
    if missing:
        raise MergeError(f"no choice for {', '.join(missing[:5])}")
    fd, index = tempfile.mkstemp(prefix="ubs-merge-index-")
    os.close(fd)
    os.unlink(index)                      # read-tree creates it
    ienv = {"GIT_INDEX_FILE": index}
    summary = []
    try:
        rc, out = await _run(cwd, "read-tree", tree, env=ienv)
        if rc != 0:
            raise MergeError("git read-tree failed: " + out[-300:], 500)
        for path in paths:
            c = choices[path] or {}
            if c.get("take") in TAKES:
                src = await _entry(cwd, ours if c["take"] == "ours" else theirs, path)
                if src:
                    rc, out = await _run(cwd, "update-index", "--add", "--cacheinfo",
                                         f"{src[0]},{src[1]},{path}", env=ienv)
                else:
                    rc, out = await _run(cwd, "update-index", "--force-remove", "--", path, env=ienv)
                summary.append(f"{path}: took {branch if c['take'] == 'ours' else merge_from}'s")
            elif isinstance(c.get("hunks"), list):
                m = await _entry(cwd, tree, path)
                data = await _blob(cwd, m[1]) if m else None
                if data is None:
                    raise MergeError(f"{path}: pick a whole side for this file")
                text = apply(parse(data.decode("utf-8", errors="surrogateescape")), c["hunks"])
                rc, sha = await _run(cwd, "hash-object", "-w", "--stdin", "--no-filters",
                                     stdin=text.encode("utf-8", errors="surrogateescape"))
                if rc != 0:
                    raise MergeError("git hash-object failed: " + sha[-300:], 500)
                rc, out = await _run(cwd, "update-index", "--cacheinfo", f"{m[0]},{sha.strip()},{path}", env=ienv)
                picks = [h if isinstance(h, str) else "edited" for h in c["hunks"]]
                summary.append(f"{path}: {len(picks)} hunk(s) — " + ", ".join(picks))
            else:
                raise MergeError(f"{path}: choose ours / theirs, or a choice per hunk")
            if rc != 0:
                raise MergeError(f"git update-index failed for {path}: " + out[-300:], 500)
        rc, new_tree = await _run(cwd, "write-tree", env=ienv)
        if rc != 0:
            raise MergeError("git write-tree failed: " + new_tree[-300:], 500)
    finally:
        try:
            os.unlink(index)
        except OSError:
            pass
    msg = (f"Merge origin/{merge_from} into {branch}\n\n"
           "Conflicts resolved on the build server:\n" + "".join(f"  {s}\n" for s in summary))
    rc, commit = await _run(cwd, "commit-tree", new_tree.strip(), "-p", ours, "-p", theirs, "-m", msg,
                            env=await _identity(cwd))
    if rc != 0:
        raise MergeError("git commit-tree failed: " + commit[-300:], 500)
    commit = commit.strip()
    res = {"commit": commit, "short": commit[:8], "summary": summary, "pushed": False}
    if push:
        rc, out = await _run(cwd, "push", "origin", f"{commit}:refs/heads/{branch}", timeout=600)
        if rc != 0:
            why = "origin moved (not a fast-forward); reload and resolve again" \
                if re.search(r"non-fast-forward|fetch first|rejected", out) else (out.splitlines()[-1] if out else f"rc={rc}")
            raise MergeError(f"push to origin/{branch} failed: {why}", 409 if "moved" in why else 502)
        res["pushed"] = True
        await _git(cwd, "update-ref", f"{NS}/{branch}", commit, timeout=10)
    return res
