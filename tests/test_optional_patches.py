#!/usr/bin/env python3
"""A patch that drifts against a newer upstream must not stop the build when it only adds an extra (BBRv3, KernelSU
list/supercall extras), must say why it did not apply, and must be reported. Required patches still fail. The helper is
run under errexit + pipefail, exactly like build.sh runs it."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOOD = "--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n a\n-b\n+B\n c\n"
BAD = "--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n x\n-y\n+z\n w\n"


class OptionalPatches(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="hc-optpatch-"))
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        (self.t / "f.txt").write_text("a\nb\nc\nd\ne\nf\n")
        (self.t / "good.patch").write_text(GOOD)
        (self.t / "bad.patch").write_text(BAD)
        subprocess.run("git init -q . && git add f.txt && git commit -qm i", shell=True, cwd=self.t, env=env, check=True)

    def run_bash(self, body):
        script = f'set -eo pipefail\nexport WORKDIR="{self.t}"\nsource "{ROOT}/functions.sh" 2>/dev/null\n{body}\n'
        return subprocess.run(["bash", "-c", script], cwd=self.t, capture_output=True, text=True)

    def test_an_optional_patch_that_does_not_apply_is_skipped_reported_and_explained(self):
        r = self.run_bash('apply_optional_patch_file "$WORKDIR/bad.patch"; echo "rc=$?"')
        self.assertIn("rc=0", r.stdout, r.stdout + r.stderr)
        self.assertEqual((self.t / "optional-skipped-patches.txt").read_text().split(), ["bad.patch"])
        self.assertFalse((self.t / "skipped-patches.txt").exists())
        self.assertIn("Hunk #1 FAILED", r.stdout + r.stderr)  # the log says what drifted

    def test_a_required_patch_that_does_not_apply_still_fails_and_is_listed(self):
        r = self.run_bash('set +e; apply_patch_file "$WORKDIR/bad.patch"; echo "rc=$?"')
        self.assertIn("rc=1", r.stdout)
        self.assertEqual((self.t / "skipped-patches.txt").read_text().split(), ["bad.patch"])
        self.assertFalse((self.t / "optional-skipped-patches.txt").exists())

    def test_an_optional_patch_that_applies_is_applied_normally(self):
        r = self.run_bash('apply_optional_patch_file "$WORKDIR/good.patch"; echo "rc=$?"')
        self.assertIn("rc=0", r.stdout)
        self.assertEqual((self.t / "f.txt").read_text().splitlines()[1], "B")
        self.assertFalse((self.t / "optional-skipped-patches.txt").exists())

    def test_optional_stays_scoped_to_one_call(self):
        r = self.run_bash('apply_optional_patch_file "$WORKDIR/bad.patch"; set +e; apply_patch_file "$WORKDIR/bad.patch"; echo "rc=$?"')
        self.assertIn("rc=1", r.stdout)

    def test_build_marks_exactly_the_extras_optional(self):
        b = (ROOT / "build.sh").read_text()
        self.assertTrue(any(x.strip() == "apply_bbrv3" for x in b.splitlines()))
        for name in ("escape-persistent_allow_list", "supercalls-allow-userspace"):
            line = next(x for x in b.splitlines() if name in x and "apply_" in x and not x.strip().startswith("#"))
            self.assertIn("apply_optional_patch_file", line, name)
        for name in ("0001-feat-add-multiple-managers", "0001-feat-avc-log-spoofing", "10_enable_susfs_for_ksu"):
            line = next(x for x in b.splitlines() if name in x and "apply_" in x and not x.strip().startswith("#"))
            self.assertNotIn("optional", line, name)


if __name__ == "__main__":
    unittest.main()
