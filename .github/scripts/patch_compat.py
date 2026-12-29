#!/usr/bin/env python3
"""Check a patch against patch-compat.json for the kernel being built.

  patch_compat.py check <patch file name> <Linux version>     prints "<status>|<detail>"

Status:
  incompatible  the kernel is outside the range the patch was written for (kernel_min / kernel_below / kernel_max)
  verified      this exact Linux version is recorded in verified_versions (confirmed by a real build)
  unverified    the patch is listed, but not recorded as verified for this Linux version
  unlisted      the patch is not in the manifest

The manifest never makes a patch apply: build.sh still dry-runs every patch against the real source tree first. It only
refuses a patch outside its declared range and says how much is known about the rest.
"""
import json
import os
import sys
from pathlib import Path

MANIFEST = Path(os.environ.get("PATCH_COMPAT_FILE") or Path(__file__).resolve().parents[2] / "data" / "patch-compat.json")


def line_of(version):
    parts = (version or "").split(".")
    try:
        return int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return None


def check(name, version, manifest=None):
    try:
        data = manifest if manifest is not None else json.loads(MANIFEST.read_text())
    except (OSError, ValueError):
        return "unlisted", "no readable patch-compat.json"
    entry = (data.get("patches") or {}).get(name)
    if entry is None:
        return "unlisted", "not in patch-compat.json"
    line = line_of(version)
    if line is None:
        return "unverified", "kernel version unknown"
    shown = f"{line[0]}.{line[1]}"
    for key, bad in (("kernel_min", lambda lim: line < lim), ("kernel_below", lambda lim: line >= lim),
                     ("kernel_max", lambda lim: line > lim)):
        if entry.get(key):
            lim = line_of(entry[key])
            if lim and bad(lim):
                word = {"kernel_min": "at least", "kernel_below": "below", "kernel_max": "at most"}[key]
                return "incompatible", f"written for kernels {word} {entry[key]}, this is {version}"
    if version in (entry.get("verified_versions") or []):
        return "verified", ""
    return "unverified", f"not recorded as verified for Linux {version} (baseline: {entry.get('target_baseline', 'not verified')})"


def main(argv):
    if len(argv) != 4 or argv[1] != "check":
        print(__doc__)
        return 2
    status, detail = check(argv[2], argv[3])
    print(f"{status}|{detail}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
