#!/usr/bin/env python3
"""Compare a build's Module.symvers with the checksums stock drivers expect. Exit 1 on any difference.
Symbols the build does not list are ignored: drivers export many of them to each other."""
import sys


def checksums(path):
    out = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) >= 2 and parts[0].startswith("0x"):
                out[parts[1]] = int(parts[0], 16)
    return out


def main(reference, built):
    want, have = checksums(reference), checksums(built)
    common = want.keys() & have.keys()
    bad = sorted(s for s in common if want[s] != have[s])
    print(f"KMI: {len(common) - len(bad)} of {len(common)} symbols match, {len(bad)} differ")
    for symbol in bad[:40]:
        print(f"  {symbol}: stock 0x{want[symbol]:08x}, this build 0x{have[symbol]:08x}")
    # nothing in common means the file is not what we think it is; never call that a pass
    return 1 if bad or "module_layout" not in common else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
