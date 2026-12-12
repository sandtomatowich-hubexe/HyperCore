#!/usr/bin/env python3
"""Give the AnyKernel3 installer the HyperCore identity.

  brand.py --dir DIR --banner FILE --brand NAME [--community LINE] [--version-line TEXT] [--report FILE]

AnyKernel3 prints the files `banner` and `version` from the root of the installer before it starts. This writes the HyperCore
banner as `banner` (and a version line as `version` when that file exists). In anykernel.sh, the blocks of consecutive print lines
(ui_print / echo) that name the template's previous project (ahmed-alnassif, Ahmed Al-Nassif, GKID) are rewritten line by line:
the project's name becomes the brand (so "GKID Supported: $kernel_supported" keeps working as a status line); a line about the
previous maintainer (a link, a handle) becomes the community line given by --community, or is dropped together with its lead-in
line ("...if you need help:") when there is none. Then the files the installer shows (anykernel.sh, banner, version, META-INF) are
searched again and every mention that is left is reported, so a leftover is visible, not silent.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SYMBOLS = re.compile("[\u2600-\u27BF\U0001F300-\U0001FAFF\uFE0F]+")  # emoji and dingbats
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


def rewrite_block(lines, brand, community):
    """Rewrite one block of print lines. Returns (new lines, number of lines changed or dropped)."""
    out, changed = [], 0
    for line in lines:
        if re.search(r"ahmed|alnassif", line, re.I):
            changed += 1
            if community:
                out.append(re.sub(r'"[^"]*"\s*;?\s*$', '"' + community + '"', line) if '"' in line else line)
            else:
                while out and out[-1].rstrip().rstrip('"\'').endswith(":"):  # the lead-in of a link that is gone
                    out.pop()
        elif FORBIDDEN.search(line):
            changed += 1
            # the old project's name becomes the brand; an emoji that decorated the old sentence goes with it
            out.append(re.sub(r"\s*" + SYMBOLS.pattern, "", FORBIDDEN.sub(brand, line)))
        else:
            out.append(line)
    return out, changed


def clean_script(path, brand, community):
    """Rewrite print blocks that name the old project. Returns (blocks rewritten, new text)."""
    lines = path.read_text(errors="replace").split("\n")
    result, last, rewritten = [], 0, 0
    for start, end in printed_blocks(lines):
        block = lines[start:end + 1]
        if not any(FORBIDDEN.search(l) for l in block):
            continue
        new, changed = rewrite_block(block, brand, community)
        result += lines[last:start] + new
        last = end + 1
        rewritten += 1
    result += lines[last:]
    return rewritten, "\n".join(result)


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
    ap.add_argument("--brand", required=True)
    ap.add_argument("--community", default="")
    ap.add_argument("--version-line", default="")
    ap.add_argument("--report")
    a = ap.parse_args(argv[1:])
    root = Path(a.dir)
    report = {"banner": "not_written", "version_file": "absent", "rewritten_print_blocks": 0, "leftover": []}
    root.mkdir(parents=True, exist_ok=True)
    (root / "banner").write_text(Path(a.banner).read_text())
    report["banner"] = "written"
    if (root / "version").is_file() and a.version_line:
        (root / "version").write_text(a.version_line.rstrip("\n") + "\n")
        report["version_file"] = "rewritten"
    script = root / "anykernel.sh"
    if script.is_file():
        rewritten, text = clean_script(script, a.brand, a.community)
        if rewritten:
            script.write_text(text)
        report["rewritten_print_blocks"] = rewritten
    report["leftover"] = leftovers(root, ["anykernel.sh", "banner", "version", "META-INF/**/*"])
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=2) + "\n")
    print(f"banner written, {report['rewritten_print_blocks']} print block(s) rewritten, {len(report['leftover'])} mention(s) left")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
