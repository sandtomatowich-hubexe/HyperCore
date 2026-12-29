#!/usr/bin/env python3
"""Make a fork that the multi-manager patch does not fit accept the other managers.

Usage: all_managers.py KSU_TREE HEADER

HEADER holds manager_signatures[] entries (the fixed list plus current release certificates). Handles the SukiSU
(apk_sign_keys[] table), FinaSU (the same, with a trusted flag per row), BakaSU (table guarded by
KSU_MULTI_MANAGER_SUPPORT, plus the KernelSU-Next ioctls) and KernelSU-Next (KSU_NEXT_MANAGER_LIST in Kbuild, or the
older single check) layouts. Exits 1 and changes nothing if the tree matches none of them."""
import pathlib
import re
import sys

EXTRA = [  # rifsxd/KernelSU-Next, MamboSU, VortexSU, WildKSU
    ("0x3e6", "79e590113c4c4c0c222978e413a5faa801666957b1212a328e46c00c69821bf7"),
    ("0x384", "a9462b8b98ea1ca7901b0cbdcebfaa35f0aa95e51b01d66e6b6d2c81b97746d8"),
    ("0x381", "67eec44718428adad14e6a9dca57822759aba7e77a8cad7071f6f6704df8bb48"),
    ("0x381", "52d52d8c8bfbe53dc2b6ff1c613184e2c03013e090fe8905d8e3d5dc2658c2e4"),
]
HERE = pathlib.Path(__file__).resolve().parent


def signatures(header):
    found = re.findall(r'\.size\s*=\s*(\w+),\s*\.hash\s*=\s*"([0-9a-f]{64})"', header.read_text())
    unique = {sha: size for size, sha in found + EXTRA}
    return [(size, sha) for sha, size in unique.items()]


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one {old.strip()!r}")
    return text.replace(old, new)


def main(tree, header):
    kernel = pathlib.Path(tree) / "kernel"
    apk = kernel / "manager" / "apk_sign.c"
    code = apk.read_text()
    sigs = signatures(pathlib.Path(header))
    rows = "".join(f'    {{ {size}, "{sha}" }},\n' for size, sha in sigs)
    out = {}
    kbuild = kernel / "Kbuild"
    build = kbuild.read_text() if kbuild.is_file() else ""
    bakasu = "    { EXPECTED_SIZE_KOWX712, EXPECTED_HASH_KOWX712 }, // KOWX712/KernelSU\n"
    single = "\treturn check_v2_signature(path, EXPECTED_MANAGER_SIZE, EXPECTED_MANAGER_HASH);\n"
    table = re.search(r"\}\s*apk_sign_keys\[\]\s*=\s*\{.*?\n(?=\};)", code, re.S)

    finasu = re.compile(r"static apk_sign_key_t apk_sign_keys\[\]\s*=\s*\{.*?\n(?=\};)", re.S)
    if bakasu in code:
        out[apk] = replace_once(code, bakasu, bakasu + rows)
        dispatch = kernel / "supercall" / "dispatch.c"
        text = dispatch.read_text()
        if "ksunext_compat" not in text:
            for anchor, name in (("// 101. HOOK_TYPE - Get hook type", "compat_handlers.c"),
                                 ("    // downstream begin", "compat_table.c")):
                text = replace_once(text, anchor, (HERE / "bakasu" / name).read_text().rstrip("\n"))
            out[dispatch] = text
    elif "APK_SIGN_FLAG_TRUSTED" in code and finasu.search(code):
        # FinaSU: the preset managers are listed but not trusted, and the first row that matches wins
        def trust(found):
            body = found.group(0).replace(', 0, "', ', APK_SIGN_FLAG_TRUSTED, "')
            new = "".join(f'    {{ {size}, "{sha}", APK_SIGN_FLAG_TRUSTED, "extra" }},\n'
                          for size, sha in sigs if sha not in body)
            body = body.rstrip()
            return body + ("" if body.endswith((",", "{", "#endif")) else ",") + "\n" + new
        out[apk] = finasu.sub(trust, code)
    elif table:
        body = table.group(0).rstrip()
        if not body.endswith((",", "{")):  # the last entry may lack a trailing comma, possibly before a comment
            body = re.sub(r"\}(?=[ \t]*(//[^\n]*|/\*[^\n]*\*/)?$)", "},", body)
        out[apk] = code[:table.start()] + body + "\n" + rows + code[table.end():]
    elif "KSU_NEXT_MANAGER_LIST" in code and (found := re.search(r"^(KSU_NEXT_MANAGER_LIST :?= *)(\S+)$", build, re.M)):
        # "size:hash,size:hash"; the size is read as hexadecimal
        have = found.group(2)
        extra = [f"{int(size, 0):#x}:{sha}" for size, sha in sigs if sha not in have]
        out[kbuild] = build[:found.start(2)] + ",".join([have, *extra]) + build[found.end(2):]
    elif single in code:
        checks = "".join(f'\t\t|| check_v2_signature(path, {size}, "{sha}")\n' for size, sha in sigs)
        out[apk] = replace_once(code, single, single.rstrip(";\n") + "\n" + checks + "\t\t;\n")
    else:
        raise ValueError("unknown manager signature layout")

    for path, text in out.items():
        path.write_text(text)
    print(f"{len(sigs)} extra manager signatures added")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:3])
    except (OSError, ValueError) as err:
        sys.exit(f"all_managers: {err}")
