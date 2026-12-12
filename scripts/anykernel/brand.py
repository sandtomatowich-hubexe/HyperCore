#!/usr/bin/env python3
"""Give the AnyKernel3 installer the HyperCore identity.

  brand.py --dir DIR --banner FILE [--version-line TEXT] [--report FILE]

AnyKernel3 prints the files `banner` and `version` from the root of the installer before it starts. This writes the HyperCore
banner as `banner` (and a version line as `version` when that file exists), and then looks for what is left of the template's
previous project name (ahmed-alnassif, Ahmed Al-Nassif, GKID) in the files the installer shows: anykernel.sh, banner, version and
META-INF. In anykernel.sh, a block of consecutive ui_print / echo lines that names it is removed whole (a banner is such a block);
anything else is only reported. The report says what was done and what is left, so a leftover is visible, not silent.
"""
import argparse
import json
import re
import sys
from pathlib import Path

FORBIDDEN = re.compile(r"ahmed[-_ ]?al[-_ ]?nassif|ahmed-alnassif|\bgkid\b|gkid[-_]", re.I)
PRINT = re.compile(r"^\s*(ui_print|echo|print)\b")


def printed_blocks(lines):
    """Index ranges (start, end) of runs of print lines, blank lines inside a run included."""
    runs, i = [], 0
    while i < len(lines):
        if PRINT.match(lines[i]):
            j = i
            while j + 1 < len(lines) and (PRINT.match(lines[j + 1]) or (not lines[j + 1].strip() and j + 2 < len(lines) and PRINT.match(lines[j + 2]))):
                j += 1
            runs.append((i, j))
            i = j + 1
        else:
            i += 1
    return runs


def clean_script(path):
    """Remove print blocks that name the old project. Returns (blocks removed, new text)."""
    lines = path.read_text(errors="replace").split("\n")
    drop, removed = set(), 0
    for start, end in printed_blocks(lines):
        if any(FORBIDDEN.search(lines[k]) for k in range(start, end + 1)):
            drop.update(range(start, end + 1))
            removed += 1
    return removed, "\n".join(l for k, l in enumerate(lines) if k not in drop)


def leftovers(root, names):
    found = []
    for name in names:
        for p in ([root / name] if "/" not in name and "*" not in name else sorted(root.glob(name))):
            if not p.is_file():
                continue
            try:
                text = p.read_text()
            except (UnicodeDecodeError, OSError):
                continue  # a binary
            for n, line in enumerate(text.splitlines(), 1):
                if FORBIDDEN.search(line):
                    found.append({"file": str(p.relative_to(root)), "line": n, "text": line.strip()[:120]})
    return found


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--banner", required=True)
    ap.add_argument("--version-line", default="")
    ap.add_argument("--report")
    a = ap.parse_args(argv[1:])
    root = Path(a.dir)
    report = {"banner": "not_written", "version_file": "absent", "removed_print_blocks": 0, "leftover": []}
    root.mkdir(parents=True, exist_ok=True)
    (root / "banner").write_text(Path(a.banner).read_text())
    report["banner"] = "written"
    if (root / "version").is_file() and a.version_line:
        (root / "version").write_text(a.version_line.rstrip("\n") + "\n")
        report["version_file"] = "rewritten"
    script = root / "anykernel.sh"
    if script.is_file():
        removed, text = clean_script(script)
        if removed:
            script.write_text(text)
        report["removed_print_blocks"] = removed
    report["leftover"] = leftovers(root, ["anykernel.sh", "banner", "version", "META-INF/**/*"])
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=2) + "\n")
    print(f"banner written, {report['removed_print_blocks']} print block(s) removed, {len(report['leftover'])} mention(s) left")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
