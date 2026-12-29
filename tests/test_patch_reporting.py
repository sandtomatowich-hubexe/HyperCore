#!/usr/bin/env python3
"""The reporting path of the patch step, run through the real shell functions: feature states recorded from evidence,
optional and required patch reports (release files, GitHub job summary, metadata), the exact-version safeguard, and the
patch compatibility record. Each test builds its own scratch work directory."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
PATCH = "--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n a\n-b\n+B\n c\n"
BAD = "--- a/f.txt\n+++ b/f.txt\n@@ -1,3 +1,3 @@\n x\n-y\n+z\n w\n"
ALL_ON = "CONFIG_NTSYNC=y\nCONFIG_BBG=y\nCONFIG_TCP_CONG_BBR=y\nCONFIG_LRU_GEN=y\nCONFIG_LRU_GEN_ENABLED=y\n"


class Work(unittest.TestCase):
    def setUp(self):
        self.w = Path(tempfile.mkdtemp(prefix="hc-report-"))
        for d in ("artifacts", "out", "ksrc/net/ipv4", ".github"):
            (self.w / d).mkdir(parents=True)
        (self.w / ".github" / "scripts").symlink_to(ROOT / ".github" / "scripts")
        (self.w / "patch-compat.json").write_bytes((ROOT / "data" / "patch-compat.json").read_bytes())
        (self.w / "summary.md").write_text("")
        (self.w / "tree").mkdir()
        (self.w / "tree" / "f.txt").write_text("a\nb\nc\nd\ne\nf\n")
        subprocess.run("git init -q . && git add -A && git commit -qm i", shell=True, cwd=self.w / "tree", env=GIT_ENV, check=True)
        (self.w / "good.patch").write_text(PATCH)
        (self.w / "bad.patch").write_text(BAD)

    def sh(self, body, **env):
        e = dict(WORKDIR=str(self.w), KSRC=str(self.w / "ksrc"), RELEASE_DIR=str(self.w / "artifacts"), OUTDIR=str(self.w / "out"),
                 KERNEL_VERSION="6.1", LINUX_VERSION="6.1.193", KSU="KSU", VARIANT="KSU", LTO="noneLTO",
                 KERNEL_REPO="https://github.com/example/common", KERNEL_BRANCH="android14-6.1-lts",
                 GITHUB_STEP_SUMMARY=str(self.w / "summary.md"), PATCH_COMPAT_FILE=str(self.w / "patch-compat.json"))
        e.update(env)
        exports = "".join(f'export {k}="{v}"\n' for k, v in e.items())
        script = (f'set -eo pipefail\n{exports}source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\n'
                  f'cd "{self.w}"\n{body}\n')
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def summary(self):
        return (self.w / "summary.md").read_text()

    def art(self, name):
        return (self.w / "artifacts" / name).read_text()

    def status(self, **env):
        self.sh("record_feature_status", **env)
        return dict(x.split("=") for x in (self.w / "feature-status.txt").read_text().split())


class FeatureStatus(Work):
    def evidence(self, config=ALL_ON, plb=True):
        (self.w / "out" / ".config").write_text(config)
        if plb:
            (self.w / "ksrc" / "net/ipv4/tcp_plb.c").write_text("/* plb */")

    ENV = dict(NTSYNC_PATCHED="1", BBG_SETUP_OK="1", BBRV3_VERSION="Google")

    def test_everything_applied_with_full_evidence(self):
        self.evidence()
        self.assertEqual(self.status(**self.ENV), {"ntsync": "applied", "baseband_guard": "applied", "bbrv3": "applied", "mglru": "applied"})

    def test_a_missing_piece_of_evidence_means_skipped_not_enabled(self):
        self.evidence(ALL_ON.replace("CONFIG_NTSYNC=y\n", ""))
        self.assertEqual(self.status(**self.ENV)["ntsync"], "skipped")
        self.evidence(ALL_ON.replace("CONFIG_BBG=y\n", ""))
        self.assertEqual(self.status(**self.ENV)["baseband_guard"], "skipped")
        self.evidence(ALL_ON.replace("CONFIG_LRU_GEN_ENABLED=y\n", ""))
        self.assertEqual(self.status(**self.ENV)["mglru"], "skipped")

    def test_a_step_that_did_not_succeed_is_skipped_even_when_the_config_asks_for_it(self):
        self.evidence()
        s = self.status(NTSYNC_PATCHED="", BBG_SETUP_OK="", BBRV3_VERSION="")
        self.assertEqual((s["ntsync"], s["baseband_guard"], s["bbrv3"]), ("skipped", "skipped", "skipped"))

    def test_bbrv3_needs_the_patch_the_new_file_and_bbr_in_the_config(self):
        self.evidence(plb=False)
        self.assertEqual(self.status(**self.ENV)["bbrv3"], "skipped")  # patch claimed, but tcp_plb.c is not there
        self.evidence(ALL_ON.replace("CONFIG_TCP_CONG_BBR=y\n", ""))
        self.assertEqual(self.status(**self.ENV)["bbrv3"], "skipped")

    def test_ntsync_is_not_attempted_from_6_12(self):
        self.evidence()
        self.assertEqual(self.status(KERNEL_VERSION="6.12", **self.ENV)["ntsync"], "not_attempted")

    def test_states_reach_the_metadata_and_a_missing_file_leaves_them_out(self):
        self.evidence()
        self.sh("record_feature_status; write_tg_meta a.zip", **self.ENV)
        meta = json.loads(self.art("a.meta.json"))
        self.assertEqual(meta["feature_status"]["bbrv3"], "applied")
        self.assertEqual(meta["feature_versions"]["bbrv3"], "Google")
        (self.w / "feature-status.txt").unlink()
        self.sh("write_tg_meta b.zip")
        self.assertEqual(json.loads(self.art("b.meta.json"))["feature_status"], {})  # the message then says "Unknown"

    def test_skipped_patches_reach_the_metadata_once(self):
        (self.w / "optional-skipped-patches.txt").write_text("bbrv3.patch\nbbrv3.patch\nother.patch\n")
        self.sh("write_tg_meta a.zip")
        self.assertEqual(json.loads(self.art("a.meta.json"))["skipped_optional"], ["bbrv3.patch", "other.patch"])
        self.sh("rm optional-skipped-patches.txt; write_tg_meta c.zip")
        self.assertEqual(json.loads(self.art("c.meta.json"))["skipped_optional"], [])


class PatchReports(Work):
    def test_an_optional_skip_is_in_the_summary_the_release_files_and_the_log(self):
        r = self.sh('cd tree; apply_optional_patch_file "$WORKDIR/bad.patch"; apply_optional_patch_file "$WORKDIR/bad.patch"; cd ..; report_skipped_patches')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.art("optional-skipped-patches.txt").split(), ["bad.patch"])  # listed once
        self.assertIn("### Optional patches that did not apply", self.summary())
        self.assertEqual(self.summary().count("- bad.patch"), 1)
        self.assertFalse((self.w / "artifacts" / "skipped-patches.txt").exists())

    def test_nothing_is_reported_when_every_patch_applied(self):
        r = self.sh('cd tree; apply_optional_patch_file "$WORKDIR/good.patch"; cd ..; report_skipped_patches')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("did not apply", self.summary())
        self.assertFalse((self.w / "artifacts" / "optional-skipped-patches.txt").exists())

    def test_a_required_skip_is_reported_separately_and_still_fails_an_exact_version_build(self):
        body = 'cd tree; set +e; apply_patch_file "$WORKDIR/bad.patch"; echo "rc=$?"; set -e; cd ..; report_skipped_patches; echo "after"'
        r = self.sh(body, KERNEL_EXACT_VERSION="6.1.193")
        self.assertIn("rc=1", r.stdout)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("after", r.stdout)
        self.assertEqual(self.art("skipped-patches.txt").split(), ["bad.patch"])
        self.assertIn("### Patches that did not apply", self.summary())

    def test_a_required_skip_without_an_exact_version_is_reported_and_continues(self):
        r = self.sh('cd tree; set +e; apply_patch_file "$WORKDIR/bad.patch"; set -e; cd ..; report_skipped_patches; echo after')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("after", r.stdout)

    def test_allow_skipped_patches_still_lets_an_exact_version_build_continue(self):
        r = self.sh('cd tree; set +e; apply_patch_file "$WORKDIR/bad.patch"; set -e; cd ..; report_skipped_patches; echo after',
                    KERNEL_EXACT_VERSION="6.1.193", ALLOW_SKIPPED_PATCHES="true")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_an_optional_skip_does_not_stop_an_exact_version_build_but_is_reported(self):
        # By design: optional patches never decide the build. The skip is in the summary, the release files and the message.
        r = self.sh('cd tree; apply_optional_patch_file "$WORKDIR/bad.patch"; cd ..; report_skipped_patches; echo after', KERNEL_EXACT_VERSION="6.1.193")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("### Optional patches that did not apply", self.summary())

    def test_required_and_optional_skips_do_not_mix(self):
        self.sh('cd tree; set +e; apply_patch_file "$WORKDIR/bad.patch"; apply_optional_patch_file "$WORKDIR/good.patch"; cd ..; report_skipped_patches')
        self.assertFalse((self.w / "artifacts" / "optional-skipped-patches.txt").exists())
        self.assertEqual(self.art("skipped-patches.txt").split(), ["bad.patch"])

    def test_only_the_intended_patches_are_optional_in_the_build(self):
        build = (ROOT / "build.sh").read_text()
        optional = [x.strip() for x in build.splitlines() if "apply_optional_patch_file" in x and not x.strip().startswith("#")]
        self.assertEqual(len(optional), 2, optional)
        self.assertTrue(all(("escape-persistent_allow_list" in x or "supercalls-allow-userspace" in x) for x in optional))
        extra = (ROOT / "functions-extra.sh").read_text()
        self.assertEqual(extra.count("PATCH_OPTIONAL=1"), 1)  # apply_bbrv3, for the bundled bbrv3.patch only
        self.assertIn('PATCH_OPTIONAL=1 apply_patch_file "$own"', extra)
        for required in ("0001-feat-add-multiple-managers", "0001-feat-avc-log-spoofing", "10_enable_susfs_for_ksu", "ntsync_base.patch"):
            line = next(x for x in build.splitlines() if required in x and "apply" in x and not x.strip().startswith("#"))
            self.assertNotIn("optional", line, required)


class Compatibility(Work):
    def test_a_patch_outside_its_declared_kernel_range_is_refused_and_leaves_the_tree_alone(self):
        (self.w / "droid.patch").write_text(PATCH)
        compat = json.loads((self.w / "patch-compat.json").read_text())
        compat["patches"]["droid.patch"] = {"origin": "x", "origin_ref": "not verified", "kernel_below": "6.12", "verified_versions": []}
        (self.w / "patch-compat.json").write_text(json.dumps(compat))
        r = self.sh('cd tree; set +e; apply_patch_file "$WORKDIR/droid.patch"; echo "rc=$?"', LINUX_VERSION="6.12.5")
        self.assertIn("rc=1", r.stdout)
        self.assertEqual((self.w / "tree" / "f.txt").read_text().splitlines()[1], "b")
        self.assertEqual((self.w / "skipped-patches.txt").read_text().split(), ["droid.patch"])
        self.assertIn("droid.patch|skipped|incompatible", (self.w / "patch-compat-report.txt").read_text())

    def test_the_same_patch_in_range_is_applied_and_reported_as_unverified(self):
        (self.w / "droid.patch").write_text(PATCH)
        compat = json.loads((self.w / "patch-compat.json").read_text())
        compat["patches"]["droid.patch"] = {"origin": "x", "origin_ref": "not verified", "kernel_below": "6.12", "verified_versions": []}
        (self.w / "patch-compat.json").write_text(json.dumps(compat))
        r = self.sh('cd tree; apply_patch_file "$WORKDIR/droid.patch"; cd ..; report_skipped_patches', LINUX_VERSION="6.1.193")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.w / "tree" / "f.txt").read_text().splitlines()[1], "B")
        self.assertIn("droid.patch|applied|unverified", self.art("patch-compat-report.txt"))
        self.assertIn("without a recorded verification for Linux 6.1.193", self.summary())

    def test_a_version_recorded_as_verified_is_not_flagged(self):
        (self.w / "droid.patch").write_text(PATCH)
        compat = json.loads((self.w / "patch-compat.json").read_text())
        compat["patches"]["droid.patch"] = {"origin": "x", "origin_ref": "y", "verified_versions": ["6.1.193"]}
        (self.w / "patch-compat.json").write_text(json.dumps(compat))
        self.sh('cd tree; apply_patch_file "$WORKDIR/droid.patch"; cd ..; report_skipped_patches')
        self.assertIn("droid.patch|applied|verified", self.art("patch-compat-report.txt"))
        self.assertNotIn("Patch compatibility", self.summary())

    def test_a_failing_dry_run_is_never_overridden_by_the_record(self):
        compat = json.loads((self.w / "patch-compat.json").read_text())
        compat["patches"]["bad.patch"] = {"origin": "x", "origin_ref": "y", "verified_versions": ["6.1.193"]}
        (self.w / "patch-compat.json").write_text(json.dumps(compat))
        r = self.sh('cd tree; set +e; apply_patch_file "$WORKDIR/bad.patch"; echo "rc=$?"')
        self.assertIn("rc=1", r.stdout)
        self.assertIn("bad.patch|skipped|verified", (self.w / "patch-compat-report.txt").read_text())

    def test_an_unlisted_patch_is_applied_on_the_dry_run_alone_and_reported(self):
        self.sh('cd tree; apply_patch_file "$WORKDIR/good.patch"')
        self.assertIn("good.patch|applied|unlisted", (self.w / "patch-compat-report.txt").read_text())

    def test_a_missing_manifest_does_not_break_the_build(self):
        (self.w / "patch-compat.json").unlink()
        r = self.sh('cd tree; apply_patch_file "$WORKDIR/good.patch"; echo "rc=$?"')
        self.assertIn("rc=0", r.stdout, r.stdout + r.stderr)

    def test_the_shipped_manifest_limits_match_what_build_sh_does(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pc", ROOT / ".github/scripts/patch_compat.py")
        pc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pc)
        manifest = json.loads((ROOT / "data" / "patch-compat.json").read_text())
        chk = lambda n, v: pc.check(n, v, manifest)[0]
        self.assertEqual(chk("001.GKI-below-6.12-fix_sysvipc_kabi_6_7_8.patch", "6.12.1"), "incompatible")
        self.assertEqual(chk("001.GKI-below-6.12-fix_sysvipc_kabi_6_7_8.patch", "6.1.193"), "unverified")
        self.assertEqual(chk("001.GKI-6.12-or-above-fix_sysvipc_kabi.patch", "6.1.193"), "incompatible")
        self.assertEqual(chk("002.5.10_or_lower_use_android_abi_padding_for_posix_mqueue.patch", "6.1.193"), "incompatible")
        self.assertEqual(chk("002.5.10_or_lower_use_android_abi_padding_for_posix_mqueue.patch", "5.10.209"), "unverified")
        self.assertEqual(chk("not-a-patch.patch", "6.1.193"), "unlisted")

    def test_nothing_in_the_manifest_claims_a_verification_that_no_build_made(self):
        manifest = json.loads((ROOT / "data" / "patch-compat.json").read_text())
        for name, entry in manifest["patches"].items():
            self.assertEqual(entry["verified_versions"], [], name)

    def test_every_listed_patch_exists_in_the_repository(self):
        manifest = json.loads((ROOT / "data" / "patch-compat.json").read_text())
        have = {p.name for p in ROOT.rglob("*.patch")}
        for name in manifest["patches"]:
            self.assertIn(name, have, name)


if __name__ == "__main__":
    unittest.main()
