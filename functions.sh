#!/usr/bin/env bash

# Kernel lines, their Android release, KMI branch, SUSFS branch and default source now live in sources.json
# (schema and procedure for adding a source: SOURCES.md). The functions below only read it, through py/sources.py.
SOURCES_REGISTRY="${SOURCES_REGISTRY:-${WORKDIR:-.}/data/sources.json}"
SOURCES_PY="${SOURCES_PY:-${WORKDIR:-.}/py/sources.py}"

# Pinned SUSFS commit per kernel line, optional. Not part of the source registry.
declare -A GKI_SUSFS_COMMIT=(
#  ["6.1"]="153f88df3be2501d2d33364f8fe05247aecb3cef"
#  ["6.6"]="3f0b811b2e105afd8dc858cd71389090e01f404b"
#  ["6.12"]="fb58aef70a9c2aca8f0f85fba14017af94c4e789"
)

registry() {
  python3 "$SOURCES_PY" --registry "$SOURCES_REGISTRY" "$@"
}

# Fail early, with one line per problem, when sources.json is broken
validate_source_registry() {
  registry validate >/dev/null || { error "sources.json is invalid, see the problems above"; exit 1; }
}

android_release_for_version() {
  registry line-field "$1" android_release 2>/dev/null || echo "unknown"
}

# Built-in default source for a kernel line: repo|branch|kmi|source_id|repo_label|branch_label|variant_flag
# Active feature flags (for example NH=true) pick the matching branch variant of the source.
# KERNEL_SOURCE (a source id) selects a source other than the default of the line.
resolve_kernel_source() {
  local ver="$1" out
  local -a flags=()
  [ "${NH:-false}" = "true" ] && flags+=(--flag "NH=true")
  # KERNEL_SOURCE picks a registry source by id. Empty or "default" keeps the line's default source.
  [ -n "${KERNEL_SOURCE:-}" ] && flags+=(--source "$KERNEL_SOURCE")

  out="$(registry select "$ver" "${flags[@]}")" || { error "No kernel source could be selected for KERNEL_VERSION='$ver'"; exit 1; }
  echo "$out"
}

resolve_susfs_branch() {
  local ver="$1" branch

  branch="$(registry line-field "$ver" susfs_branch)" || { error "No susfs4ksu branch mapped for KERNEL_VERSION='$ver'"; exit 1; }
  echo "$branch"
}

kernel_version_lt() {
  [ "$1" = "$2" ] && return 1
  local IFS=.
  local -a a=($1) b=($2)
  local i max=${#a[@]}
  [ ${#b[@]} -gt "$max" ] && max=${#b[@]}
  for ((i=0; i<max; i++)); do
    local ai="${a[i]:-0}"
    local bi="${b[i]:-0}"
    if ((10#$ai < 10#$bi)); then return 0; fi
    if ((10#$ai > 10#$bi)); then return 1; fi
  done
  return 1
}

kernel_version_eq() {
  [ "$1" = "$2" ] || return 1
  return 0
}

kernel_version_ge() {
  kernel_version_lt "$1" "$2" && return 1
  return 0
}

kernel_version_gt() {
  [ "$1" = "$2" ] && return 1
  kernel_version_lt "$2" "$1"
}

kernel_version_le() {
  kernel_version_gt "$1" "$2" && return 1
  return 0
}

apply_ntsync_compat_patch() {
  local branch="$1"
  local url="https://github.com/WildKernels/kernel_patches/raw/main/common/ntsync/ntsync_compat_${branch}.patch"

  if command curl -LSsf -o /dev/null "$url" 2>/dev/null; then
    curl -LSs "$url" | patch -p1 --fuzz=3
    success "NTSync compat patch applied for $branch"
  else
    warning "No NTSync compat patch found for $branch"
  fi
}

install_ksu() {
  local REPO="$1"
  local REF="$2"
  local URL

  if [ -z "$REPO" ] || [ -z "$REF" ]; then
    echo "Usage: install_ksu <user/repo> <ref>"
    exit 1
  fi

  URL="https://raw.githubusercontent.com/$REPO/$REF/kernel/setup.sh"
  log "Installing KernelSU from $REPO | $REF"
  git ls-remote --exit-code "https://github.com/$REPO" "refs/heads/$REF" "refs/tags/$REF" >/dev/null \
    || { error "$REPO has no branch/tag '$REF' (set the matching repo variable to a valid ref). Branches there: $(git ls-remote --heads "https://github.com/$REPO" 2>/dev/null | sed 's#.*refs/heads/##' | head -n 15 | tr '\n' ' ')"; exit 1; }
  curl -fLSs "$URL" -o /tmp/ksu-setup.sh || { error "Could not download $URL"; exit 1; }
  bash /tmp/ksu-setup.sh "$REF"
}

ksu_included() {
  [ "$KSU" == "yes" ]
  return $?
}

susfs_included() {
  [ "$KSU_SUSFS" == "true" ]
  return $?
}

simplify_gh_url() {
  local URL="$1"
  echo "$URL" | sed -E 's|^https?://github\.com/||; s|\.git$||; s|/$||'
}

# The LTO mode a build really gets: Compat and Vanilla+NoLTO are always built without LTO (configs/gki_defconfig.sh).
effective_lto() {
  if [ "${C_LTO:-}" != "true" ] && { [ "${KSU_COMPAT:-}" = "true" ] || [ "${KSU:-}" = "vnlto" ]; }; then
    echo "noneLTO"
  else
    echo "${LTO:-fullLTO}"
  fi
}

# Filename tag for the LTO mode. FullLTO, the default, has none.
lto_zip_tag() {
  case "$(effective_lto)" in
    thinLTO) echo "-ThinLTO" ;;
    noneLTO) echo "-NoLTO" ;;
  esac
}

# Root manager and configuration as shown in the zip name, e.g. SukiSU+SuSFS or Compat+BakaSU+SuSFS+NoDS
zip_variant() {
  local name prefix=""
  case "$KSU" in
    "SKSU") name="SukiSU" ;;
    "KOWSU") name="KowSU" ;;
    "RKSU") name="RKSU" ;;
    "MAMBO") name="MamboSU" ;;
    "MIDORI") name="MidoriSU" ;;
    "BSU") name="BakaSU" ;;
    "KSUN") name="KernelSU-Next" ;;
    "FINA") name="FinaSU" ;;
    "KSU") name="KernelSU" ;;
    *) name="Vanilla" ;;
  esac
  susfs_included && name+="+SuSFS"
  [ "${KSU_COMPAT:-}" = "true" ] && prefix="Compat+"
  # Vanilla never has DroidSpaces, so NoDS only says something for a root build
  [ "${No_DS:-}" = "true" ] && [ "$name" != "Vanilla" ] && name+="+NoDS"
  echo "${prefix}${name}"
}

# <linux version>-AK3-<variant>[-ThinLTO|-NoLTO]-C<CI run number>.zip
zip_name() {
  local n="${RUN_NUM:-}"
  n="${n#-r}"
  echo "${LINUX_VERSION}-AK3-$(zip_variant)$(lto_zip_tag)-C${n:-0}.zip"
}

config() {
  $KSRC/scripts/config --file $DEFCONFIG_FILE $@
}

log() {
  echo -e "[*] $*"
}
info() { log "$@"; }

success() {
  echo -e "[+] $*"
}

warning() {
  echo -e "[!] $*"
}

error() {
  echo -e "[-] $*"
}

retry() {
    local max_attempts=5
    local delay=2
    local attempt=1

    while [ $attempt -le $max_attempts ]; do
        if "$@"; then
            return 0
        fi

        error "Command failed (attempt $attempt/$max_attempts): $*"
        log "Retrying in ${delay}s..."
        sleep $delay
        delay=$((delay + 1))
        attempt=$((attempt + 1))
    done

    error "Command failed after $max_attempts attempts: $*" >&2
    return 1
}

curl() { retry command curl "$@"; }
wget() { retry command wget "$@"; }

bash() {
    case "$*" in

        *curl*|*wget*|*git*clone*|*git*fetch*|*git*pull*|*git*push*|*git*ls-remote*|*git*submodule*)
            retry command bash "$@"
            ;;
        *)
            command bash "$@"
            ;;
    esac
}

git() {
    local cmd="$1"
    shift

    case "$cmd" in
        clone|fetch|pull|push|ls-remote|submodule)
            retry command git "$cmd" "$@"
            ;;
        *)
            command git "$cmd" "$@"
            ;;
    esac
}

export -f retry curl git wget bash

generate_gh_changelog() {
    local repo="$1"
    local branch="$2"
    local count="${3:-5}"
    local output="$4"

    gh api "repos/${repo}/commits?sha=${branch}&per_page=${count}" \
        --jq '.[] | "- [" + .sha[0:7] + "](" + .html_url + ") " + (.commit.message | split("\n")[0])' \
        > "$output"
}

# Status of a patch for the kernel being built, from patch-compat.json: "verified|", "unverified|why",
# "incompatible|why" or "unlisted|why". Never fails the build by itself.
patch_compat_status() {
    local out
    out="$(python3 "${WORKDIR:-.}/.github/scripts/patch_compat.py" check "$1" "${LINUX_VERSION:-}" 2>/dev/null)" || out=""
    printf '%s\n' "${out:-unlisted|compatibility check unavailable}"
}

# One line per patch for the release notes: name|result|compatibility|detail (see report_skipped_patches)
_patch_report() {
    printf '%s|%s|%s|%s\n' "$1" "$2" "$3" "$4" >> "${WORKDIR:-.}/patch-compat-report.txt"
}

# Apply a patch (file path, patch text, or stdin). A patch that patch-compat.json declares for other kernels than
# the one being built is refused; everything else must pass a dry run against the real source tree first.
# Returns 1 for a patch that was not applied, except an optional one (see apply_optional_patch_file).
apply_patch_file() {
    local pname="patch from stdin or data" compat status detail rc=0
    [[ -n "${1:-}" && -f "${1:-}" ]] && pname="$(basename "$1")"
    compat="$(patch_compat_status "$pname")"
    status="${compat%%|*}"
    detail="${compat#*|}"
    if [[ "$status" == "incompatible" ]]; then
        error "$pname is not for this kernel: $detail"
        _patch_failed "$pname" "" "$detail" || rc=$?
        _patch_report "$pname" "skipped" "$status" "$detail"
        return $rc
    fi
    _PATCH_RESULT=applied
    _apply_patch_core "$@" || rc=$?
    if [[ "$rc" -ne 0 || "${_PATCH_RESULT:-}" == "skipped" ]]; then
        _patch_report "$pname" "skipped" "$status" "$detail"
    else
        _patch_report "$pname" "applied" "$status" "$detail"
    fi
    return $rc
}

_apply_patch_core() {
    local patch="$1"
    local patch_data=""
    local pname="patch from stdin or data"

    if [[ -n "$patch" && -f "$patch" ]]; then
        patch_data=$(cat "$patch")
        pname="$(basename "$patch")"
        info "Applying: $(basename "$patch")"
    elif [[ -n "$patch" ]]; then
        patch_data="$patch"
        info "Applying patch from data"
    else
        patch_data=$(cat)
        info "Applying patch from stdin"
    fi

    [[ -z "$patch_data" ]] && { error "No patch data"; return 1; }

    if echo "$patch_data" | git apply --check - 2>/dev/null; then
        if echo "$patch_data" | git apply - 2>/dev/null; then
            success "Applied patch successfully"
            return 0
        fi
    fi

    warning "git apply failed, trying patch with fuzz"

    if echo "$patch_data" | patch -p1 --fuzz=3 --batch --forward --dry-run >/dev/null 2>&1; then
        if echo "$patch_data" | patch -p1 --fuzz=3 --batch --forward >/dev/null 2>&1; then
            success "Applied patch with fuzz"
            return 0
        fi
        error "Failed to apply patch"
        _patch_failed "$pname" "$patch_data"
        return $?
    fi

    if echo "$patch_data" | patch -p1 --fuzz=3 --batch -R --dry-run >/dev/null 2>&1; then
        log "Patch already applied (reverse dry-run succeeded)"
        return 0
    fi

    warning "Skipping: patch does not apply in either direction"
    _patch_failed "$pname" "$patch_data"
    return $?
}

# What a dry run of a patch says is wrong: for every file with a problem its name, then each failed hunk ("Hunk #2 FAILED at
# 117."), a missing file, or a patch that is already applied. The first lines of a dry run are the hunks that fit, so a plain head
# of the output hides the failure; this keeps only the lines that matter. Reads the patch text in $1, prints at most 30 lines.
patch_failure_report() {
    echo "$1" | patch -p1 --fuzz=3 --batch --forward --dry-run 2>&1 | awk '
        /^checking file/ { file = $0; shown = 0; next }
        /FAILED|[Cc]an.t find file|No file to patch|malformed patch|Reversed|previously applied|rejects|Only garbage/ {
            if (!shown && file != "") { print file; shown = 1 }
            print
        }' | head -n 30 | sed 's/^/        /' || true
}

# A patch did not apply. Show why (which files and hunks), so the log says what drifted instead of only "skipped", and record it.
# Optional patches (PATCH_OPTIONAL=1, see apply_optional_patch_file) go to their own list and do not fail the step; everything
# else is listed in skipped-patches.txt and fails as before.
_patch_failed() {
    local pname="$1" patch_data="$2" reason="${3:-}" why="" list
    _PATCH_RESULT=skipped
    if [[ -n "$patch_data" ]]; then
        why="$(patch_failure_report "$patch_data")"
    fi
    [[ -n "$why" ]] && printf '%s\n' "    why $pname does not apply:" "$why" >&2
    [[ -n "$reason" ]] && printf '%s\n' "    why $pname was not applied: $reason" >&2
    if [[ "${PATCH_OPTIONAL:-}" == "1" ]]; then
        list="${WORKDIR:-.}/optional-skipped-patches.txt"
        grep -qxF -- "$pname" "$list" 2>/dev/null || echo "$pname" >> "$list"
        warning "$pname is optional; continuing without it"
        return 0
    fi
    list="${WORKDIR:-.}/skipped-patches.txt"
    grep -qxF -- "$pname" "$list" 2>/dev/null || echo "$pname" >> "$list"
    return 1
}

# Like apply_patch_file, for patches that add a convenience or an extra feature and are not needed for a
# working kernel (BBRv3, KernelSU list/supercall extras). When one drifts against a newer upstream it is
# reported in the job summary and in Telegram, and the build carries on without it.
apply_optional_patch_file() {
    PATCH_OPTIONAL=1 apply_patch_file "$@"
}

apply_kernel_patches() {
    local patch_dir="${1:-$KERNEL_PATCHES/common}"
    local failed=0

    [[ ! -d "$patch_dir" ]] && { error "$patch_dir not found"; return 1; }

    local patches=()
    while IFS= read -r -d '' patch; do
        patches+=("$patch")
    done < <(find "$patch_dir" -type f \( -name "*.patch" -o -name "*.diff" \) -print0 | sort -z -V)

    [[ ${#patches[@]} -eq 0 ]] && { warning "No patches found in $patch_dir"; return 0; }

    info "Found ${#patches[@]} patches in $patch_dir"

    for patch in "${patches[@]}"; do
        if ! apply_patch_file "$patch"; then
            ((failed++))
        fi
    done

    [[ $failed -eq 0 ]] && success "All patches applied successfully" || warning "Applied $((${#patches[@]} - failed))/${#patches[@]} patches, $failed failed"
    return $failed
}

apply_force_load_module_patch() {
    local file=""

    if [[ -f "kernel/module/version.c" ]]; then
        file="kernel/module/version.c"
    elif [[ -f "kernel/module.c" ]]; then
        file="kernel/module.c"
    else
        warning "Module file not found - skipping force load patch"
        return 0
    fi

    if grep -q "disagrees about version of symbol.*but ignore" "$file"; then
        success "Force load module patch already applied"
        return 0
    fi

    python3 - "$file" <<'PYEOF'
import re
import sys

path = sys.argv[1]

with open(path, "r") as f:
    content = f.read()

# Match the specific pr_warn(...) + return 0; pair from check_version()'s
# bad_version label. This string is unique to that function on both 5.10
# (kernel/module.c) and 6.1+ (kernel/module/version.c).
pattern = re.compile(
    r'(pr_warn\("%s: disagrees about version of symbol %s\\n",\s*'
    r'\n?\s*info->name, symname\);\s*\n\s*)return 0;'
)

def repl(m):
    prefix = m.group(1).replace(
        'disagrees about version of symbol %s\\n"',
        'disagrees about version of symbol %s, but ignore...\\n"',
    )
    return prefix + "return 1;"

new_content, n = pattern.subn(repl, content, count=1)

if n == 0:
    print("PATCH_PATTERN_NOT_FOUND", file=sys.stderr)
    sys.exit(1)

with open(path, "w") as f:
    f.write(new_content)
PYEOF

    if [[ $? -eq 0 ]]; then
        success "Force load module patch applied to $file"
    else
        warning "Force load module patch pattern not found in $file (source may differ from expected) - skipping"
        return 1
    fi
}

apply_extract_cert_key_pass_patch() {
    local file="certs/extract-cert.c"

    if [[ ! -f "$file" ]]; then
        warning "extract-cert.c not found - skipping key_pass patch"
        return 0
    fi

    if grep -q "ifdef USE_PKCS11_ENGINE" "$file" && grep -qB2 "static const char \*key_pass;" "$file" | grep -q "ifdef USE_PKCS11_ENGINE"; then
        success "extract-cert key_pass patch already applied"
        return 0
    fi

    sed -i '/^static const char \*key_pass;/i #ifdef USE_PKCS11_ENGINE' "$file"
    sed -i '/^static const char \*key_pass;/a #endif' "$file"
    # every use has to sit behind the same guard as the declaration, or the host tool does not compile
    sed -i 's/^\([[:space:]]*\)key_pass = getenv("KBUILD_SIGN_PIN");$/#ifdef USE_PKCS11_ENGINE\n&\n#endif/' "$file"

    sed -i 's/^\([[:space:]]*\)if (key_pass)$/\1#ifdef USE_PKCS11_ENGINE\n\1if (key_pass)/' "$file"
    sed -i '/ERR(!ENGINE_ctrl_cmd_string(e, "PIN", key_pass, 0), "Set PKCS#11 PIN");/a #endif' "$file"

    success "extract-cert key_pass patch applied via sed"
}

fix_task_mmu_corruption() {
    local file="fs/proc/task_mmu.c"
    local patch="$KERNEL_PATCHES/susfs/0001-fix-sync-task_mmu.c-SuSFS-patch-with-upstream.patch"

    if [[ ! -f "$file" ]]; then
        warning "task_mmu.c not found, skipping fix"
        return 0
    fi

    git checkout -- "$file"
    apply_patch_file "$patch"
}

fix_namespace_susfs_mount() {
    local file="fs/namespace.c"

    if [[ ! -f "$file" ]]; then
        warning "namespace.c not found - skipping fix"
        return 0
    fi

    if grep -q "#define CL_COPY_MNT_NS" "$file" && grep -q "extern struct static_key_true susfs_is_sdcard_android_data_not_decrypted" "$file"; then
        success "namespace.c SuSFS mount definitions already applied"
        return 0
    fi

    sed -i '/#include <linux\/mnt_idmapping.h>/a #ifdef CONFIG_KSU_SUSFS_SUS_MOUNT\n#include <linux/susfs_def.h>\n#endif' "$file"

    sed -i '/#include "internal.h"/a \\n#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT\nextern bool susfs_is_current_ksu_domain(void);\nextern struct static_key_true susfs_is_sdcard_android_data_not_decrypted;\n\n#define CL_COPY_MNT_NS BIT(25)\n\n#endif' "$file"

    success "namespace.c SuSFS mount definitions added via sed"
}

cleanup_abi_gki_protected_exports() {
    local files_found=0

    for path in "android" "."; do
        if [[ -d "$path" ]] && compgen -G "$path/*protected_exports*" > /dev/null; then
            rm -rf "$path"/*protected_exports*
            files_found=1
        fi
    done

    if [[ $files_found -eq 0 ]]; then
        success "No ABI GKI protected exports files found to remove"
    else
        success "Removed ABI GKI protected exports file(s)"
    fi
}

build_and_install_pahole() {
    local pahole_dir="$HOME/.local/src/pahole"
    local install_prefix="$HOME/.local"
    local bin_dir="$install_prefix/bin"
    local lib_dir="$install_prefix/lib"
    local start_dir
    start_dir="$(pwd)"

    export CCACHE_DIR="${CCACHE_DIR:-$HOME/.ccache}"
    export PATH="$bin_dir:$PATH"
    export LD_LIBRARY_PATH="$lib_dir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

    mkdir -p "$bin_dir" "$CCACHE_DIR"

    if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get remove -y --purge dwarves pahole 2>/dev/null || true
        sudo apt-get autoremove -y 2>/dev/null || true
        hash -r
    fi

    local missing=()
    for pkg in cmake libdw-dev libelf-dev zlib1g-dev; do
        if ! dpkg -s "$pkg" &>/dev/null; then
            missing+=("$pkg")
        fi
    done
    if (( ${#missing[@]} )); then
        sudo apt-get update -qq
        sudo apt-get install -y -qq "${missing[@]}" || {
            error "failed to install build deps: ${missing[*]}"
            return 1
        }
    fi

    if [[ ! -d "$pahole_dir/.git" ]]; then
        rm -rf "$pahole_dir"
        git clone --depth=1 https://git.kernel.org/pub/scm/devel/pahole/pahole.git "$pahole_dir" || {
            error "failed to clone pahole"
            return 1
        }
    else
        git -C "$pahole_dir" fetch --depth=1 origin master
        git -C "$pahole_dir" reset --hard origin/master
    fi

    local build_dir="$pahole_dir/build"
    rm -rf "$build_dir"
    mkdir -p "$build_dir"
    cd "$build_dir" || return 1

    cmake \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$install_prefix" \
        -DCMAKE_C_COMPILER_LAUNCHER=ccache \
        -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
        -DCMAKE_INSTALL_RPATH="$lib_dir" \
        -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
        -D__LIB=lib \
        .. || {
        error "cmake failed"
        cd "$start_dir"
        return 1
    }

    make -j"$(nproc)" || {
        error "pahole build failed"
        cd "$start_dir"
        return 1
    }

    make install || {
        error "pahole install failed"
        cd "$start_dir"
        return 1
    }

    cd "$start_dir"

    hash -r
    if ! command -v pahole >/dev/null 2>&1; then
        error "pahole not found in PATH after install"
        return 1
    fi
    if ! pahole --version >/dev/null 2>&1; then
        error "pahole found but fails to run (check LD_LIBRARY_PATH/rpath)"
        return 1
    fi

    success "pahole $(pahole --version | head -1) installed to $bin_dir"
    return 0
}

apply_susfs_patches() {
    log "Applying SUSFS patches"

    cp -R $SUSFS_PATCHES/fs/* ./fs
    cp -R $SUSFS_PATCHES/include/linux/* ./include/linux/

    if [ "$SUSFS_PATCH" = "gki-android14-6.1" ]; then
      cd $SUSFS_DIR
      apply_patch_file "$KERNEL_PATCHES/susfs/susfs_fs_namespace_fix.patch" || true
      cd $OLDPWD
    fi

    local susfs_patch="$SUSFS_PATCHES/50_add_susfs_in_${SUSFS_PATCH}.patch"
    if patch -p1 --fuzz=3 --batch --forward --dry-run < "$susfs_patch" >/dev/null 2>&1; then
        patch -p1 --fuzz=3 --batch --forward < "$susfs_patch" || { error "Failed to apply required SUSFS patch: $(basename "$susfs_patch")"; return 1; }
        success "Applied $(basename "$susfs_patch")"
    elif patch -p1 --fuzz=3 --batch -R --dry-run < "$susfs_patch" >/dev/null 2>&1; then
        log "SUSFS patch already applied: $(basename "$susfs_patch")"
    else
        error "Required SUSFS patch does not apply cleanly: $(basename "$susfs_patch")"
        return 1
    fi

    if [ "$KERNEL_VERSION" = "6.12" ]; then
      fix_task_mmu_corruption
    fi

    SUSFS_VERSION=$(grep -E '^#define SUSFS_VERSION' ./include/linux/susfs.h | cut -d' ' -f3 | sed 's/"//g')
    echo "SUSFS_VERSION=$SUSFS_VERSION" >> $GITHUB_ENV
}

clone_susfs() {
    DEPTH=${1:-1}
    local pin="${SUSFS_COMMIT:-${GKI_SUSFS_COMMIT[$KERNEL_VERSION]:-}}"

    if [ ! -d "$SUSFS_DIR" ]; then
        if [ -n "$pin" ]; then
            log "Cloning $SUSFS_URL (branch $SUSFS_BRANCH) to pin commit $pin"
            git clone -q --single-branch -b "$SUSFS_BRANCH" "$SUSFS_URL" "$SUSFS_DIR"
        else
            log "Cloning $SUSFS_URL (branch $SUSFS_BRANCH, depth $DEPTH, no pin)"
            git clone --depth=$DEPTH -q "$SUSFS_URL" -b "$SUSFS_BRANCH" "$SUSFS_DIR"
        fi
    else
        log "$SUSFS_DIR already exists, reusing existing clone"
    fi

    if [ -n "$pin" ]; then
        # A pin may be written relative to a commit, <sha>^ or <sha>~2 ("the commit before that one"); it is resolved here
        case "$pin" in
            *[~^]*)
                local target
                target="$(command git -C "$SUSFS_DIR" rev-parse --verify -q "${pin}^{commit}")" || {
                    error "SUSFS pin '$pin' does not name a commit in $SUSFS_URL (branch $SUSFS_BRANCH)"
                    exit 1
                }
                log "SUSFS pin '$pin' is commit $target"
                pin="$target"
                ;;
        esac
        git -C "$SUSFS_DIR" fetch -q origin "$pin" 2>/dev/null || true
        if ! git -C "$SUSFS_DIR" checkout -q "$pin"; then
            error "Failed to checkout pinned commit $pin for KERNEL_VERSION=$KERNEL_VERSION on branch $SUSFS_BRANCH"
            exit 1
        fi
        success "Commit pin $pin applied for KERNEL_VERSION=$KERNEL_VERSION (branch $SUSFS_BRANCH)"
    else
        log "No commit pin configured for KERNEL_VERSION=$KERNEL_VERSION, using branch $SUSFS_BRANCH tip"
    fi

    log "susfs4ksu HEAD is now $(git -C "$SUSFS_DIR" rev-parse HEAD)"
}
