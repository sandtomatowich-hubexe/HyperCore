#!/usr/bin/env python3
"""BBRv3: the bundled patch is tried first. When it does not apply, an adapted backport is taken from the patch repository
named in BBRV3_BACKPORT_URL (the workflow defaults it to WildKernels/kernel_patches; empty or "none" turns it off),
whole only (it has to touch every file a complete one touches), after a dry run, preferring the -lts variant on an -lts
branch. When nothing applies the kernel keeps stock BBR v1 and the patch is reported as skipped. The patch repositories
in these tests are local fixtures."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["net/ipv4/tcp_bbr.c", "include/net/tcp.h", "net/ipv4/tcp_input.c"]
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def patch_text(token, complete=True):
    """A small BBRv3-shaped patch: edits the three existing files (context line 'old-<token>') and adds tcp_plb.c."""
    out = ""
    for f in (FILES if complete else FILES[:1]):
        out += (f"diff --git a/{f} b/{f}\n--- a/{f}\n+++ b/{f}\n@@ -1,3 +1,3 @@\n head\n-old-{token}\n+new-{token}\n tail\n")
    if complete:
        out += ("diff --git a/net/ipv4/tcp_plb.c b/net/ipv4/tcp_plb.c\nnew file mode 100644\n--- /dev/null\n"
                "+++ b/net/ipv4/tcp_plb.c\n@@ -0,0 +1,2 @@\n+/* plb */\n+int plb;\n")
    return out


def git(cwd, cmd):
    subprocess.run(cmd, shell=True, cwd=cwd, env=GIT_ENV, check=True, capture_output=True)


class Bbrv3(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="hc-bbrv3-"))
        self.tree, self.kp, self.up = self.t / "tree", self.t / "kernel-patches", self.t / "upstream"

    def make_tree(self, token):
        for f in FILES:
            p = self.tree / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"head\nold-{token}\ntail\n")
        git(self.tree, "git init -q . && git add -A && git commit -qm base")

    def bundled(self, token):
        (self.kp / "bbrv3").mkdir(parents=True)
        (self.kp / "bbrv3" / "bbrv3.patch").write_text(patch_text(token))

    def upstream(self, files):
        for name, text in files.items():
            p = self.up / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        git(self.up, "git init -q . && git add -A && git commit -qm up")

    def run_bash(self, url="default", branch=""):
        url = str(self.up) if url == "default" else url
        script = (f'set -eo pipefail\nexport WORKDIR="{self.t}" KERNEL_PATCHES="{self.kp}" KERNEL_VERSION=6.1 LINUX_VERSION=6.1.193\n'
                  f'export BBRV3_BACKPORT_URL="{url or ""}" KERNEL_BRANCH="{branch}"\nsource "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\n'
                  f'cd "{self.tree}"\napply_bbrv3; echo "rc=$? version=[$BBRV3_VERSION] repo=[$BBRV3_REPO]"\n')
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def test_the_bundled_patch_is_used_when_it_applies(self):
        self.make_tree("a"); self.bundled("a")
        r = self.run_bash(url=str(self.t / "does-not-exist"))
        self.assertIn("rc=0 version=[Google] repo=[google/bbr]", r.stdout, r.stdout + r.stderr)
        self.assertTrue((self.tree / "net/ipv4/tcp_plb.c").exists())

    def test_the_value_none_turns_the_backport_search_off(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1.patch": patch_text("b")})
        r = self.run_bash(url="none")
        self.assertIn("rc=0 version=[] repo=[]", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "old-b")

    def test_an_lts_branch_prefers_the_lts_variant_over_a_newer_monthly_one(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1_2026-10.patch": patch_text("b").replace("new-b", "new-monthly"),
                       "common/bbrv3/bbrv3_6.1_lts.patch": patch_text("b").replace("new-b", "new-lts")})
        self.run_bash(branch="android14-6.1-lts")
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "new-lts")

    def test_a_non_lts_branch_takes_the_newest_monthly_variant(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1_2026-09.patch": patch_text("b").replace("new-b", "new-sep"),
                       "common/bbrv3/bbrv3_6.1_2026-10.patch": patch_text("b").replace("new-b", "new-oct")})
        self.run_bash(branch="android14-6.1")
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "new-oct")

    def test_the_variant_that_does_not_fit_is_skipped_for_the_one_that_does(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1_lts.patch": patch_text("zzz"), "common/bbrv3/bbrv3_6.1_2026-10.patch": patch_text("b")})
        r = self.run_bash(branch="android14-6.1-lts")
        self.assertIn("rc=0 version=[adapted", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "new-b")

    def test_the_log_lists_the_candidates_and_why_each_one_was_not_used(self):
        self.make_tree("zzz"); self.bundled("a")
        self.upstream({"common/bbrv3/part.patch": patch_text("zzz", complete=False),
                       "common/bbrv3/bbrv3_6.1_lts.patch": patch_text("b"),
                       "README.md": "not a patch"})
        r = self.run_bash(branch="android14-6.1-lts")
        out = r.stdout + r.stderr
        self.assertIn("Backport candidates in", out)
        self.assertIn("common/bbrv3/bbrv3_6.1_lts.patch", out)
        self.assertIn("skipped common/bbrv3/part.patch: not a complete BBRv3 backport", out)
        self.assertIn("skipped common/bbrv3/bbrv3_6.1_lts.patch: does not apply to this tree", out)
        self.assertIn("FAILED", out)  # the failed hunk of the candidate that was complete but did not fit

    def test_a_repository_without_any_bbr_patch_says_what_it_does_have(self):
        self.make_tree("zzz"); self.bundled("a")
        self.upstream({"common/ntsync/ntsync_base.patch": patch_text("b"), "docs/readme.md": "x"})
        out = (lambda r: r.stdout + r.stderr)(self.run_bash())
        self.assertIn("No *.patch with a bbrv3-like path", out)
        self.assertIn("common", out)  # the top of the repository is listed so the layout is visible

    def test_an_unrelated_patch_is_not_a_candidate_because_of_the_name_of_the_clone_directory(self):
        # the clone directory is /tmp/bbrv3-backport; matching "bbrv3" against the whole path made every patch a candidate
        self.make_tree("zzz"); self.bundled("a")
        self.upstream({"common/ntsync/ntsync_base.patch": patch_text("b")})
        out = (lambda r: r.stdout + r.stderr)(self.run_bash())
        self.assertNotIn("ntsync_base.patch", out)
        self.assertNotIn("Backport candidates in", out)

    def test_the_bundled_patch_failure_names_the_hunk(self):
        self.make_tree("zzz"); self.bundled("a")
        out = (lambda r: r.stdout + r.stderr)(self.run_bash(url="none"))
        self.assertIn("why bbrv3.patch does not apply", out)
        self.assertIn("FAILED", out)

    def test_without_an_explicit_backport_url_nothing_replaces_the_bundled_patch(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1.patch": patch_text("b")})
        r = self.run_bash(url="")
        self.assertIn("rc=0 version=[] repo=[]", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "old-b")
        self.assertEqual((self.t / "optional-skipped-patches.txt").read_text().split(), ["bbrv3.patch"])

    def test_an_explicitly_named_backport_is_used_when_the_bundled_one_drifted(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1.patch": patch_text("b")})
        r = self.run_bash()
        self.assertIn("rc=0 version=[adapted", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "new-b")
        self.assertFalse((self.t / "optional-skipped-patches.txt").exists())

    def test_a_partial_backport_is_never_applied(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/part.patch": patch_text("b", complete=False)})
        r = self.run_bash()
        self.assertIn("rc=0 version=[] repo=[]", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "old-b")

    def test_nothing_applies_keeps_the_build_alive_reports_the_skip_and_says_why(self):
        self.make_tree("zzz"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_6.1.patch": patch_text("b")})
        r = self.run_bash()
        self.assertIn("rc=0 version=[] repo=[]", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.t / "optional-skipped-patches.txt").read_text().split(), ["bbrv3.patch"])
        self.assertIn("FAILED", r.stdout + r.stderr)

    def test_an_unreachable_upstream_does_not_stop_the_build(self):
        self.make_tree("zzz"); self.bundled("a")
        r = self.run_bash(url=str(self.t / "no-such-repo"))
        self.assertIn("rc=0 version=[] repo=[]", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.t / "optional-skipped-patches.txt").read_text().split(), ["bbrv3.patch"])

    def test_the_version_matching_backport_is_tried_first(self):
        self.make_tree("b"); self.bundled("a")
        self.upstream({"common/bbrv3/bbrv3_5.15.patch": patch_text("b"), "common/bbrv3/bbrv3_6.1.patch": patch_text("b").replace("new-b", "new-61")})
        self.run_bash()
        self.assertEqual((self.tree / "net/ipv4/tcp_bbr.c").read_text().splitlines()[1], "new-61")


if __name__ == "__main__":
    unittest.main()
