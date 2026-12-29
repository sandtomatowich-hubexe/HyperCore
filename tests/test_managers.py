#!/usr/bin/env python3
"""Managers: the registry, the signing certificates collected for the all-managers option (from synthetic APKs: a real signing
block is built here), the Telegram button that opens a manager's channel, the build-everything output, and the grouping of
kernels that differ only in what their root solution skipped."""

import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".github/scripts"))
os.environ.setdefault("BOT_TOKEN", "x")
os.environ.setdefault("CHAT_ID", "1")
import telegram_release as tg  # noqa: E402

spec = importlib.util.spec_from_file_location("cs", ROOT / "scripts/managers/collect_signatures.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
REG = json.loads((ROOT / "data" / "managers.json").read_text())["managers"]


def fake_apk(cert):
    """A file with an APK signing block (v2) holding one certificate, in the layout extract_manager_cert.py reads."""
    cert_section = struct.pack("<I", len(cert)) + cert
    sd = struct.pack("<I", 0) + struct.pack("<I", len(cert_section)) + cert_section
    signer = struct.pack("<I", len(sd)) + sd + struct.pack("<I", 0)
    payload = struct.pack("<I", 4 + len(signer)) + struct.pack("<I", len(signer)) + signer
    pair = struct.pack("<Q", 4 + len(payload)) + struct.pack("<I", 0x7109871A) + payload
    block = struct.pack("<Q", len(pair) + 24) + pair + struct.pack("<Q", len(pair) + 24) + b"APK Sig Block 42"
    return b"PK\x03\x04local" + block + b"PK\x05\x06end"


HEADER = """#ifndef MANAGER_HASH_H
static struct manager_signature manager_signatures[] = {
\t{
\t\t.size = 0x033b,
\t\t.hash = "aaaa",
\t},
};

#define MANAGER_SIGNATURES_COUNT 1
#endif
"""


class Registry(unittest.TestCase):
    def test_every_entry_is_complete(self):
        for code, m in REG.items():
            self.assertTrue(m["name"] and m["repo"], code)
            self.assertIn("/", m["repo"], code)
            self.assertIn("telegram", m, code)

    def test_the_build_sh_root_codes_are_all_known(self):
        for code in ("KSU", "BSU", "KSUN", "FINA", "SKSU", "KOWSU", "RKSU", "MAMBO", "MIDORI"):
            self.assertIn(code, REG)

    def test_sukisu_is_collected_from_its_manager_repository_first(self):
        self.assertEqual(REG["SKSU"]["apk_repo"][0], "SukiSU-Nova/SukiSU-Nova")
        self.assertEqual(REG["MIDORI"]["repo"], "midori01/KernelSU")

    def test_a_telegram_link_is_a_t_me_address_or_empty(self):
        for code, m in REG.items():
            self.assertTrue(m["telegram"] == "" or m["telegram"].startswith("https://t.me/"), code)


class Collect(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hc-mgr-"))
        self.header = self.d / "manager_hash.h"
        self.header.write_text(HEADER)

    def run_collect(self, releases, only=""):
        rel = self.d / "releases.json"
        rel.write_text(json.dumps(releases))
        rep = self.d / "report.txt"
        r = subprocess.run(["python3", str(ROOT / "scripts/managers/collect_signatures.py"), "--into", str(self.header), "--report", str(rep), "--only", only],
                           capture_output=True, text=True, env=dict(os.environ, MANAGER_RELEASES_JSON=str(rel)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return [l.split("|") for l in rep.read_text().splitlines()]

    def apk(self, name, cert):
        p = self.d / name
        p.write_bytes(fake_apk(cert))
        return str(p)

    def test_a_manager_signature_is_read_from_its_release_and_added(self):
        cert = b"certificate-of-ksun" * 20
        rep = self.run_collect({"KernelSU-Next/KernelSU-Next": [self.apk("n.apk", cert)]}, only="KSUN")
        self.assertEqual(rep[0][:3], ["KSUN", "KernelSU-Next", "applied"])
        text = self.header.read_text()
        self.assertIn(hashlib.sha256(cert).hexdigest(), text)
        self.assertIn(".size = 0x%04x" % len(cert), text)
        self.assertIn("// KernelSU-Next", text)
        self.assertLess(text.index(hashlib.sha256(cert).hexdigest()), text.index("#define MANAGER_SIGNATURES_COUNT"))
        self.assertIn('.hash = "aaaa"', text)  # the existing entries stay

    def test_a_signature_that_is_already_there_is_not_added_twice(self):
        cert = b"x" * 50
        self.header.write_text(HEADER.replace("aaaa", hashlib.sha256(cert).hexdigest()))
        rep = self.run_collect({"tiann/KernelSU": [self.apk("k.apk", cert)]}, only="KSU")
        self.assertEqual(rep[0][2], "already")
        self.assertEqual(self.header.read_text().count(hashlib.sha256(cert).hexdigest()), 1)

    def test_a_manager_with_two_repositories_gets_an_entry_for_each_distinct_key(self):
        reg = self.d / "reg.json"
        reg.write_text(json.dumps({"managers": {"SKSU": {"name": "SukiSU", "apk_repo": ["a/Nova", "b/Ultra"]}}}))
        rel = self.d / "r.json"
        rel.write_text(json.dumps({"a/Nova": [self.apk("a.apk", b"nova" * 20)], "b/Ultra": [self.apk("b.apk", b"ultra" * 20)]}))
        out = self.d / "rep.txt"
        r = subprocess.run(["python3", str(ROOT / "scripts/managers/collect_signatures.py"), "--into", str(self.header), "--registry", str(reg), "--report", str(out)],
                           capture_output=True, text=True, env=dict(os.environ, MANAGER_RELEASES_JSON=str(rel)))
        self.assertEqual(r.returncode, 0, r.stderr)
        states = [l.split("|")[2] for l in out.read_text().splitlines()]
        self.assertEqual(states, ["applied", "applied"])
        self.assertIn(hashlib.sha256(b"nova" * 20).hexdigest(), self.header.read_text())
        self.assertIn(hashlib.sha256(b"ultra" * 20).hexdigest(), self.header.read_text())

    def test_the_metadata_keeps_the_best_result_of_a_managers_repositories(self):
        w = self.d
        (w / "artifacts").mkdir(exist_ok=True)
        (w / "manager-signatures.txt").write_text("SKSU|SukiSU (a/Nova)|skipped|||no release\nSKSU|SukiSU (b/Ultra)|applied|0x1|h|x\nKSU|KernelSU|skipped|||x\n")
        script = (f'set -eo pipefail\nexport WORKDIR="{w}" KSRC="{w}/k" RELEASE_DIR="{w}/artifacts" OUTDIR=x KSU=KSU VARIANT=KSU LTO=noneLTO LINUX_VERSION=6.1.193 '
                  f'KERNEL_VERSION=6.1 KERNEL_REPO=https://github.com/e/c KERNEL_BRANCH=b\nsource "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\ncd "{w}"\nwrite_tg_meta m.zip\n')
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads((w / "artifacts/m.meta.json").read_text())["managers"], {"SKSU": "applied", "KSU": "skipped"})

    def test_two_managers_signed_with_one_key_give_one_entry(self):
        cert = b"shared-key" * 10
        rep = self.run_collect({"rsuntk/KernelSU": [self.apk("a.apk", cert)], "RapliVx/MamboSU": [self.apk("b.apk", cert)]}, only="RKSU,MAMBO")
        self.assertEqual([r[2] for r in rep], ["applied", "already"])
        self.assertEqual(self.header.read_text().count(hashlib.sha256(cert).hexdigest()), 1)

    def test_a_manager_without_a_release_or_with_a_broken_apk_is_skipped_and_reported(self):
        broken = self.d / "broken.apk"
        broken.write_bytes(b"not an apk")
        rep = self.run_collect({"tiann/KernelSU": [], "Baka-SU/BakaSU": [str(broken)]}, only="KSU,BSU")
        self.assertEqual([r[2] for r in rep], ["skipped", "skipped"])
        self.assertEqual(self.header.read_text(), HEADER)  # nothing guessed, nothing added

    def test_the_next_apk_of_a_release_is_tried_when_the_first_is_unreadable(self):
        broken = self.d / "broken.apk"
        broken.write_bytes(b"nope")
        cert = b"good" * 30
        rep = self.run_collect({"tiann/KernelSU": [str(broken), self.apk("g.apk", cert)]}, only="KSU")
        self.assertEqual(rep[0][2], "applied")

    def test_a_header_without_the_array_is_an_error_not_a_silent_skip(self):
        self.header.write_text("#define NOTHING 1\n")
        rel = self.d / "r.json"
        rel.write_text(json.dumps({"tiann/KernelSU": [self.apk("k.apk", b"c" * 40)]}))
        r = subprocess.run(["python3", str(ROOT / "scripts/managers/collect_signatures.py"), "--into", str(self.header), "--only", "KSU"],
                           capture_output=True, text=True, env=dict(os.environ, MANAGER_RELEASES_JSON=str(rel)))
        self.assertNotEqual(r.returncode, 0)

    def test_the_shell_step_reports_into_the_metadata_and_never_fails_the_build(self):
        w = self.d / "w"
        (w / "kernel/manager").mkdir(parents=True)
        (w / "kernel/manager/manager_hash.h").write_text(HEADER)
        (self.d / "scripts").symlink_to(ROOT / "scripts")
        (self.d / "artifacts").mkdir()
        rel = self.d / "rel.json"
        rel.write_text(json.dumps({"tiann/KernelSU": [self.apk("k.apk", b"k" * 40)]}))
        script = (f'set -eo pipefail\nexport WORKDIR="{self.d}" KSRC="{self.d}/ksrc" RELEASE_DIR="{self.d}/artifacts" OUTDIR=x KSU=KSU VARIANT=KSU LTO=noneLTO '
                  f'LINUX_VERSION=6.1.193 KERNEL_VERSION=6.1 KERNEL_REPO=https://github.com/e/c KERNEL_BRANCH=b MANAGER_RELEASES_JSON="{rel}" GITHUB_STEP_SUMMARY="{self.d}/s.md"\n'
                  f'source "{ROOT}/functions.sh" 2>/dev/null\nsource "{ROOT}/functions-extra.sh" 2>/dev/null\ncd "{self.d}"\n'
                  f'collect_all_manager_signatures "{w}"; write_tg_meta a.zip\n')
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        meta = json.loads((self.d / "artifacts/a.meta.json").read_text())
        self.assertEqual(meta["managers"]["KSU"], "applied")
        self.assertEqual(meta["managers"]["BSU"], "skipped")  # no release for it in this run
        self.assertIn("### Manager signatures", (self.d / "s.md").read_text())

    def test_the_release_signatures_can_be_switched_off(self):
        w = self.d / "w"
        (w / "kernel/manager").mkdir(parents=True)
        (w / "kernel/manager/manager_hash.h").write_text(HEADER)
        script = (f'set -eo pipefail\nexport WORKDIR="{self.d}" MM_RELEASE_SIGNATURES=false\nsource "{ROOT}/functions.sh" 2>/dev/null\n'
                  f'source "{ROOT}/functions-extra.sh" 2>/dev/null\ncollect_all_manager_signatures "{w}"\n')
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((w / "kernel/manager/manager_hash.h").read_text(), HEADER)


def meta(name, repo, **over):
    m = {"linux": "6.1.193", "source_repo": "android/common", "source_branch": "android14-6.1-lts", "commit": "a" * 40, "compiler": "clang 17",
         "lto": "thinLTO", "features": {"droidspaces": True}, "feature_status": {"bbrv3": "skipped"}, "skipped_optional": ["bbrv3.patch"],
         "root": {"name": name, "repo": repo, "version": "v1", "count": "10"}, "variant": name}
    m.update(over)
    return m


class Telegram(unittest.TestCase):
    def test_the_button_opens_the_managers_channel_when_one_is_recorded(self):
        label, url = tg.root_label(meta("RKSU", "rsuntk/KernelSU"))
        self.assertEqual(url, "https://t.me/rsukrnlsu")
        self.assertTrue(label.startswith("RKSU Manager v1"))

    def test_the_recorded_channels_are_the_ones_given(self):
        want = {"KernelSU": "https://t.me/KernelSU_group/3234", "FinaSU": "https://t.me/FolkPatch", "KowSU": "https://t.me/kowsu_build", "KernelSU-Next": "https://t.me/ksunext_ci",
                "BakaSU": "https://t.me/BakaSU_Grp/4", "SukiSU Nova": "https://t.me/Sukiksu/7121", "RKSU": "https://t.me/rsukrnlsu"}
        for name, link in want.items():
            self.assertEqual(tg.manager_channel(name), link, name)

    def test_without_a_channel_the_button_opens_the_repository(self):
        self.assertEqual(tg.root_label(meta("WildKSU", "WildKernels/WildKSU"))[1], "https://github.com/WildKernels/WildKSU")
        self.assertEqual(tg.root_label(meta("MidoriSU", "midori01/KernelSU"))[1], "https://github.com/midori01/KernelSU/releases")

    def test_the_button_shows_the_driver_version_and_uapi(self):
        root = {"name": "BakaSU", "repo": "Baka-SU/BakaSU", "version": "v1.0.0", "count": "35354", "uapi": "7"}
        self.assertEqual(tg.root_label(meta("BakaSU", "x/y", root=root, susfs="v2.4.0"))[0], "BakaSU Manager v1.0.0 (35354/7)")

    def test_compat_builds_get_their_own_message_after_the_lto_modes(self):
        items = [(f"{v}-{lto}.zip", meta(n, "x/y", lto=lto, variant=v)) for v, n, lto in (
            ("Compat+BakaSU", "BakaSU", "noneLTO"), ("BakaSU", "BakaSU", "noneLTO"), ("BakaSU", "BakaSU", "fullLTO"),
            ("KernelSU", "KernelSU", "fullLTO"))]
        got = [[z for z, _ in g] for g in tg.group_items(items)]
        self.assertEqual(got, [["KernelSU-fullLTO.zip", "BakaSU-fullLTO.zip"], ["BakaSU-noneLTO.zip"], ["Compat+BakaSU-noneLTO.zip"]])

    def test_the_driver_version_is_read_from_the_compiler_command(self):
        d = Path(tempfile.mkdtemp())
        (d / "drivers/kernelsu").mkdir(parents=True)
        (d / "drivers/kernelsu/.ksu.o.cmd").write_text("cmd := clang -DKSU_VERSION=35354 -c ksu.c")
        r = subprocess.run(["bash", "-c", f'set -eo pipefail; source "{ROOT}/functions.sh" 2>/dev/null; source "{ROOT}/functions-extra.sh" 2>/dev/null; driver_version_code "{d}"'],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "35354", r.stderr)

    def test_a_channel_file_can_be_pointed_elsewhere_and_a_bad_link_is_ignored(self):
        d = Path(tempfile.mkdtemp())
        f = d / "m.json"
        f.write_text(json.dumps({"managers": {"X": {"name": "KernelSU", "telegram": "https://example.com/x"},
                                              "Y": {"name": "BakaSU", "telegram": "https://t.me/baka"}}}))
        os.environ["MANAGERS_JSON"] = str(f)
        try:
            self.assertEqual(tg.root_label(meta("KernelSU", "tiann/KernelSU"))[1], "https://github.com/tiann/KernelSU")
            self.assertEqual(tg.root_label(meta("BakaSU", "Baka-SU/BakaSU"))[1], "https://t.me/baka")
        finally:
            del os.environ["MANAGERS_JSON"]

    def test_a_missing_registry_falls_back_to_github(self):
        os.environ["MANAGERS_JSON"] = "/nonexistent/m.json"
        try:
            self.assertEqual(tg.root_label(meta("RKSU", "rsuntk/KernelSU"))[1], "https://github.com/rsuntk/KernelSU")
        finally:
            del os.environ["MANAGERS_JSON"]

    def test_kernels_that_differ_only_in_a_root_specific_skip_share_a_message(self):
        a = meta("KernelSU", "tiann/KernelSU", skipped_optional=["bbrv3.patch", "0001-feat-supercalls-allow-userspace-to-pull-list-entries.patch"])
        b = meta("BakaSU", "Baka-SU/BakaSU", skipped_optional=["bbrv3.patch"])
        self.assertEqual(len(tg.group_items([("a.zip", a), ("b.zip", b)])), 1)

    def test_a_different_bbrv3_result_does_split_them(self):
        a = meta("KernelSU", "tiann/KernelSU")
        b = meta("BakaSU", "Baka-SU/BakaSU", skipped_optional=[], feature_status={"bbrv3": "applied"})
        self.assertEqual(len(tg.group_items([("a.zip", a), ("b.zip", b)])), 2)

    def test_the_group_table_shows_every_skipped_patch_of_its_members(self):
        a = meta("KernelSU", "tiann/KernelSU", skipped_optional=["bbrv3.patch", "extra-a.patch"])
        b = meta("BakaSU", "Baka-SU/BakaSU", skipped_optional=["bbrv3.patch", "extra-b.patch"])
        blocks = tg.build_group_blocks([("a.zip", a), ("b.zip", b)])
        for name in ("bbrv3.patch", "extra-a.patch", "extra-b.patch"):
            self.assertIn(f"{name} (skipped)", blocks[1]["text"])


class BuildAll(unittest.TestCase):
    def matrix(self, **env):
        e = dict(os.environ, KERNEL_VERSION="6.1", ALLOWED_LINES="6.1", **env)
        r = subprocess.run(["python3", "py/generate-matrix.py"], capture_output=True, text=True, env=e, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads([l for l in r.stdout.splitlines() if l.startswith("matrix=")][0][7:])["include"]

    def test_kernel_all_builds_every_variant_whatever_the_checkboxes_say(self):
        names = [e["name"] for e in self.matrix(BUILD_ALL="true")]
        for fragment in ("Vanilla", "KSU+SUSFS", "BSU+SUSFS", "KSUN", "FINA", "SukiSU", "KowSU"):
            self.assertTrue(any(fragment in n for n in names), fragment)
        self.assertGreater(len(names), 15)
        self.assertTrue(any("MidoriSU" in n for n in names))
        for held in ("RKSU", "MamboSU"):
            self.assertFalse(any(held in n for n in names), held)

    def test_bakasu_and_kernelsu_are_separate_choices(self):
        ksu = [e["KSU"] for e in self.matrix(BUILD_KSU_SUSFS="true")]
        bsu = [e["KSU"] for e in self.matrix(BUILD_BSU_SUSFS="true")]
        self.assertEqual((set(ksu), set(bsu)), ({"KSU"}, {"BSU"}))

    def test_without_it_only_the_ticked_variants_are_built(self):
        names = [e["name"] for e in self.matrix(BUILD_KSU="true")]
        self.assertTrue(all("KSU" in n for n in names), names)
        self.assertLess(len(names), 5)

    def test_midorisu_is_built_by_its_variable_and_never_by_default(self):
        self.assertEqual([e["name"] for e in self.matrix(BUILD_MIDORI_SUSFS="true")], ["6.1-MidoriSU+SUSFS", "6.1-Compat+MidoriSU+SUSFS"])
        self.assertFalse(any("Midori" in e["name"] for e in self.matrix(BUILD_KSU="true")))

    def test_the_workflow_offers_the_output_and_hands_the_build_job_a_plain_kernel_run(self):
        wf = (ROOT / ".github/workflows/build.yml").read_text()
        self.assertIn('- "kernel-all"', wf)
        self.assertIn("BUILD_ALL: ${{ github.event.inputs.TODO == 'kernel-all' }}", wf)
        self.assertIn("TODO: ${{ inputs.TODO == 'defconfig' && 'defconfig' || 'kernel' }}", wf)


if __name__ == "__main__":
    unittest.main()
