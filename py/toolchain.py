#!/usr/bin/env python3
"""The compiler choices of the TOOLCHAIN workflow input (toolchains.json).

  toolchain.py validate                      the registry is well formed (CI)
  toolchain.py check <id> <line> [<line>..]  every listed kernel line has this toolchain; exit 1 with one line per problem
  toolchain.py resolve <id> <line>           key=value lines for build.sh: id, label, kind, version, url, ref, clang

An empty <id> means the registry default. Nothing here downloads anything.
"""
import json
import os
import sys
from pathlib import Path

REGISTRY = Path(os.environ.get("TOOLCHAIN_REGISTRY") or Path(__file__).resolve().parents[1] / "data" / "toolchains.json")
KINDS = ("antman", "aosp", "tarball", "link-file", "kleaf")


def load(path=None):
    return json.loads(Path(path or REGISTRY).read_text())


def problems(reg):
    out = []
    if reg.get("schema") != 1:
        out.append("schema must be 1")
    tcs = reg.get("toolchains")
    if not isinstance(tcs, dict) or not tcs:
        return out + ["toolchains must be a non-empty object"]
    if reg.get("default") not in tcs:
        out.append(f"default '{reg.get('default')}' is not a listed toolchain")
    for tid, tc in tcs.items():
        if not tc.get("label"):
            out.append(f"{tid}: label is missing")
        kind = tc.get("kind")
        if kind not in KINDS:
            out.append(f"{tid}: kind must be one of {', '.join(KINDS)}")
        elif kind in ("aosp", "kleaf"):
            tpl = tc.get("url_template", "")
            if not tpl.startswith("https://") or "{clang}" not in tpl or "{ref}" not in tpl:
                out.append(f"{tid}: url_template must be an https URL containing {{ref}} and {{clang}}")
            for line, e in (tc.get("lines") or {}).items():
                for key in ("clang", "version", "ref"):
                    if not e.get(key):
                        out.append(f"{tid}.lines.{line}: {key} is missing")
                if e.get("ref") and not (e["ref"].startswith("refs/tags/") or len(e["ref"]) == 40):
                    out.append(f"{tid}.lines.{line}: ref must be an immutable tag (refs/tags/...) or a full commit SHA")
            if not tc.get("lines"):
                out.append(f"{tid}: lines must list at least one kernel line")
        elif kind in ("tarball", "link-file"):
            if not str(tc.get("url", "")).startswith(("https://", "file://")):
                out.append(f"{tid}: url must be an https URL")
    return out


def resolve(reg, tid, line):
    tid = tid or reg["default"]
    tc = (reg.get("toolchains") or {}).get(tid)
    if tc is None:
        raise SystemExit(f"unknown toolchain '{tid}'. Available: {', '.join(reg.get('toolchains', {}))}")
    info = {"id": tid, "label": tc["label"], "kind": tc["kind"], "version": "", "url": "", "ref": "", "clang": ""}
    if tc["kind"] in ("aosp", "kleaf"):
        e = (tc.get("lines") or {}).get(line)
        if e is None:
            raise SystemExit(f"{tc['label']} has no entry for kernel line {line} in toolchains.json "
                             f"(listed: {', '.join(tc.get('lines', {})) or 'none'}). Pick another toolchain or add the entry")
        info.update(version=e["version"], ref=e["ref"], clang=e["clang"],
                    url=tc["url_template"].format(ref=e["ref"], clang=e["clang"]))
    elif tc["kind"] in ("tarball", "link-file"):
        info["url"] = tc["url"]
    return info


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    reg = load()
    if cmd == "validate" and len(argv) == 2:
        bad = problems(reg)
        for b in bad:
            print(f"toolchains.json: {b}")
        if not bad:
            print(f"OK: {len(reg['toolchains'])} toolchains, default {reg['default']}")
        return 1 if bad else 0
    if cmd == "check" and len(argv) >= 4:
        failed = 0
        for line in argv[3:]:
            try:
                resolve(reg, argv[2], line)
            except SystemExit as e:
                print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else str(e))
                failed = 1
        return failed
    if cmd == "resolve" and len(argv) == 4:
        for k, v in resolve(reg, argv[2], argv[3]).items():
            print(f"{k}={v}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
