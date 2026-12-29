import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "managers", "all_managers.py")
SHA = "a" * 64
HEADER = f'+{{ .size = 0x100, .hash = "{SHA}" }},\n'

FINASU = """static apk_sign_key_t apk_sign_keys[] = {
    { 0x1, "aa", APK_SIGN_FLAG_TRUSTED, "FinaSU" },
#if (KSU_PRESET_MANAGER_MASK & 0x01)
    { 0x2, "bb", 0, "KernelSU" },
#endif
};
#else
static apk_sign_key_t apk_sign_keys[] = {
    { EXPECTED_SIZE, EXPECTED_HASH, APK_SIGN_FLAG_TRUSTED, "KernelSU" },
};
#endif
"""


def patch(files):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = os.path.join(tmp, "kernel", name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)
        header = os.path.join(tmp, "managers.patch")
        with open(header, "w") as f:
            f.write(HEADER)
        run = subprocess.run([sys.executable, SCRIPT, tmp, header], capture_output=True, text=True)
        out = {}
        for name in files:
            with open(os.path.join(tmp, "kernel", name)) as f:
                out[name] = f.read()
        return run, out


class AllManagers(unittest.TestCase):
    def test_finasu_keys_are_added_as_trusted(self):
        run, out = patch({"manager/apk_sign.c": FINASU})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        text = out["manager/apk_sign.c"]
        self.assertEqual(text.count(SHA), 2)
        self.assertIn('"bb", APK_SIGN_FLAG_TRUSTED, "KernelSU"', text)

    def test_ksun_kbuild_list(self):
        run, out = patch({
            "manager/apk_sign.c": "#ifdef KSU_NEXT_MANAGER_LIST\n#endif\n",
            "Kbuild": "KSU_NEXT_MANAGER_LIST := 0x1:bb\n",
        })
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn(f"0x100:{SHA}", out["Kbuild"])


if __name__ == "__main__":
    unittest.main()
