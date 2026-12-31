#!/usr/bin/env python3
"""Post finished builds to Telegram.

Each kernel zip becomes one rich message (Bot API 10.3): a table with the kernel details, a table with the
feature switches, link buttons for the root solution and the CI run, and the zip itself as a document block.
If Telegram rejects the rich message, the same information is sent as a normal document with an HTML caption.

Environment (set by the workflow):
  BOT_TOKEN, CHAT_ID           required; TOPIC_ID optional (forum topics only). This is the first target.
  TELEGRAM_CLOSE_TOPIC         optional; a topic is closed after its builds are posted unless this is "false".
  TELEGRAM_TARGETS             optional, more targets: one "chat_id" or "chat_id/thread_id" per line (or separated by commas
                               or semicolons). A chat is a number such as -1001234567890 or a channel name such as @mychannel.
  CHAT_ID_2 / TOPIC_ID_2 ...   optional, more targets as secret pairs (up to _9), same meaning as CHAT_ID / TOPIC_ID.
                               Every target gets the same posts; a target that fails does not stop the others.
  BUILD_RESULT                 result of the build matrix: success / failure / cancelled
  RELEASE_URL, RUN_URL, COMMIT_URL, RUN_NUMBER
  ARTIFACT_DIR                 default: release-artifacts (zips plus the <zip>.meta.json files written by build.sh)

Bot uploads are limited to 50 MB per file; bigger zips are skipped with a note.
The token is passed to curl through stdin so it never shows up in a process list.
"""
import collections.abc
import functools
import glob
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

LIMIT = 49 * 1024 * 1024
print = functools.partial(print, flush=True)  # so the CI log shows when each step happened
E = os.environ.get
TOKEN, CHAT, TOPIC = E("BOT_TOKEN", ""), E("CHAT_ID", ""), E("TOPIC_ID", "")
ART = E("ARTIFACT_DIR", "release-artifacts")
# <linux version>-AK3-<variant>[-ThinLTO|-NoLTO]-C<run>.zip
ZIP = re.compile(r"^(\d+\.\d+\.\d+)-AK3-(.+?)(-ThinLTO|-NoLTO)?-C(\d+)\.zip$")




class _PerThread(collections.abc.MutableMapping):
    """A dict with separate contents in each thread, so that parallel uploads do not read each other's replies."""
    def __init__(self):
        self._local = threading.local()

    def _d(self):
        return self._local.__dict__.setdefault("d", {})

    def __getitem__(self, k):
        return self._d()[k]

    def __setitem__(self, k, v):
        self._d()[k] = v

    def __delitem__(self, k):
        del self._d()[k]

    def __iter__(self):
        return iter(self._d())

    def __len__(self):
        return len(self._d())


LAST_REPLY = _PerThread()  # the latest Bot API answer


class TopicClosed(Exception):
    """The topic is closed and cannot be reopened: every further upload would be refused after the whole file is sent."""


def call(method, fields, upload=None):
    """POST to the Bot API. Returns (ok, description). A post refused because the topic is closed (nothing was sent) reopens
    the topic and tries once more."""
    ok, desc = _request(method, fields, upload)
    if not ok and "TOPIC_CLOSED" in desc and method.startswith("send") and "message_thread_id" in fields:
        topic = {k: fields[k] for k in ("chat_id", "message_thread_id")}
        if _request("reopenForumTopic", topic)[0]:
            ok, desc = _request(method, fields, upload)
        if not ok and "TOPIC_CLOSED" in desc:
            raise TopicClosed(desc)
    return ok, desc


def _request(method, fields, upload=None):
    cmd = ["curl", "-sS", "--max-time", "900", "-K", "-"]
    for k, v in fields.items():
        cmd += ["--form-string", f"{k}={v}"]
    if upload:
        # One (name, path) pair, or a list of them for a message that carries several files
        for name, path in ([upload] if isinstance(upload, tuple) else upload):
            cmd += ["-F", f"{name}=@{path}"]
    cfg = f'url = "https://api.telegram.org/bot{TOKEN}/{method}"\n'
    out = subprocess.run(cmd, input=cfg, capture_output=True, text=True)
    try:
        res = json.loads(out.stdout)
    except ValueError:
        return False, f"no JSON reply ({out.stderr.strip()[:200]})"
    LAST_REPLY.clear()
    LAST_REPLY.update(res)
    return bool(res.get("ok")), res.get("description", "")


CHAT_RE = re.compile(r"^(-?\d{5,20}|@[A-Za-z][A-Za-z0-9_]{3,})$")
THREAD_RE = re.compile(r"^\d{1,12}$")
_CURRENT = None  # the (chat, thread) being served; None means the first target


def parse_targets(text):
    """Targets from a list written as "chat", "chat/thread" or "chat:thread" per line, comma or semicolon. Returns
    (targets, problems); a problem names the position of the entry, never its value, so no chat id reaches the log."""
    targets, problems = [], []
    for n, raw in enumerate([x.strip() for x in re.split(r"[\n,;]+", text or "") if x.strip()], 1):
        chat, _, thread = raw.replace(":", "/").partition("/") if not raw.startswith("@") else raw.partition("/")
        chat, thread = chat.strip(), thread.strip()
        if not CHAT_RE.match(chat):
            problems.append(f"entry {n} is not a chat id or @channel name")
        elif thread and not THREAD_RE.match(thread):
            problems.append(f"entry {n} has a thread id that is not a number")
        else:
            targets.append((chat, thread))
    return targets, problems


def build_targets():
    """Every chat to post to, first target first, without duplicates. Returns (targets, problems)."""
    found, problems = [], []
    if CHAT:
        found.append((CHAT, TOPIC))
    more, bad = parse_targets(E("TELEGRAM_TARGETS", ""))
    found += more
    problems += bad
    for i in range(2, 10):
        chat, topic = E(f"CHAT_ID_{i}", "").strip(), E(f"TOPIC_ID_{i}", "").strip()
        if not chat:
            continue
        got, bad = parse_targets(f"{chat}/{topic}" if topic else chat)
        found += got
        problems += [f"CHAT_ID_{i}: {b.split(' ', 2)[2]}" for b in bad]
    unique = []
    for t in found:
        if t not in unique:
            unique.append(t)
    return unique, problems


def mask(target):
    """A name for a target in logs: the last four characters of the chat and the thread, never the whole id."""
    chat, thread = target
    return f"chat ...{chat[-4:]}" + (f" topic {thread}" if thread else "")


def common(extra=None):
    chat, topic = _CURRENT if _CURRENT is not None else (CHAT, TOPIC)
    f = {"chat_id": chat}
    if topic:
        f["message_thread_id"] = topic
    f.update(extra or {})
    return f


def load_meta(zip_path):
    base = os.path.basename(zip_path)
    meta_path = zip_path[:-4] + ".meta.json"
    if os.path.exists(meta_path):
        with open(meta_path) as fh:
            return json.load(fh)
    m = ZIP.match(base)
    return {"zip": base, "variant": m.group(2) if m else base, "linux": m.group(1) if m else "",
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
    """Green "Enable" or red "Disable". With a url the chip becomes a blue link to the project."""
    if v:
        # A link to the project is blue, like the version chips of other release channels; a plain switch is green
        return chip(label or "Enable", url, "primary" if url else "success")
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


def toolchain_label(meta):
    """The selected toolchain by its registry name and the clang version it reports ("AOSP Clang 17.0.2"). Metadata
    without that record falls back to the raw compiler line."""
    tc = meta.get("toolchain") or {}
    if tc.get("label"):
        return f"{tc['label']} {tc['version']}".strip() if tc.get("version") else tc["label"]
    return toolchain(meta.get("compiler"))


def lto_label(raw):
    return {"thinLTO": "ThinLTO", "fullLTO": "FullLTO", "noneLTO": "NoLTO"}.get(raw, raw or "Unknown")


# Each LTO mode gets its own button colour so ThinLTO and FullLTO are told apart at a glance, not just by their text:
# NoLTO red, ThinLTO green, FullLTO blue.
LTO_CHIP_STYLE = {"thinLTO": "success", "fullLTO": "primary", "noneLTO": "danger"}


def manager_channel(name):
    """The Telegram channel of a root manager from managers.json, or "" when none is recorded for it."""
    path = os.environ.get("MANAGERS_JSON") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "managers.json")
    try:
        with open(path) as f:
            managers = json.load(f).get("managers", {})
    except (OSError, ValueError):
        return ""
    for m in managers.values():
        if m.get("name", "").lower() == (name or "").lower():
            link = (m.get("telegram") or "").strip()
            if link.startswith("https://t.me/"):
                return link
            link = (m.get("link") or "").strip()
            return link if link.startswith("https://github.com/") else ""
    return ""


def root_label(meta):
    """Button text ("BakaSU Manager v1.0.0 (35354/7)") and link of the root solution. The link is the one managers.json
    records (Telegram channel or release page), otherwise the GitHub repository."""
    r = meta.get("root") or {}
    if not r.get("name"):
        return None, None
    ver = r.get("version") or ""
    cnt = r.get("count") or ""
    code = f"{cnt}/{r['uapi']}" if cnt and r.get("uapi") else cnt
    label = f"{r['name']} Manager" + (f" {ver}" if ver else "") + (f" ({code})" if code else "")
    url = manager_channel(r["name"]) or (f"https://github.com/{r['repo']}" if r.get("repo") else None)
    return label, url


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


def link_rows():
    """The Release / CI / Commit buttons in Telegram's blue, as a list of zero or one block."""
    links = []
    for text, key in (("Release", "RELEASE_URL"), (f"CI #{E('RUN_NUMBER', '')}".strip(), "RUN_URL"),
                      ("Commit", "COMMIT_URL")):
        if E(key):
            links.append({"text": text, "url": E(key), "style": "primary"})
    return [{"type": "buttons", "buttons": links, "align": "center"}] if links else []


def build_blocks(meta, zip_path, attach):
    ft = meta.get("features") or {}
    repo, branch = meta.get("source_repo", ""), meta.get("source_branch", "")
    prov = meta.get("provenance") or {}
    t1 = [
        [cell("Kernel"), cell(f"Linux {meta.get('linux', '')}")],
    ]
    if E("SOURCE_REPO"):
        # The repository that builds and publishes this kernel (the patches and the releases come from there). The kernel
        # source rows below stay what they are: where the kernel tree itself comes from.
        t1.append([cell("Builder"), cell(chip(E("SOURCE_REPO").rstrip("/").split("/")[-1], f"https://github.com/{E('SOURCE_REPO')}"))])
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
    t1.append([cell("Toolchain"), cell(toolchain_label(meta))])
    lto_raw = meta.get("lto")
    t1.append([cell("LTO"), cell(chip(lto_label(lto_raw), None, LTO_CHIP_STYLE.get(lto_raw, "")))])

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
    blocks += link_rows()
    blocks.append({"type": "document", "document": {"type": "document", "media": f"attach://{attach}"}})
    return blocks


# What the two tables of a message show. Kernels whose values are all equal share one message; the root solution,
# SuSFS version and zip name are per file and are not part of the key.
GROUP_KEYS = ("linux", "source_repo", "source_branch", "commit", "source_overridden", "provenance", "compiler", "toolchain", "lto",
              "feature_status")
LTO_ORDER = {"fullLTO": 0, "thinLTO": 1, "noneLTO": 2}


def is_compat(meta):
    return "Compat" in (meta.get("variant") or "")


def group_key(meta):
    return json.dumps([is_compat(meta)] + [meta.get(k) for k in GROUP_KEYS], sort_keys=True, default=str)


# The order of the files under "Download", the same in every message
ROOT_ORDER = ("KernelSU", "KowSU", "KernelSU-Next", "SukiSU Nova", "BakaSU", "FinaSU", "RKSU", "MamboSU", "MidoriSU")


def file_order(item):
    zip_path, meta = item
    variant = meta.get("variant") or os.path.basename(zip_path)
    name = (meta.get("root") or {}).get("name") or ""
    rank = ROOT_ORDER.index(name) if name in ROOT_ORDER else len(ROOT_ORDER)
    return rank, "NoDS" in variant, bool(meta.get("susfs")), variant


def group_items(items):
    """One message per kernel and LTO mode (FullLTO, ThinLTO, NoLTO), then Compat on its own; inside a message the
    files follow ROOT_ORDER."""
    groups = {}
    for item in sorted(items, key=file_order):
        groups.setdefault(group_key(item[1]), []).append(item)

    def order(g):
        meta = g[0][1]
        return meta.get("linux", ""), is_compat(meta), LTO_ORDER.get(meta.get("lto"), 3)

    return sorted(groups.values(), key=order)


def attach_name(i):
    return f"kernelzip{i}"


def variant_note(meta):
    """What sets this file apart from the others under the same tables."""
    variant = meta.get("variant") or ""
    notes = [n for n, on in (("NoDS", "NoDS" in variant),) if on]
    return ", ".join(notes)


def patch_list(items):
    """The "Patches" box: what the builds recorded as integrated, then what was left out."""
    meta = items[0][1]
    status, versions, ft = meta.get("feature_status") or {}, meta.get("feature_versions") or {}, meta.get("features") or {}
    names = [x for x in meta.get("extra_patches") or []]
    for key, name in (("bbrv3", "BBRv3"), ("baseband_guard", "BBG"), ("mglru", "MGLRU")):
        if status.get(key) == "applied":
            ver = versions.get(key) if key == "baseband_guard" else ""
            names.append(f"{name} {ver}" if ver else name)
    if MODULES or ft.get("nethunter"):
        names.append("NetHunter")
    names += [name for key, name in (("zstd", "LZ4+ZSTD"), ("lz4kd", "LZ4KD")) if ft.get(key)]
    skipped = sorted({x for _, m in items for x in m.get("skipped_optional") or []})
    lines = ["HyperCore Patches"] + [f"\u2022 {n}" for n in names] + [f"\u00d7 {n} (skipped)" for n in skipped]
    return "\n".join(lines)


def susfs_chip(items):
    values = sorted({m.get("susfs") or "" for _, m in items})
    if values == [""]:
        return chip("None", None, "danger")
    return chip(values[0] if len(values) == 1 else "Varies by build")


def workbench_layout(items, tables):
    """The tables of build_blocks, cut down and ordered like the workbench message."""
    meta = items[0][1]
    top = {r[0]["text"]: r for r in tables[0]["cells"]}
    low = {r[0]["text"]: r for r in tables[1]["cells"]}
    builder = f"https://github.com/{E('SOURCE_REPO')}" if E("SOURCE_REPO") else None
    t1 = [[cell("Kernel"), cell(chip(f"HyperCore-{meta.get('linux', '')}", builder))]]
    t1 += [top[k] for k in ("Branch", "Toolchain", "LTO") if k in top]
    if is_compat(meta):
        t1.append([cell("Build"), cell(chip("Compat", None, "danger"))])
    t2 = [[cell("SuSFS"), cell(susfs_chip(items))]]
    t2 += [low[k] for k in ("Mountless Engine", "Droidspaces", "Re:Kernel", "NTSync")]
    return [dict(tables[0], cells=t1), {"type": "pre", "text": patch_list(items)}, dict(tables[1], cells=t2)]


def build_group_blocks(items):
    """One message for the zips of one kernel and LTO mode: the tables, the Release / CI / Commit row, then a collapsed
    "Download" section with each file under its own root button."""
    shared = dict(items[0][1])
    shared["skipped_optional"] = sorted({x for _, m in items for x in m.get("skipped_optional") or []})
    base = build_blocks(shared, items[0][0], "x")
    blocks = [b for b in base if b["type"] == "table"]
    # a feature that is not the same for every file says so instead of showing the first file's value
    for row in blocks[1]["cells"]:
        label = row[0]["text"]
        values = set()
        for z, meta in items:
            own = build_blocks(meta, z, "x")[1]["cells"]
            values.update(json.dumps(r[1], sort_keys=True) for r in own if r[0]["text"] == label)
        if label != "Skipped patches" and len(values) > 1:
            row[1] = cell(chip("Varies by build"))
    blocks = workbench_layout(items, blocks)
    # Release / CI / Commit: right under the build-info table, not buried in the collapsed Download section
    blocks[1:1] = link_rows()
    files = []
    mixed_susfs = len({bool(m.get("susfs")) for _, m in items}) > 1
    for i, (z, meta) in enumerate(items):
        label, url = root_label(meta)
        note = variant_note(meta)
        if label and mixed_susfs and not meta.get("susfs"):
            note = ", ".join(x for x in ("no SuSFS", note) if x)
        label = label or "Vanilla"
        button = {"text": f"{label} ({note})" if note else label, "style": "primary"}
        button.update({"url": url} if url else {"disabled": {}})
        files.append({"type": "buttons", "buttons": [button], "align": "center"})
        name = "kernelzip" if len(items) == 1 else attach_name(i)
        files.append({"type": "document", "document": {"type": "document", "media": f"attach://{name}"}})
    blocks.append({"type": "details", "summary": "Download", "blocks": files})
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


def is_too_large(desc):
    """Telegram refused the request because it is too big (HTTP 413). The server answers before it creates anything, so
    nothing was posted and a smaller request is safe."""
    d = (desc or "").lower()
    return "request entity too large" in d or "payload too large" in d


MODULES = []  # NetHunter driver modules: shown inside a kernel message, never as a kernel of their own
STAGED = {}  # zip path -> Telegram file_id


def stage_uploads(zips, chat):
    """Upload each zip on its own and keep its file_id, so that one grouped message can carry many files without one huge
    request (Telegram answers 413 to that). The temporary message is deleted. If this does not work the group is split.
    TELEGRAM_PRE_UPLOAD=false turns it off."""
    if (E("TELEGRAM_PRE_UPLOAD") or "").lower() == "false":
        return
    def one(z):
        LAST_REPLY.clear()
        fields = {"chat_id": chat, "disable_notification": "true"}
        if chat == first["chat_id"]:
            fields = dict(first, disable_notification="true")  # same topic as the real post, not General
        ok, desc = call("sendDocument", fields, ("document", z))
        wait = (LAST_REPLY.get("parameters") or {}).get("retry_after")
        if not ok and wait:  # rate limited: wait as told, then try once more
            time.sleep(int(wait) + 1)
            LAST_REPLY.clear()
            ok, desc = call("sendDocument", fields, ("document", z))
        msg = LAST_REPLY.get("result") or {}
        file_id = (msg.get("document") or {}).get("file_id")
        if not (ok and file_id):
            print(f"::warning::could not pre-upload {os.path.basename(z)} ({desc})")
            return
        STAGED[z] = file_id
        print(f"{time.strftime('%H:%M:%S')} uploaded {os.path.basename(z)}")
        call("deleteMessage", {"chat_id": chat, "message_id": str(msg.get("message_id", ""))})

    first = common()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, [z for z in zips if z not in STAGED]))


def send_rich_group(items, silent, styled=True):
    """Send (zip_path, meta) pairs of one kernel as a single rich message."""
    blocks = build_group_blocks(items)
    if not styled:
        blocks = strip_styles(blocks)
    names = ["kernelzip"] if len(items) == 1 else [attach_name(i) for i in range(len(items))]
    media = {f"attach://{n}": STAGED[z] for n, (z, _) in zip(names, items) if z in STAGED}
    for b in [x for top in blocks for x in [top, *(top.get("blocks") or [])]]:
        if b["type"] == "document":
            ref = b["document"]["media"]
            b["document"]["media"] = media.get(ref, ref)
    uploads = [(n, z) for n, (z, _) in zip(names, items) if z not in STAGED]
    fields = common({"rich_message": json.dumps({"blocks": blocks, "skip_entity_detection": True}),
                     "disable_notification": "true" if silent else "false"})
    if len(items) == 1 and uploads:
        uploads = uploads[0]
    return call("sendRichMessage", fields, uploads or None)


def send_rich(meta, zip_path, silent, styled=True):
    return send_rich_group([(zip_path, meta)], silent, styled)


def fallback_caption(meta):
    ft = meta.get("features") or {}
    onoff_s = lambda v: "on" if v else "off"
    prov = meta.get("provenance") or {}
    lines = [f"<b>{html.escape(meta.get('variant', ''))}</b>"]
    links = []
    for name, key in (("Release", "RELEASE_URL"), ("CI", "RUN_URL"), ("Commit", "COMMIT_URL")):
        if E(key):
            links.append(f'<a href="{html.escape(E(key))}">{name}</a>')
    if links:
        lines.append(" | ".join(links))
    lines += [f"Kernel: Linux {html.escape(meta.get('linux', ''))}",
              f"Toolchain: {html.escape(toolchain_label(meta))}",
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
    return "\n".join(lines)[:1000]


def send_fallback(meta, zip_path, silent):
    fields = common({"parse_mode": "HTML", "caption": fallback_caption(meta),
                     "disable_notification": "true" if silent else "false"})
    return call("sendDocument", fields, ("document", zip_path))


def total_size(paths):
    return sum(os.path.getsize(p) for p in paths if os.path.exists(p))


# ---- post links (read by the /stable command of the Telegram bot) -------------------------------------
KERNELS = {}  # Linux version -> {"targets": {"name/topic": {bucket: url}}, "items": {zip path: meta}}
BUCKETS = {"fullLTO": "FullLTO", "thinLTO": "ThinLTO", "noneLTO": "NoLTO"}


def record_links(group):
    """Remember the link of the message that was just posted. Only chats with a public @name are recorded: the file is
    attached to a public release, and a private chat link would give away the chat id."""
    msg = LAST_REPLY.get("result")
    if not isinstance(msg, dict):
        return
    name, mid = (msg.get("chat") or {}).get("username"), msg.get("message_id")
    if not name or not mid:
        return
    topic = msg.get("message_thread_id") if msg.get("is_topic_message") else None
    meta = group[0][1]
    bucket = "Compat" if is_compat(meta) else BUCKETS.get(meta.get("lto"))
    if not bucket:
        return
    kernel = KERNELS.setdefault(meta.get("linux") or "", {"targets": {}, "items": {}})
    target = f"{name}/{topic}" if topic else name
    path = f"{target}/{mid}"
    kernel["targets"].setdefault(target, {}).setdefault(bucket, f"https://t.me/{path}")
    kernel["items"].update(dict(group))


def kernel_features(metas):
    """What the builds of one kernel recorded as integrated, in a stable order and without duplicates."""
    names = []
    for meta in metas:
        status, versions = meta.get("feature_status") or {}, meta.get("feature_versions") or {}
        ft = meta.get("features") or {}
        found = list(meta.get("extra_patches") or [])
        for key, label in (("bbrv3", "BBRv3"), ("baseband_guard", "Baseband Guard"), ("mglru", "MGLRU"),
                           ("ntsync", "NTSync")):
            if status.get(key) == "applied":
                ver = versions.get(key) if key == "baseband_guard" else ""
                found.append(f"{label} {ver}" if ver else label)
        found += [label for key, label in (("zstd", "LZ4+ZSTD"), ("lz4kd", "LZ4KD"), ("droidspaces", "Droidspaces"),
                                           ("nethunter", "NetHunter"), ("rekernel", "Re:Kernel"),
                                           ("nomount", "NoMount")) if ft.get(key)]
        names += [n for n in found if n not in names]
    return names


def write_links(result):
    if not KERNELS:
        return
    kernels = {}
    for linux, data in KERNELS.items():
        metas = [data["items"][z] for z in sorted(data["items"])]
        kernels[linux] = {
            "targets": data["targets"],
            "features": kernel_features(metas),
            "roots": sorted({(m.get("root") or {}).get("name") for m in metas} - {None, ""}),
            "susfs": sorted({m.get("susfs") for m in metas} - {None, ""}),
        }
    path = E("LINKS_FILE") or "telegram-links.json"
    with open(path, "w") as fh:
        json.dump({"schema": 1, "release_url": E("RELEASE_URL", ""), "build_result": result, "kernels": kernels},
                  fh, indent=2)
    print(f"Wrote {path}")


class Sender:
    """The posting of one set of kernels to one target. rich_ok and styled_ok are remembered across the groups of that target."""

    def __init__(self):
        self.rich_ok = True
        self.styled_ok = True
        self.failed = False

    def rich(self, group, silent):
        ok, desc = send_rich_group(group, silent, styled=self.styled_ok)
        if not ok and self.styled_ok and is_style_rejection(desc):
            # Telegram refused the button colours themselves, so nothing was posted: try once without them
            print(f"::warning::sendRichMessage rejected the button colours ({desc}); retrying without colours")
            self.styled_ok = False
            ok, desc = send_rich_group(group, silent, styled=False)
        return ok, desc

    def post(self, group, silent):
        if self.rich_ok:
            if len(group) > 1 and total_size([z for z, _ in group]) > LIMIT:
                stage_uploads([z for z, _ in group], E("TELEGRAM_STAGE_CHAT", "").strip() or common()["chat_id"])
            ok, desc = self.rich(group, silent)
            if ok:
                record_links(group)
                if len(group) > 1:
                    print(f"Posted {len(group)} kernels in one message ({os.path.basename(group[0][0])} and others)")
                return
            if len(group) > 1 and is_too_large(desc):
                # Nothing was posted. Upload the zips one by one, then send the same message with their file_ids
                zips = [z for z, _ in group]
                stage_uploads(zips, E("TELEGRAM_STAGE_CHAT", "").strip() or common()["chat_id"])
                if all(z in STAGED for z in zips):
                    ok, desc = self.rich(group, silent)
                    if ok:
                        record_links(group)
                        print(f"Posted {len(group)} kernels in one message (pre-uploaded files)")
                        return
            if len(group) > 1 and is_too_large(desc):
                # One request cannot carry that many zips: nothing was posted, so send the two halves, each as its own message
                mid = (len(group) + 1) // 2
                print(f"::warning::{len(group)} kernels are too big for one message ({desc}); sending {mid} and {len(group) - mid} separately")
                time.sleep(2)
                self.post(group[:mid], silent)
                time.sleep(2)
                self.post(group[mid:], True)
                return
            if len(group) > 1 and desc.startswith("Bad Request"):
                # Telegram explicitly refused the combined message, so nothing was posted: send each kernel as its own
                # rich message instead (never after a network error or timeout, where the first one may have arrived)
                print(f"::warning::Telegram refused the combined message ({desc}); sending each kernel separately")
                for j, member in enumerate(group):
                    if j:
                        time.sleep(2)
                    self.post([member], silent or j > 0)
                return
            print(f"::warning::sendRichMessage failed ({desc}); falling back to plain documents")
            self.rich_ok = False
        for j, (z, meta) in enumerate(group):
            if j:
                time.sleep(2)
            ok, desc = send_fallback(meta, z, silent or j > 0)
            if not ok:
                print(f"::error::Telegram upload of {os.path.basename(z)} failed: {desc}")
                self.failed = True
            else:
                record_links([(z, meta)])


def deliver(items, zips, result):
    """Everything for the current target: the grouped kernel messages and, when something went wrong, a status message.
    Returns True when every part was posted."""
    sender = Sender()
    # Kernels with identical tables share one message (tables once, then each zip under its root solution)
    for gi, group in enumerate(group_items(items)):
        if gi:
            time.sleep(2)  # stay under the per-chat rate limit
        sender.post(group, gi > 0)
    for z in MODULES:
        if os.path.getsize(z) <= LIMIT:
            ok, _ = call("sendDocument", common({"caption": "NetHunter driver module", "disable_notification": "true"}),
                         ("document", z))
            sender.failed = sender.failed or not ok
    if not zips or result != "success":
        text = "<b>No kernels were produced.</b>" if not zips else \
               f"<b>Build finished with problems</b> ({html.escape(result)}). Only the successful kernels were posted."
        if E("RUN_URL"):
            text += f'\n<a href="{html.escape(E("RUN_URL"))}">CI #{html.escape(E("RUN_NUMBER", ""))}</a>'
        ok, desc = call("sendMessage", common({"text": text, "parse_mode": "HTML"}))
        sender.failed = sender.failed or not ok
    return not sender.failed


def close_topic():
    """Close the forum topic of the current target so that members cannot write under the builds. The bot has to be an
    admin with "Manage topics". The repository variable TELEGRAM_CLOSE_TOPIC=false turns this off."""
    fields = common()
    if (E("TELEGRAM_CLOSE_TOPIC") or "").strip().lower() == "false" or "message_thread_id" not in fields:
        return
    ok, desc = call("closeForumTopic", fields)
    if ok:
        print("Closed the topic")
    elif "TOPIC_NOT_MODIFIED" not in desc:  # already closed
        print(f"::warning::could not close the topic ({desc}); the bot needs the 'Manage topics' admin right")


def main():
    global _CURRENT
    targets, problems = build_targets()
    for p in problems:
        print(f"::warning::Telegram target ignored: {p}")
    if not TOKEN or not targets:
        print("::error::BOT_TOKEN and CHAT_ID secrets are required")
        return 1

    zips = sorted(glob.glob(os.path.join(ART, "*.zip")))
    MODULES[:] = [z for z in zips if os.path.basename(z).startswith("WirelessKSU")]
    zips = [z for z in zips if z not in MODULES]
    result = E("BUILD_RESULT", "success")
    items = []
    for z in zips:
        if os.path.getsize(z) > LIMIT:
            print(f"::warning::{os.path.basename(z)} is over the 50 MB bot limit; not uploaded")
            continue
        items.append((z, load_meta(z)))

    KERNELS.clear()
    failed = []
    for n, target in enumerate(targets, 1):
        _CURRENT = target
        if len(targets) > 1:
            print(f"Posting to target {n} of {len(targets)} ({mask(target)})")
        try:
            if not deliver(items, zips, result):
                failed.append(mask(target))
            elif items:
                close_topic()
        except TopicClosed as e:
            print(f"::error::The topic of {mask(target)} is closed and could not be reopened ({e}); no more uploads to it. "
                  "Reopen it, or give the bot the 'Manage topics' admin right, then re-run this job.")
            failed.append(mask(target))
        finally:
            _CURRENT = None
        if n < len(targets):
            time.sleep(2)
    write_links(result)
    if failed:
        print(f"::error::Posting failed for: {', '.join(failed)}" + ("" if len(failed) < len(targets) else " (every target)"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
    
