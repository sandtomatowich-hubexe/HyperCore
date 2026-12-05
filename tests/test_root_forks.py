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


class Defaults(unittest.TestCase):
    def resolved(self, fork, **env):
        r = sh(f'susfs_included() {{ [ "${{WITH_SUSFS:-yes}}" = yes ]; }}\nresolve_root_fork {fork}; echo "$ROOT_LABEL|$ROOT_REPO|$ROOT_REF"', **env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip().split("|")

    def test_rksu_works_without_any_variable(self):
        self.assertEqual(self.resolved("RKSU"), ["RKSU", "rsuntk/KernelSU", "susfs-rksu-master"])

    def test_mambosu_works_without_any_variable(self):
        self.assertEqual(self.resolved("MAMBO"), ["MamboSU", "hzzmonetvn/MamboSU", "susfs-rksu-master"])

    def test_empty_variables_mean_the_default(self):
        self.assertEqual(self.resolved("RKSU", RKSU_REPO="", RKSU_REF=""), ["RKSU", "rsuntk/KernelSU", "susfs-rksu-master"])
        self.assertEqual(self.resolved("MAMBO", MAMBOSU_REPO="", MAMBOSU_REF=""), ["MamboSU", "hzzmonetvn/MamboSU", "susfs-rksu-master"])

    def test_the_variables_still_override_repository_and_branch(self):
        self.assertEqual(self.resolved("RKSU", RKSU_REPO="me/KernelSU", RKSU_REF="v1.2"), ["RKSU", "me/KernelSU", "v1.2"])
        self.assertEqual(self.resolved("MAMBO", MAMBOSU_REPO="me/Mambo", MAMBOSU_REF="dev"), ["MamboSU", "me/Mambo", "dev"])

    def test_without_susfs_the_plain_branch_is_used(self):
        self.assertEqual(self.resolved("RKSU", WITH_SUSFS="no")[2], "main")
        self.assertEqual(self.resolved("MAMBO", WITH_SUSFS="no")[2], "master")

    def test_an_unknown_fork_is_an_error(self):
        r = sh("resolve_root_fork SOMETHING")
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
        self.assertIn("ksu_tree_has_susfs", b)

    def test_the_workflow_no_longer_fails_a_run_for_the_missing_variables(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        self.assertNotIn("-z \"$RKSU_REPO\"", wf)
        self.assertNotIn("-z \"$MAMBOSU_REPO\"", wf)
        self.assertNotIn("|| 'main'", wf.split("MAMBOSU_REF")[1][:80])


if __name__ == "__main__":
    unittest.main()
