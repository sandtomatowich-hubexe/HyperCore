#!/usr/bin/env python3
"""What the log says when a patch does not fit (the failing hunk, not the hunks that did), the SUSFS API check that would have caught
MamboSU in run 132898631476 before the compile, SUSFS pins written relative to a commit, and the per-fork SUSFS pin."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
LINES = "".join(f"line{i}\n" for i in range(1, 41))
# hunk 1 fits, hunk 2 does not (its context does not exist in the file)
TWO_HUNKS = ("--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n line1\n-line2\n+LINE2\n line3\n"
             "@@ -30,3 +30,3 @@\n nonsense-a\n-nonsense-b\n+nonsense-c\n nonsense-d\n")


def sh(body, cwd=None, **env):
    exports = "".join(f'export {k}="{v}"\n' for k, v in env.items())
    script = f'set -eo pipefail\n{exports}source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\n{body}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=cwd)


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hc-diag-"))
        (self.d / "f.txt").write_text(LINES)
        subprocess.run("git init -q . && git add -A && git commit -qm i", shell=True, cwd=self.d, env=GIT_ENV, check=True)
        (self.d / "two.patch").write_text(TWO_HUNKS)

    def test_the_report_names_the_file_and_the_failed_hunk_not_the_hunk_that_fit(self):
        r = sh(f'patch_failure_report "$(cat {self.d}/two.patch)"', cwd=self.d)
        self.assertIn("checking file f.txt", r.stdout)
        self.assertIn("Hunk #2 FAILED", r.stdout)
        self.assertNotIn("Hunk #1 FAILED", r.stdout)
        self.assertNotIn("succeeded", r.stdout)

    def test_a_long_run_of_good_hunks_does_not_hide_the_failure(self):
        # the log of run 132898631476: the first twelve lines of the dry run were all "succeeded", the failure came after them
        good = "".join(f"@@ -{i},3 +{i},3 @@\n line{i}\n-line{i + 1}\n+LINE{i + 1}\n line{i + 2}\n" for i in range(1, 30, 3))
        bad = "@@ -38,3 +38,3 @@\n nope\n-nope2\n+nope3\n nope4\n"
        (self.d / "long.patch").write_text("--- a/f.txt\n+++ b/f.txt\n" + good + bad)
        r = sh(f'patch_failure_report "$(cat {self.d}/long.patch)"', cwd=self.d)
        self.assertIn("FAILED", r.stdout, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count("checking file"), 1)

    def test_a_patch_that_fits_has_nothing_to_report(self):
        (self.d / "ok.patch").write_text("--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n line1\n-line2\n+LINE2\n line3\n")
        self.assertEqual(sh(f'patch_failure_report "$(cat {self.d}/ok.patch)"', cwd=self.d).stdout.strip(), "")

    def test_an_already_applied_patch_is_said_to_be(self):
        (self.d / "f.txt").write_text(LINES.replace("line2\n", "LINE2\n", 1))
        (self.d / "one.patch").write_text("--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n line1\n-line2\n+LINE2\n line3\n")
        r = sh(f'patch_failure_report "$(cat {self.d}/one.patch)"', cwd=self.d)
        self.assertIn("Reversed (or previously applied)", r.stdout)

    def test_apply_patch_file_prints_the_failed_hunk_when_it_skips(self):
        r = sh(f'export WORKDIR={self.d}; set +e; apply_patch_file {self.d}/two.patch; echo "rc=$?"', cwd=self.d)
        self.assertIn("rc=1", r.stdout)
        self.assertIn("Hunk #2 FAILED", r.stdout + r.stderr)

    def test_a_required_patch_that_does_not_fit_says_which_hunk(self):
        r = sh(f'require_patch {self.d}/two.patch', cwd=self.d)
        self.assertNotEqual(r.returncode, 0)
        out = r.stdout + r.stderr
        self.assertIn("REQUIRED patch does not apply: two.patch", out)
        self.assertIn("Hunk #2 FAILED", out)
        self.assertIn("git: error", out)
        self.assertEqual((self.d / "f.txt").read_text(), LINES)  # nothing was changed

    def test_a_dry_run_leaves_no_reject_files_behind(self):
        sh(f'patch_failure_report "$(cat {self.d}/two.patch)"', cwd=self.d)
        self.assertEqual(sorted(p.name for p in self.d.iterdir() if p.name.endswith((".rej", ".orig"))), [])


def kernel_side(root, version="v2.4.0", cmds=("CMD_SUSFS_HIDE_SUS_MNTS_FOR_NON_SU_PROCS", "CMD_SUSFS_ADD_SUS_PATH")):
    inc = Path(root) / "kernel_patches" / "include" / "linux"
    inc.mkdir(parents=True)
    (inc / "susfs.h").write_text(f'#define SUSFS_VERSION "{version}"\nint susfs_set_hide_sus_mnts_for_non_su_procs(void __user **a);\nint susfs_add_sus_path(void);\n')
    (inc / "susfs_def.h").write_text("".join(f"#define {c} 0x1\n" for c in cmds))
    return Path(root) / "kernel_patches"


def ksu_tree(root, body):
    k = Path(root) / "kernel"
    k.mkdir(parents=True)
    (k / "supercalls.c").write_text(body)
    return Path(root)


class ApiCheck(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hc-api-"))
        self.summary = self.d / "summary.md"
        self.summary.write_text("")

    def check(self, tree_body, **kw):
        patches = kernel_side(self.d / "susfs", **kw)
        tree = ksu_tree(self.d / "ksu", tree_body)
        return sh(f'susfs_api_check "{tree}"', SUSFS_PATCHES=str(patches), GITHUB_STEP_SUMMARY=str(self.summary), ROOT_LABEL="MamboSU")

    def test_agreeing_trees_pass_quietly(self):
        r = self.check("case CMD_SUSFS_ADD_SUS_PATH: susfs_add_sus_path(); break;\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("agree", r.stdout)
        self.assertEqual(self.summary.read_text(), "")

    def test_the_mambosu_mismatch_of_run_132898631476_is_named_before_the_compile(self):
        body = ("case CMD_SUSFS_HIDE_SUS_MNTS_FOR_ALL_PROCS:\n  susfs_set_hide_sus_mnts_for_all_procs(arg);\n  break;\n"
                "case CMD_SUSFS_ADD_SUS_PATH: susfs_add_sus_path(); break;\n")
        r = self.check(body)
        self.assertEqual(r.returncode, 0)  # a warning, not a failure: a disabled #ifdef would be a false alarm
        out = r.stdout + r.stderr
        self.assertIn("CMD_SUSFS_HIDE_SUS_MNTS_FOR_ALL_PROCS", out)
        self.assertIn("susfs_set_hide_sus_mnts_for_all_procs()", out)
        self.assertNotIn("CMD_SUSFS_ADD_SUS_PATH ", out.split("does not define:")[1].split("\n")[0])  # what matches is not listed
        self.assertIn("4abb488c0^", out)
        self.assertIn("MAMBOSU_SUSFS_COMMIT", out)
        self.assertIn("SUSFS API mismatch (MamboSU)", self.summary.read_text())
        self.assertIn("v2.4.0", out)

    def test_a_function_the_tree_defines_itself_is_not_a_mismatch(self):
        body = "static int susfs_local_helper(int x)\n{\n  return x;\n}\nint f(void){ return susfs_local_helper(1); }\n"
        self.assertIn("agree", self.check(body).stdout)

    def test_a_tree_without_susfs_names_passes(self):
        self.assertIn("agree", self.check("int main(void) { return 0; }\n").stdout)

    def test_missing_kernel_side_files_skip_the_check_without_failing(self):
        tree = ksu_tree(self.d / "ksu", "case CMD_SUSFS_X: break;\n")
        r = sh(f'susfs_api_check "{tree}"', SUSFS_PATCHES=str(self.d / "nothing"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("skipped", r.stdout + r.stderr)

    def test_build_sh_checks_after_the_fork_is_patched_and_before_the_kernel_side_is_applied(self):
        b = (ROOT / "build.sh").read_text()
        self.assertLess(b.index("clone_susfs"), b.index("susfs_api_check"))
        self.assertLess(b.index("require_patch"), b.index("susfs_api_check"))
        self.assertLess(b.index("susfs_api_check"), b.index("apply_susfs_patches", b.index("susfs_api_check")))


def fake_susfs(base):
    """A susfs4ksu-like repository with three commits on a branch; returns the repository and the three commit ids."""
    d = Path(base) / "susfs-origin"
    d.mkdir(parents=True)
    ids = []
    subprocess.run("git init -q -b gki-android14-6.1 .", shell=True, cwd=d, env=GIT_ENV, check=True)
    for n in (1, 2, 3):
        (d / "kernel_patches").mkdir(exist_ok=True)
        (d / "kernel_patches" / "version.txt").write_text(f"v{n}\n")
        subprocess.run(f'git add -A && git commit -qm "commit {n}"', shell=True, cwd=d, env=GIT_ENV, check=True)
        ids.append(subprocess.run("git rev-parse HEAD", shell=True, cwd=d, capture_output=True, text=True).stdout.strip())
    return d, ids


class Pins(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hc-pin-"))
        self.origin, self.ids = fake_susfs(self.d)

    def clone(self, pin, line="6.1"):
        work = self.d / "work"
        if work.exists():
            subprocess.run(f"rm -rf {work}", shell=True)
        return sh('clone_susfs; git -C "$SUSFS_DIR" rev-parse HEAD', SUSFS_URL=str(self.origin), SUSFS_BRANCH="gki-android14-6.1",
                  SUSFS_DIR=str(work), KERNEL_VERSION=line, SUSFS_COMMIT=pin)

    def test_a_plain_commit_pin_still_works(self):
        r = self.clone(self.ids[0])
        self.assertEqual(r.stdout.strip().splitlines()[-1], self.ids[0], r.stdout + r.stderr)

    def test_the_commit_before_another_can_be_written_with_a_caret(self):
        r = self.clone(f"{self.ids[2][:9]}^")
        self.assertEqual(r.stdout.strip().splitlines()[-1], self.ids[1], r.stdout + r.stderr)
        self.assertIn(self.ids[1], r.stdout)

    def test_a_tilde_goes_back_several_commits(self):
        r = self.clone(f"{self.ids[2]}~2")
        self.assertEqual(r.stdout.strip().splitlines()[-1], self.ids[0], r.stdout + r.stderr)

    def test_a_relative_pin_that_names_nothing_is_an_error_not_a_silent_tip(self):
        r = self.clone("deadbeef1^")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not name a commit", r.stdout + r.stderr)

    def test_no_pin_takes_the_tip(self):
        # 6.6 has no default pin (GKI_SUSFS_COMMIT); 6.1 does
        self.assertEqual(self.clone("", line="6.6").stdout.strip().splitlines()[-1], self.ids[2])


class ForkPins(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="hc-fp-")
        for repo in ("rsuntk/KernelSU", "hzzmonetvn/MamboSU", "midori01/KernelSU"):
            d = Path(self.base) / repo
            d.mkdir(parents=True)
            subprocess.run("git init -q -b master . && git commit -q --allow-empty -m c", shell=True, cwd=d, env=GIT_ENV, check=True)

    def pin(self, fork, **env):
        r = sh(f'susfs_included() {{ true; }}\nresolve_root_fork {fork} && echo "PIN=[$ROOT_SUSFS_PIN]"', KSU_GIT_BASE=self.base, **env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip().splitlines()[-1]

    def test_each_fork_reads_its_own_pin(self):
        self.assertEqual(self.pin("MAMBO", MAMBOSU_SUSFS_COMMIT="4abb488c0^"), "PIN=[4abb488c0^]")
        self.assertEqual(self.pin("RKSU", RKSU_SUSFS_COMMIT="abc1234"), "PIN=[abc1234]")
        self.assertEqual(self.pin("MIDORI", MIDORISU_SUSFS_COMMIT="def5678"), "PIN=[def5678]")

    def test_a_forks_pin_does_not_leak_into_another_fork(self):
        self.assertEqual(self.pin("RKSU", MAMBOSU_SUSFS_COMMIT="4abb488c0^"), "PIN=[]")

    def test_no_pin_by_default(self):
        self.assertEqual(self.pin("MAMBO"), "PIN=[]")

    def test_build_sh_lets_the_forks_pin_win_over_the_global_one(self):
        b = (ROOT / "build.sh").read_text()
        self.assertIn('export SUSFS_COMMIT="$ROOT_SUSFS_PIN"', b)
        self.assertLess(b.index('export SUSFS_COMMIT="$ROOT_SUSFS_PIN"'), b.index("clone_susfs", b.index("ROOT_SUSFS_PIN")))

    def test_the_workflow_hands_the_pins_to_the_build_job(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        for name in ("RKSU_SUSFS_COMMIT", "MAMBOSU_SUSFS_COMMIT", "MIDORISU_SUSFS_COMMIT"):
            self.assertIn(f"{name}: ${{{{ vars.{name} }}}}", wf, name)


if __name__ == "__main__":
    unittest.main()
