#!/usr/bin/env python3
"""Kernel build timestamp policy (HC-REQ-BUILD-TIMESTAMP-001).

  build_timestamp.py validate                          the policy (build-timestamp.json plus the variables) is valid
  build_timestamp.py plan --repo DIR --out FILE        resolve the policy, print the effective KBUILD_BUILD_TIMESTAMP
  build_timestamp.py verify --plan FILE [--image F] [--generated DIR]
                                                       compare the plan with what the built kernel reports

Policies: reproducible (a fixed time), source-derived (the commit time of the kernel source, with its revision), build-time
(the runner clock, read once while planning). The effective value is written in UTC in the format of `date` ("kbuild-date"),
for example "Thu Nov 26 01:33:39 UTC 2026".

Precedence, highest first: the variables HYPERCORE_TIMESTAMP_POLICY and HYPERCORE_TIMESTAMP, then build-timestamp.json. There is
no other source: an invalid or unresolvable policy is an error, never a silent substitute, and the current time is only used
by the build-time policy, which has to be selected explicitly.

Planning needs no compiler. verify reads the kernel image after the build and reports one of: verified, mismatch (exit 1),
unavailable (nothing to inspect).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

CONFIG = Path(os.environ.get("BUILD_TIMESTAMP_CONFIG") or Path(__file__).resolve().parents[1] / "data" / "build-timestamp.json")
POLICIES = ("reproducible", "source-derived", "build-time")
SOURCES = {"reproducible": "config-fixed", "source-derived": "kernel-source-head", "build-time": "runner-clock"}
ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class PolicyError(Exception):
    pass


def kbuild_date(epoch):
    """`date` output in the C locale and UTC: 'Thu Nov 26 01:33:39 UTC 2026' (the day is padded with a space)."""
    d = datetime.fromtimestamp(epoch, timezone.utc)
    return f"{DAYS[d.weekday()]} {MONTHS[d.month - 1]} {d.day:2d} {d:%H:%M:%S} UTC {d:%Y}"


def parse_iso(value, where):
    if not isinstance(value, str) or not ISO_UTC.match(value):
        raise PolicyError(f"{where} must be a UTC time written like 2026-11-26T01:33:39Z, got {value!r}")
    try:
        return int(datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
    except ValueError as e:
        raise PolicyError(f"{where} is not a real time: {e}")


def load_config(path=None):
    p = Path(path or CONFIG)
    try:
        return json.loads(p.read_text())
    except OSError:
        raise PolicyError(f"{p.name} is missing; it holds the timestamp policy")
    except ValueError as e:
        raise PolicyError(f"{p.name} is not valid JSON: {e}")


def configured(cfg, env):
    """Validate the configuration and the variables, and return the policy settings with where each came from.
    Raises PolicyError with the first problem."""
    if cfg.get("schema") != 1:
        raise PolicyError("build-timestamp.json: schema must be 1")
    out = cfg.get("output") or {}
    if out.get("timezone") != "UTC":
        raise PolicyError(f"build-timestamp.json: output.timezone must be UTC (the only supported zone), got {out.get('timezone')!r}")
    if out.get("format") != "kbuild-date":
        raise PolicyError(f"build-timestamp.json: output.format must be kbuild-date (the only supported format), got {out.get('format')!r}")
    policy, origin = cfg.get("policy"), "build-timestamp.json"
    var_policy = (env.get("HYPERCORE_TIMESTAMP_POLICY") or "").strip()
    if var_policy:
        policy, origin = var_policy, "variable HYPERCORE_TIMESTAMP_POLICY"
    if policy not in POLICIES:
        raise PolicyError(f"unknown timestamp policy {policy!r} (from {origin}); supported: {', '.join(POLICIES)}")
    fixed, fixed_origin = (cfg.get("reproducible") or {}).get("timestamp"), "build-timestamp.json"
    var_fixed = (env.get("HYPERCORE_TIMESTAMP") or "").strip()
    if var_fixed:
        if policy != "reproducible":
            raise PolicyError(f"HYPERCORE_TIMESTAMP is set, but the policy is {policy}; it is only used by the reproducible policy")
        fixed, fixed_origin = var_fixed, "variable HYPERCORE_TIMESTAMP"
    if policy == "reproducible":
        parse_iso(fixed, f"the reproducible timestamp (from {fixed_origin})")
    elif policy == "build-time" and (cfg.get("build_time") or {}).get("source") != "runner-clock":
        raise PolicyError("build-timestamp.json: build_time.source must be runner-clock (the only supported clock)")
    elif policy == "source-derived" and (cfg.get("source_derived") or {}).get("source") != "kernel-source-head":
        raise PolicyError("build-timestamp.json: source_derived.source must be kernel-source-head (the only supported source)")
    return {"policy": policy, "policy_from": origin, "fixed": fixed, "fixed_from": fixed_origin}


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise PolicyError(f"git {' '.join(args)} failed in {repo}: {r.stderr.strip() or 'no output'}")
    return r.stdout.strip()


def plan(cfg, env, repo=None, now=None):
    """Resolve the policy to a record: configured policy, selected source, resolved value, effective KBUILD_BUILD_TIMESTAMP,
    format and zone, and the source revision when there is one. Nothing is verified yet."""
    c = configured(cfg, env)
    policy, revision = c["policy"], ""
    if policy == "reproducible":
        epoch = parse_iso(c["fixed"], "the reproducible timestamp")
    elif policy == "source-derived":
        if not repo:
            raise PolicyError("the source-derived policy needs the kernel source directory")
        if not Path(repo).is_dir():
            raise PolicyError(f"the kernel source directory {repo} does not exist")
        revision = git(repo, "rev-parse", "HEAD")
        raw = git(repo, "log", "-1", "--format=%ct")
        if not raw.isdigit():
            raise PolicyError(f"the commit time of {revision} could not be read")
        epoch = int(raw)
    else:
        epoch = int(time.time() if now is None else now)
    return {
        "schema": 1,
        "configured_policy": policy,
        "policy_from": c["policy_from"],
        "selected_source": SOURCES[policy],
        "source_revision": revision,
        "resolved_epoch": epoch,
        "resolved_utc": datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "effective_kbuild_build_timestamp": kbuild_date(epoch),
        "format": "kbuild-date",
        "timezone": "UTC",
        "verification": {"state": "not_verified"},
    }


BANNER = re.compile(rb"Linux version [^\n\x00]*")


def observed(image=None, generated=None):
    """What the built kernel itself says: the version line inside the image, else UTS_VERSION from the generated headers."""
    if image and Path(image).is_file():
        m = BANNER.search(Path(image).read_bytes())
        if m:
            return "kernel image", m.group(0).decode("utf-8", "replace")
    for name in ("utsversion.h", "compile.h"):
        f = Path(generated or "") / name
        if generated and f.is_file():
            m = re.search(r'#define UTS_VERSION "([^"]*)"', f.read_text(errors="replace"))
            if m:
                return f"include/generated/{name}", m.group(1)
    return None, ""


def verify(record, image=None, generated=None):
    """Record in the plan whether the effective timestamp is what the kernel reports. Returns the new state."""
    where, text = observed(image, generated)
    eff = record["effective_kbuild_build_timestamp"]
    if where is None:
        record["verification"] = {"state": "unavailable", "reason": "no kernel image or generated header to inspect"}
    elif eff in text:
        record["verification"] = {"state": "verified", "found_in": where, "observed": text[:200]}
    else:
        record["verification"] = {"state": "mismatch", "found_in": where, "observed": text[:200],
                                  "expected": eff}
    return record["verification"]["state"]


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    p = sub.add_parser("plan")
    p.add_argument("--repo")
    p.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--plan", required=True)
    v.add_argument("--image")
    v.add_argument("--generated")
    a = ap.parse_args(argv[1:])
    try:
        if a.cmd == "validate":
            c = configured(load_config(), os.environ)
            print(f"OK: timestamp policy {c['policy']} (from {c['policy_from']})")
            return 0
        if a.cmd == "plan":
            rec = plan(load_config(), os.environ, a.repo)
            Path(a.out).write_text(json.dumps(rec, indent=2) + "\n")
            print(rec["effective_kbuild_build_timestamp"])
            return 0
        rec = json.loads(Path(a.plan).read_text())
        state = verify(rec, a.image, a.generated)
        Path(a.plan).write_text(json.dumps(rec, indent=2) + "\n")
        print(f"{state}: {rec['verification'].get('observed', rec['verification'].get('reason', ''))}")
        return 1 if state == "mismatch" else 0
    except PolicyError as e:
        print(f"::error::timestamp policy: {e}" if os.environ.get("GITHUB_ACTIONS") else f"timestamp policy: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
