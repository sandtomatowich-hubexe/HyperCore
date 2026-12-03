#!/usr/bin/env python3
"""Post finished builds to Telegram.

Each kernel zip becomes one rich message (Bot API 10.3): a table with the kernel details, a table with the
feature switches, link buttons for the root solution and the CI run, and the zip itself as a document block.
If Telegram rejects the rich message, the same information is sent as a normal document with an HTML caption.

Environment (set by the workflow):
  BOT_TOKEN, CHAT_ID           required; TOPIC_ID optional (forum topics only)
  BUILD_RESULT                 result of the build matrix: success / failure / cancelled
  RELEASE_URL, RUN_URL, COMMIT_URL, RUN_NUMBER
  ARTIFACT_DIR                 default: release-artifacts (zips plus the <zip>.meta.json files written by build.sh)

Bot uploads are limited to 50 MB per file; bigger zips are skipped with a note.
The token is passed to curl through stdin so it never shows up in a process list.
"""
import glob
import html
import json
import os
import re
import subprocess
import sys
import time

LIMIT = 49 * 1024 * 1024
E = os.environ.get
TOKEN, CHAT, TOPIC = E("BOT_TOKEN", ""), E("CHAT_ID", ""), E("TOPIC_ID", "")
ART = E("ARTIFACT_DIR", "release-artifacts")
ZIP = re.compile(r"^([^-]+)-(.+)-(v\d{2}\.\d{2}\.\d{2}(?:-r\d+)?)-(\d+\.\d+\.\d+)\.zip$")


def call(method, fields, upload=None):
    """POST to the Bot API. Returns (ok, description)."""
    cmd = ["curl", "-sS", "--max-time", "900", "-K", "-"]
    for k, v in fields.items():
        cmd += ["--form-string", f"{k}={v}"]
    if upload:
        cmd += ["-F", f"{upload[0]}=@{upload[1]}"]
    cfg = f'url = "https://api.telegram.org/bot{TOKEN}/{method}"\n'
    out = subprocess.run(cmd, input=cfg, capture_output=True, text=True)
    try:
        res = json.loads(out.stdout)
    except ValueError:
        return False, f"no JSON reply ({out.stderr.strip()[:200]})"
    return bool(res.get("ok")), res.get("description", "")


def common(extra=None):
    f = {"chat_id": CHAT}
    if TOPIC:
        f["message_thread_id"] = TOPIC
    f.update(extra or {})
    return f


def load_meta(zip_path):
    base = os.path.basename(zip_path)
    meta_path = zip_path[:-4] + ".meta.json"
    if os.path.exists(meta_path):
        with open(meta_path) as fh:
            return json.load(fh)
    m = ZIP.match(base)
    return {"zip": base, "variant": m.group(2) if m else base, "linux": m.group(4) if m else "",
            "root": {}, "features": {}}


# ---- rich message pieces -------------------------------------------------------------------------------
def cell(text):
    return {"text": text, "align": "left", "valign": "middle"}


def chip(label, url=None, style=None):
    """A button shown inline in a table cell: a link chip, or a value chip that does nothing when tapped.

    style is the Bot API button colour: "primary" (blue), "success" (green) or "danger" (red). Without one,
    Telegram draws the chip in its plain grey/default look, which is why unstyled chips look flat.
    """
    b = {"text": label}
    if url:
        b["url"] = url
    else:
        b["disabled"] = {}
    if style:
        b["style"] = style
    return {"type": "button", "button": b}


def onoff(v, url=None, label=None):
    """Green "Enable" or red "Disable". With a url the green chip becomes a link to the project."""
    if v:
        return chip(label or "Enable", url, "success")
    return chip("Disable", None, "danger")


# Where each integrated feature comes from, so the chip can link to it (see CREDITS.md)
FEATURE_REPO = {
    "nomount": "maxsteeel/nomount",
    "droidspaces": "ravindu644/Droidspaces-OSS",
    "rekernel": "Sakion-Team/Re-Kernel",
    "ntsync": "WildKernels/kernel_patches",
    "baseband_guard": "vc-teahouse/Baseband-guard",
    "lz4kd": "ShirkNeko/SukiSU_patch",
    "bbrv3": "google/bbr",
}


def feature_chip(meta, key, enabled, shown_when_on="Enable"):
    """A feature switch taken from the variant's own settings. Enabled: green, linking to the project and showing its
    version when the build knew it. Disabled: red."""
    if not enabled:
        return onoff(False)
    ver = (meta.get("feature_versions") or {}).get(key, "")
    repo = (meta.get("feature_repos") or {}).get(key) or FEATURE_REPO.get(key)
    label = (f"{shown_when_on} {ver}" if shown_when_on != "Enable" else ver) if ver else shown_when_on
    return onoff(True, f"https://github.com/{repo}" if repo else None, label or "Enable")


# What the build recorded for a feature it integrates itself (build.sh: record_feature_status):
#   applied        integrated, and the resolved kernel config confirms it
#   skipped        the build tried, and it did not end up integrated
#   not_attempted  not tried for this kernel or variant
FEATURE_STATES = ("applied", "skipped", "not_attempted")


def feature_state(meta, key):
    """The recorded state, or None for metadata written before states were recorded. For those only a skip that
    was recorded (skipped_optional) is known; anything else stays unknown rather than being assumed enabled."""
    state = (meta.get("feature_status") or {}).get(key)
    if state in FEATURE_STATES:
        return state
    if key == "bbrv3" and any("bbrv3" in x for x in meta.get("skipped_optional") or []):
        return "skipped"
    return None


def status_chip(meta, key):
    """Green and linked when applied, red when skipped, plain when not attempted or not known."""
    state = feature_state(meta, key)
    if state == "applied":
        return feature_chip(meta, key, True)
    if state == "skipped":
        return chip("Skipped", None, "danger")
    if state == "not_attempted":
        return chip("Not attempted")
    return chip("Unknown")


def toolchain(raw):
    t = (raw or "").strip()
    t = re.sub(r"git\b", "", t).strip()
    return re.sub(r"(?i)clang", "Clang", t) or "Unknown"


def lto_label(raw):
    return {"thinLTO": "ThinLTO", "fullLTO": "FullLTO", "noneLTO": "NoLTO"}.get(raw, raw or "Unknown")


def root_label(meta):
    r = meta.get("root") or {}
    if not r.get("name"):
        return None, None
    ver = r.get("version") or ""
    cnt = r.get("count") or ""
    label = r["name"] + (f" {ver}" if ver else "") + (f" ({cnt})" if cnt else "")
    if meta.get("susfs"):
        label += f" \u00b7 SuSFS {meta['susfs']}"
    return label, f"https://github.com/{r['repo']}" if r.get("repo") else None


def source_urls(repo, branch):
    """Links for the kernel source: GitHub owner/repo, or a full URL such as android.googlesource.com."""
    if repo.startswith("http"):
        base = repo.rstrip("/")
        return base, f"{base}/+/refs/heads/{branch}"
    return f"https://github.com/{repo}", f"https://github.com/{repo}/tree/{branch}"


def commit_url(repo, sha):
    if repo.startswith("http"):
        return f"{repo.rstrip('/')}/+/{sha}"
    return f"https://github.com/{repo}/commit/{sha}"


def source_label(meta):
    """Tell apart a source HyperCore manages from the original project it comes from."""
    prov = meta.get("provenance") or {}
    if meta.get("source_overridden"):
        return "Source (custom)"
    return {"managed": "Source (HyperCore-managed)", "external": "Source (upstream)"}.get(prov.get("role"), "Source")


def build_blocks(meta, zip_path, attach):
    ft = meta.get("features") or {}
    repo, branch = meta.get("source_repo", ""), meta.get("source_branch", "")
    prov = meta.get("provenance") or {}
    t1 = [
        [cell("Kernel"), cell(f"Linux {meta.get('linux', '')}")],
    ]
    if repo:
        repo_url, branch_url = source_urls(repo, branch)
        t1.append([cell(source_label(meta)), cell(chip(repo.rstrip("/").split("/")[-1], repo_url))])
        if branch:
            t1.append([cell("Branch"), cell(chip(branch, branch_url))])
        if meta.get("commit"):
            t1.append([cell("Commit"), cell(chip(meta["commit"][:12], commit_url(repo, meta["commit"])))])
    if prov.get("role") == "managed" and prov.get("upstream_repo") and not meta.get("source_overridden"):
        up_repo, up_branch = prov["upstream_repo"], prov.get("upstream_branch", "")
        up_short = re.sub(r"^https://(www\.)?github\.com/", "", up_repo).rstrip("/")
        up_url, up_branch_url = source_urls(up_short if "github.com" in up_repo else up_repo, up_branch)
        t1.append([cell("Upstream"), cell(chip(up_short.split("/")[-1], up_url))])
        if up_branch:
            t1.append([cell("Upstream branch"), cell(chip(up_branch, up_branch_url))])
    t1.append([cell("Toolchain"), cell(toolchain(meta.get("compiler")))])
    lto = lto_label(meta.get("lto"))
    t1.append([cell("LTO"), cell(chip(lto, None, "danger" if lto == "NoLTO" else "success"))])

    skipped_patches = sorted(set(meta.get("skipped_optional") or []))
    t2 = [
        [cell("Mountless Engine"),
         cell(feature_chip(meta, "nomount", ft.get("nomount"), "NoMount") if ft.get("nomount") else chip("None", None, "danger"))],
        [cell("Droidspaces"), cell(feature_chip(meta, "droidspaces", ft.get("droidspaces")))],
        [cell("Re:Kernel"), cell(feature_chip(meta, "rekernel", ft.get("rekernel")))],
        [cell("NTSync"), cell(status_chip(meta, "ntsync"))],
        [cell("Baseband Guard"), cell(status_chip(meta, "baseband_guard"))],
        [cell("LZ4+ZSTD"), cell(onoff(ft.get("zstd")))],
        [cell("LZ4KD"), cell(feature_chip(meta, "lz4kd", ft.get("lz4kd")))],
        [cell("MGLRU"), cell(status_chip(meta, "mglru"))],
        [cell("BBRv3"), cell(status_chip(meta, "bbrv3"))],
    ]
    if skipped_patches:
        t2.append([cell("Skipped patches"), cell(chip(f"{len(skipped_patches)} optional", None, "danger"))])
    blocks = [
        {"type": "table", "cells": t1, "is_bordered": True, "is_compact": True},
        {"type": "table", "cells": t2, "is_bordered": True, "is_compact": True},
    ]
    label, url = root_label(meta)
    if label and url:
        blocks.append({"type": "buttons", "buttons": [{"text": label, "url": url, "style": "primary"}], "align": "center"})
    links = []
    if E("RELEASE_URL"):
        links.append({"text": "Release", "url": E("RELEASE_URL")})
    if E("RUN_URL"):
        links.append({"text": f"CI #{E('RUN_NUMBER', '')}".strip(), "url": E("RUN_URL")})
    if E("COMMIT_URL"):
        links.append({"text": "Commit", "url": E("COMMIT_URL")})
    if links:
        blocks.append({"type": "buttons", "buttons": links, "align": "center"})
    blocks.append({"type": "document", "document": {"type": "document", "media": f"attach://{attach}"}})
    return blocks


def _plain_button(b):
    return {k: v for k, v in b.items() if k != "style"} if isinstance(b, dict) else b


def strip_styles(node):
    """The same blocks without button colours. Only the "style" of Telegram button objects is removed: the object under
    "button" (a chip in a table cell) and the items of "buttons" (a row of link buttons). Any other "style" key stays."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "button":
                out[k] = _plain_button(v)
            elif k == "buttons" and isinstance(v, list):
                out[k] = [_plain_button(b) for b in v]
            else:
                out[k] = strip_styles(v)
        return out
    if isinstance(node, list):
        return [strip_styles(x) for x in node]
    return node


def is_style_rejection(desc):
    """True only when Telegram itself refused the message because of the button style field: an API "Bad Request" that
    names the style. Network errors, timeouts ("no JSON reply"), rate limits, server errors and every other refusal
    return False, because there the first request may already have been delivered and a retry could post twice."""
    d = desc or ""
    return d.startswith("Bad Request") and re.search(r"\bstyle\b", d, re.I) is not None


def send_rich(meta, zip_path, silent, styled=True):
    blocks = build_blocks(meta, zip_path, "kernelzip")
    if not styled:
        blocks = strip_styles(blocks)
    fields = common({"rich_message": json.dumps({"blocks": blocks, "skip_entity_detection": True}),
                     "disable_notification": "true" if silent else "false"})
    return call("sendRichMessage", fields, ("kernelzip", zip_path))


def fallback_caption(meta):
    ft = meta.get("features") or {}
    onoff_s = lambda v: "on" if v else "off"
    prov = meta.get("provenance") or {}
    lines = [f"<b>{html.escape(meta.get('variant', ''))}</b>",
             f"Kernel: Linux {html.escape(meta.get('linux', ''))}",
             f"Toolchain: {html.escape(toolchain(meta.get('compiler')))}",
             f"LTO: {html.escape(lto_label(meta.get('lto')))}"]
    if meta.get("source_repo"):
        lines.append(f"{source_label(meta)}: {html.escape(meta['source_repo'])} @ {html.escape(meta.get('source_branch', ''))}")
    if prov.get("role") == "managed" and prov.get("upstream_repo") and not meta.get("source_overridden"):
        lines.append(f"Upstream: {html.escape(prov['upstream_repo'])} @ {html.escape(prov.get('upstream_branch', ''))}")
    label, url = root_label(meta)
    if label:
        lines.append(f'Root: <a href="{html.escape(url or "")}">{html.escape(label)}</a>' if url else f"Root: {html.escape(label)}")
    lines.append("Droidspaces {} | Re:Kernel {} | NoMount {} | LZ4+ZSTD {} | LZ4KD {}".format(
        onoff_s(ft.get("droidspaces")), onoff_s(ft.get("rekernel")), onoff_s(ft.get("nomount")),
        onoff_s(ft.get("zstd")), onoff_s(ft.get("lz4kd"))))
    labels = (("ntsync", "NTSync"), ("baseband_guard", "Baseband Guard"), ("mglru", "MGLRU"), ("bbrv3", "BBRv3"))
    not_in = [n for k, n in labels if feature_state(meta, k) == "skipped"]
    if not_in:
        lines.append("Not integrated: " + html.escape(", ".join(not_in)))
    if meta.get("skipped_optional"):
        lines.append("Skipped (did not apply): " + html.escape(", ".join(sorted(set(meta["skipped_optional"])))))
    links = []
    for name, key in (("Release", "RELEASE_URL"), ("CI", "RUN_URL"), ("Commit", "COMMIT_URL")):
        if E(key):
            links.append(f'<a href="{html.escape(E(key))}">{name}</a>')
    if links:
        lines.append(" | ".join(links))
    return "\n".join(lines)[:1000]


def send_fallback(meta, zip_path, silent):
    fields = common({"parse_mode": "HTML", "caption": fallback_caption(meta),
                     "disable_notification": "true" if silent else "false"})
    return call("sendDocument", fields, ("document", zip_path))


def main():
    if not TOKEN or not CHAT:
        print("::error::BOT_TOKEN and CHAT_ID secrets are required")
        return 1

    zips = sorted(glob.glob(os.path.join(ART, "*.zip")))
    result = E("BUILD_RESULT", "success")
    failed = False
    rich_ok = True
    styled_ok = True

    for i, z in enumerate(zips):
        name = os.path.basename(z)
        if os.path.getsize(z) > LIMIT:
            print(f"::warning::{name} is over the 50 MB bot limit; not uploaded")
            continue
        if i:
            time.sleep(2)  # stay under the per-chat rate limit
        meta = load_meta(z)
        silent = i > 0
        if rich_ok:
            ok, desc = send_rich(meta, z, silent, styled=styled_ok)
            if not ok and styled_ok and is_style_rejection(desc):
                # Telegram refused the button colours themselves, so nothing was posted: try once without them
                print(f"::warning::sendRichMessage rejected the button colours ({desc}); retrying without colours")
                styled_ok = False
                ok, desc = send_rich(meta, z, silent, styled=False)
            if not ok:
                print(f"::warning::sendRichMessage failed ({desc}); falling back to plain documents")
                rich_ok = False
        if not rich_ok:
            ok, desc = send_fallback(meta, z, silent)
        if not ok:
            print(f"::error::Telegram upload of {name} failed: {desc}")
            failed = True

    if not zips or result != "success":
        text = "<b>No kernels were produced.</b>" if not zips else \
               f"<b>Build finished with problems</b> ({html.escape(result)}). Only the successful kernels were posted."
        if E("RUN_URL"):
            text += f'\n<a href="{html.escape(E("RUN_URL"))}">CI #{html.escape(E("RUN_NUMBER", ""))}</a>'
        ok, desc = call("sendMessage", common({"text": text, "parse_mode": "HTML"}))
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
