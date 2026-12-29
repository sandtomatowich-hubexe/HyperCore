#!/usr/bin/env python3
"""The TOOLCHAIN input: the registry, the per-line resolution, refusal of an unsupported line before any build, and the
install step (run here with a local tarball standing in for the download)."""

import importlib.util
import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("tc", ROOT / "py" / "toolchain.py")
tc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tc)
REG = json.loads((ROOT / "data" / "toolchains.json").read_text())


class Registry(unittest.TestCase):
    def test_the_shipped_registry_is_valid(self):
        self.assertEqual(tc.problems(REG), [])

    def test_the_default_is_the_compiler_the_pipeline_used_before(self):
        self.assertEqual(REG["default"], "neutron")
        self.assertEqual(REG["toolchains"]["neutron"]["kind"], "antman")

    def test_aosp_6_1_is_the_clang_android_14_uses_pinned_to_an_immutable_tag(self):
        r = tc.resolve(REG, "aosp", "6.1")
        self.assertEqual((r["clang"], r["version"]), ("r487747c", "17.0.2"))
        self.assertTrue(r["ref"].startswith("refs/tags/"))
        self.assertEqual(r["url"], "https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+archive/"
                                   "refs/tags/android-14.0.0_r2/clang-r487747c.tar.gz")

    def test_an_empty_id_means_the_default(self):
        self.assertEqual(tc.resolve(REG, "", "6.1")["id"], "neutron")

    def test_a_line_without_an_entry_is_refused_not_guessed(self):
        for line in ("5.10", "5.15", "6.6", "6.12"):
            with self.assertRaises(SystemExit) as cm:
                tc.resolve(REG, "aosp", line)
            self.assertIn(f"no entry for kernel line {line}", str(cm.exception))

    def test_an_unknown_toolchain_is_refused_and_the_choices_are_named(self):
        with self.assertRaises(SystemExit) as cm:
            tc.resolve(REG, "gcc", "6.1")
        self.assertIn("neutron", str(cm.exception))

    def test_malformed_entries_are_reported(self):
        def bad(mutate):
            reg = json.loads(json.dumps(REG))
            mutate(reg)
            return tc.problems(reg)
        self.assertTrue(bad(lambda r: r.update(default="nope")))
        self.assertTrue(bad(lambda r: r["toolchains"]["aosp"].update(kind="mystery")))
        self.assertTrue(bad(lambda r: r["toolchains"]["aosp"].update(url_template="http://x/{ref}/{clang}")))
        self.assertTrue(bad(lambda r: r["toolchains"]["aosp"].update(url_template="https://x/nothing-to-fill")))
        self.assertTrue(bad(lambda r: r["toolchains"]["aosp"]["lines"]["6.1"].update(ref="refs/heads/main")))  # a branch moves
        self.assertTrue(bad(lambda r: r["toolchains"]["aosp"]["lines"]["6.1"].pop("version")))
        self.assertTrue(bad(lambda r: r["toolchains"]["aosp"].update(lines={})))
        self.assertTrue(bad(lambda r: r.update(schema=2)))

    def test_a_full_commit_sha_is_an_acceptable_pin(self):
        reg = json.loads(json.dumps(REG))
        reg["toolchains"]["aosp"]["lines"]["6.1"]["ref"] = "a" * 40
        self.assertEqual(tc.problems(reg), [])

    def test_check_reports_every_unsupported_line_and_passes_a_supported_one(self):
        run = lambda *a: subprocess.run(["python3", str(ROOT / "py/toolchain.py"), *a], capture_output=True, text=True)
        self.assertEqual(run("check", "aosp", "6.1").returncode, 0)
        self.assertEqual(run("check", "neutron", "6.1", "6.6", "6.12").returncode, 0)
        r = run("check", "aosp", "6.1", "6.6", "5.15")
        self.assertEqual(r.returncode, 1)
        self.assertIn("6.6", r.stdout)
        self.assertIn("5.15", r.stdout)
        self.assertEqual(run("validate").returncode, 0)


class Install(unittest.TestCase):
    """install_toolchain with a local tarball: the same path an AOSP prebuilt takes."""

    def fixture(self, version="17.0.2", executable=True):
        d = Path(tempfile.mkdtemp(prefix="hc-tc-"))
        src = d / "src/bin"
        src.mkdir(parents=True)
        clang = src / "clang"
        clang.write_text(f'#!/bin/sh\necho "Android (1234, based on r487747) clang version {version} (https://example.invalid abc)"\n')
        clang.chmod(0o755 if executable else 0o644)
        tar = d / "clang.tar.gz"
        with tarfile.open(tar, "w:gz") as t:
            t.add(d / "src/bin", arcname="bin")
        reg = {"schema": 1, "default": "neutron", "toolchains": {
            "neutron": REG["toolchains"]["neutron"],
            "fake": {"label": "Fake Clang", "kind": "tarball", "url": f"file://{tar}"}}}
        (d / "reg.json").write_text(json.dumps(reg))
        return d

    def run_install(self, d, expect_version=None, tool="fake"):
        reg = json.loads((d / "reg.json").read_text())
        if expect_version:
            reg["toolchains"]["fake"] = {"label": "Fake Clang", "kind": "aosp", "url_template": "https://x/{ref}/{clang}",
                                         "lines": {"6.1": {"clang": "r1", "version": expect_version, "ref": "refs/tags/t"}}}
            # the download itself is stood in for by a tarball: point the resolved URL at the fixture
            (d / "reg.json").write_text(json.dumps(reg))
        w = d / "work"
        (w / "py").mkdir(parents=True)
        (w / "py/toolchain.py").symlink_to(ROOT / "py/toolchain.py")
        script = (f'set -eo pipefail\nexport WORKDIR="{w}" KERNEL_VERSION=6.1 TOOLCHAIN={tool} TOOLCHAIN_REGISTRY="{d / "reg.json"}"\n'
                  f'source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\n'
                  'install_toolchain; echo "ID=$TOOLCHAIN_ID LABEL=$TOOLCHAIN_LABEL VERSION=$TOOLCHAIN_VERSION BIN=$CLANG_BIN"\n')
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def test_a_downloaded_toolchain_is_installed_and_its_version_recorded(self):
        d = self.fixture()
        r = self.run_install(d)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ID=fake LABEL=Fake Clang VERSION=17.0.2", r.stdout)
        self.assertTrue((d / "work/toolchain-fake/bin/clang").exists())

    def test_a_missing_clang_in_the_archive_stops_the_build(self):
        d = self.fixture(executable=False)
        r = self.run_install(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Clang not found", r.stdout + r.stderr)

    def test_an_unreachable_download_stops_the_build(self):
        d = self.fixture()
        reg = json.loads((d / "reg.json").read_text())
        reg["toolchains"]["fake"]["url"] = "file:///nonexistent/clang.tar.gz"
        (d / "reg.json").write_text(json.dumps(reg))
        r = self.run_install(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Could not download", r.stdout + r.stderr)

    def test_an_unsupported_line_stops_before_anything_is_downloaded(self):
        d = self.fixture()
        reg = json.loads((d / "reg.json").read_text())
        reg["toolchains"]["fake"] = {"label": "Fake Clang", "kind": "aosp", "url_template": "https://x/{ref}/{clang}",
                                     "lines": {"6.6": {"clang": "r1", "version": "18.0.1", "ref": "refs/tags/t"}}}
        (d / "reg.json").write_text(json.dumps(reg))
        r = self.run_install(d)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((d / "work/toolchain-fake").exists())

    def test_the_toolchain_reaches_the_build_metadata(self):
        d = self.fixture()
        w = d / "work"
        self.run_install(d)
        (w / "artifacts").mkdir()
        script = (f'set -eo pipefail\nexport WORKDIR="{w}" KSRC="{w}/ksrc" RELEASE_DIR="{w}/artifacts" OUTDIR="{w}/out" KSU=KSU VARIANT=KSU LTO=noneLTO '
                  f'LINUX_VERSION=6.1.193 KERNEL_VERSION=6.1 KERNEL_REPO=https://github.com/e/c KERNEL_BRANCH=b TOOLCHAIN=fake TOOLCHAIN_REGISTRY="{d / "reg.json"}"\n'
                  f'source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\ncd "{w}"\n'
                  'install_toolchain >/dev/null; write_tg_meta a.zip\n')
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        meta = json.loads((w / "artifacts/a.meta.json").read_text())
        self.assertEqual(meta["toolchain"]["id"], "fake")
        self.assertEqual((meta["toolchain"]["label"], meta["toolchain"]["version"]), ("Fake Clang", "17.0.2"))


class Wiring(unittest.TestCase):
    def test_build_sh_installs_the_toolchain_through_the_registry(self):
        b = (ROOT / "build.sh").read_text()
        self.assertIn("install_toolchain", b)
        self.assertNotIn("Neutron-Toolchains/antman", b)  # the download moved into the registry-driven function

    def test_the_workflow_refuses_an_unsupported_toolchain_before_any_build_job(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        self.assertIn('python3 py/toolchain.py check "$TOOLCHAIN" $lines', wf)
        self.assertIn("python3 py/toolchain.py validate", wf)


if __name__ == "__main__":
    unittest.main()
