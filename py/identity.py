#!/usr/bin/env python3
"""The identity of a HyperCore kernel (build-identity.json).

  identity.py validate
  identity.py resolve --linux 6.1.193 --kmi android14-6.1 --kmi-generation 11 [--device duchamp] --out FILE
  identity.py banner --record FILE --timestamp "Thu Nov 26 01:33:39 UTC 2026" [--build-number 1]
  identity.py driver-name --record FILE --tag v4.2.0-rc3
  identity.py verify --record FILE --image Image

resolve prints shell assignments (IDENT_*) and writes the record. banner prints the text the installer shows. verify compares
the record with the version line inside the built kernel image.
"""
import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

CONFIG = Path(os.environ.get("BUILD_IDENTITY_CONFIG") or Path(__file__).resolve().parents[1] / "data" / "build-identity.json")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
FIELDS = {"{android}", "{kmi_generation}", "{brand}", "{tag}"}
# "HYPERCORE" in the figlet "small" font, four rows, 48 columns wide
ART = (
    " _  _ __   __ ___  ___ ___   ___  ___  ___  ___",
    "| || |\\ \\ / /| _ \\| __| _ \\ / __|/ _ \\| _ \\| __|",
    "| __ | \\ V / |  _/| _||   /| (__| (_) |   /| _|",
    "|_||_|  |_|  |_|  |___|_|_\\ \\___|\\___/|_|_\\|___|",
)
WIDTH = max(len(line) for line in ART)
RULE = "-" * WIDTH


class IdentityError(Exception):
    pass


def load(path=None):
    p = Path(path or CONFIG)
    try:
        return json.loads(p.read_text())
    except OSError:
        raise IdentityError(f"{p.name} is missing")
    except ValueError as e:
        raise IdentityError(f"{p.name} is not valid JSON: {e}")


def configured(cfg, env):
    """Validate the file and the variables; return the effective fields."""
    if cfg.get("schema") != 1:
        raise IdentityError("build-identity.json: schema must be 1")
    out = {}
    for key, var in (("brand", "HYPERCORE_BRAND"), ("build_user", "HYPERCORE_BUILD_USER"), ("build_host", "HYPERCORE_BUILD_HOST")):
        value = (env.get(var) or "").strip() or cfg.get(key)
        if not isinstance(value, str) or not NAME.match(value):
            raise IdentityError(f"{key} must be letters, digits, '.', '_' or '-' (1 to 64 characters), got {value!r}"
                                f"{' (from variable ' + var + ')' if (env.get(var) or '').strip() else ''}")
        out[key] = value
    for key in ("release_format", "driver_name_format"):
        fmt = cfg.get(key)
        if not isinstance(fmt, str) or not fmt:
            raise IdentityError(f"{key} is missing")
        unknown = set(re.findall(r"\{[^}]*\}", fmt)) - FIELDS
        if unknown:
            raise IdentityError(f"{key} uses unknown fields {sorted(unknown)}; allowed: {sorted(FIELDS)}")
        out[key] = fmt
    if "{brand}" not in out["release_format"]:
        raise IdentityError("release_format must contain {brand}")
    tagline = cfg.get("tagline", "")
    if not isinstance(tagline, str) or len(tagline) > 60 or any(c in tagline for c in "\"'`$\\"):
        raise IdentityError("tagline must be plain text of at most 60 characters")
    out["tagline"] = tagline
    gen = (env.get("HYPERCORE_KMI_GENERATION") or "").strip()
    if gen and not gen.isdigit():
        raise IdentityError(f"HYPERCORE_KMI_GENERATION must be a number, got {gen!r}")
    out["kmi_generation_override"] = gen
    default = str(cfg.get("kmi_generation_default", "")).strip()
    if default and not default.isdigit():
        raise IdentityError(f"kmi_generation_default must be a number or empty, got {default!r}")
    out["kmi_generation_default"] = default
    url = (env.get("HYPERCORE_COMMUNITY_URL") or "").strip() or str(cfg.get("community_url", "")).strip()
    if url and not re.match(r"^https://[A-Za-z0-9._~:/?#@!$&()*+,;=%-]+$", url):
        raise IdentityError(f"community_url must be an https link without quotes or spaces, got {url!r}")
    out["community_url"] = url
    return out


def fill(fmt, **values):
    text = fmt
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    # a field that has no value takes its separator with it: android14--HyperCore -> android14-HyperCore
    return re.sub(r"-{2,}", "-", text).strip("-")


def resolve(cfg, env, linux, kmi, kmi_generation="", device=""):
    c = configured(cfg, env)
    if not device:
        try:  # the registry's default device, the same one the source gate uses
            device = json.loads((Path(__file__).resolve().parents[1] / "data" / "sources.json").read_text()).get("default_device", "")
        except (OSError, ValueError):
            device = ""
    m = re.match(r"^(android\d+)", kmi or "")
    if not m:
        raise IdentityError(f"the kernel's KMI name {kmi!r} does not start with androidNN")
    # precedence: the variable, then what the kernel source says, then the file's default (the value the requirement states)
    from_source = kmi_generation if str(kmi_generation).isdigit() else ""
    generation = c["kmi_generation_override"] or from_source or c["kmi_generation_default"]
    suffix = fill(c["release_format"], android=m.group(1), kmi_generation=generation, brand=c["brand"])
    if not re.match(r"^[A-Za-z0-9._-]+$", suffix):
        raise IdentityError(f"the kernel release suffix {suffix!r} has characters a kernel release cannot hold")
    return {
        "schema": 1, "brand": c["brand"], "tagline": c["tagline"], "build_user": c["build_user"], "build_host": c["build_host"],
        "device": (device or "").upper(), "linux_version": linux, "release_suffix": suffix,
        "kernel_release": f"{linux}-{suffix}", "kmi_generation": generation,
        "kmi_generation_source": ("variable HYPERCORE_KMI_GENERATION" if c["kmi_generation_override"] else
                                  "kernel source" if from_source else "build-identity.json" if generation else "not found"),
        "community_line": community_line(c["community_url"], env.get("GITHUB_REPOSITORY", "")),
        "driver_name_format": c["driver_name_format"],
        "verification": {"release": "not_verified", "driver_name": "not_verified"},
    }


def community_line(url, repository):
    """The line that replaces the previous maintainer's link in the installer: the configured community link, else this
    repository, else nothing."""
    if url:
        return f"Telegram: {url}" if "t.me/" in url else f"Community: {url}"
    return f"GitHub: https://github.com/{repository}" if re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", repository or "") else ""


def driver_name(rec, tag):
    return fill(rec["driver_name_format"], tag=tag or "", brand=rec["brand"])


def banner(rec, timestamp, build_number="1"):
    lines = list(ART) + ["", " " * ((WIDTH - len(rec["tagline"])) // 2) + rec["tagline"], "", RULE,
                         f"  Kernel  : {rec['kernel_release']}",
                         f"  Device  : {rec['device'] or 'UNKNOWN'}",
                         f"  Builder : {rec['build_user']} @ {rec['build_host']}",
                         RULE, "", f"#{build_number} {timestamp}"]
    return "\n".join(lines) + "\n"


VERSION_LINE = re.compile(rb"Linux version [^\n\x00]*")


def verify(rec, image):
    """Compare the record with the kernel's own version line: release and driver name (when one was set)."""
    p = Path(image)
    if not p.is_file():
        rec["verification"] = {"release": "unavailable", "driver_name": "unavailable"}
        return rec["verification"]
    data = p.read_bytes()
    m = VERSION_LINE.search(data)
    if not m:
        rec["verification"]["release"] = "unavailable"
    else:
        rec["verification"]["release"] = "verified" if f"Linux version {rec['kernel_release']} " in m.group(0).decode("utf-8", "replace") + " " else "mismatch"
        rec["verification"]["observed"] = m.group(0).decode("utf-8", "replace")[:160]
    name = rec.get("driver_name_applied")
    if name:
        rec["verification"]["driver_name"] = "verified" if name.encode() in data else "not_found"
    else:
        rec["verification"]["driver_name"] = "not_applied"
    return rec["verification"]


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    r = sub.add_parser("resolve")
    r.add_argument("--linux", required=True)
    r.add_argument("--kmi", required=True)
    r.add_argument("--kmi-generation", default="")
    r.add_argument("--device", default="")
    r.add_argument("--out", required=True)
    b = sub.add_parser("banner")
    b.add_argument("--record", required=True)
    b.add_argument("--timestamp", required=True)
    b.add_argument("--build-number", default="1")
    d = sub.add_parser("driver-name")
    d.add_argument("--record", required=True)
    d.add_argument("--tag", default="")
    v = sub.add_parser("verify")
    v.add_argument("--record", required=True)
    v.add_argument("--image", required=True)
    a = ap.parse_args(argv[1:])
    try:
        if a.cmd == "validate":
            c = configured(load(), os.environ)
            print(f"OK: {c['brand']}, builder {c['build_user']} @ {c['build_host']}")
            return 0
        if a.cmd == "resolve":
            rec = resolve(load(), os.environ, a.linux, a.kmi, a.kmi_generation, a.device)
            Path(a.out).write_text(json.dumps(rec, indent=2) + "\n")
            for k in ("brand", "build_user", "build_host", "device", "release_suffix", "kernel_release", "kmi_generation_source", "community_line"):
                print(f"IDENT_{k.upper()}={shlex.quote(rec[k])}")
            return 0
        rec = json.loads(Path(a.record).read_text())
        if a.cmd == "banner":
            sys.stdout.write(banner(rec, a.timestamp, a.build_number))
            return 0
        if a.cmd == "driver-name":
            print(driver_name(rec, a.tag))
            return 0
        res = verify(rec, a.image)
        Path(a.record).write_text(json.dumps(rec, indent=2) + "\n")
        print(f"release {res['release']}, driver name {res['driver_name']}")
        return 0
    except IdentityError as e:
        print(f"::error::identity: {e}" if os.environ.get("GITHUB_ACTIONS") else f"identity: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
