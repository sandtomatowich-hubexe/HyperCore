#!/usr/bin/env bash
# Additions to the build pipeline derived from GKID-Kernels (Ahmed Al-Nassif, GPL-3.0). See NOTICE.md.
# Integration steps for KernelSU-Next, BakaSU, FinaSU and Re-Kernel follow WildKernels/GKI_KernelSU_SUSFS
# and LingLuo17/AnyKernel3 (both GPL-3.0), see CREDITS.md. Sourced by build.sh after functions.sh.

# Apply a patch in the current directory or abort the whole build.
# (functions.sh:apply_patch_file silently skips patches that don't apply.)
require_patch() {
    local p="$1"
    if git apply --check "$p" 2>/dev/null && git apply "$p"; then
        success "Applied $(basename "$p")"
        return 0
    fi
    error "REQUIRED patch does not apply: $(basename "$p") (cwd: $(pwd))"
    command git apply --check "$p" 2>&1 | head -n 8 | sed 's/^/        git: /' >&2 || true
    local why
    why="$(patch_failure_report "$(cat "$p")")"
    [ -n "$why" ] && printf '%s\n' "    the hunks that do not fit:" "$why" >&2
    exit 1
}

# Checkout of the KSU fork that was linked into drivers/
ksu_root_dir() {
    local link="$KSRC/drivers/kernelsu"
    [ -e "$link" ] || { error "drivers/kernelsu not found; no KSU fork was integrated"; exit 1; }
    dirname "$(readlink -f "$link")"
}

# ---------------------------------------------------------------------------------------------------------
# HyperCore identity (build-identity.json, py/identity.py): the kernel release in uname -r, the builder, the name the root
# manager shows as "Kernel driver version", and the banner of the installer.
# ---------------------------------------------------------------------------------------------------------

# The KMI generation of the kernel source ("11" in android14-11), from KMI_GENERATION= in its build.config files; empty when
# the tree does not say. HYPERCORE_KMI_GENERATION overrides it. Nothing is guessed.
kmi_generation_from_source() {
    local f v
    for f in "$KSRC"/build.config.common "$KSRC"/build.config.constants "$KSRC"/build.config.*; do
        [ -f "$f" ] || continue
        v="$(sed -nE 's/^KMI_GENERATION=([0-9]+).*/\1/p' "$f" | head -n 1)"
        if [ -n "$v" ]; then echo "$v"; return 0; fi
    done
    return 0
}

# Sets IDENT_* (brand, build user and host, device, release suffix, kernel release) and writes $WORKDIR/identity-record.json.
resolve_identity() {
    local rec="$WORKDIR/identity-record.json" out
    out="$(python3 "$WORKDIR/py/identity.py" resolve --linux "$LINUX_VERSION" --kmi "${KERNEL_KMI:-}" \
        --kmi-generation "$(kmi_generation_from_source)" --device "${HYPERCORE_DEVICE:-}" --out "$rec")" || {
        error "The kernel identity could not be resolved; stopping before the kernel is compiled"
        exit 1
    }
    eval "$out"
    log "Identity: $IDENT_KERNEL_RELEASE, builder $IDENT_BUILD_USER @ $IDENT_BUILD_HOST, device $IDENT_DEVICE (KMI generation: $IDENT_KMI_GENERATION_SOURCE)"
}

# Put the HyperCore name into the root fork's driver version (KSU_VERSION_FULL in its kernel/Kbuild, which is what the manager
# shows as "Kernel driver version"). Done for every fork that defines it on one line; a fork that does not is recorded as not
# applied (the check after the build says so), never edited blindly.
brand_ksu_driver() {
    local rec="$WORKDIR/identity-record.json" root kbuild tag name
    [ -e "$KSRC/drivers/kernelsu" ] || return 0
    root="$(ksu_root_dir)"; kbuild="$root/kernel/Kbuild"
    if [ ! -f "$kbuild" ] || ! grep -qE '^[[:space:]]*KSU_VERSION_FULL[[:space:]]*[:?]?=' "$kbuild"; then
        warning "This KernelSU fork does not define KSU_VERSION_FULL in kernel/Kbuild; its driver version keeps its own name"
        return 0
    fi
    if grep -E '^[[:space:]]*KSU_VERSION_FULL[[:space:]]*[:?]?=.*\\$' "$kbuild" >/dev/null; then
        warning "KSU_VERSION_FULL spans several lines in this fork; its driver version keeps its own name"
        return 0
    fi
    tag="$(command git -C "$root" describe --tags --abbrev=0 2>/dev/null || true)"
    tag="${tag//[^A-Za-z0-9._-]/_}"
    name="$(python3 "$WORKDIR/py/identity.py" driver-name --record "$rec" --tag "$tag")" || exit 1
    sed -i -E "s|^([[:space:]]*)KSU_VERSION_FULL[[:space:]]*[:?]?=.*|\1KSU_VERSION_FULL := ${name}|" "$kbuild"
    DRIVER_NAME="$name" python3 -c 'import json, os, sys
p = sys.argv[1]
r = json.load(open(p))
r["driver_name_applied"] = os.environ["DRIVER_NAME"]
json.dump(r, open(p, "w"), indent=2)' "$rec"
    log "Root manager driver version: $name"
}

# After the build: what the kernel reports (the image's version line and the driver name) against the record. A release that does
# not match is a failure of the configuration and stops the build; a driver name that is not found is reported (some forks build
# the string in another way) but does not.
verify_identity() {
    local rec="$WORKDIR/identity-record.json" res
    res="$(python3 "$WORKDIR/py/identity.py" verify --record "$rec" --image "${KERNEL_IMAGE:-/nonexistent}")" || exit 1
    log "Identity check: $res"
    if grep -q '"release": "mismatch"' "$rec"; then
        error "The kernel does not report the release $IDENT_KERNEL_RELEASE: $(sed -nE 's/.*"observed": "([^"]*)".*/\1/p' "$rec")"
        exit 1
    fi
    {
        echo "### Kernel identity"
        echo "- release: \`$IDENT_KERNEL_RELEASE\` ($res)"
        echo "- builder: $IDENT_BUILD_USER @ $IDENT_BUILD_HOST"
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
}

# The installer: write the HyperCore banner (AnyKernel3 prints the file `banner`), remove banner blocks that still name the
# template's previous project, and report what is left of it. Needs the timestamp record.
brand_anykernel() {
    local ak="$WORKDIR/anykernel" rec="$WORKDIR/identity-record.json" tsrec="$WORKDIR/timestamp-record.json" ts left
    ts="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["effective_kbuild_build_timestamp"])' "$tsrec")" || exit 1
    python3 "$WORKDIR/py/identity.py" banner --record "$rec" --timestamp "$ts" --build-number "${KBUILD_BUILD_VERSION:-1}" > "$WORKDIR/hypercore-banner.txt" || exit 1
    python3 "$WORKDIR/scripts/anykernel/brand.py" --dir "$ak" --banner "$WORKDIR/hypercore-banner.txt" \
        --brand "$IDENT_BRAND" --community "$IDENT_COMMUNITY_LINE" --version-line "$IDENT_BRAND ${RELEASE:-} (Linux $LINUX_VERSION)" --report "$WORKDIR/installer-branding.json" || exit 1
    left="$(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["leftover"]))' "$WORKDIR/installer-branding.json")"
    if [ "$left" != "0" ]; then
        warning "The installer still mentions the template's previous project ($left place(s)); see installer-branding.json"
        {
            echo "### Installer branding"
            echo "Still mentioned in the installer files:"
            python3 -c 'import json,sys
for x in json.load(open(sys.argv[1]))["leftover"]: print("- " + x["file"] + ":" + str(x["line"]) + " " + x["text"])' "$WORKDIR/installer-branding.json"
        } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    fi
}

# Kernel build timestamp policy (build-timestamp.json, py/build_timestamp.py, HC-REQ-BUILD-TIMESTAMP-001). The policy is
# resolved here, before anything is compiled, and the effective value is what Kbuild receives as KBUILD_BUILD_TIMESTAMP. A
# policy that cannot be resolved stops the build; the host's current time is never used unless the build-time policy was
# selected. The record (policy, source, resolved value, effective value, format and zone, source revision) is kept in
# $WORKDIR/timestamp-record.json and goes into the build metadata.
resolve_build_timestamp() {
    local rec="$WORKDIR/timestamp-record.json" eff
    eff="$(python3 "$WORKDIR/py/build_timestamp.py" plan --repo "$KSRC" --out "$rec")" || {
        error "The build timestamp policy could not be resolved; stopping before the kernel is compiled"
        exit 1
    }
    export KBUILD_BUILD_TIMESTAMP="$eff"
    log "KBUILD_BUILD_TIMESTAMP='$eff' ($(python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); print(r["configured_policy"]+", from "+r["policy_from"]+", source "+r["selected_source"]+(", revision "+r["source_revision"][:12] if r["source_revision"] else ""))' "$rec"))"
}

# After the kernel is built: compare the effective timestamp with what the kernel itself reports. A mismatch stops the build;
# a missing image is recorded as unavailable. The result is written into the record.
verify_build_timestamp() {
    local rec="$WORKDIR/timestamp-record.json" res
    res="$(python3 "$WORKDIR/py/build_timestamp.py" verify --plan "$rec" --image "${KERNEL_IMAGE:-}" --generated "$OUTDIR/include/generated")" || {
        error "The kernel does not report the timestamp that was passed to Kbuild: $res"
        exit 1
    }
    log "Build timestamp $res"
    {
        echo "### Build timestamp"
        python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); v=r["verification"]; print("- policy: "+r["configured_policy"]+" (from "+r["policy_from"]+")"); print("- KBUILD_BUILD_TIMESTAMP: `"+r["effective_kbuild_build_timestamp"]+"`"); print("- kernel reports it: "+v["state"])' "$rec"
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
}

# Install the compiler chosen by the TOOLCHAIN input (toolchains.json, resolved by py/toolchain.py) and put it on PATH.
# Sets CLANG_BIN, TOOLCHAIN_ID, TOOLCHAIN_LABEL, TOOLCHAIN_VERSION (what the installed clang reports) and
# TOOLCHAIN_SOURCE (where it came from), which go into the build metadata.
install_toolchain() {
    local spec key val dir expect archive="${TMPDIR:-/tmp}/toolchain.tar.gz"
    TC_ID="" TC_LABEL="" TC_KIND="" TC_VERSION="" TC_URL="" TC_REF="" TC_CLANG=""
    spec="$(python3 "$WORKDIR/py/toolchain.py" resolve "${TOOLCHAIN:-}" "$KERNEL_VERSION")" || exit 1
    while IFS='=' read -r key val; do
        case "$key" in
            id) TC_ID="$val" ;; label) TC_LABEL="$val" ;; kind) TC_KIND="$val" ;; version) TC_VERSION="$val" ;;
            url) TC_URL="$val" ;; ref) TC_REF="$val" ;; clang) TC_CLANG="$val" ;;
        esac
    done <<< "$spec"
    log "Toolchain: $TC_LABEL (${TC_ID})"
    case "$TC_KIND" in
        antman)
            CLANG_BIN="$WORKDIR/neutron-clang/bin"
            mkdir -p "$WORKDIR/neutron-clang"
            # antman sometimes gets no usable reply from GitHub: try three times before giving up
            local try
            for try in 1 2 3; do
                (cd "$WORKDIR/neutron-clang" && bash <(curl -fsSL --retry 3 "https://raw.githubusercontent.com/Neutron-Toolchains/antman/main/antman") -S) || true
                [ -x "$CLANG_BIN/clang" ] && break
                [ "$try" = 3 ] || { warning "Toolchain download failed (attempt $try of 3); retrying"; sleep $((try * 20)); }
            done
            TOOLCHAIN_SOURCE="https://github.com/Neutron-Toolchains/antman"
            ;;
        aosp|tarball|kleaf|link-file)
            dir="$WORKDIR/toolchain-$TC_ID"
            rm -rf "$dir"; mkdir -p "$dir"
            if [ "$TC_KIND" = link-file ]; then
                TC_URL="$(curl -fsSL --retry 3 "$TC_URL" | grep -om1 'https://[^[:space:]"]*')" || true
            fi
            [ -n "$TC_URL" ] || { error "No download address found for $TC_LABEL"; exit 1; }
            curl -fL --retry 3 -o "$archive" "$TC_URL" || { error "Could not download $TC_LABEL from $TC_URL"; exit 1; }
            tar -xzf "$archive" -C "$dir" || { error "Could not unpack $TC_LABEL from $TC_URL"; exit 1; }
            rm -f "$archive"
            CLANG_BIN="$dir/bin"
            # some archives wrap everything in a top-level folder
            if [ ! -e "$CLANG_BIN/clang" ]; then
                local nested
                nested="$(find "$dir" -mindepth 3 -maxdepth 4 -path '*/bin/clang' | head -n 1)"
                [ -z "$nested" ] || CLANG_BIN="${nested%/clang}"
            fi
            TOOLCHAIN_SOURCE="$TC_URL"
            ;;
        *) error "Unknown toolchain kind '$TC_KIND'"; exit 1 ;;
    esac
    if [ ! -x "$CLANG_BIN/clang" ]; then
        error "Clang not found in ${CLANG_BIN}."
        exit 1
    fi
    TOOLCHAIN_ID="$TC_ID"
    TOOLCHAIN_KIND="$TC_KIND"
    TOOLCHAIN_LABEL="$TC_LABEL"
    TOOLCHAIN_VERSION="$("$CLANG_BIN/clang" --version 2>/dev/null | head -n 1 | sed -nE 's/.*clang version ([0-9]+(\.[0-9]+)*).*/\1/p')"
    # A downloaded prebuilt must be the compiler the registry names: otherwise the wrong archive was fetched
    if [ -n "$TC_VERSION" ] && [ "$TOOLCHAIN_VERSION" != "$TC_VERSION" ]; then
        error "$TC_LABEL reports clang ${TOOLCHAIN_VERSION:-unknown}, but toolchains.json expects $TC_VERSION ($TC_URL)"
        exit 1
    fi
    success "$TC_LABEL ready: clang ${TOOLCHAIN_VERSION:-unknown}"
}

# RKSU, MamboSU and MidoriSU: which repository and branch to integrate. Both default to the projects' own repositories, so the
# RKSU_REPO / RKSU_REF and MAMBOSU_REPO / MAMBOSU_REF repository variables are optional overrides (empty means default).
#   RKSU     rsuntk/KernelSU (Rissu's fork)
#   MamboSU  hzzmonetvn/MamboSU (a fork of RapliVx/KernelSU)
#   MidoriSU midori01/KernelSU
# The branch is found, not assumed: with SUSFS the first of susfs-rksu-master, master, main that exists in that repository
# (git ls-remote), without SUSFS the first of master, main. A branch named in a variable has to exist. Whether the chosen tree
# carries SUSFS itself is decided afterwards (ksu_tree_has_susfs); if it does not, SUSFS is applied as a required patch.
# Sets ROOT_LABEL, ROOT_REPO, ROOT_REF and ROOT_SUSFS_PIN (the fork's own SUSFS pin: RKSU_SUSFS_COMMIT, MAMBOSU_SUSFS_COMMIT or
# MIDORISU_SUSFS_COMMIT; it wins over SUSFS_COMMIT for that fork, because a fork's KernelSU side is written for one SUSFS version).
# KSU_GIT_BASE (default https://github.com) is where repositories are cloned from.
resolve_root_fork() {
    local want base="${KSU_GIT_BASE:-https://github.com}" candidates ref heads
    ROOT_SUSFS_PIN=""
    case "$1" in
        RKSU)  ROOT_LABEL="RKSU";    ROOT_REPO="${RKSU_REPO:-rsuntk/KernelSU}";       want="${RKSU_REF:-}"; ROOT_SUSFS_PIN="${RKSU_SUSFS_COMMIT:-}" ;;
        MAMBO) ROOT_LABEL="MamboSU"; ROOT_REPO="${MAMBOSU_REPO:-hzzmonetvn/MamboSU}"; want="${MAMBOSU_REF:-}"; ROOT_SUSFS_PIN="${MAMBOSU_SUSFS_COMMIT:-}" ;;
        MIDORI) ROOT_LABEL="MidoriSU"; ROOT_REPO="${MIDORISU_REPO:-midori01/KernelSU}"; want="${MIDORISU_REF:-}"; ROOT_SUSFS_PIN="${MIDORISU_SUSFS_COMMIT:-}" ;;
        *) error "resolve_root_fork: unknown root fork '$1'"; return 1 ;;
    esac
    # "command git": the retrying git wrapper prints its progress on stdout, which would end up in the branch list
    for _try in 1 2 3; do
        heads="$(command git ls-remote --heads "$base/$ROOT_REPO" 2>/dev/null | sed 's#.*refs/heads/##')"
        [ -n "$heads" ] && break
        sleep "$((_try * 2))"
    done
    if [ -z "$heads" ]; then
        error "Could not list the branches of $ROOT_REPO ($base/$ROOT_REPO)"
        return 1
    fi
    if [ -n "$want" ]; then
        printf '%s\n' "$heads" | grep -qxF -- "$want" || {
            error "$ROOT_REPO has no branch '$want'. Branches there: $(printf '%s' "$heads" | grep -v '^dependabot/' | head -n 15 | tr '\n' ' ')"
            return 1
        }
        ROOT_REF="$want"
        return 0
    fi
    if susfs_included; then candidates="susfs-rksu-master master main"; else candidates="master main"; fi
    for ref in $candidates; do
        if printf '%s\n' "$heads" | grep -qxF -- "$ref"; then ROOT_REF="$ref"; return 0; fi
    done
    error "$ROOT_REPO has none of: $candidates. Branches there: $(printf '%s' "$heads" | grep -v '^dependabot/' | head -n 15 | tr '\n' ' ') (set the matching _REF variable)"
    return 1
}

# Clone a KernelSU fork at a branch and link it into the kernel tree, the way install_ksun does. The fork's own setup.sh is
# not used: those scripts end with "git checkout <ref> || echo Checkout default branch", and some clone another repository
# than the one they were downloaded from, so a branch that is not there quietly gives the default branch (this is what
# happened to MamboSU in run 128610776652). A direct clone of the named branch cannot do that.
install_ksu_direct() {
    local repo="$1" ref="$2" base="${KSU_GIT_BASE:-https://github.com}" got
    log "Installing KernelSU from $repo @ $ref"
    rm -rf KernelSU
    command git clone -q "$base/$repo" -b "$ref" KernelSU || { error "Could not clone $repo @ $ref"; exit 1; }
    got="$(command git -C KernelSU rev-parse --abbrev-ref HEAD)"
    [ "$got" = "$ref" ] || { error "Cloned $repo is on '$got', not '$ref'"; exit 1; }
    link_ksu_tree
}

# KowSU with SUSFS. KOWSU_SUSFS_REF moves the pin; the patch has to fit the revision it names.
install_kowsu_susfs() {
    local base="${KSU_GIT_BASE:-https://github.com}" ref="${KOWSU_SUSFS_REF:-6dce769e13c22b066ca72303ef2a35444d9de535}"
    rm -rf KernelSU
    command git clone -q "$base/${KOWSU_REPO:-KOWX712/KernelSU}" KernelSU || { error "Could not clone KowSU"; exit 1; }
    command git -C KernelSU checkout -q "$ref" || { error "KowSU has no ref '$ref'"; exit 1; }
    (cd KernelSU && require_patch "$PATCHES_DIR/10_enable_susfs_for_kowsu.patch") || exit 1
    link_ksu_tree
    clone_susfs
    apply_susfs_patches
    python3 "$WORKDIR/scripts/midorisu/input_hook_compat.py" KernelSU || { error "Input hook compatibility step failed"; exit 1; }
    susfs_api_check KernelSU
}

# The KernelSU side of SUSFS and the kernel side have to be of the same SUSFS generation. A fork written for an older or newer
# SUSFS than the kernel-side patch we apply fails to compile (run 132898631476: MamboSU asked for
# CMD_SUSFS_HIDE_SUS_MNTS_FOR_ALL_PROCS, which susfs4ksu v2.4.0 renamed ..._FOR_NON_SU_PROCS). This lists the SUSFS commands and
# functions the KernelSU tree uses that the kernel-side files do not define, before a long compile finds them. It only warns,
# because a name inside a disabled #ifdef would be a false alarm, and writes the finding to the job summary.
# $1 = KernelSU tree, $SUSFS_PATCHES = the kernel-side files of the susfs4ksu checkout.
susfs_api_check() {
    local root="$1" defs name missing="" hint
    defs="$(cat "$SUSFS_PATCHES"/include/linux/susfs*.h "$SUSFS_PATCHES"/fs/susfs.c 2>/dev/null || true)"
    if [ -z "$defs" ]; then
        warning "SUSFS API check skipped: no kernel-side SUSFS files under $SUSFS_PATCHES"
        return 0
    fi
    for name in $(grep -rhoE 'CMD_SUSFS_[A-Z0-9_]+' "$root/kernel" 2>/dev/null | sort -u); do
        grep -qw -- "$name" <<<"$defs" || missing+="$name "
    done
    for name in $(grep -rhoE '\bsusfs_[a-z0-9_]+\(' "$root/kernel" 2>/dev/null | tr -d '(' | sort -u); do
        grep -qw -- "$name" <<<"$defs" && continue
        grep -rqE "^[A-Za-z_].*[[:space:]*]${name}\(.*\)[[:space:]]*\{?[[:space:]]*$" "$root/kernel" 2>/dev/null && continue
        missing+="$name() "
    done
    if [ -z "$missing" ]; then
        log "SUSFS API check: the KernelSU tree and the kernel-side SUSFS agree"
        return 0
    fi
    warning "SUSFS API mismatch: the KernelSU tree uses names that the kernel-side SUSFS ($(sed -nE 's/^#define SUSFS_VERSION[[:space:]]+"?([^"]*)"?.*/\1/p' "$SUSFS_PATCHES"/include/linux/susfs.h 2>/dev/null | head -n 1)) does not define: $missing"
    hint="Pin the kernel-side SUSFS to the version ${ROOT_LABEL:-this fork} was written for: RKSU_SUSFS_COMMIT, MAMBOSU_SUSFS_COMMIT or MIDORISU_SUSFS_COMMIT for one fork, SUSFS_COMMIT for every variant."
    case "$missing" in
        *HIDE_SUS_MNTS_FOR_ALL_PROCS*)
            hint+=" CMD_SUSFS_HIDE_SUS_MNTS_FOR_ALL_PROCS is the name before susfs4ksu commit 4abb488c0 renamed it, so a pin of 4abb488c0^ (the commit before the rename) is the first one to try." ;;
    esac
    warning "$hint"
    {
        echo "### SUSFS API mismatch (${ROOT_LABEL:-KernelSU})"
        echo "Not defined by the kernel-side SUSFS: \`$missing\`"
        echo "$hint"
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    return 0
}

# True when the KernelSU fork already carries SUSFS in its own tree (a SUSFS branch, or SukiSU's layout), so that simonpunk's
# KernelSU-side patch must not be applied on top of it.
ksu_tree_has_susfs() {
    local root="$1"
    [ -f "$root/kernel/extension/susfs.c" ] || grep -qs "KSU_SUSFS" "$root/kernel/Kconfig"
}

# Extra managers' signatures (patches/0001-feat-add-multiple-managers.patch), MM=true.
# The patch targets tiann's apk_sign.c layout. Forks with their own multi-manager support may not
# match it; then the fork's built-in support is used and the +MM tag is left off the zip name.
# All managers: on top of the fixed list of the multiple-managers patch, add the signing certificate of every manager in
# managers.json that publishes an APK (scripts/managers/collect_signatures.py). A manager that cannot be fetched is skipped and
# reported; MM_RELEASE_SIGNATURES=false keeps the fixed list only. The result is in $WORKDIR/manager-signatures.txt.
collect_all_manager_signatures() {
    local root="$1" header="$1/kernel/manager/manager_hash.h" rep="$WORKDIR/manager-signatures.txt"
    : > "$rep"
    if [ "${MM_RELEASE_SIGNATURES:-true}" = "false" ]; then
        log "Manager signatures from releases are switched off (MM_RELEASE_SIGNATURES=false)"
        return 0
    fi
    [ -f "$header" ] || { warning "$header not found; the manager signature list was not extended"; return 0; }
    python3 "$WORKDIR/scripts/managers/collect_signatures.py" --into "$header" --report "$rep" >/dev/null \
        || warning "Collecting manager signatures failed; the fixed list stays"
    if [ -s "$rep" ]; then
        log "Managers accepted by this kernel: $(awk -F'|' '$3=="applied"||$3=="already"{print $2}' "$rep" | tr '\n' ',' | sed 's/,$//')"
        {
            echo "### Manager signatures"
            awk -F'|' '{print "- " $2 ": " $3 ($6 != "" && $3 == "skipped" ? " (" $6 ")" : "")}' "$rep"
        } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    fi
}

# For forks the multi-manager patch does not fit (BakaSU, SukiSU, KernelSU-Next): add the signatures in their own layout
add_fork_managers() {
    local tmp rc=0
    tmp="$(mktemp -d)"; mkdir -p "$tmp/kernel/manager"
    # The same fixed list the other forks get, then the current release certificates on top
    sed -n '/^+static const struct manager_signature manager_signatures/,/^+};/s/^+//p' \
        "$PATCHES_DIR/0001-feat-add-multiple-managers.patch" | sed '/Primary (from Kbuild)/,/},/d' > "$tmp/kernel/manager/manager_hash.h"
    collect_all_manager_signatures "$tmp"
    python3 "$WORKDIR/scripts/managers/all_managers.py" "$1" "$tmp/kernel/manager/manager_hash.h" || rc=1
    rm -rf "$tmp"
    return $rc
}

add_multi_managers() {
    [ "${MM:-false}" = "true" ] || return 0
    local root; root="$(ksu_root_dir)"
    if (cd "$root" && git apply --check "$PATCHES_DIR/0001-feat-add-multiple-managers.patch" 2>/dev/null); then
        (cd "$root" && git apply "$PATCHES_DIR/0001-feat-add-multiple-managers.patch")
        success "Extra manager signatures applied"
        VARIANT+="+MM"
        collect_all_manager_signatures "$root"
    elif [ "$KSU" = "BSU" ] && grep -rqs --include='Kconfig*' 'KSU_MULTI_MANAGER_SUPPORT' "$root/kernel"; then
        export MM_KCONFIG=true
        log "BakaSU has its own multi-manager option; enabling CONFIG_KSU_MULTI_MANAGER_SUPPORT"
        add_fork_managers "$root" || warning "Could not extend BakaSU's manager list"
        VARIANT+="+MM"
    elif add_fork_managers "$root"; then
        success "Extra manager signatures applied"
        VARIANT+="+MM"
    else
        warning "Multi-manager patch does not fit this fork; using the fork's own manager support"
    fi
}

# In-tree integration of a KSU checkout already cloned into ./KernelSU
link_ksu_tree() {
    local drv="$KSRC/drivers"
    [ ! -e "$drv/kernelsu" ] || { error "drivers/kernelsu already exists"; exit 1; }
    [ -f KernelSU/kernel/Kconfig ] && [ -f KernelSU/kernel/Makefile ] \
        || { error "KernelSU checkout has no kernel/Kconfig or kernel/Makefile"; exit 1; }
    ln -s "$(realpath --relative-to="$drv" "$KSRC/KernelSU/kernel")" "$drv/kernelsu"
    grep -q 'obj-.*CONFIG_KSU.*kernelsu/' "$drv/Makefile" || printf '\nobj-$(CONFIG_KSU) += kernelsu/\n' >> "$drv/Makefile"
    grep -q 'source "drivers/kernelsu/Kconfig"' "$drv/Kconfig" || sed -i '/endmenu/i source "drivers/kernelsu/Kconfig"' "$drv/Kconfig"
}

# Patching creates commits (git cherry-pick, merge, commit). A CI runner has no git identity, and git then stops with
# "Committer identity unknown" (or "empty ident name ... not allowed"). This gives the build an identity through the
# environment, so no git config file is modified, and only when git has no usable identity of its own, so an identity
# you configured yourself is kept. Safe to call more than once.
ensure_git_identity() {
    if ! command git var GIT_AUTHOR_IDENT >/dev/null 2>&1; then
        export GIT_AUTHOR_NAME="${GIT_AUTHOR_NAME:-hypercore-ci}"
        export GIT_AUTHOR_EMAIL="${GIT_AUTHOR_EMAIL:-ci@localhost}"
    fi
    if ! command git var GIT_COMMITTER_IDENT >/dev/null 2>&1; then
        export GIT_COMMITTER_NAME="${GIT_COMMITTER_NAME:-hypercore-ci}"
        export GIT_COMMITTER_EMAIL="${GIT_COMMITTER_EMAIL:-ci@localhost}"
    fi
}

# pershoot's two susfs4ksu fixes (they touch only kernel_patches/fs/susfs.c), cherry-picked onto the SUSFS checkout.
# PERSHOOT_SUSFS_URL and PERSHOOT_SUSFS_COMMITS override the source and the commits (the tests use a local repository).
apply_pershoot_susfs_fixes() {
    local url="${PERSHOOT_SUSFS_URL:-https://gitlab.com/pershoot/susfs4ksu.git}" commit
    local -a commits
    read -r -a commits <<< "${PERSHOOT_SUSFS_COMMITS:-6387756d64b3ab9ececefc4523627a9ee05a7519 161c058fed5544a6573d87124f346dadd5c4962d}"

    ( cd "$SUSFS_DIR" \
      && ensure_git_identity \
      && git fetch -q "$url" "${commits[@]}" \
      && for commit in "${commits[@]}"; do git cherry-pick "$commit" || exit 1; done ) \
      || { error "pershoot susfs4ksu fixes failed to apply"; exit 1; }
}

# KernelSU-Next with SUSFS: pershoot's dev-susfs fork already ships SUSFS (no KernelSU-side patch).
# Steps follow WildKernels/GKI_KernelSU_SUSFS.
install_ksun() {
    local repo="${KSUN_REPO:-pershoot/KernelSU-Next}" ref="${KSUN_REF:-dev-susfs}"
    if ! git ls-remote --exit-code "https://github.com/$repo" "refs/heads/$ref" >/dev/null 2>&1; then
        warning "$repo has no branch '$ref'; trying KernelSU-Next/KernelSU-Next"
        repo="KernelSU-Next/KernelSU-Next"
        git ls-remote --exit-code "https://github.com/$repo" "refs/heads/$ref" >/dev/null 2>&1 \
            || { error "No branch '$ref' on pershoot/KernelSU-Next or $repo (set KSUN_REF)"; exit 1; }
    fi
    log "KernelSU-Next from $repo @ $ref"
    export KSUN_USED_REPO="$repo"
    git clone -q "https://github.com/$repo" -b "$ref" KernelSU
    link_ksu_tree

    # Upstream's Kbuild hard-errors at parse time (mrproper) when neither KPROBES nor KSU_SUSFS is set yet
    sed -i 's/$(error "KernelSU requires either CONFIG_KPROBES=y or CONFIG_KSU_SUSFS=y")/$(warning "KernelSU requires either CONFIG_KPROBES=y or CONFIG_KSU_SUSFS=y")/' KernelSU/kernel/Kbuild

    clone_susfs
    if [ "$repo" = "pershoot/KernelSU-Next" ]; then
        apply_pershoot_susfs_fixes
    fi
    apply_susfs_patches
}

# BakaSU: kernel-side compat so the susfs4ksu 50_add patch builds and links.
# The SUSFS patch calls a few hooks that BakaSU may define globally, define statically, or not define at all.
# Each hook is classified from the final source (scripts/bakasu/classify_hooks.py) and handled accordingly:
#   global  -> nothing to do, BakaSU's own implementation is linked
#   static  -> the `static` keyword is removed so BakaSU's real implementation is exported
#   missing -> a weak stub is generated (a strong definition anywhere else always wins, so it can never clash)
# Approach for the stubs from WildKernels/GKI_KernelSU_SUSFS, see CREDITS.md.
bakasu_compat() {
    local root kb mk tool="$WORKDIR/scripts/bakasu/classify_hooks.py"
    local sym st file row refs=() need=() expo=() body="" rows=()
    root="$(ksu_root_dir)"; kb="$root/kernel/Kbuild"; mk="$root/kernel/tools/susfs_compat.mk"

    log "BakaSU @ $(command git -C "$root" rev-parse --short HEAD 2>/dev/null || echo unknown) | SUSFS @ $(command git -C "$SUSFS_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"

    # Kbuild refuses code that isn't a git submodule
    sed -i 's/$(error You should use $(REPO_NAME) as a git submodule instead of copying code directly)/$(warning You should use $(REPO_NAME) as a git submodule instead of copying code directly)/' "$kb"

    # BakaSU can refuse SUSFS revisions it has not caught up with. That guard exists to prevent a kernel that
    # builds but misbehaves, so it is only bypassed on explicit request.
    if [ -f "$mk" ] && grep -q 'Please wait susfs update' "$mk"; then
        if [ "${BSU_ALLOW_SUSFS_MISMATCH:-false}" = "true" ]; then
            warning "Removing BakaSU's SUSFS hard stop on request (BSU_ALLOW_SUSFS_MISMATCH=true); this BakaSU/SUSFS pair is NOT confirmed to work"
            sed -i '/susfs has NOT update with latest KernelSU source/,$d' "$mk"
        else
            error "BakaSU blocks this SUSFS revision ($(command git -C "$SUSFS_DIR" rev-parse --short HEAD)). Pin SUSFS with the SUSFS_COMMIT variable, pin BakaSU with BSU_REF, or set BSU_ALLOW_SUSFS_MISMATCH=true to override at your own risk."
            exit 1
        fi
    fi

    # Only hooks the patched kernel really calls matter
    for sym in my_write_context my_write_access my_setprocattr ksu_setup_preinit_file ksu_preinit_handle_post_execveat; do
        if grep -rqw --include='*.c' --include='*.h' "$sym" "$KSRC/fs" "$KSRC/security" "$KSRC/kernel" "$KSRC/include" "$KSRC/mm" 2>/dev/null; then
            refs+=("$sym")
        fi
    done
    ((${#refs[@]})) || { log "The patched kernel calls none of the BakaSU SUSFS hooks"; return 0; }

    mapfile -t rows < <(python3 "$tool" "$root/kernel" "${refs[@]}")
    {
        echo "### BakaSU SUSFS hook check"
        echo "| Hook | State in BakaSU |"
        echo "|---|---|"
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    for row in "${rows[@]}"; do
        read -r sym st file <<< "$row"
        echo "| \`$sym\` | $st |" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
        case "$st" in
            global)  log "$sym: provided by BakaSU (${file#$root/})" ;;
            static)  expo+=("$sym") ;;
            missing) need+=("$sym") ;;
            *)       error "Unexpected classifier output: $row"; exit 1 ;;
        esac
    done

    if ((${#expo[@]})); then
        python3 "$tool" --export-static "$root/kernel" "${expo[@]}" >/dev/null
        warning "Exported BakaSU's static hooks: ${expo[*]}"
    fi

    ((${#need[@]})) || return 0
    for sym in "${need[@]}"; do
        case "$sym" in
            my_write_context)  body+='__attribute__((weak)) ssize_t my_write_context(struct file *file, char *buf, size_t size) { return -EINVAL; }'$'\n' ;;
            my_write_access)   body+='__attribute__((weak)) ssize_t my_write_access(struct file *file, char *buf, size_t size) { return -EINVAL; }'$'\n' ;;
            my_setprocattr)    body+='__attribute__((weak)) int my_setprocattr(const char *name, void *value, size_t size) { return 0; }'$'\n' ;;
            ksu_setup_preinit_file) body+='__attribute__((weak)) int ksu_setup_preinit_file(struct filename **filename_ptr, struct user_arg_ptr *argv_user) { return -EINVAL; }'$'\n' ;;
            ksu_preinit_handle_post_execveat) body+='__attribute__((weak)) int ksu_preinit_handle_post_execveat(int *fd, struct filename **filename_ptr, void *argv_user, void *envp_user, int *flags, int *retval, int *preinit_fd) { return 0; }'$'\n' ;;
        esac
    done
    { printf '%s\n' '/* Weak SUSFS compat stubs: only used when BakaSU defines no strong version (approach from WildKernels/GKI_KernelSU_SUSFS) */' '#include <linux/fs.h>' 'struct filename;' 'struct user_arg_ptr;'; printf '%s' "$body"; } > "$root/kernel/bakasu_susfs_compat.c"
    grep -q 'bakasu_susfs_compat.o' "$kb" || printf '\n# SUSFS compat stubs\nobj-y += bakasu_susfs_compat.o\n' >> "$kb"
    warning "Added weak SUSFS compat stubs for: ${need[*]}"
}

# FinaSU: its kernel/setup.sh clones upstream tiann/KernelSU, so integrate it in-tree by hand,
# then trust the official FinaSU manager through the second signature slot in Kbuild.
# Approach taken from LingLuo17/AnyKernel3 and WildKernels/GKI_KernelSU_SUSFS.
install_finasu() {
    # Default: before d98db124, whose path_hide.c needs a SUSFS symbol the kernel-side patch does not have (link error).
    # Set FINA_REF=main to follow upstream again.
    local ref="${FINA_REF:-feaa74ea2a33257d9334d0321815d0335580aa40}"
    git clone -q https://github.com/LyraVoid/FinaSU.git KernelSU
    if [ -n "$ref" ]; then git -C KernelSU checkout -q "$ref" || { error "FinaSU has no ref '$ref'"; exit 1; }; fi
    link_ksu_tree

    if susfs_included; then
        if [ -f KernelSU/kernel/extension/susfs.c ]; then
            log "FinaSU ships SUSFS natively; not applying the susfs4ksu KernelSU-side patch"
        else
            warning "FinaSU checkout has no native SUSFS; applying susfs4ksu's KernelSU-side patch"
            clone_susfs
            (cd KernelSU && require_patch "$SUSFS_PATCHES/KernelSU/10_enable_susfs_for_ksu.patch")
        fi
    fi
    # Manager certificate -> second trust slot (otherwise the official KernelSU manager takes over)
    local apk json url size hash
    apk="$(mktemp -d)/manager.apk"
    json="$(curl -fsS --max-time 30 ${GITHUB_TOKEN:+-H "Authorization: Bearer $GITHUB_TOKEN"} https://api.github.com/repos/LyraVoid/FinaSU/releases/latest)" \
        || { error "Could not read FinaSU's latest release"; exit 1; }
    url="$(printf '%s' "$json" | python3 -c "import json,sys; d=json.load(sys.stdin); print(next(a['browser_download_url'] for a in d.get('assets',[]) if a['name'].endswith('.apk')))" 2>/dev/null || true)"
    [ -n "$url" ] || { error "FinaSU latest release has no APK asset"; exit 1; }
    curl -fsSL --retry 3 --max-time 300 -o "$apk" "$url" || { error "Could not download $url"; exit 1; }
    read -r size hash < <(python3 "$WORKDIR/scripts/finasu/extract_manager_cert.py" "$apk" | head -n1)
    [ -n "$size" ] && [ -n "$hash" ] || { error "Could not extract the FinaSU manager certificate"; exit 1; }
    log "FinaSU manager certificate: size=$size sha256=$hash"
    awk -v size="$size" -v hash="$hash" '
        !done && /^ccflags-y \+= -DEXPECTED_HASH=/ {
            print
            print "KSU_EXPECTED_SIZE2 := " size
            print "KSU_EXPECTED_HASH2 := " hash
            print "KSU_SECOND_SIGNATURE_RELEASE := 1"
            done = 1; next
        }
        { print }' KernelSU/kernel/Kbuild > KernelSU/kernel/Kbuild.new && mv KernelSU/kernel/Kbuild.new KernelSU/kernel/Kbuild
    grep -q '^KSU_EXPECTED_HASH2 := ' KernelSU/kernel/Kbuild \
        || { error "Kbuild injection failed (anchor line missing; FinaSU's Kbuild layout changed)"; exit 1; }
}

# FinaSU's Kbuild turns SELinux hiding on only when it recognises the SELinux sources after the SUSFS kernel patch: either
# the hooks SUSFS added, or untouched ones it can hook at run time. Same test here, so a lost feature shows in the log.
finasu_selinux_hide_check() {
    local fs="$KSRC/security/selinux/selinuxfs.c" lsm="$KSRC/security/selinux/hooks.c"
    susfs_included || return 0
    if grep -q 'ksu_selinux_hide_running' "$fs" && grep -q 'ksu_selinux_hide_running' "$lsm"; then
        log "FinaSU SELinux hide: using the hooks from the SUSFS patch"
    elif ! grep -Eq 'ksu_selinux_hide_|fake_status|handle_sel_(write|open)|handle_selinux_setprocattr' "$fs" "$lsm"; then
        log "FinaSU SELinux hide: using FinaSU's own run-time hooks"
    else
        warning "FinaSU SELinux hide will be unavailable: the SELinux sources are only partly hooked"
    fi
}

# Variant tags for optional zram features
apply_extra_features() {
    local feat f
    if [ "${ZSTD:-false}" = "true" ]; then VARIANT+="+ZSTD"; fi
}

# ---------------------------------------------------------------------------------------------------------
# BBRv3: the bundled patch, or an adapted backport only when one is named explicitly
# ---------------------------------------------------------------------------------------------------------

# True when the patch would apply to the current tree, by the same methods as apply_patch_file. Changes nothing.
patch_applies() {
    local data
    data="$(cat "$1")" || return 1
    if echo "$data" | git apply --check - 2>/dev/null; then return 0; fi
    echo "$data" | patch -p1 --fuzz=3 --batch --forward --dry-run >/dev/null 2>&1
}

# BBRv3 is only worth having whole. Half of the 20-patch series would not build, so a candidate has to touch every file
# a complete backport touches.
bbrv3_looks_complete() {
    local f="$1" path
    for path in net/ipv4/tcp_plb.c net/ipv4/tcp_bbr.c include/net/tcp.h net/ipv4/tcp_input.c; do
        grep -qF "+++ b/$path" "$f" || grep -qF "diff --git a/$path " "$f" || return 1
    done
}

# Rank adapted BBRv3 candidates for the selected kernel branch.
bbrv3_rank_candidates() {
    local path score lts=0
    case "${KERNEL_BRANCH:-}" in *-lts*) lts=1 ;; esac

    while IFS= read -r path; do
        [ -n "$path" ] || continue
        score=0

        case "$path" in
            *"$KERNEL_VERSION"*|*android14*) score=$((score + 1)) ;;
        esac

        if [ "$lts" = 1 ]; then
            case "$path" in
                *-lts*|*_lts*|*lts.patch) score=$((score + 2)) ;;
            esac
        fi

        printf '%s|%s\n' "$score" "$path"
    done | sort -t'|' -k1,1nr -k2,2r | cut -d'|' -f2-
}

# Sets BBRV3_VERSION / BBRV3_REPO.
apply_bbrv3() {
    local own="$KERNEL_PATCHES/bbrv3/bbrv3.patch"
    local tmp="${TMPDIR:-/tmp}/bbrv3-backport"
    local cand list sha url="${BBRV3_BACKPORT_URL:-}"

    BBRV3_VERSION=""
    BBRV3_REPO=""
    log "Applying BBRv3 patch"

    if patch_applies "$own" && apply_patch_file "$own"; then
        BBRV3_VERSION="Google"
        BBRV3_REPO="google/bbr"
        return 0
    fi

    warning "The bundled bbrv3.patch does not apply to Linux ${LINUX_VERSION:-$KERNEL_VERSION}"

    # android14-6.1-lts has its own port in this repository (GKI struct layouts preserved); BBR stays next to it
    local lts="$WORKDIR/patches/extra/6.1/bbrv3-lts.patch"
    if [ "${KERNEL_BRANCH:-}" = "android14-6.1-lts" ] && patch_applies "$lts" && apply_patch_file "$lts"; then
        BBRV3_VERSION="workbench backport"
        BBRV3_REPO="dikafarabian/workbench"
        return 0
    fi

    if [ -n "$url" ] && [ "$url" != "none" ]; then
        warning "Looking for an adapted backport in $url"
        rm -rf "$tmp"

        if command git clone -q --depth 1 "$url" "$tmp" 2>/dev/null; then
            # paths are matched inside the clone: the clone directory is itself called bbrv3-backport, which would match everything
            list="$(
                cd "$tmp" && find . -type f -name '*.patch' \
                    \( -ipath '*bbrv3*' -o -ipath '*/bbr/*' \) \
                    -not -ipath '*archived*' 2>/dev/null |
                    sed "s#^\./#$tmp/#" |
                    bbrv3_rank_candidates || true
            )"
            if [ -z "$list" ]; then
                warning "No *.patch with a bbrv3-like path in $url. Top of the repository: $(find "$tmp" -maxdepth 2 -type d -not -path '*/.git*' | sed "s#^$tmp/\?##" | grep -v '^$' | head -n 25 | tr '\n' ' ')"
            else
                log "Backport candidates in $url, best first:"
                printf '%s\n' "$list" | sed "s#^$tmp/#    #" | head -n 20
            fi

            while IFS= read -r cand; do
                [ -n "$cand" ] || continue
                if ! bbrv3_looks_complete "$cand"; then
                    log "    skipped ${cand#"$tmp"/}: not a complete BBRv3 backport (it lacks one of the core TCP files)"
                    continue
                fi
                if ! patch_applies "$cand"; then
                    log "    skipped ${cand#"$tmp"/}: does not apply to this tree"
                    patch_failure_report "$(cat "$cand")" | head -n 8 >&2
                    continue
                fi
                apply_patch_file "$cand" || continue

                sha="$(command git -C "$tmp" rev-parse --short HEAD 2>/dev/null || true)"
                BBRV3_VERSION="adapted${sha:+ $sha}"
                BBRV3_REPO="$(printf '%s' "$url" |
                    sed -E 's#^https?://github.com/##; s#\.git$##')"

                success "BBRv3 (adapted backport) applied from ${cand#"$tmp"/}"
                return 0
            done <<< "$list"

            warning "No backport in $url applies to this kernel"
        else
            warning "Could not fetch $url"
        fi
    fi

    PATCH_OPTIONAL=1 apply_patch_file "$own"
    return 0
}

# Re-Kernel: built in from Sakion-Team/Re-Kernel (steps from LingLuo17/AnyKernel3)
apply_rekernel() {
    [ "${REKERNEL:-false}" = "true" ] || return 0
    local tmp=/tmp/rekernel d="$KSRC/drivers/rekernel"
    rm -rf "$tmp" "$d"
    git clone -q --depth 1 https://github.com/Sakion-Team/Re-Kernel.git "$tmp"
    [ -d "$tmp/LKM-Source" ] || { error "Re-Kernel has no LKM-Source directory (upstream layout changed)"; exit 1; }
    mkdir -p "$d" && cp -a "$tmp/LKM-Source/." "$d/"
    sed -i 's/^obj-m := rekernel\.o$/obj-$(CONFIG_REKERNEL) += rekernel.o/' "$d/Makefile"
    grep -qF 'ccflags-$(CONFIG_REKERNEL_LEGACY_NETLINK) += -DLEGACY_NETLINK' "$d/Makefile" \
        || echo 'ccflags-$(CONFIG_REKERNEL_LEGACY_NETLINK) += -DLEGACY_NETLINK' >> "$d/Makefile"
    sed -i '/^[[:space:]]*depends on MODULES[[:space:]]*$/d' "$d/Kconfig"
    grep -qF 'source "drivers/rekernel/Kconfig"' "$KSRC/drivers/Kconfig" || sed -i '/^endmenu$/i source "drivers/rekernel/Kconfig"' "$KSRC/drivers/Kconfig"
    grep -qF 'obj-$(CONFIG_REKERNEL) += rekernel/' "$KSRC/drivers/Makefile" || echo 'obj-$(CONFIG_REKERNEL) += rekernel/' >> "$KSRC/drivers/Makefile"
    sed -i 's|#include <../android/binder_internal.h>|#include "../android/binder_internal.h"|g' "$d/rekernel_binder.c"
    grep -qF '#include <linux/seq_file.h>' "$d/rekernel_binder.c" || sed -i '/#include <linux\/kprobes.h>/a #include <linux/seq_file.h>' "$d/rekernel_binder.c"
    REKERNEL_VERSION="$(command git -C "$tmp" describe --tags --abbrev=0 2>/dev/null || command git -C "$tmp" rev-parse --short HEAD 2>/dev/null || true)"
    success "Re-Kernel integrated"
    VARIANT+="+REKERNEL"
}

# Apply a patch that may already be in the tree: apply it, skip it if it is already there, abort otherwise
apply_zram_patch() {
    local p="$1"
    if patch -p1 -F 3 --dry-run < "$p" >/dev/null 2>&1; then
        patch -p1 -F 3 --no-backup-if-mismatch < "$p" >/dev/null && success "Applied $(basename "$p")"
    elif patch -p1 -R --dry-run < "$p" >/dev/null 2>&1; then
        log "$(basename "$p") is already applied"
    else
        error "$(basename "$p") does not apply to this kernel"; exit 1
    fi
}

# LZ4KD: upgraded LZ4 + NEON decompressor (vendored from LingLuo17/AnyKernel3), then the LZ4K / LZ4KD /
# LZ4K_OPLUS sources and zram patches from ShirkNeko/SukiSU_patch for this kernel line.
apply_lz4kd() {
    [ "${LZ4KD:-false}" = "true" ] || return 0
    local sp=/tmp/SukiSU_patch pd lz4kd oplus n
    rm -rf "$sp"
    git clone -q --depth 1 https://github.com/ShirkNeko/SukiSU_patch.git "$sp"
    pd="$sp/other/zram/zram_patch/$KERNEL_VERSION"
    lz4kd="$pd/lz4kd.patch"; oplus="$pd/lz4k_oplus.patch"
    for n in "$sp/other/zram/lz4k" "$sp/other/zram/lz4k_oplus" "$lz4kd" "$oplus" "$WORKDIR/zram/lz4" "$WORKDIR/zram/apply_lz4_neon.sh"; do
        [ -e "$n" ] || { error "LZ4KD needs $n, which does not exist (no zram patches for kernel $KERNEL_VERSION upstream?)"; exit 1; }
    done

    log "LZ4KD: upgrading LZ4 and adding the NEON decompressor"
    rm -f lib/lz4/lz4_compress.c lib/lz4/lz4_decompress.c lib/lz4/lz4defs.h lib/lz4/lz4hc_compress.c
    cp -r "$WORKDIR"/zram/lz4/. lib/lz4/
    cp -r "$WORKDIR"/zram/include/linux/. include/linux/
    bash "$WORKDIR/zram/apply_lz4_neon.sh" || { error "apply_lz4_neon.sh failed"; exit 1; }
    if [ -f fs/f2fs/Makefile ] && ! grep -qF 'f2fs-$(CONFIG_F2FS_IOSTAT) += iostat.o' fs/f2fs/Makefile; then
        echo 'f2fs-$(CONFIG_F2FS_IOSTAT) += iostat.o' >> fs/f2fs/Makefile
    fi

    log "LZ4KD: adding LZ4K, LZ4KD and LZ4K_OPLUS"
    cp -r "$sp"/other/zram/lz4k/include/linux/. include/linux/
    cp -r "$sp"/other/zram/lz4k/lib/. lib/
    cp -r "$sp"/other/zram/lz4k/crypto/. crypto/
    cp -r "$sp/other/zram/lz4k_oplus" lib/
    apply_zram_patch "$lz4kd"
    apply_zram_patch "$oplus"
    VARIANT+="+LZ4KD"
}

# The driver version the manager app shows: the -DKSU_VERSION the root driver was really compiled with, read from the
# compiler command files. Empty when it cannot be read (the release button then has no number).
driver_version_code() {
    find -L "$1" -name '.*.o.cmd' -path '*kernelsu*' -exec grep -ohE -- '-DKSU_VERSION=[0-9]{5,}' {} + 2>/dev/null \
        | head -n 1 | cut -d= -f2 || true
}

# Per-zip metadata for the Telegram bot (.github/scripts/telegram_release.py)
write_tg_meta() {
    local zip="$1" rname="" rrepo="" rver="" rcount="" ruapi="" root=""
    case "$KSU" in
        KSU)  rname="KernelSU";      rrepo="tiann/KernelSU" ;;
        BSU)  rname="BakaSU";        rrepo="Baka-SU/BakaSU" ;;
        KSUN) rname="KernelSU-Next"; rrepo="${KSUN_USED_REPO:-KernelSU-Next/KernelSU-Next}" ;;
        FINA) rname="FinaSU";        rrepo="LyraVoid/FinaSU" ;;
        SKSU) rname="SukiSU Nova";   rrepo="${SKSU_REPO:-SukiSU-Nova/SukiSU-Nova}" ;;
        KOWSU) rname="KowSU";        rrepo="${KOWSU_REPO:-KOWX712/KernelSU}" ;;
        RKSU|MAMBO|MIDORI) rname="${ROOT_LABEL:-$KSU}"; rrepo="${ROOT_REPO:-}" ;;
    esac
    if [ -n "$rname" ] && [ -e "$KSRC/drivers/kernelsu" ]; then
        root="$(dirname "$(readlink -f "$KSRC/drivers/kernelsu")")"
        rver="$(command git -C "$root" describe --tags --abbrev=0 2>/dev/null || command git -C "$root" rev-parse --short HEAD 2>/dev/null || true)"
        rcount="$(driver_version_code "${OUTDIR:-$WORKDIR/out}")"
        ruapi="$(grep -rhoE 'KERNEL_SU_UAPI_VERSION[ =,]+[0-9]+' "$root/uapi" 2>/dev/null | grep -oE '[0-9]+$' | head -n 1 || true)"
    fi
    ZIP_NAME="$zip" ROOT_NAME="$rname" ROOT_REPO="$rrepo" ROOT_VER="$rver" ROOT_COUNT="$rcount" ROOT_UAPI="$ruapi" \
    SRC_REPO="$(simplify_gh_url "$KERNEL_REPO")" SRC_BRANCH="$KERNEL_BRANCH" \
    META_SRC_ID="${KERNEL_SOURCE_ID:-}" META_SRC_OVERRIDDEN="$(source_overridden && echo true || echo false)" \
    META_PROV="$(registry provenance "${KERNEL_SOURCE_ID:-}" --format json 2>/dev/null || true)" \
    META_COMMIT="$(command git -C "$KSRC" rev-parse HEAD 2>/dev/null || true)" META_PIN_REQUEST="${KERNEL_PIN_REQUEST:-${KERNEL_EXACT_VERSION:-}}" \
    META_LTO="$LTO" META_COMPILER="${COMPILER_STRING:-}" META_SUSFS="${SUSFS_VERSION:-}" META_LINUX="$LINUX_VERSION" \
    META_VARIANT="$VARIANT" META_OUT="$RELEASE_DIR/${zip%.zip}.meta.json" \
    META_EXTRA="$(cat "$WORKDIR/extra-patches.txt" 2>/dev/null | tr '\n' ',' || true)" \
    META_OPT_SKIPPED="$(sort -u "$WORKDIR/optional-skipped-patches.txt" 2>/dev/null | tr '\n' ',' || true)" \
    META_NOMOUNT_VER="${NOMOUNT_VERSION:-}" META_REKERNEL_VER="${REKERNEL_VERSION:-}" META_BBG_VER="${BBG_VERSION:-}" \
    META_BBRV3_VER="${BBRV3_VERSION:-}" META_BBRV3_REPO="${BBRV3_REPO:-}" \
    META_TC_ID="${TOOLCHAIN_ID:-}" META_TC_LABEL="${TOOLCHAIN_LABEL:-}" META_TC_VERSION="${TOOLCHAIN_VERSION:-}" META_TC_SOURCE="${TOOLCHAIN_SOURCE:-}" \
    META_TS_FILE="$WORKDIR/timestamp-record.json" META_MGR_FILE="$WORKDIR/manager-signatures.txt" \
    META_ID_FILE="$WORKDIR/identity-record.json" META_INST_FILE="$WORKDIR/installer-branding.json" \
    META_FEATURE_STATUS="$(cat "$WORKDIR/feature-status.txt" 2>/dev/null | tr '\n' ',' || true)" \
    python3 - <<'PY'
import json, os
e = os.environ.get
def flag(k): return e(k, "false") == "true"

def _managers():
    """code -> best result of that manager's lookups (applied, already, skipped); a manager may have several repositories"""
    rank, out = {"skipped": 0, "already": 1, "applied": 2}, {}
    path = e("META_MGR_FILE")
    for line in (open(path).read().splitlines() if path and os.path.exists(path) else []):
        parts = line.split("|")
        if len(parts) >= 3 and (parts[0] not in out or rank.get(parts[2], 0) > rank.get(out[parts[0]], 0)):
            out[parts[0]] = parts[2]
    return out

meta = {
    "zip": e("ZIP_NAME"), "variant": e("META_VARIANT"), "linux": e("META_LINUX"),
    "source_repo": e("SRC_REPO"), "source_branch": e("SRC_BRANCH"),
    "source_id": e("META_SRC_ID"), "source_overridden": e("META_SRC_OVERRIDDEN") == "true",
    "commit": e("META_COMMIT"), "pin_request": e("META_PIN_REQUEST"),
    "compiler": e("META_COMPILER"), "lto": e("META_LTO"), "susfs": e("META_SUSFS"),
    "root": {"name": e("ROOT_NAME"), "repo": e("ROOT_REPO"), "version": e("ROOT_VER"), "count": e("ROOT_COUNT"), "uapi": e("ROOT_UAPI")},
    "features": {
        "droidspaces": flag("DROIDSPACES"), "nethunter": flag("NH"), "nomount": flag("NM"),
        "rekernel": flag("REKERNEL"), "zstd": flag("ZSTD"), "lz4kd": flag("LZ4KD"),
        "mm": "+MM" in (e("META_VARIANT") or ""),
    },
    # Optional patches that did not apply to this kernel/root combination (the build went on without them)
    "extra_patches": [x for x in (e("META_EXTRA") or "").split(",") if x],
    "skipped_optional": [x for x in (e("META_OPT_SKIPPED") or "").split(",") if x],
    # Versions of the integrated projects, where the build could read them (tag, else short commit)
    "feature_versions": {k: v for k, v in (("nomount", e("META_NOMOUNT_VER")), ("rekernel", e("META_REKERNEL_VER")),
                                           ("baseband_guard", e("META_BBG_VER")), ("bbrv3", e("META_BBRV3_VER"))) if v},
    # The kernel's identity (release, builder, driver name) and whether the kernel reports it; the installer's branding result
    "identity": (json.load(open(e("META_ID_FILE"))) if e("META_ID_FILE") and os.path.exists(e("META_ID_FILE")) else {}),
    "installer": (json.load(open(e("META_INST_FILE"))) if e("META_INST_FILE") and os.path.exists(e("META_INST_FILE")) else {}),
    # Managers whose signature this kernel accepts beyond its own (all-managers option): code -> applied / already / skipped
    "managers": _managers(),
    # What the build recorded for the features it integrates itself: applied / skipped / not_attempted
    "toolchain": {k: v for k, v in (("id", e("META_TC_ID")), ("label", e("META_TC_LABEL")), ("version", e("META_TC_VERSION")), ("source", e("META_TC_SOURCE"))) if v},
    "build_timestamp": (json.load(open(e("META_TS_FILE"))) if e("META_TS_FILE") and os.path.exists(e("META_TS_FILE")) else {}),
    "feature_status": dict(x.split("=", 1) for x in (e("META_FEATURE_STATUS") or "").split(",") if "=" in x),
    # Repository a feature really came from when it is not the default one (BBRv3: Google's, or WildKernels' backport)
    "feature_repos": {k: v for k, v in (("bbrv3", e("META_BBRV3_REPO")),) if v},
}
try:
    # Who controls the source and which external project it comes from, so notifications never present an upstream
    # branch as a HyperCore one
    prov = json.loads(e("META_PROV") or "null")
except ValueError:
    prov = None
if prov:
    meta["provenance"] = {k: prov.get(k) for k in ("role", "kind", "upstream_repo", "upstream_branch", "credits")}
with open(e("META_OUT"), "w") as f:
    json.dump(meta, f, indent=1)
PY
}

# ---------------------------------------------------------------------------------------------------------
# Exact kernel version selection and reproducibility records
# ---------------------------------------------------------------------------------------------------------

# Clone the kernel source. Without KERNEL_EXACT_VERSION this is the original shallow clone of the branch tip.
# With it, the branch history is fetched commit-only (no file contents), the commit that carries exactly that
# Linux version is found from the Makefile (py/resolve_kernel_commit.py) and checked out.
# latest-stable / latest-lts become one exact version of the selected kernel line, from kernel.org's release list.
# KERNEL_PIN_REQUEST remembers what was asked. Any other value is left alone. Never substitutes: failing to read the
# list, or a line kernel.org does not list, is an error.
resolve_pin_keyword() {
    local kind exact
    kind="$(python3 "${WORKDIR:-.}/py/kernel_versions.py" classify "${KERNEL_EXACT_VERSION:-}")" || return 1
    case "$kind" in
        latest-stable|latest-lts)
            exact="$(python3 "${WORKDIR:-.}/py/kernel_versions.py" resolve --line "$KERNEL_VERSION" --pin "$kind")" \
                || { error "Could not resolve '$KERNEL_EXACT_VERSION' for the $KERNEL_VERSION line, see the problem above"; return 1; }
            KERNEL_PIN_REQUEST="$kind"
            KERNEL_EXACT_VERSION="$exact"
            ;;
    esac
}

clone_kernel_source() {
    if [ -z "${KERNEL_EXACT_VERSION:-}" ]; then
        if kernel_version_eq "$KERNEL_VERSION" "6.1"; then
            git clone -q --depth=1 --recurse-submodules "$KERNEL_REPO" -b "$KERNEL_BRANCH" "$KSRC"
        else
            git clone -q --depth=1 "$KERNEL_REPO" -b "$KERNEL_BRANCH" "$KSRC"
        fi
        return 0
    fi

    python3 "$WORKDIR/py/kernelver.py" "$KERNEL_VERSION" "$KERNEL_EXACT_VERSION" || exit 1
    resolve_pin_keyword || exit 1
    # The first job resolves the pin once and hands every build the same commit, so a push that lands while the matrix
    # runs cannot give two variants different sources. Without it (build.sh run by hand) the pin is resolved here.
    local pin="${KERNEL_PIN_COMMIT:-$KERNEL_EXACT_VERSION}"
    log "Exact kernel version requested: ${KERNEL_PIN_REQUEST:-$KERNEL_EXACT_VERSION} (base $KERNEL_VERSION)"

    # Servers that do not support partial clones ignore the filter and send the full history instead
    git clone -q --filter=tree:0 --no-checkout --single-branch "$KERNEL_REPO" -b "$KERNEL_BRANCH" "$KSRC"
    local res sha
    res="$(python3 "$WORKDIR/py/resolve_kernel_commit.py" "$KSRC" "refs/remotes/origin/$KERNEL_BRANCH" "$KERNEL_VERSION" "$pin")" \
        || { error "Could not resolve '$pin' on $KERNEL_BRANCH, see the problem above"; exit 1; }
    sha="$(printf '%s' "$res" | python3 -c 'import json,sys; print(json.load(sys.stdin)["commit"])')"
    # For a commit pin, the Linux version is whatever that commit's Makefile reports
    KERNEL_PIN_EXPECTED_VERSION="$(printf '%s' "$res" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')"
    # A pinned version must match what the commit reports. The first job resolved both, so a mismatch means the history moved.
    if [[ "$KERNEL_EXACT_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && [ "$KERNEL_EXACT_VERSION" != "$KERNEL_PIN_EXPECTED_VERSION" ]; then
        error "Commit $sha reports Linux $KERNEL_PIN_EXPECTED_VERSION but Linux $KERNEL_EXACT_VERSION was requested. Not substituting"
        exit 1
    fi
    log "$pin is commit $sha (Linux $KERNEL_PIN_EXPECTED_VERSION)"
    command git -C "$KSRC" checkout -q --detach "$sha"
    if kernel_version_eq "$KERNEL_VERSION" "6.1"; then
        command git -C "$KSRC" submodule update --init --recursive --depth 1 -q \
            || command git -C "$KSRC" submodule update --init --recursive -q
    fi
}

# The checked-out tree must report exactly the version that was asked for
verify_exact_kernel_version() {
    [ -n "${KERNEL_EXACT_VERSION:-}" ] || return 0
    local expected="${KERNEL_PIN_EXPECTED_VERSION:-$KERNEL_EXACT_VERSION}"
    if [ "${LINUX_VERSION%%[!0-9.]*}" != "$expected" ]; then
        error "Requested Linux $expected ($KERNEL_EXACT_VERSION) but the source reports $LINUX_VERSION"
        exit 1
    fi
}

# Record exactly what was built from, for reproducibility (job summary, build env, release notes).
# Everything is read back from the checked-out tree, then compared with what was configured.
record_kernel_source() {
    local sha origin branch tag link subs repo_label
    sha="$(command git -C "$KSRC" rev-parse HEAD)"
    origin="$(command git -C "$KSRC" remote get-url origin 2>/dev/null || true)"
    branch="$(command git -C "$KSRC" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
    tag="$(command git -C "$KSRC" describe --tags --exact-match HEAD 2>/dev/null || true)"
    subs="$(command git -C "$KSRC" submodule status 2>/dev/null | sed 's/^[ +-]//' || true)"

    # the tree must come from the configured repository and branch
    [ "${origin%.git}" = "${KERNEL_REPO%.git}" ] \
        || { error "Kernel source mismatch: configured $KERNEL_REPO but the checkout came from ${origin:-unknown}"; exit 1; }
    if [ -z "${KERNEL_EXACT_VERSION:-}" ] && [ "$branch" != "$KERNEL_BRANCH" ]; then
        error "Kernel source mismatch: configured branch $KERNEL_BRANCH but the checkout is on ${branch:-unknown}"; exit 1
    fi

    KERNEL_COMMIT="$sha"
    repo_label="$(simplify_gh_url "$origin")"
    case "$origin" in
        *github.com*) link="https://github.com/$repo_label/commit/$sha" ;;
        *)            link="${origin%.git}/+/$sha" ;;
    esac
    # Who controls this source, for every report: a HyperCore-managed source and the upstream project it tracks are
    # always named separately, and an external project is never presented as HyperCore's.
    local prov_role prov_kind prov_up_repo prov_up_branch overridden=false
    source_overridden && overridden=true
    read -r prov_role prov_kind prov_up_repo prov_up_branch <<< "$(registry provenance "${KERNEL_SOURCE_ID:-}" --format json 2>/dev/null \
        | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p.get("role") or "unknown", p.get("kind") or "-", p.get("upstream_repo") or "-", p.get("upstream_branch") or "-")' 2>/dev/null || echo "unknown - - -")"
    [ "$prov_kind" = "-" ] && prov_kind=""; [ "$prov_up_repo" = "-" ] && prov_up_repo=""; [ "$prov_up_branch" = "-" ] && prov_up_branch=""
    {
        echo "KERNEL_SOURCE_ID=${KERNEL_SOURCE_ID:-}"
        echo "KERNEL_SOURCE_ROLE=${prov_role:-unknown}"
        echo "KERNEL_SOURCE_KIND=$prov_kind"
        echo "KERNEL_SOURCE_OVERRIDDEN=$overridden"
        echo "KERNEL_UPSTREAM_REPO=$prov_up_repo"
        echo "KERNEL_UPSTREAM_BRANCH=$prov_up_branch"
    } >> "$GITHUB_ENV"
    {
        echo "KERNEL_COMMIT=$sha"
        echo "KERNEL_EXACT_REQUESTED=${KERNEL_PIN_REQUEST:-${KERNEL_EXACT_VERSION:-}}"
        echo "KERNEL_SOURCE_URL=$origin"
        echo "KERNEL_SOURCE_REPO=$repo_label"
        echo "KERNEL_SOURCE_BRANCH=$KERNEL_BRANCH"
        echo "KERNEL_TAG=$tag"
    } >> "$GITHUB_ENV"
    log "Kernel source: $origin, branch $KERNEL_BRANCH, commit ${sha:0:12}${tag:+, tag $tag}, Linux $LINUX_VERSION ($([ "$overridden" = true ] && echo "custom source, not assessed" || registry provenance "${KERNEL_SOURCE_ID:-}" 2>/dev/null || echo "source role unknown"))"
    {
        echo "### Kernel source"
        if [ "$overridden" = true ]; then
            echo "The kernel is fetched from a repository set by a repository variable. HyperCore has not assessed it. It is not part of this repository."
        elif [ "$prov_role" = managed ]; then
            echo "The kernel is fetched from a repository managed by HyperCore, which tracks an external upstream project. It is not part of this repository."
        else
            echo "The kernel is fetched from an external project's repository, not managed by HyperCore. It is not part of this repository."
        fi
        echo
        echo "| | |"
        echo "|---|---|"
        echo "| This repository (workflow) | ${GITHUB_REPOSITORY:-unknown} @ \`${GITHUB_SHA:0:12}\` |"
        echo "| Kernel source repository | [$origin]($origin) ($KERNEL_REPO_ORIGIN) |"
        echo "| Kernel source branch | \`$KERNEL_BRANCH\` ($KERNEL_BRANCH_ORIGIN) |"
        echo "| Resolved commit | [\`$sha\`]($link) |"
        echo "| Tag | ${tag:-none} |"
        echo "| Kernel base | $KERNEL_VERSION |"
        echo "| Registry source | \`${KERNEL_SOURCE_ID:-unknown}\`$(source_overridden && echo ' (replaced by a repository variable)') |"
        echo "| Source role | $(registry provenance "$KERNEL_SOURCE_ID" 2>/dev/null || echo unknown) |"
        echo "| Upstream project | $(registry provenance "$KERNEL_SOURCE_ID" --format json 2>/dev/null | python3 -c 'import json,sys; p=json.load(sys.stdin); print("%s @ %s" % (p["upstream_repo"], p["upstream_branch"]))' 2>/dev/null || echo unknown) |"
        echo "| Device status | $(source_overridden && echo 'not assessed, the source was replaced by a repository variable' || registry status "$KERNEL_SOURCE_ID" ${HYPERCORE_DEVICE:+"$HYPERCORE_DEVICE"} 2>/dev/null || echo unknown) |"
        echo "| Requested exact version or commit | ${KERNEL_PIN_REQUEST:-${KERNEL_EXACT_VERSION:-none (branch default)}} |"
        echo "| Resolved Linux version | $LINUX_VERSION |"
        echo "| Resolved commit | \`$(command git -C "$KSRC" rev-parse HEAD)\` |"
        echo "| Linux version | $LINUX_VERSION |"
        if [ -n "$subs" ]; then
            echo "| Submodules | $(printf '%s' "$subs" | sed 's/ (.*//' | awk '{printf "`%s` %s<br>", substr($1,1,12), $2}') |"
        fi
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
}

# SUSFS revision actually used (the branch tip unless pinned)
record_patch_sources() {
    local sc
    sc="$(command git -C "$SUSFS_DIR" rev-parse HEAD 2>/dev/null || true)"
    [ -n "$sc" ] || return 0
    echo "SUSFS_COMMIT_USED=$sc" >> "$GITHUB_ENV"
    {
        echo "### Patch sources"
        echo "| | |"
        echo "|---|---|"
        echo "| susfs4ksu | [\`${sc:0:12}\`](https://gitlab.com/simonpunk/susfs4ksu/-/commit/$sc) (${SUSFS_COMMIT:-branch tip} requested) |"
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
}

# Patches that were skipped because they do not apply. Normally only reported; with an exact kernel
# version they are an error, because a silently missing patch means a silently missing feature.
report_skipped_patches() {
    local o="$WORKDIR/optional-skipped-patches.txt" c="$WORKDIR/patch-compat-report.txt" unver
    if [ -s "$o" ]; then
        sort -u "$o" > "$RELEASE_DIR/optional-skipped-patches.txt"
        {
            echo "### Optional patches that did not apply"
            echo "The build continued without them."
            sed 's/^/- /' "$RELEASE_DIR/optional-skipped-patches.txt"
        } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
        warning "Optional patches that did not apply: $(tr '\n' ' ' < "$RELEASE_DIR/optional-skipped-patches.txt")"
    fi
    if [ -s "$c" ]; then
        sort -u "$c" > "$RELEASE_DIR/patch-compat-report.txt"
        unver="$(awk -F'|' '$2=="applied" && $3!="verified"' "$RELEASE_DIR/patch-compat-report.txt" | wc -l)"
        if [ "$unver" -gt 0 ]; then
            {
                echo "### Patch compatibility"
                echo "$unver patches applied (each passed a dry run against the source tree) without a recorded verification for Linux ${LINUX_VERSION:-unknown}. Per patch: patch-compat-report.txt in the artifacts; the record is patch-compat.json."
            } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
        fi
    fi
    local f="$WORKDIR/skipped-patches.txt"
    [ -s "$f" ] || return 0
    sort -u "$f" > "$RELEASE_DIR/skipped-patches.txt"
    {
        echo "### Patches that did not apply"
        sed 's/^/- /' "$RELEASE_DIR/skipped-patches.txt"
    } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    warning "Patches that did not apply: $(tr '\n' ' ' < "$RELEASE_DIR/skipped-patches.txt")"
    if [ -n "${KERNEL_EXACT_VERSION:-}" ] && [ "${ALLOW_SKIPPED_PATCHES:-false}" != "true" ]; then
        error "Linux $KERNEL_EXACT_VERSION was requested and the patches above do not apply to it. Pin SUSFS with SUSFS_COMMIT, pick another version, or set the ALLOW_SKIPPED_PATCHES variable to true to build without them."
        exit 1
    fi
}

# Record what really ended up in the kernel, so the release notes do not assume it. Called once the config has been
# generated ($OUTDIR/.config). Writes "name=state" lines for write_tg_meta:
#   applied        the integration step succeeded and the resolved config / source tree confirms it
#   skipped        the build tried, and the evidence is missing
#   not_attempted  not tried for this kernel or variant
record_feature_status() {
    local cfg="$OUTDIR/.config" out="$WORKDIR/feature-status.txt" st
    : > "$out"
    has() { grep -q "^$1=y" "$cfg" 2>/dev/null; }

    # NTSync: patched in for kernels below 6.12 only (NTSYNC_PATCHED is set by build.sh when both patches applied)
    if kernel_version_lt "$KERNEL_VERSION" "6.12"; then
        st=skipped; [ "${NTSYNC_PATCHED:-}" = "1" ] && has CONFIG_NTSYNC && st=applied
    else
        st=not_attempted
    fi
    echo "ntsync=$st" >> "$out"

    # Baseband Guard: setup script ran (BBG_SETUP_OK) and the option survived into the resolved config
    st=skipped; [ "${BBG_SETUP_OK:-}" = "1" ] && has CONFIG_BBG && st=applied
    echo "baseband_guard=$st" >> "$out"

    # BBRv3: a patch was applied (BBRV3_VERSION is set only then), its new file exists, and BBR is built in
    st=skipped
    [ -n "${BBRV3_VERSION:-}" ] && [ -f "$KSRC/net/ipv4/tcp_plb.c" ] && has CONFIG_TCP_CONG_BBR && st=applied
    echo "bbrv3=$st" >> "$out"

    # MGLRU: no patch of its own, so the resolved config is the evidence
    st=skipped; has CONFIG_LRU_GEN && has CONFIG_LRU_GEN_ENABLED && st=applied
    echo "mglru=$st" >> "$out"
    unset -f has
}

# ---------------------------------------------------------------------------------------------------------
# Kernel source configuration (repository and branch), independent of the repository running the workflow
# ---------------------------------------------------------------------------------------------------------

# Accept https://host/path or owner/repo (GitHub shorthand); anything else is refused
normalize_kernel_repo() {
    local r="${1%/}"
    case "$r" in
        https://*) printf '%s\n' "$r" ;;
        */*)       case "$r" in *:*|*" "*) return 1 ;; esac; printf 'https://github.com/%s\n' "$r" ;;
        *)         return 1 ;;
    esac
}

# Where the kernel comes from, and why. Most specific first:
#   1. KERNEL_REPO_<base> / KERNEL_BRANCH_<base>   any base, written like 6_1, 5_10, 6_12
#   2. 6.1 only: KERNEL_REPO, and KERNEL_BRANCH (or KERNEL_BRANCH_NH for NetHunter builds)
#   3. the built-in default of the source registry (sources.json): the device source for 6.1, the Android Common
#      Kernel -lts branches for the other lines
# Layers 1 and 2 are the repository variables and win over the registry. "6.1 only" is the registry's
# legacy_override_line, which keeps the unsuffixed variables working exactly as before.
# Sets KERNEL_REPO, KERNEL_BRANCH, KERNEL_KMI, KERNEL_SOURCE_ID and, for the build summary, where each value came from.
resolve_kernel_source_config() {
    local key="${KERNEL_VERSION//./_}" repo="" branch="" kmi="" repo_src="" branch_src="" v
    local def_repo="" def_branch="" source_id="" variant_flag="" legacy_line

    IFS='|' read -r def_repo def_branch kmi source_id repo_src branch_src variant_flag <<< "$(resolve_kernel_source "$KERNEL_VERSION")"
    [ -n "$def_repo" ] && [ -n "$def_branch" ] || { error "No kernel source is defined for base $KERNEL_VERSION"; exit 1; }
    repo="$def_repo"; branch="$def_branch"
    legacy_line="$(registry legacy-override-line)" || { error "sources.json has no legacy_override_line"; exit 1; }

    if kernel_version_eq "$KERNEL_VERSION" "$legacy_line"; then
        if [ -n "${KERNEL_REPO:-}" ] && [ "${KERNEL_REPO%/}" != "$def_repo" ]; then
            repo="$KERNEL_REPO"; repo_src="variable KERNEL_REPO"
        fi
        if [ -n "$variant_flag" ]; then
            v="KERNEL_BRANCH_${variant_flag}"
            if [ -n "${!v:-}" ]; then branch="${!v}"; branch_src="variable $v"; fi
        else
            if [ -n "${KERNEL_BRANCH:-}" ]; then branch="$KERNEL_BRANCH"; branch_src="variable KERNEL_BRANCH"; fi
        fi
    fi

    if ! kernel_version_eq "$KERNEL_VERSION" "$legacy_line" && { [ -n "${KERNEL_REPO:-}" ] || [ -n "${KERNEL_BRANCH:-}" ]; }; then
        warning "KERNEL_REPO and KERNEL_BRANCH only apply to the ${legacy_line} base; use KERNEL_REPO_${key} and KERNEL_BRANCH_${key} for $KERNEL_VERSION"
    fi
    v="KERNEL_REPO_$key";   if [ -n "${!v:-}" ]; then repo="${!v}";   repo_src="variable $v";   fi
    v="KERNEL_BRANCH_$key"; if [ -n "${!v:-}" ]; then branch="${!v}"; branch_src="variable $v"; fi

    local raw="$repo"
    repo="$(normalize_kernel_repo "$raw")" \
        || { error "Kernel source '$raw' (${repo_src}) must be an https:// URL or owner/repo"; exit 1; }
    [[ "$branch" =~ ^[A-Za-z0-9._/+-]+$ ]] \
        || { error "Kernel branch '$branch' (${branch_src}) contains characters that are not allowed"; exit 1; }

    KERNEL_REPO="$repo"; KERNEL_BRANCH="$branch"; KERNEL_KMI="$kmi"; KERNEL_SOURCE_ID="$source_id"
    KERNEL_REPO_ORIGIN="$repo_src"; KERNEL_BRANCH_ORIGIN="$branch_src"
    log "Kernel source: $KERNEL_REPO ($repo_src), branch $KERNEL_BRANCH ($branch_src)"
}

# Check, before any build job starts, that a pinned version or commit exists in the given source. It makes the same
# commit-only (partial) clone as clone_kernel_source and runs the same resolver, but downloads no file contents.
# Prints the resolved commit on success. On failure the reason goes to stderr and the status is 1.
preflight_pin_for() {  # preflight_pin_for <repo> <branch> <kernel line> <version or commit>
    local repo="$1" branch="$2" line="$3" pin="$4" dir res rc
    dir="$(mktemp -d)"
    GIT_CLONE_PROTECTION_ACTIVE=false git clone -q --filter=tree:0 --no-checkout --single-branch "$repo" -b "$branch" "$dir" 2>/dev/null \
        || { rm -rf "$dir"; error "Could not clone branch $branch of $repo to check $pin"; return 1; }
    res="$(python3 "${WORKDIR:-.}/py/resolve_kernel_commit.py" "$dir" "refs/remotes/origin/$branch" "$line" "$pin")"; rc=$?
    rm -rf "$dir"
    [ "$rc" -eq 0 ] || return 1
    # Set for the caller (this function must not run in a subshell): the full commit and the Linux version it reports
    PIN_COMMIT="$(printf '%s' "$res" | python3 -c 'import json,sys; print(json.load(sys.stdin)["commit"])')"
    PIN_VERSION="$(printf '%s' "$res" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')"
    echo "$pin resolves to $PIN_COMMIT (Linux $PIN_VERSION)"
}

# The same check for the kernel source that the current KERNEL_VERSION and variables select
# Sets PIN_COMMIT and PIN_VERSION, and KERNEL_PIN_REQUEST when a latest-* selector was turned into a version.
preflight_pin() {
    [ -n "${KERNEL_EXACT_VERSION:-}" ] || return 0
    resolve_pin_keyword || return 1
    resolve_kernel_source_config >/dev/null || return 1
    preflight_pin_for "$KERNEL_REPO" "$KERNEL_BRANCH" "$KERNEL_VERSION" "$KERNEL_EXACT_VERSION" || {
        [ -z "${KERNEL_PIN_REQUEST:-}" ] \
            || error "${KERNEL_PIN_REQUEST} means Linux $KERNEL_EXACT_VERSION on the $KERNEL_VERSION line, but the selected source does not have it. Not substituting another version"
        return 1
    }
}

# Optional, read-only compatibility probe (repository variable HYPERCORE_PROBE=true). It reads the cloned source and the
# generated .config and writes a report next to the build artifacts and into the job summary. It changes nothing: not the
# source, not LOCALVERSION, no commit. A failing probe only prints a warning, so it can never break a build.
# Needs KSRC, OUTDIR and RELEASE_DIR. See PROBE.md.
run_compat_probe() {
    [ "${HYPERCORE_PROBE:-}" = "true" ] || return 0
    local out="${RELEASE_DIR:?}" name="${VARIANT:-build}" sha7
    sha7="$(command git -C "$KSRC" --no-optional-locks rev-parse --short HEAD 2>/dev/null || true)"
    mkdir -p "$out"
    if python3 "${WORKDIR:-.}/py/module_probe.py" --src "$KSRC" --config "$OUTDIR/.config" \
            --kernel-name "${KERNEL_NAME:-}" --run-num="${RUN_NUM:-}" --sha7 "$sha7" --brand "${HYPERCORE_PROBE_BRAND:-HyperCore}" \
            --release-suffix "${IDENT_RELEASE_SUFFIX:-}" \
            --json "$out/probe-$name.json" --markdown "$out/probe-$name.md" >/dev/null; then
        [ -z "${GITHUB_STEP_SUMMARY:-}" ] || cat "$out/probe-$name.md" >> "$GITHUB_STEP_SUMMARY"
        log "Compatibility probe written to probe-$name.md and probe-$name.json (read-only, nothing was changed)"
    else
        warning "The compatibility probe failed. The build continues unchanged."
    fi
    return 0
}

# The registry's view of the Linux version this build really has: the supported range of the source (an error) and
# whether a build or boot of it was recorded (information). Needs LINUX_VERSION and resolve_kernel_source_config.
enforce_version_policy() {
    local custom=""
    source_overridden && custom="$KERNEL_VERSION"
    registry version-check --kernel-version "$KERNEL_VERSION" --source "${KERNEL_SOURCE:-}" --version "$LINUX_VERSION" \
        ${HYPERCORE_DEVICE:+--device "$HYPERCORE_DEVICE"} --custom-lines "$custom" >/dev/null \
        || { error "Linux $LINUX_VERSION is not supported by this source, see the problem above"; exit 1; }
}

# True when a repository variable replaced the registry's repository or branch (needs resolve_kernel_source_config
# to have run). The registry's compatibility assessment then no longer describes what will be built.
source_overridden() {
    [[ "${KERNEL_REPO_ORIGIN:-}" == variable* || "${KERNEL_BRANCH_ORIGIN:-}" == variable* ]]
}

# Space-separated kernel lines whose source is currently replaced by repository variables
overridden_lines() {
    local line out=()
    for line in $(registry lines); do
        ( KERNEL_VERSION="$line"; resolve_kernel_source_config >/dev/null 2>&1; source_overridden ) && out+=("$line")
    done
    echo "${out[*]:-}"
}

# Refuse a kernel source that is unsupported for the target device, or a not-verified one chosen explicitly without
# ALLOW_UNVERIFIED. The workflow checks this once in its first job; this repeats it so build.sh cannot be run around it.
# Needs resolve_kernel_source_config to have run.
enforce_source_gate() {
    local custom=""
    source_overridden && custom="$KERNEL_VERSION"
    registry gate --kernel-version "$KERNEL_VERSION" --source "${KERNEL_SOURCE:-}" \
        ${HYPERCORE_DEVICE:+--device "$HYPERCORE_DEVICE"} \
        --allow-unverified "${ALLOW_UNVERIFIED:-false}" --custom-lines "$custom" >/dev/null \
        || { error "Kernel source $KERNEL_VERSION is not allowed for this device, see the problems above"; exit 1; }
}

# Extra patches taken from dikafarabian/workbench (patches/extra/6.1); ds4, boeffla and sss from LuminaireProtocol. Off unless EXTRA_PATCHES is "all" or a comma
# separated list of: bore le9uo kcompressd reflex adios fixmap ds4 boeffla sss bypass brutal. Each is optional: one that does not apply is skipped.
# bbrv3 in that list also tries workbench's android14-6.1-lts backport when no other BBRv3 patch applied.
extra_wanted() {
    local list=",${EXTRA_PATCHES:-},"
    [[ "$list" == *",all,"* || "$list" == *",$1,"* ]]
}

apply_extra_patches() {
    # these live in this repository; KERNEL_PATCHES is the downloaded third-party patch collection
    local dir="$WORKDIR/patches/extra/6.1" id file label symbols
    : > "$WORKDIR/extra-patches.txt"
    kernel_version_eq "$KERNEL_VERSION" "6.1" || return 0
    while IFS='|' read -r id label symbols; do
        extra_wanted "$id" || continue
        file="$dir/$id.patch"
        if patch_applies "$file" && apply_optional_patch_file "$file"; then
            echo "$label" >> "$WORKDIR/extra-patches.txt"
            EXTRA_SYMBOLS+=" $symbols"
        else
            warning "Extra patch $label does not apply to Linux ${LINUX_VERSION:-$KERNEL_VERSION}; skipped"
            patch_failure_report "$(cat "$file")" >&2 || true
            echo "$id.patch" >> "$WORKDIR/optional-skipped-patches.txt"
        fi
    done <<'LIST'
bore|BORE 7.0.1|SCHED_BORE
le9uo|le9uo 1.15|
kcompressd|Kcompressd 0.5|KCOMPRESSD CRYPTO_LZ4HC
reflex|Reflex 0.4.0|CPU_FREQ_GOV_REFLEX
adios|ADIOS 3.3.0|MQ_IOSCHED_ADIOS
fixmap|Fixmap revert|
ds4|DS4 Clones|
boeffla|Boeffla Wakelock Blocker|BOEFFLA_WL_BLOCKER
sss|sss Governor|CPU_FREQ_GOV_SSS
bypass|Bypass Charging (Duchamp)|EVONIX_OEM_BYPASS
LIST
    if extra_wanted bbrv3 && [ -z "${BBRV3_VERSION:-}" ] && [ "${KERNEL_BRANCH:-}" = "android14-6.1-lts" ] \
        && patch_applies "$dir/bbrv3-lts.patch" && apply_optional_patch_file "$dir/bbrv3-lts.patch"; then
        BBRV3_VERSION="workbench backport"
        BBRV3_REPO="dikafarabian/workbench"
        # BBRv3 did go in after all, so the bundled patch is not "skipped"
        sed -i '/^bbrv3\.patch$/d' "$WORKDIR/optional-skipped-patches.txt" 2>/dev/null || true
    fi
}

# TCP Brutal (apernet), built in from a pinned revision. Registered next to BBR, never the default: an application
# has to select it with TCP_CONGESTION and set its own rate. Upstream's repository LICENSE is GPL-3.0.
BRUTAL_PIN=926915970780324448f7d37f502be2fba20e89f3

apply_brutal() {
    extra_wanted brutal || return 0
    kernel_version_eq "$KERNEL_VERSION" "6.1" || return 0
    local tmp="${TMPDIR:-/tmp}/tcp-brutal" d="$KSRC/net/ipv4/brutal"
    rm -rf "$tmp"
    command git init -q "$tmp"
    command git -C "$tmp" fetch -q --depth=1 https://github.com/apernet/tcp-brutal "$BRUTAL_PIN" \
        && command git -C "$tmp" checkout -q FETCH_HEAD \
        || { error "Could not download TCP Brutal $BRUTAL_PIN"; exit 1; }
    mkdir -p "$d"
    cp "$tmp"/brutal.h "$tmp"/brutal_cc.c "$tmp"/brutal_sockopt.c "$tmp"/brutal_rules.c "$d/"
    cat > "$d/Kconfig" <<'EOT'
config TCP_CONG_BRUTAL
	bool "TCP Brutal congestion control"
	depends on TCP_CONG_ADVANCED
	help
	  Fixed-rate congestion control from the Hysteria project. Applications
	  select it per socket. Do not use it as the system default.
EOT
    cat > "$d/Makefile" <<'EOT'
obj-$(CONFIG_TCP_CONG_BRUTAL) += brutal.o
brutal-objs := brutal_cc.o brutal_sockopt.o brutal_rules.o
# BBRv3 replaces the min_tso_segs hook with tso_segs
ifneq ($(shell grep -Eq '\(\*tso_segs\)\(struct sock \*sk, [a-z0-9_ ]+ mss_now\)' $(srctree)/include/net/tcp.h && echo y),)
ccflags-y += -DBRUTAL_HAVE_TSO_SEGS
endif
EOT
    grep -qF 'source "net/ipv4/brutal/Kconfig"' "$KSRC/net/ipv4/Kconfig" \
        || sed -i '/^config TCP_MD5SIG$/i source "net/ipv4/brutal/Kconfig"\n' "$KSRC/net/ipv4/Kconfig"
    grep -qF 'source "net/ipv4/brutal/Kconfig"' "$KSRC/net/ipv4/Kconfig" \
        || { error "TCP Brutal: net/ipv4/Kconfig anchor not found"; exit 1; }
    echo 'obj-$(CONFIG_TCP_CONG_BRUTAL) += brutal/' >> "$KSRC/net/ipv4/Makefile"
    echo "TCP Brutal" >> "$WORKDIR/extra-patches.txt"
    EXTRA_SYMBOLS+=" TCP_CONG_BRUTAL"
    success "TCP Brutal added"
}

enable_extra_configs() {
    local s
    for s in ${EXTRA_SYMBOLS:-}; do
        echo "CONFIG_$s=y" >> "$KSRC/arch/arm64/configs/gki_defconfig"
    done
}

# MidoriSU with SUSFS, 6.1 only. The method and the pins follow dikafarabian/workbench (kernel/ksu/variants/midorisu):
# KowSU as the base, midori01's setup script and two extra commits, a de-inlined SUSFS kernel patch and the KernelSU side
# of it from a third midori01 commit. All three revisions are pinned because they only fit each other.
MIDORI_BASE_PIN=df4de3f2aaabdcbf87397c1e494996820ef22328
MIDORI_EXTRA_PIN=13481808e8a1bd92294bbf9620dca2761b942191
MIDORI_SUSFS_PIN=a660a45bb3c41394d62a91b505e003f0ee6c59f5

# $1 = repository to create, $2 = commit. Fetches it with its two parents and one more, so both can be diffed, from midori01, else from workbench's mirror.
midorisu_fetch_extras() {
    local dir="$1" ref="$2"
    command git init -q --bare "$dir"
    command git -C "$dir" fetch -q --depth=4 "${MIDORI_EXTRA_URL:-https://github.com/midori01/KernelSU}" "$ref" 2>/dev/null \
        || command git -C "$dir" fetch -q --depth=4 "${MIDORI_MIRROR_URL:-https://github.com/dikafarabian/MidoriSU}" "refs/pins/${ref:0:12}"
}

# $1 = bare repository, $2 = revision, $3 = label. Applies that one commit to the KernelSU tree.
midorisu_apply_commit() {
    local file
    file="$(mktemp)"
    command git -C "$1" format-patch -1 --stdout "$2" > "$file" || { error "$3: commit $2 not found"; exit 1; }
    patch -d KernelSU -p1 --fuzz=3 --batch --forward < "$file" || { error "$3 does not apply"; exit 1; }
    success "Applied $3"
}

install_midorisu() {
    local base="${MIDORISU_BASE_REF:-$MIDORI_BASE_PIN}" ref="${MIDORISU_REF:-$MIDORI_EXTRA_PIN}" extras script code count
    local patched removed_blk=""
    kernel_version_eq "$KERNEL_VERSION" "6.1" || { error "MidoriSU is only set up for 6.1"; exit 1; }
    ROOT_LABEL="MidoriSU"
    ROOT_REPO="midori01/KernelSU"

    log "MidoriSU: KowSU base ${base:0:12}"
    rm -rf KernelSU
    command git clone -q "${MIDORI_BASE_URL:-https://github.com/KOWX712/KernelSU}" KernelSU || { error "Could not clone KowSU"; exit 1; }
    # The pinned base is on no upstream branch any more, so a plain clone does not contain it
    command git -C KernelSU cat-file -e "$base^{commit}" 2>/dev/null || command git -C KernelSU fetch -q origin "$base" || true
    command git -C KernelSU checkout -q "$base" || { error "KowSU commit $base not found"; exit 1; }
    link_ksu_tree

    # midori01's own setup script (manager certificate and version). It is downloaded code, so it runs without the tokens.
    script="$(curl -fsSL "${MIDORI_SETUP_URL:-https://raw.githubusercontent.com/midori01/gki_ksu_workflow/main/.github/scripts/setup_ksu.sh}")" \
        && [[ "$script" == '#!'* ]] || { error "Could not download MidoriSU's setup_ksu.sh"; exit 1; }
    count="$(command git clone -q --bare --filter=tree:0 --single-branch -b main "${MIDORI_EXTRA_URL:-https://github.com/midori01/KernelSU}" /tmp/midori-count 2>/dev/null \
        && command git -C /tmp/midori-count rev-list --count HEAD || echo 0)"
    rm -rf /tmp/midori-count
    code=$((30999 + count))
    env -u GITHUB_TOKEN -u GH_TOKEN KSU_VERSION="$code" bash <<< "$script" || { error "MidoriSU setup_ksu.sh failed"; exit 1; }

    extras="$(mktemp -d)"
    midorisu_fetch_extras "$extras" "$ref" || { error "MidoriSU commit $ref could not be fetched"; exit 1; }
    midorisu_apply_commit "$extras" "$ref~2" "MidoriSU extras (temp fix)"
    midorisu_apply_commit "$extras" "$ref~1" "MidoriSU extras"

    export SUSFS_COMMIT="${MIDORISU_SUSFS_COMMIT:-$MIDORI_SUSFS_PIN}"
    clone_susfs
    patched="$(mktemp)"
    python3 "$WORKDIR/scripts/midorisu/deinline.py" "$SUSFS_PATCHES/50_add_susfs_in_${SUSFS_PATCH}.patch" "$patched" \
        || { error "De-inlining the SUSFS patch failed"; exit 1; }
    cp -R "$SUSFS_PATCHES"/fs/* ./fs
    cp -R "$SUSFS_PATCHES"/include/linux/* ./include/linux/
    # the SUSFS patch's context has no blk.h include in namespace.c on 6.1; take it out while patching
    if grep -qF '#include <trace/hooks/blk.h>' fs/namespace.c && ! grep -qxF ' #include <trace/hooks/blk.h>' "$patched"; then
        sed -i '/^#include <trace\/hooks\/blk\.h>$/d' fs/namespace.c
        removed_blk=1
    fi
    patch -p1 --fuzz=3 --batch --forward < "$patched" || { error "The de-inlined SUSFS patch does not apply"; exit 1; }
    if [ -n "$removed_blk" ]; then
        sed -i '/^#include "internal\.h"$/a #include <trace/hooks/blk.h>' fs/namespace.c
        grep -qF '#include <trace/hooks/blk.h>' fs/namespace.c || { error "Could not restore blk.h in namespace.c"; exit 1; }
    fi
    midorisu_apply_commit "$extras" "$ref" "SUSFS KernelSU side (de-inlined)"
    rm -rf "$extras" "$patched"

    python3 "$WORKDIR/scripts/midorisu/input_hook_compat.py" KernelSU || { error "Input hook compatibility step failed"; exit 1; }
    grep -q '^config KSU_SUSFS$' KernelSU/kernel/Kconfig || { error "KSU_SUSFS is missing from MidoriSU's Kconfig"; exit 1; }
    SUSFS_VERSION=$(grep -E '^#define SUSFS_VERSION' ./include/linux/susfs.h | cut -d' ' -f3 | sed 's/"//g')
    echo "SUSFS_VERSION=$SUSFS_VERSION" >> "$GITHUB_ENV"
}

# Experimental: build the already patched and configured tree with Kleaf (Bazel) instead of make. The Image, symbol
# versions and System.map are copied to where the make build leaves them, so packaging and the KMI gate stay the same.
kleaf_build() {
    local ws="$WORKDIR/kleaf" repo_bin="$WORKDIR/repo" lto out canonical
    case "${LTO:-thinLTO}" in fullLTO) lto=full ;; noneLTO) lto=none ;; *) lto=thin ;; esac
    [ "${KSU_COMPAT:-false}" != "true" ] || lto=none

    make "${MAKE_ARGS[@]}" savedefconfig || { error "savedefconfig failed"; exit 1; }

    curl -fsSL --retry 3 -o "$repo_bin" https://storage.googleapis.com/git-repo-downloads/repo || { error "Could not download repo"; exit 1; }
    chmod +x "$repo_bin"
    mkdir -p "$ws"
    git config --global user.email > /dev/null 2>&1 || git config --global user.email "ci@localhost"
    git config --global user.name > /dev/null 2>&1 || git config --global user.name "hypercore-ci"
    git config --global color.ui false
    (
        cd "$ws" || exit 1
        "$repo_bin" init -q --depth=1 -u https://android.googlesource.com/kernel/manifest -b "common-${KERNEL_BRANCH}" < /dev/null &&
        "$repo_bin" sync -q -c --no-tags --no-clone-bundle -j"$(nproc)"
    ) || { error "Could not sync the Kleaf workspace for common-${KERNEL_BRANCH}"; exit 1; }

    rm -rf "$ws/common"
    cp -a "$KSRC" "$ws/common"
    cp "$OUTDIR/defconfig" "$ws/common/arch/arm64/configs/gki_defconfig"

    local args=(build --config=fast --notrim "--lto=$lto")
    (
        cd "$ws" || exit 1
        # Kleaf rejects a defconfig its own compiler would write differently; adopt its canonical form once
        if ! env -u JAVA_HOME tools/bazel "${args[@]}" //common:kernel_aarch64_config; then
            canonical="$(find out -path '*/common/defconfig' | head -n 1)"
            [ -n "$canonical" ] && cp "$canonical" common/arch/arm64/configs/gki_defconfig
        fi
        env -u JAVA_HOME tools/bazel "${args[@]}" //common:kernel_aarch64
    ) || { error "Kleaf build failed"; exit 1; }

    out="$ws/bazel-bin/common/kernel_aarch64"
    mkdir -p "$OUTDIR/arch/arm64/boot"
    cp -f "$out/Image" "$OUTDIR/arch/arm64/boot/Image" || { error "Kleaf produced no Image"; exit 1; }
    cp -f "$out/Module.symvers" "$out/System.map" "$OUTDIR/" || { error "Kleaf output lacks Module.symvers or System.map"; exit 1; }
}
