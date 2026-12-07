"""
app/mergeresolve.py against real git repos: the in-memory merge, the conflict
hunks it shows, and the resolved merge commit it pushes.

    python3 -m unittest tests.test_mergeresolve -v
"""

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import mergeresolve as mr        # noqa: E402

GITENV = {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "T",
          "GIT_COMMITTER_EMAIL": "t@x", "GIT_CONFIG_NOSYSTEM": "1"}

BASE = """PlayerSettings:
  companyName: Acme
  bundleVersion: 1.4.2
  AndroidBundleVersionCode: 40
  someOther: 1
  more: 2
  evenMore: 3
  last: 4
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GITENV, "HOME": str(cwd)},
                          check=True, capture_output=True, text=True).stdout.strip()


def have_merge_tree() -> bool:
    try:
        v = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.split()[2]
        major, minor = (int(x) for x in v.split(".")[:2])
        return (major, minor) >= (2, 38)
    except Exception:
        return False


@unittest.skipUnless(have_merge_tree(), "needs git 2.38+")
class MergeResolve(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="ubs-merge-"))
        self._env = dict(os.environ)
        os.environ.update(GITENV)
        os.environ["HOME"] = str(self.d)
        w = self.d / "seed"
        w.mkdir()
        git(w, "init", "-q", "-b", "main")
        (w / "ProjectSettings").mkdir()
        (w / "ProjectSettings/ProjectSettings.asset").write_text(BASE)
        (w / "README.md").write_text("hello\n")
        git(w, "add", "-A"); git(w, "commit", "-qm", "init")
        git(w, "checkout", "-qb", "quest")
        (w / "ProjectSettings/ProjectSettings.asset").write_text(
            BASE.replace("1.4.2", "1.4.3-quest").replace("Code: 40", "Code: 57"))
        (w / "README.md").write_text("quest readme\n")
        git(w, "commit", "-qam", "quest bump")
        git(w, "checkout", "-q", "main")
        (w / "ProjectSettings/ProjectSettings.asset").write_text(
            BASE.replace("1.4.2", "1.5.0").replace("Code: 40", "Code: 41"))
        (w / "README.md").write_text("main readme\n")
        git(w, "commit", "-qam", "main bump")
        git(self.d, "clone", "-q", "--bare", str(w), "origin.git")
        git(self.d, "clone", "-q", str(self.d / "origin.git"), "proj")
        self.proj = str(self.d / "proj")
        self.origin = self.d / "origin.git"

    def tearDown(self):
        os.environ.clear(); os.environ.update(self._env)
        shutil.rmtree(self.d, ignore_errors=True)

    def run_(self, coro):
        return asyncio.run(coro)

    def test_prepare_lists_conflicts_with_hunks(self):
        r = self.run_(mr.prepare(self.proj, "quest", "main"))
        self.assertEqual(r["state"], "conflicts")
        files = {f["path"]: f for f in r["files"]}
        self.assertEqual(set(files), {"README.md", "ProjectSettings/ProjectSettings.asset"})
        ps = files["ProjectSettings/ProjectSettings.asset"]
        self.assertEqual(ps["kind"], "text")
        self.assertEqual(len(ps["hunks"]), 1)
        h = ps["hunks"][0]
        self.assertIn("1.4.3-quest", h["ours"])
        self.assertIn("1.5.0", h["theirs"])
        self.assertIn("companyName", h["before"])
        # The clone's working tree and origin/* refs are untouched.
        self.assertEqual(git(self.proj, "status", "--porcelain"), "")

    def test_resolve_pushes_a_merge_commit(self):
        r = self.run_(mr.prepare(self.proj, "quest", "main"))
        out = self.run_(mr.resolve(self.proj, "quest", "main", r["ours"]["sha"], r["theirs"]["sha"], {
            "README.md": {"take": "ours"},
            "ProjectSettings/ProjectSettings.asset": {"hunks": ["theirs"]},
        }))
        self.assertTrue(out["pushed"])
        tip = git(self.origin, "rev-parse", "quest")
        self.assertEqual(tip, out["commit"])
        parents = git(self.origin, "rev-list", "--parents", "-1", "quest").split()[1:]
        self.assertEqual(parents, [r["ours"]["sha"], r["theirs"]["sha"]])
        self.assertEqual(git(self.origin, "show", "quest:README.md"), "quest readme")
        ps = git(self.origin, "show", "quest:ProjectSettings/ProjectSettings.asset")
        self.assertIn("bundleVersion: 1.5.0", ps)
        self.assertNotIn("<<<<<<<", ps)
        self.assertIn("resolved on the build server", git(self.origin, "log", "-1", "--format=%B", "quest"))
        # Merged now: a second look says so.
        self.assertEqual(self.run_(mr.prepare(self.proj, "quest", "main"))["state"], "up_to_date")

    def test_resolve_refuses_when_origin_moved(self):
        r = self.run_(mr.prepare(self.proj, "quest", "main"))
        w = self.d / "w2"
        git(self.d, "clone", "-q", "-b", "quest", str(self.origin), "w2")
        (w / "new.txt").write_text("x\n"); git(w, "add", "-A"); git(w, "commit", "-qm", "moved")
        git(w, "push", "-q", "origin", "quest")
        with self.assertRaises(mr.MergeError) as cm:
            self.run_(mr.resolve(self.proj, "quest", "main", r["ours"]["sha"], r["theirs"]["sha"],
                                 {"README.md": {"take": "ours"},
                                  "ProjectSettings/ProjectSettings.asset": {"take": "theirs"}}))
        self.assertEqual(cm.exception.status, 409)

    def test_missing_choice_is_refused(self):
        r = self.run_(mr.prepare(self.proj, "quest", "main"))
        with self.assertRaises(mr.MergeError):
            self.run_(mr.resolve(self.proj, "quest", "main", r["ours"]["sha"], r["theirs"]["sha"],
                                 {"README.md": {"take": "ours"}}))

    def test_conflicts_preview(self):
        ours, theirs = git(self.proj, "rev-parse", "origin/quest"), git(self.proj, "rev-parse", "origin/main")
        self.assertEqual(sorted(self.run_(mr.conflicts(self.proj, ours, theirs))),
                         ["ProjectSettings/ProjectSettings.asset", "README.md"])


class Parse(unittest.TestCase):
    def test_parse_and_apply(self):
        text = "a\n<<<<<<< ours\nx\n=======\ny\n>>>>>>> theirs\nb\n<<<<<<< o\n||||||| base\nz0\n=======\nz\n>>>>>>> t\n"
        segs = mr.parse(text)
        self.assertEqual([("text" in s) for s in segs], [True, False, True, False])
        self.assertEqual(mr.apply(segs, ["theirs", "both"]), "a\ny\nb\nz\n")
        self.assertEqual(mr.apply(segs, ["both_theirs_first", "ours"]), "a\ny\nx\nb\n")
        self.assertEqual(mr.apply(segs, [{"text": "q"}, "theirs"]), "a\nq\nb\nz\n")
        with self.assertRaises(mr.MergeError):
            mr.apply(segs, ["ours"])

    def test_rules(self):
        rules = mr.valid_rules([{"path": "/ProjectSettings/*.asset", "take": "theirs"}])
        self.assertEqual(rules, [{"path": "ProjectSettings/*.asset", "take": "theirs"}])
        self.assertEqual(mr.rule_for("ProjectSettings/ProjectSettings.asset", rules), "theirs")
        self.assertIsNone(mr.rule_for("README.md", rules))
        with self.assertRaises(ValueError):
            mr.valid_rules([{"path": "x", "take": "mine"}])


if __name__ == "__main__":
    unittest.main()
