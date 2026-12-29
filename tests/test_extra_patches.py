import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ExtraPatches(unittest.TestCase):
    def test_every_patch_is_found_although_kernel_patches_points_elsewhere(self):
        script = r'''
set -euo pipefail
export WORKDIR="$2" KERNEL_PATCHES="$2/kernel-patches" KSRC="$2" KERNEL_VERSION=6.1 KERNEL_BRANCH=android14-6.1-lts EXTRA_PATCHES=all
source <(sed -n '/^extra_wanted()/,$p' "$1/functions-extra.sh")
kernel_version_eq() { [ "$1" = "$2" ]; }
warning() { echo "WARN $*"; }
patch_failure_report() { :; }
patch_applies() { [ -f "$1" ] || { echo "MISSING $1"; return 1; }; }
apply_optional_patch_file() { :; }
echo bbrv3.patch > "$2/optional-skipped-patches.txt"
apply_extra_patches
echo "count=$(wc -l < "$2/extra-patches.txt") bbr=${BBRV3_VERSION:-} skipped=$(cat "$2/optional-skipped-patches.txt")"
'''
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "patches").symlink_to(ROOT / "patches")
            out = subprocess.run(["bash", "-c", script, "x", str(ROOT), tmp], capture_output=True, text=True, check=True).stdout
        self.assertNotIn("MISSING", out)
        self.assertIn("count=10 bbr=workbench backport skipped=", out.strip())
        self.assertTrue(out.strip().endswith("skipped="))


if __name__ == "__main__":
    unittest.main()
