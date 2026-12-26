#!/usr/bin/env python3
"""The released zip's filename must not spell out every feature/compat flag it carries (SuSFS, NoDS, Multiple-Managers,
Compat, ...): zip_variant_slug() in functions.sh stands in for $VARIANT in the filename and in BASE_NAME, while the full,
descriptive $VARIANT keeps going into the metadata, the AnyKernel flashing string and the Telegram message untouched."""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def slug(variant, ksu):
    script = f'source "{ROOT}/functions.sh"\nVARIANT="{variant}"\nKSU="{ksu}"\nzip_variant_slug\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout.strip()


class ZipVariantSlug(unittest.TestCase):
    def test_the_slug_never_contains_the_feature_names_the_zip_name_used_to_reveal(self):
        variant = "Compat+NoLTO+KernelSU+SuSFS+NoDS+Multiple-Managers"
        s = slug(variant, "KSU")
        for leaked in ("SuSFS", "NoDS", "Multiple-Managers", "Compat", "NoLTO"):
            self.assertNotIn(leaked, s)

    def test_the_slug_is_short(self):
        variant = "Compat+NoLTO+KernelSU-Next+SuSFS+NoDS+Multiple-Managers"
        s = slug(variant, "KSUN")
        self.assertLess(len(s), 12, s)

    def test_the_slug_is_a_safe_zip_filename_fragment(self):
        s = slug("KernelSU+SuSFS", "KSU")
        self.assertRegex(s, r"^[a-z0-9-]+$")

    def test_different_variants_of_the_same_root_get_different_slugs(self):
        plain = slug("KernelSU", "KSU")
        susfs = slug("KernelSU+SuSFS", "KSU")
        multi = slug("KernelSU+SuSFS+Multiple-Managers", "KSU")
        self.assertEqual(len({plain, susfs, multi}), 3)

    def test_the_same_variant_always_gets_the_same_slug(self):
        self.assertEqual(slug("KernelSU+SuSFS", "KSU"), slug("KernelSU+SuSFS", "KSU"))

    def test_the_root_manager_is_still_recognisable_in_the_slug(self):
        cases = {"KSU": "ksu", "BSU": "bsu", "KSUN": "ksun", "SKSU": "sksu", "KOWSU": "kowsu",
                 "RKSU": "rksu", "MAMBO": "mambo", "MIDORI": "midori", "FINA": "fina"}
        for ksu, code in cases.items():
            self.assertTrue(slug(ksu, ksu).startswith(code + "-"), (ksu, slug(ksu, ksu)))
        self.assertTrue(slug("Vanilla", "no").startswith("van-"))
        self.assertTrue(slug("Vanilla+NoLTO", "vnlto").startswith("vnl-"))

    def test_the_zip_filename_regex_still_parses_the_new_short_variant(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("telegram_release", ROOT / ".github" / "scripts" / "telegram_release.py")
        import os
        os.environ.setdefault("BOT_TOKEN", "x")
        os.environ.setdefault("CHAT_ID", "1")
        tg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tg)
        name = f"GKI67-{slug('KernelSU+SuSFS', 'KSU')}-v26.12.26-r2-6.1.196.zip"
        m = tg.ZIP.match(name)
        self.assertIsNotNone(m, name)
        self.assertEqual((m.group(1), m.group(4)), ("GKI67", "6.1.196"))


if __name__ == "__main__":
    unittest.main()
