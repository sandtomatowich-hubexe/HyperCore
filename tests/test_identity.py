#!/usr/bin/env python3
"""The HyperCore identity: kernel release, builder, banner of the installer, the root manager's driver name, and the check
against the built kernel. The installer fixtures are made up; the real AnyKernel3 template was not available."""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


idn = load("idn", "py/identity.py")
brand = load("brand", "scripts/anykernel/brand.py")
CFG = json.loads((ROOT / "build-identity.json").read_text())
TS = "Thu Nov 26 01:33:39 UTC 2026"
EXPECTED_BANNER = """  _  _  _   _ ____  _____ ____   ____  _____
 | || || | | |  _ \\| ____|  _ \\ / ___|| ____|
 | __ || |_| | |_) |  _| | |_) |\\___ \\|  _|
 |_||_| \\___/|____/|_____|____/ |____/|_____|

          Android Kernel Engineering

--------------------------------------------
  Kernel  : 6.1.193-android14-11-HyperCore
  Device  : DUCHAMP
  Builder : Sep @ MqDeadline
--------------------------------------------

#1 Thu Nov 26 01:33:39 UTC 2026
"""


def record(**env):
    return idn.resolve(CFG, env, "6.1.193", "android14-6.1", "11", "duchamp")


class Config(unittest.TestCase):
    def test_the_shipped_identity_is_the_one_in_the_requirement(self):
        r = record()
        self.assertEqual((r["brand"], r["build_user"], r["build_host"], r["device"]), ("HyperCore", "Sep", "MqDeadline", "DUCHAMP"))
        self.assertEqual(r["kernel_release"], "6.1.193-android14-11-HyperCore")
        self.assertEqual(r["release_suffix"], "android14-11-HyperCore")

    def test_the_banner_is_exactly_the_one_that_was_asked_for(self):
        self.assertEqual(idn.banner(record(), TS), EXPECTED_BANNER)

    def test_the_banner_names_nothing_of_the_template(self):
        text = idn.banner(record(), TS).lower()
        for word in ("ahmed", "gkid", "alnassif"):
            self.assertNotIn(word, text)

    def test_the_variables_override_the_file(self):
        r = record(HYPERCORE_BRAND="Core", HYPERCORE_BUILD_USER="Dev", HYPERCORE_BUILD_HOST="box", HYPERCORE_KMI_GENERATION="12")
        self.assertEqual((r["kernel_release"], r["build_user"], r["build_host"]), ("6.1.193-android14-12-Core", "Dev", "box"))

    def test_an_unreadable_generation_is_left_out_not_guessed(self):
        r = idn.resolve(CFG, {}, "6.1.193", "android14-6.1", "", "duchamp")
        self.assertEqual((r["kernel_release"], r["kmi_generation_source"]), ("6.1.193-android14-HyperCore", "not found"))

    def test_the_generation_comes_from_the_kernel_source_when_it_is_there(self):
        self.assertEqual(record()["kmi_generation_source"], "kernel source")

    def test_invalid_values_are_refused(self):
        for env in ({"HYPERCORE_BRAND": "has space"}, {"HYPERCORE_BUILD_USER": ""} if False else {"HYPERCORE_BUILD_HOST": "a/b"},
                    {"HYPERCORE_BRAND": "x" * 80}, {"HYPERCORE_KMI_GENERATION": "eleven"}):
            with self.assertRaises(idn.IdentityError, msg=str(env)):
                record(**env)

    def test_malformed_files_are_refused(self):
        def bad(**over):
            c = dict(CFG, **over)
            with self.assertRaises(idn.IdentityError, msg=str(over)):
                idn.resolve(c, {}, "6.1.193", "android14-6.1", "11", "duchamp")
        bad(schema=2)
        bad(release_format="{android}-{nonsense}")
        bad(release_format="{android}-{kmi_generation}")  # no brand
        bad(driver_name_format="")
        bad(tagline="it's \"quoted\"")
        bad(build_user="Sep Dev")

    def test_a_kmi_name_that_is_not_androidnn_is_refused(self):
        with self.assertRaises(idn.IdentityError):
            idn.resolve(CFG, {}, "6.1.193", "6.1", "11", "duchamp")

    def test_the_driver_name(self):
        r = record()
        self.assertEqual(idn.driver_name(r, "v4.2.0-rc3"), "v4.2.0-rc3-HyperCore")
        self.assertEqual(idn.driver_name(r, ""), "HyperCore")

    def test_the_default_device_comes_from_the_source_registry(self):
        self.assertEqual(idn.resolve(CFG, {}, "6.1.193", "android14-6.1", "11", "")["device"], "DUCHAMP")


class Verify(unittest.TestCase):
    def image(self, text):
        f = Path(tempfile.mkdtemp()) / "Image"
        f.write_bytes(b"\x00junk\x00" + text.encode() + b"\x00")
        return f

    def test_the_kernel_reporting_the_release_is_verified(self):
        r = record()
        r["driver_name_applied"] = "v4.2.0-rc3-HyperCore"
        img = self.image("v4.2.0-rc3-HyperCore")
        data = img.read_bytes() + b"Linux version 6.1.193-android14-11-HyperCore (Sep@MqDeadline) (clang) #1 SMP PREEMPT\n\x00"
        img.write_bytes(data)
        v = idn.verify(r, img)
        self.assertEqual((v["release"], v["driver_name"]), ("verified", "verified"))

    def test_another_release_is_a_mismatch(self):
        r = record()
        v = idn.verify(r, self.image("Linux version 6.1.193-Ak347-abc (a@b) #1 SMP\n"))
        self.assertEqual(v["release"], "mismatch")
        self.assertIn("Ak347", v["observed"])

    def test_a_release_that_only_starts_the_same_is_not_verified(self):
        r = record()
        self.assertEqual(idn.verify(r, self.image("Linux version 6.1.193-android14-11-HyperCore-dirty (a@b) #1\n"))["release"], "mismatch")

    def test_a_driver_name_that_is_not_in_the_image_is_reported_not_assumed(self):
        r = record()
        r["driver_name_applied"] = "v4.2.0-rc3-HyperCore"
        v = idn.verify(r, self.image("Linux version 6.1.193-android14-11-HyperCore (a@b) #1\n"))
        self.assertEqual(v["driver_name"], "not_found")

    def test_a_fork_that_was_not_branded_says_so(self):
        self.assertEqual(idn.verify(record(), self.image("Linux version 6.1.193-android14-11-HyperCore (a@b)\n"))["driver_name"], "not_applied")

    def test_no_image_is_unavailable(self):
        self.assertEqual(idn.verify(record(), "/nonexistent/Image")["release"], "unavailable")


AK_SH = """### AnyKernel3 Ramdisk Mod Script
properties() { '
kernel.string=GKID v1 by ahmed-alnassif
do.devicecheck=0
supported_kernel="6.1"
'; }

ui_print " "
ui_print "  ____ _  _____ ____ "
ui_print " / ___| |/ /_ _|  _ \\\\ "
ui_print "GKID Kernels by ahmed-alnassif"
ui_print " "

. tools/ak3-core.sh;
split_boot;
flash_boot;
"""


class Installer(unittest.TestCase):
    def tree(self, extra=None, version=False):
        d = Path(tempfile.mkdtemp(prefix="hc-ak-"))
        (d / "anykernel.sh").write_text(AK_SH)
        (d / "banner").write_text("GKID by ahmed-alnassif\n")
        (d / "META-INF/com/google/android").mkdir(parents=True)
        (d / "META-INF/com/google/android/update-binary").write_text("#!/sbin/sh\nui_print() { echo \"$1\"; }\n")
        if version:
            (d / "version").write_text("GKID v1\n")
        for name, text in (extra or {}).items():
            (d / name).write_text(text)
        return d

    def run_brand(self, d, version_line=""):
        b = Path(tempfile.mkdtemp()) / "b.txt"
        b.write_text(EXPECTED_BANNER)
        rep = Path(tempfile.mkdtemp()) / "r.json"
        args = ["python3", str(ROOT / "scripts/anykernel/brand.py"), "--dir", str(d), "--banner", str(b), "--report", str(rep)]
        if version_line:
            args += ["--version-line", version_line]
        r = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(rep.read_text())

    def test_the_banner_file_is_replaced_by_the_hypercore_banner(self):
        d = self.tree()
        self.run_brand(d)
        self.assertEqual((d / "banner").read_text(), EXPECTED_BANNER)

    def test_a_banner_block_that_names_the_old_project_is_removed_whole(self):
        d = self.tree()
        rep = self.run_brand(d)
        text = (d / "anykernel.sh").read_text()
        self.assertEqual(rep["removed_print_blocks"], 1)
        self.assertNotIn("ui_print", text)  # the art lines went with the line that names the project
        self.assertIn(". tools/ak3-core.sh;", text)  # the installer itself is intact
        self.assertIn("flash_boot;", text)

    def test_what_is_left_of_the_old_name_is_reported_not_hidden(self):
        d = self.tree()
        rep = self.run_brand(d)
        files = {x["file"] for x in rep["leftover"]}
        self.assertIn("anykernel.sh", files)  # kernel.string in properties() is not a print line
        self.assertNotIn("banner", files)

    def test_a_clean_template_reports_nothing_left(self):
        d = self.tree()
        (d / "anykernel.sh").write_text(AK_SH.replace("GKID v1 by ahmed-alnassif", "HyperCore").replace("GKID Kernels by ahmed-alnassif", "HyperCore"))
        self.assertEqual(self.run_brand(d)["leftover"], [])

    def test_the_version_file_is_rewritten_only_when_it_exists(self):
        d = self.tree(version=True)
        rep = self.run_brand(d, "HyperCore v1 (Linux 6.1.193)")
        self.assertEqual((d / "version").read_text(), "HyperCore v1 (Linux 6.1.193)\n")
        self.assertEqual(rep["version_file"], "rewritten")
        d2 = self.tree()
        self.assertEqual(self.run_brand(d2, "x")["version_file"], "absent")
        self.assertFalse((d2 / "version").exists())

    def test_other_installer_files_that_name_it_are_listed(self):
        d = self.tree()
        (d / "META-INF/com/google/android/updater-script").write_text("# GKID installer\n")
        self.assertIn("META-INF/com/google/android/updater-script", {x["file"] for x in self.run_brand(d)["leftover"]})

    def test_a_print_block_without_the_old_name_is_left_alone(self):
        d = self.tree()
        (d / "anykernel.sh").write_text(AK_SH.replace('ui_print "GKID Kernels by ahmed-alnassif"', 'ui_print "Flashing..."'))
        rep = self.run_brand(d)
        self.assertEqual(rep["removed_print_blocks"], 0)
        self.assertIn('ui_print "Flashing..."', (d / "anykernel.sh").read_text())

    def test_a_missing_script_is_not_an_error(self):
        d = Path(tempfile.mkdtemp())
        self.assertEqual(self.run_brand(d)["banner"], "written")


class Pipeline(unittest.TestCase):
    """The shell side."""

    def setUp(self):
        self.w = Path(tempfile.mkdtemp(prefix="hc-id-"))
        (self.w / "py").symlink_to(ROOT / "py")
        (self.w / "scripts").symlink_to(ROOT / "scripts")
        (self.w / "sources.json").write_bytes((ROOT / "sources.json").read_bytes())
        (self.w / "build-identity.json").write_bytes((ROOT / "build-identity.json").read_bytes())
        (self.w / "ksrc").mkdir()
        (self.w / "artifacts").mkdir()
        (self.w / "summary.md").write_text("")

    def sh(self, body, **env):
        e = dict(WORKDIR=str(self.w), KSRC=str(self.w / "ksrc"), RELEASE_DIR=str(self.w / "artifacts"), OUTDIR=str(self.w / "out"),
                 GITHUB_STEP_SUMMARY=str(self.w / "summary.md"), BUILD_IDENTITY_CONFIG=str(self.w / "build-identity.json"),
                 LINUX_VERSION="6.1.193", KERNEL_VERSION="6.1", KERNEL_KMI="android14-6.1", RELEASE="v26.12.05", KSU="KSU",
                 VARIANT="KSU", LTO="noneLTO", KERNEL_REPO="https://github.com/e/c", KERNEL_BRANCH="android14-6.1-lts")
        e.update(env)
        exports = "".join(f'export {k}="{v}"\n' for k, v in e.items())
        script = f'set -eo pipefail\n{exports}source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\ncd "{self.w}"\n{body}\n'
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def test_the_kmi_generation_is_read_from_the_kernel_source(self):
        (self.w / "ksrc/build.config.common").write_text("BRANCH=android14-6.1\nKMI_GENERATION=11\nLLVM=1\n")
        r = self.sh("kmi_generation_from_source")
        self.assertEqual(r.stdout.strip(), "11")
        self.assertEqual(self.sh("kmi_generation_from_source", KSRC=str(self.w)).stdout.strip(), "")

    def test_resolve_identity_exports_the_release_and_the_builder(self):
        (self.w / "ksrc/build.config.common").write_text("KMI_GENERATION=11\n")
        r = self.sh('resolve_identity; echo "$IDENT_RELEASE_SUFFIX|$IDENT_KERNEL_RELEASE|$IDENT_BUILD_USER|$IDENT_BUILD_HOST|$IDENT_DEVICE"')
        self.assertEqual(r.stdout.strip().splitlines()[-1], "android14-11-HyperCore|6.1.193-android14-11-HyperCore|Sep|MqDeadline|DUCHAMP")

    def test_an_invalid_identity_stops_the_build_before_the_compile(self):
        r = self.sh('resolve_identity; echo "kernel would be compiled"', HYPERCORE_BRAND="bad brand")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("kernel would be compiled", r.stdout)

    def kernelsu(self, kbuild):
        root = self.w / "ksrc/KernelSU"
        (root / "kernel").mkdir(parents=True)
        (root / "kernel/Kbuild").write_text(kbuild)
        subprocess.run("git init -q . && git add -A && git -c user.email=a@b -c user.name=t commit -qm c && git tag v4.2.0-rc3", shell=True, cwd=root, check=True)
        (self.w / "ksrc/drivers").mkdir(exist_ok=True)
        (self.w / "ksrc/drivers/kernelsu").symlink_to(root / "kernel")
        return root / "kernel/Kbuild"

    def test_the_driver_name_replaces_ksu_version_full(self):
        kb = self.kernelsu("KSU_VERSION_TAG := 4.2.0\nKSU_VERSION_FULL := v$(KSU_VERSION_TAG)-$(shell git rev-parse --short HEAD)@main\nccflags-y += -DX\n")
        r = self.sh("resolve_identity; ksu_root_dir() { echo \"$KSRC/KernelSU\"; }; brand_ksu_driver")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = kb.read_text()
        self.assertIn("KSU_VERSION_FULL := v4.2.0-rc3-HyperCore", text)
        self.assertIn("KSU_VERSION_TAG := 4.2.0", text)  # nothing else was touched
        self.assertIn("ccflags-y += -DX", text)
        self.assertEqual(json.loads((self.w / "identity-record.json").read_text())["driver_name_applied"], "v4.2.0-rc3-HyperCore")

    def test_every_definition_in_a_conditional_is_replaced(self):
        kb = self.kernelsu("ifeq ($(CONFIG_A),y)\n  KSU_VERSION_FULL := a\nelse\n  KSU_VERSION_FULL ?= b\nendif\n")
        self.sh("resolve_identity; ksu_root_dir() { echo \"$KSRC/KernelSU\"; }; brand_ksu_driver")
        self.assertEqual(kb.read_text().count("KSU_VERSION_FULL := v4.2.0-rc3-HyperCore"), 2)

    def test_a_fork_without_the_variable_is_left_alone_and_the_record_says_so(self):
        kb = self.kernelsu("KSU_VERSION := 1\n")
        r = self.sh("resolve_identity; ksu_root_dir() { echo \"$KSRC/KernelSU\"; }; brand_ksu_driver")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(kb.read_text(), "KSU_VERSION := 1\n")
        self.assertNotIn("driver_name_applied", json.loads((self.w / "identity-record.json").read_text()))

    def test_a_multi_line_definition_is_not_edited_blindly(self):
        kb = self.kernelsu("KSU_VERSION_FULL := a \\\n  b\n")
        self.sh("resolve_identity; ksu_root_dir() { echo \"$KSRC/KernelSU\"; }; brand_ksu_driver")
        self.assertEqual(kb.read_text(), "KSU_VERSION_FULL := a \\\n  b\n")

    def test_a_kernel_without_root_has_nothing_to_brand(self):
        r = self.sh("resolve_identity; brand_ksu_driver; echo done")
        self.assertIn("done", r.stdout)

    def test_the_build_stops_when_the_kernel_reports_another_release(self):
        (self.w / "out").mkdir()
        (self.w / "out/Image").write_bytes(b"Linux version 6.1.193-Ak347-abc (a@b) #1 SMP\n\x00")
        r = self.sh('resolve_identity; KERNEL_IMAGE="$OUTDIR/Image"; verify_identity; echo "zip would be made"')
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("zip would be made", r.stdout)

    def test_a_matching_kernel_passes_and_is_summarised(self):
        (self.w / "out").mkdir()
        (self.w / "out/Image").write_bytes(b"Linux version 6.1.193-android14-HyperCore (Sep@MqDeadline) #1 SMP\n\x00")
        r = self.sh('resolve_identity; KERNEL_IMAGE="$OUTDIR/Image"; verify_identity')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("release: `6.1.193-android14-HyperCore`", (self.w / "summary.md").read_text())

    def test_the_installer_gets_the_banner_with_the_timestamp_of_the_record(self):
        ak = self.w / "anykernel"
        ak.mkdir()
        (ak / "anykernel.sh").write_text(AK_SH)
        (self.w / "timestamp-record.json").write_text(json.dumps({"effective_kbuild_build_timestamp": TS}))
        (self.w / "ksrc/build.config.common").write_text("KMI_GENERATION=11\n")
        r = self.sh("resolve_identity; brand_anykernel")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((ak / "banner").read_text(), EXPECTED_BANNER)
        self.assertIn("anykernel.sh", (self.w / "summary.md").read_text())  # the mention that is left is reported

    def test_the_identity_reaches_the_build_metadata(self):
        (self.w / "ksrc/build.config.common").write_text("KMI_GENERATION=11\n")
        self.sh("resolve_identity; write_tg_meta a.zip")
        meta = json.loads((self.w / "artifacts/a.meta.json").read_text())
        self.assertEqual(meta["identity"]["kernel_release"], "6.1.193-android14-11-HyperCore")
        self.assertEqual(meta["installer"], {})

    def test_build_sh_wires_the_identity_in_the_right_order(self):
        b = (ROOT / "build.sh").read_text()
        self.assertIn('config --set-str CONFIG_LOCALVERSION "-${IDENT_RELEASE_SUFFIX}"', b)
        self.assertNotIn('CONFIG_LOCALVERSION "-${KERNEL_NAME}', b)
        self.assertLess(b.index("resolve_identity"), b.index("CONFIG_LOCALVERSION"))
        self.assertLess(b.index("verify_build_timestamp"), b.index("verify_identity"))
        self.assertLess(b.index("brand_anykernel"), b.index('log "Zipping anykernel"'))
        self.assertIn('USER="$IDENT_BUILD_USER"', b)
        self.assertIn('kernel.string=${IDENT_BRAND}', b)


if __name__ == "__main__":
    unittest.main()
