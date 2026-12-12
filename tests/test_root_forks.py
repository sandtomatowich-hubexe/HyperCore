#!/usr/bin/env python3
"""RKSU and MamboSU no longer need their repository variables: both have defaults, the SUSFS branch is used when SUSFS is
part of the build, and a tree that already carries SUSFS is not patched a second time."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sh(body, **env):
    exports = "".join(f'export {k}="{v}"\n' for k, v in env.items())
    script = f'set -eo pipefail\n{exports}source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\n{body}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


GIT_ENV = dict(__import__("os").environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def fork(base, repo, branches):
    """A repository under base/<owner>/<name> with the given branches, each with a kernel/Kconfig and kernel/Makefile."""
    d = Path(base) / repo
    d.mkdir(parents=True)
    subprocess.run("git init -q -b first . && mkdir kernel && echo 'config KSU' > kernel/Kconfig && echo 'obj-y += x.o' > kernel/Makefile "
                   "&& git add -A && git commit -qm c", shell=True, cwd=d, env=GIT_ENV, check=True)
    for b in branches:
        subprocess.run(f"git branch {b}", shell=True, cwd=d, env=GIT_ENV, check=True)
    subprocess.run("git checkout -q --detach", shell=True, cwd=d, env=GIT_ENV, check=True)
    subprocess.run("git branch -D first", shell=True, cwd=d, env=GIT_ENV, capture_output=True)
    return d


class Defaults(unittest.TestCase):
    """Branch discovery against local repositories standing in for GitHub (KSU_GIT_BASE)."""

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="hc-forks-")

    def resolve(self, fork_name, susfs=True, **env):
        env = dict(env, KSU_GIT_BASE=self.base, WITH_SUSFS="yes" if susfs else "no")
        r = sh(f'susfs_included() {{ [ "$WITH_SUSFS" = yes ]; }}\nresolve_root_fork {fork_name} && echo "$ROOT_LABEL|$ROOT_REPO|$ROOT_REF"', **env)
        return r

    def test_rksu_as_it_is_on_github_today_has_only_master(self):
        # the log of run 128610776652: rsuntk/KernelSU has master and dependabot branches, no susfs branch
        fork(self.base, "rsuntk/KernelSU", ["master", "dependabot/cargo/x", "dependabot/npm_and_yarn/y"])
        r = self.resolve("RKSU")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "RKSU|rsuntk/KernelSU|master")

    def test_a_susfs_branch_is_preferred_when_the_repository_has_one(self):
        fork(self.base, "hzzmonetvn/MamboSU", ["master", "susfs-rksu-master"])
        self.assertEqual(self.resolve("MAMBO").stdout.strip(), "MamboSU|hzzmonetvn/MamboSU|susfs-rksu-master")

    def test_without_susfs_the_plain_branch_is_used(self):
        fork(self.base, "hzzmonetvn/MamboSU", ["master", "susfs-rksu-master"])
        self.assertEqual(self.resolve("MAMBO", susfs=False).stdout.strip().split("|")[2], "master")

    def test_main_is_used_when_there_is_no_master(self):
        fork(self.base, "rsuntk/KernelSU", ["main"])
        self.assertEqual(self.resolve("RKSU").stdout.strip().split("|")[2], "main")

    def test_empty_variables_mean_the_default_repository(self):
        fork(self.base, "rsuntk/KernelSU", ["master"])
        self.assertEqual(self.resolve("RKSU", RKSU_REPO="", RKSU_REF="").stdout.strip(), "RKSU|rsuntk/KernelSU|master")

    def test_the_variables_override_repository_and_branch(self):
        fork(self.base, "me/KernelSU", ["master", "v1.2"])
        self.assertEqual(self.resolve("RKSU", RKSU_REPO="me/KernelSU", RKSU_REF="v1.2").stdout.strip(), "RKSU|me/KernelSU|v1.2")

    def test_a_branch_named_in_a_variable_has_to_exist_and_the_real_ones_are_listed(self):
        fork(self.base, "rsuntk/KernelSU", ["master", "dependabot/cargo/x"])
        r = self.resolve("RKSU", RKSU_REF="susfs-rksu-master")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("has no branch 'susfs-rksu-master'", r.stdout + r.stderr)
        self.assertIn("master", r.stdout + r.stderr)
        self.assertNotIn("dependabot", r.stdout + r.stderr)

    def test_a_repository_without_any_usable_branch_is_an_error(self):
        fork(self.base, "rsuntk/KernelSU", ["develop"])
        r = self.resolve("RKSU")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("none of", r.stdout + r.stderr)

    def test_an_unreachable_repository_is_an_error(self):
        r = self.resolve("RKSU")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not list the branches", r.stdout + r.stderr)

    def test_an_unknown_fork_is_an_error(self):
        self.assertNotEqual(sh("resolve_root_fork SOMETHING").returncode, 0)


class DirectInstall(unittest.TestCase):
    """install_ksu_direct: the named branch is cloned and linked; a missing branch is an error, never the default branch."""

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="hc-forks-")
        self.ksrc = Path(tempfile.mkdtemp(prefix="hc-ksrc-"))
        (self.ksrc / "drivers").mkdir()
        (self.ksrc / "drivers/Makefile").write_text("obj-y += x/\n")
        (self.ksrc / "drivers/Kconfig").write_text("menu \"Drivers\"\nendmenu\n")

    def install(self, repo, ref):
        script = f'cd "{self.ksrc}"\ninstall_ksu_direct "{repo}" "{ref}"; echo "done"'
        return sh(script, KSU_GIT_BASE=self.base, KSRC=str(self.ksrc))

    def test_the_named_branch_is_cloned_and_linked_into_the_kernel(self):
        fork(self.base, "hzzmonetvn/MamboSU", ["master", "susfs-rksu-master"])
        r = self.install("hzzmonetvn/MamboSU", "susfs-rksu-master")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.ksrc / "drivers/kernelsu").is_symlink())
        head = subprocess.run(["git", "-C", str(self.ksrc / "KernelSU"), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(head, "susfs-rksu-master")
        self.assertIn("kernelsu/", (self.ksrc / "drivers/Makefile").read_text())
        self.assertIn('source "drivers/kernelsu/Kconfig"', (self.ksrc / "drivers/Kconfig").read_text())

    def test_a_missing_branch_stops_the_build_instead_of_using_the_default_branch(self):
        fork(self.base, "hzzmonetvn/MamboSU", ["master"])
        r = self.install("hzzmonetvn/MamboSU", "susfs-rksu-master")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("done", r.stdout)
        self.assertFalse((self.ksrc / "drivers/kernelsu").exists())

    def test_a_missing_repository_stops_the_build(self):
        r = self.install("nobody/Nothing", "master")
        self.assertNotEqual(r.returncode, 0)


class SusfsInTree(unittest.TestCase):
    def tree(self, files):
        d = Path(tempfile.mkdtemp())
        for name, text in files.items():
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text)
        return d

    def has(self, d):
        return sh(f'ksu_tree_has_susfs "{d}" && echo yes || echo no').stdout.strip()

    def test_a_susfs_branch_is_recognised_by_its_kconfig(self):
        self.assertEqual(self.has(self.tree({"kernel/Kconfig": "config KSU_SUSFS\n\tbool\n"})), "yes")

    def test_the_sukisu_layout_is_recognised(self):
        self.assertEqual(self.has(self.tree({"kernel/extension/susfs.c": "/* */"})), "yes")

    def test_a_plain_tree_gets_the_susfs_patch(self):
        self.assertEqual(self.has(self.tree({"kernel/Kconfig": "config KSU\n\tbool\n"})), "no")
        self.assertEqual(self.has(self.tree({})), "no")


class Wiring(unittest.TestCase):
    def test_build_sh_no_longer_demands_the_repository_variables(self):
        b = (ROOT / "build.sh").read_text()
        self.assertNotIn("RKSU selected but RKSU_REPO is unset", b)
        self.assertNotIn("MamboSU selected but MAMBOSU_REPO is unset", b)
        self.assertIn("resolve_root_fork", b)
        self.assertIn("install_ksu_direct", b)
        self.assertIn("ksu_tree_has_susfs", b)

    def test_the_workflow_no_longer_fails_a_run_for_the_missing_variables(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        self.assertNotIn("-z \"$RKSU_REPO\"", wf)
        self.assertNotIn("-z \"$MAMBOSU_REPO\"", wf)
        self.assertNotIn("|| 'main'", wf.split("MAMBOSU_REF")[1][:80])


if __name__ == "__main__":
    unittest.main()
