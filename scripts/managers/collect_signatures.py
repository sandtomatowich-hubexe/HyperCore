#!/usr/bin/env python3
"""Collect the signing certificates of the known root managers for the all-managers build option.

  collect_signatures.py --into FILE [--registry managers.json] [--report FILE] [--only KSU,KSUN,...]

For every manager in managers.json that names an apk_repo, the newest GitHub release that carries an APK is downloaded, the
v2/v3 signing certificate is read (scripts/finasu/extract_manager_cert.py, the same parser the FinaSU integration uses), and an
entry {size, sha256} is added to the manager_signatures[] array of FILE (kernel/manager/manager_hash.h of the KernelSU tree),
unless that hash is already in the file. Nothing is taken from memory: the certificate is whatever the manager's own release is
signed with. A manager whose release cannot be fetched or read is skipped and reported, never guessed.

The report has one line per manager: <code>|<name>|<applied|already|skipped>|<size>|<sha256>|<detail>
Releases come from `gh api` (authenticated in CI), or from MANAGER_RELEASES_JSON, a file mapping repository to a list of APK
paths or URLs, which the tests use.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "finasu"))
from extract_manager_cert import extract_certs  # noqa: E402

ARRAY_END = re.compile(r"^\};\s*$", re.M)


def release_apks(repo):
    """URLs (or paths) of the APKs of the newest release of repo that has any; spoofed builds last."""
    override = os.environ.get("MANAGER_RELEASES_JSON")
    if override:
        return json.loads(Path(override).read_text()).get(repo, [])
    out = subprocess.run(["gh", "api", f"repos/{repo}/releases?per_page=8", "--jq",
                          '[.[] | [.assets[] | select(.name | test("\\\\.apk$"; "i")) | .browser_download_url]] | map(select(length > 0)) | .[0] // []'],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "gh api failed")
    urls = json.loads(out.stdout or "[]")
    return sorted(urls, key=lambda u: ("spoof" in u.lower(), "arm64" not in u.lower()))


def fetch(location, dest):
    if os.path.exists(location):
        return Path(location).read_bytes()
    req = urllib.request.Request(location, headers={"User-Agent": "hypercore-build"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def certificate(repo):
    """(size_hex, sha256, apk location) of the first APK of the newest release whose certificate can be read."""
    errors = []
    for location in release_apks(repo):
        try:
            data = fetch(location, None)
            for der in extract_certs(data):
                return "0x%04x" % len(der), hashlib.sha256(der).hexdigest(), location
            errors.append(f"{location}: no signing block")
        except Exception as e:  # network, zip or parse problems: try the next asset
            errors.append(f"{location}: {e}")
    raise RuntimeError("; ".join(errors) or "the release has no APK")


def add_entries(path, entries):
    """Insert entries before the closing brace of manager_signatures[] and return the new text."""
    text = Path(path).read_text()
    marker = text.find("manager_signatures[]")
    if marker < 0:
        raise RuntimeError(f"{path} has no manager_signatures[] array")
    end = ARRAY_END.search(text, marker)
    if not end:
        raise RuntimeError(f"{path}: the end of manager_signatures[] was not found")
    block = "".join(f'\t// {name}\n\t{{\n\t\t.size = {size},\n\t\t.hash = "{h}",\n\t}},\n' for name, size, h in entries)
    return text[:end.start()] + block + text[end.start():]


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--into", required=True)
    ap.add_argument("--registry", default=str(ROOT / "data" / "managers.json"))
    ap.add_argument("--report")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv[1:])
    reg = json.loads(Path(a.registry).read_text())["managers"]
    only = {x for x in a.only.split(",") if x}
    existing = Path(a.into).read_text()
    lines, entries, seen = [], [], set()
    for code, m in reg.items():
        if only and code not in only:
            continue
        repos = m.get("apk_repo") or []
        repos = [repos] if isinstance(repos, str) else list(repos)
        if not repos:
            lines.append(f"{code}|{m['name']}|skipped|||no apk_repo in managers.json")
            continue
        for repo in repos:
            label = m["name"] if len(repos) == 1 else f"{m['name']} ({repo})"
            try:
                size, h, where = certificate(repo)
            except Exception as e:
                lines.append(f"{code}|{label}|skipped|||{str(e)[:200]}")
                continue
            if h in existing or h in seen:
                lines.append(f"{code}|{label}|already|{size}|{h}|{where}")
                continue
            seen.add(h)
            entries.append((label, size, h))
            lines.append(f"{code}|{label}|applied|{size}|{h}|{where}")
    if entries:
        Path(a.into).write_text(add_entries(a.into, entries))
    if a.report:
        Path(a.report).write_text("\n".join(lines) + "\n")
    print("\n".join(l.split("|")[2] + " " + l.split("|")[1] for l in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
