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
CFG = json.loads((ROOT / "data" / "build-identity.json").read_text())
TS = "Thu Nov 26 01:33:39 UTC 2026"
EXPECTED_BANNER = ' _  _ __   __ ___  ___ ___   ___  ___  ___  ___\n| || |\\ \\ / /| _ \\| __| _ \\ / __|/ _ \\| _ \\| __|\n| __ | \\ V / |  _/| _||   /| (__| (_) |   /| _|\n|_||_|  |_|  |_|  |___|_|_\\ \\___|\\___/|_|_\\|___|\n\n           Android Kernel Engineering\n\n------------------------------------------------\n  Kernel  : 6.1.193-android14-11-HyperCore\n  Device  : DUCHAMP\n  Builder : Sep @ MqDeadline\n------------------------------------------------\n\n#1 Thu Nov 26 01:33:39 UTC 2026\n'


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

    def test_the_art_says_hypercore_and_not_hyperse(self):
        # the first version of the art (from the requirement text) spelled HYPERSE; this one is HYPERCORE in the figlet small font
        art = idn.ART
        self.assertEqual(len(art), 4)
        self.assertEqual(len(idn.RULE), max(len(l) for l in art))
        self.assertIn("/ __|/ _ \\| _ \\| __|", art[1])  # C O R E
        self.assertTrue(art[1].startswith("| || |"))        # H
        self.assertNotIn("____/ |____/", "".join(art))      # the old art had these S glyphs

    def test_every_banner_line_fits_the_rule(self):
        width = len(idn.RULE)
        for line in idn.banner(record(), TS).splitlines():
            self.assertLessEqual(len(line), max(width, len("#1 " + TS)), line)

    def test_the_banner_names_nothing_of_the_template(self):
        text = idn.banner(record(), TS).lower()
        for word in ("ahmed", "gkid", "alnassif"):
            self.assertNotIn(word, text)

    def test_the_variables_override_the_file(self):
        r = record(HYPERCORE_BRAND="Core", HYPERCORE_BUILD_USER="Dev", HYPERCORE_BUILD_HOST="box", HYPERCORE_KMI_GENERATION="12")
        self.assertEqual((r["kernel_release"], r["build_user"], r["build_host"]), ("6.1.193-android14-12-Core", "Dev", "box"))

    def test_the_generation_comes_from_the_variable_then_the_source_then_the_files_default(self):
        self.assertEqual(idn.resolve(CFG, {"HYPERCORE_KMI_GENERATION": "13"}, "6.1.193", "android14-6.1", "12", "")["kmi_generation"], "13")
        self.assertEqual(idn.resolve(CFG, {}, "6.1.193", "android14-6.1", "12", "")["kmi_generation"], "12")
        r = idn.resolve(CFG, {}, "6.1.193", "android14-6.1", "", "duchamp")
        self.assertEqual((r["kernel_release"], r["kmi_generation_source"]), ("6.1.193-android14-11-HyperCore", "build-identity.json"))

    def test_with_no_generation_anywhere_that_part_is_left_out_not_guessed(self):
        r = idn.resolve(dict(CFG, kmi_generation_default=""), {}, "6.1.193", "android14-6.1", "", "duchamp")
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


FIXTURE = ROOT / "tests" / "fixtures" / "ak3_gkid"  # the installer of a real v26.12.08-r53 SukiSU zip
COMMUNITY = "GitHub: https://github.com/sandtomatowich-hubexe/HyperCore"


class Installer(unittest.TestCase):
    def tree(self):
        import shutil
        d = Path(tempfile.mkdtemp(prefix="hc-ak-")) / "anykernel"
        shutil.copytree(FIXTURE, d)
        return d

    def run_brand(self, d, community=COMMUNITY, version_line=""):
        b = Path(tempfile.mkdtemp()) / "b.txt"
        b.write_text(EXPECTED_BANNER)
        rep = Path(tempfile.mkdtemp()) / "r.json"
        args = ["python3", str(ROOT / "scripts/anykernel/brand.py"), "--dir", str(d), "--banner", str(b), "--brand", "HyperCore",
                "--report", str(rep)]
        if community:
            args += ["--community", community]
        if version_line:
            args += ["--version-line", version_line]
        r = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return json.loads(rep.read_text())

    def test_the_template_really_has_the_old_branding(self):
        # a guard on the fixture: it is what this step has to deal with
        text = (FIXTURE / "anykernel.sh").read_text() + (FIXTURE / "banner").read_text()
        self.assertIn("GKID", text)
        self.assertIn("ahmed_alnassif", text)

    def test_the_old_banner_file_is_replaced_by_the_hypercore_banner(self):
        d = self.tree()
        self.run_brand(d)
        self.assertEqual((d / "banner").read_text(), EXPECTED_BANNER)

    def test_nothing_of_the_old_project_is_left_in_the_installer(self):
        d = self.tree()
        rep = self.run_brand(d)
        self.assertEqual(rep["leftover"], [])
        for f in (d / "anykernel.sh", d / "banner"):
            low = f.read_text().lower()
            for word in ("ahmed", "gkid", "alnassif"):
                self.assertNotIn(word, low, f.name)

    def test_the_rewritten_thank_you_line_has_no_emoji(self):
        d = self.tree()
        self.run_brand(d)
        text = (d / "anykernel.sh").read_text()
        self.assertIn('ui_print "Thank you for using HyperCore"', text)
        import re
        self.assertIsNone(re.search("[\u2600-\u27BF\U0001F300-\U0001FAFF\uFE0F]", text))

    def test_the_status_line_keeps_working_under_the_new_name(self):
        d = self.tree()
        self.run_brand(d)
        self.assertIn('ui_print " " "  -> HyperCore Supported: $kernel_supported"', (d / "anykernel.sh").read_text())

    def test_the_previous_maintainers_link_becomes_the_community_line(self):
        d = self.tree()
        self.run_brand(d)
        text = (d / "anykernel.sh").read_text()
        self.assertIn('ui_print "Thank you for using HyperCore', text)
        self.assertIn('ui_print "Please join our community if you need help with anything:"', text)
        self.assertIn(f'ui_print "{COMMUNITY}"', text)
        self.assertNotIn("t.me/ahmed", text)

    def test_without_a_community_line_the_lead_in_goes_with_the_dead_link(self):
        d = self.tree()
        self.run_brand(d, community="")
        text = (d / "anykernel.sh").read_text()
        self.assertNotIn("Please join our community", text)
        self.assertNotIn("Telegram:", text)
        self.assertIn("HyperCore Supported", text)

    def test_the_installer_itself_is_untouched(self):
        d = self.tree()
        before = (FIXTURE / "anykernel.sh").read_text().split("\n")
        self.run_brand(d)
        after = (d / "anykernel.sh").read_text().split("\n")
        for line in ("split_boot", "flash_boot", "unpack_ramdisk", "write_boot", ". tools/ak3-core.sh",
                     "kernel_version=$(uname -r | awk -F '.' '{print $1\".\"$2}')",
                     '$kernel_supported || abort "  -> Unsupported device, abort."'):
            self.assertEqual(before.count(line), after.count(line), line)

    def test_only_the_print_block_changed(self):
        d = self.tree()
        before = (FIXTURE / "anykernel.sh").read_text().split("\n")
        self.run_brand(d)
        after = (d / "anykernel.sh").read_text().split("\n")
        changed = [l for l in before if l not in after]
        self.assertTrue(changed and all(l.lstrip().startswith("ui_print") for l in changed), changed)

    def test_the_version_file_is_rewritten_only_when_it_exists(self):
        d = self.tree()
        self.assertEqual(self.run_brand(d, version_line="x")["version_file"], "absent")
        self.assertFalse((d / "version").exists())
        (d / "version").write_text("GKID v1\n")
        rep = self.run_brand(d, version_line="HyperCore v1 (Linux 6.1.193)")
        self.assertEqual((d / "version").read_text(), "HyperCore v1 (Linux 6.1.193)\n")
        self.assertEqual(rep["version_file"], "rewritten")

    def test_a_mention_outside_the_print_lines_is_reported_not_hidden(self):
        d = self.tree()
        (d / "META-INF/com/google/android/updater-script").write_text("# GKID installer\n")
        left = self.run_brand(d)["leftover"]
        self.assertEqual([x["file"] for x in left], ["META-INF/com/google/android/updater-script"])

    def test_a_print_block_without_the_old_name_is_left_alone(self):
        d = self.tree()
        (d / "anykernel.sh").write_text('ui_print "Flashing..."\nui_print "Done"\n')
        rep = self.run_brand(d)
        self.assertEqual(rep["rewritten_print_blocks"], 0)
        self.assertEqual((d / "anykernel.sh").read_text(), 'ui_print "Flashing..."\nui_print "Done"\n')

    def test_a_missing_script_is_not_an_error(self):
        self.assertEqual(self.run_brand(Path(tempfile.mkdtemp()))["banner"], "written")

    def test_the_community_line_comes_from_the_link_or_the_repository(self):
        self.assertEqual(idn.community_line("https://t.me/HyperCoreChannel", "a/b"), "Telegram: https://t.me/HyperCoreChannel")
        self.assertEqual(idn.community_line("https://example.org/x", "a/b"), "Community: https://example.org/x")
        self.assertEqual(idn.community_line("", "sandtomatowich-hubexe/HyperCore"), COMMUNITY)
        self.assertEqual(idn.community_line("", ""), "")

    def test_the_shipped_community_link_is_the_topic_chat(self):
        self.assertEqual(CFG["community_url"], "https://t.me/MqDeadline")
        self.assertEqual(record()["community_line"], "Telegram: https://t.me/MqDeadline")

    def test_without_a_configured_link_the_installer_shows_the_repository(self):
        r = idn.resolve(dict(CFG, community_url=""), {"GITHUB_REPOSITORY": "sandtomatowich-hubexe/HyperCore"}, "6.1.193", "android14-6.1", "11", "duchamp")
        self.assertEqual(r["community_line"], COMMUNITY)

    def test_the_variable_overrides_the_community_link(self):
        r = idn.resolve(CFG, {"HYPERCORE_COMMUNITY_URL": "https://t.me/Other"}, "6.1.193", "android14-6.1", "11", "duchamp")
        self.assertEqual(r["community_line"], "Telegram: https://t.me/Other")

    def test_a_community_link_with_quotes_or_spaces_is_refused(self):
        for bad in ('https://x/"y', "https://x/ y", "http://insecure.example", "javascript:alert(1)"):
            with self.assertRaises(idn.IdentityError, msg=bad):
                idn.configured(dict(CFG, community_url=bad), {})


class Pipeline(unittest.TestCase):
    """The shell side."""

    def setUp(self):
        self.w = Path(tempfile.mkdtemp(prefix="hc-id-"))
        (self.w / "py").symlink_to(ROOT / "py")
        (self.w / "scripts").symlink_to(ROOT / "scripts")
        (self.w / "sources.json").write_bytes((ROOT / "data" / "sources.json").read_bytes())
        (self.w / "build-identity.json").write_bytes((ROOT / "data" / "build-identity.json").read_bytes())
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
        (self.w / "out/Image").write_bytes(b"Linux version 6.1.193-android14-11-HyperCore (Sep@MqDeadline) #1 SMP\n\x00")
        r = self.sh('resolve_identity; KERNEL_IMAGE="$OUTDIR/Image"; verify_identity')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("release: `6.1.193-android14-11-HyperCore`", (self.w / "summary.md").read_text())

    def test_the_installer_gets_the_banner_with_the_timestamp_of_the_record(self):
        import shutil
        ak = self.w / "anykernel"
        shutil.copytree(FIXTURE, ak)
        (self.w / "timestamp-record.json").write_text(json.dumps({"effective_kbuild_build_timestamp": TS}))
        (self.w / "ksrc/build.config.common").write_text("KMI_GENERATION=11\n")
        r = self.sh("resolve_identity; brand_anykernel", GITHUB_REPOSITORY="sandtomatowich-hubexe/HyperCore")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((ak / "banner").read_text(), EXPECTED_BANNER)
        text = (ak / "anykernel.sh").read_text()
        self.assertIn('ui_print "Telegram: https://t.me/MqDeadline"', text)  # the shipped community link
        self.assertNotIn("github.com/sandtomatowich-hubexe/HyperCore", text)
        self.assertNotIn("GKID", text)
        self.assertNotIn("Installer branding", (self.w / "summary.md").read_text())  # nothing left to report

    def test_a_mention_that_cannot_be_removed_is_put_in_the_job_summary(self):
        import shutil
        ak = self.w / "anykernel"
        shutil.copytree(FIXTURE, ak)
        (ak / "tools").mkdir(exist_ok=True)
        (ak / "META-INF/com/google/android/updater-script").write_text("# GKID\n")
        (self.w / "timestamp-record.json").write_text(json.dumps({"effective_kbuild_build_timestamp": TS}))
        r = self.sh("resolve_identity; brand_anykernel")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("updater-script", (self.w / "summary.md").read_text())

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
