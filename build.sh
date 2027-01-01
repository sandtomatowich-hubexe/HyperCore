#!/usr/bin/env bash

WORKDIR="$(pwd)"
RELEASE_DIR="$WORKDIR/artifacts"

KERNEL_NAME="${KERNEL_BRAND:-GKI}"
USER="${GITHUB_REPOSITORY_OWNER:-gki}"
HOST="$KERNEL_NAME"
TIMEZONE="Asia/Damascus"
# AnyKernel3 config by Ahmed Al-Nassif (see CREDITS.md); override with a repo variable/env if you have your own
ANYKERNEL_REPO="${ANYKERNEL_REPO:-https://github.com/ahmed-alnassif/AK3-GKID}"

KERNEL_VERSION="${KERNEL_VERSION:-6.1}"

sudo timedatectl set-timezone "$TIMEZONE" || export TZ="$TIMEZONE"

RELEASE="$(date +v%y.%m.%d)${RUN_NUM}"

mkdir -p $RELEASE_DIR

GKI_RELEASES_REPO="https://github.com/${GITHUB_REPOSITORY:-owner/repo}"
OUTDIR="$WORKDIR/out"
KSRC="$WORKDIR/ksrc"
KERNEL_PATCHES="$WORKDIR/kernel-patches"
PATCHES_DIR="$WORKDIR/patches"

source $WORKDIR/functions.sh
source $WORKDIR/functions-extra.sh

# Fail fast on incompatible or unconfigured root variants before cloning/building the kernel.
# KowSU+SUSFS has its KernelSU-side patch in patches/; it is written for one KowSU revision.

# sources.json defines the kernel lines and their default sources; stop here, with one line per problem, if it is broken
validate_source_registry

# Patch steps create commits. A runner has no git identity, so give the build one before any of them runs.
ensure_git_identity

resolve_kernel_source_config
enforce_source_gate

KERNEL_DEFCONFIG="$(registry line-field "$KERNEL_VERSION" defconfig)" || exit 1

ANDROID_RELEASE="$(android_release_for_version "$KERNEL_VERSION")"
echo "KERNEL_VERSION=$KERNEL_VERSION" >> $GITHUB_ENV
echo "ANDROID_RELEASE=$ANDROID_RELEASE" >> $GITHUB_ENV
echo "KERNEL_SOURCE_REPO=$(simplify_gh_url "$KERNEL_REPO")" >> $GITHUB_ENV
echo "KERNEL_SOURCE_BRANCH=$KERNEL_BRANCH" >> $GITHUB_ENV

echo "RELEASE_REPO=$(simplify_gh_url "$GKI_RELEASES_REPO")" >> $GITHUB_ENV
echo "KERNEL_NAME=${KERNEL_NAME}${RUN_NUM}" >> $GITHUB_ENV
echo "RELEASE_NAME=$KERNEL_NAME $RELEASE" >> $GITHUB_ENV
echo "RELEASE=$RELEASE" >> $GITHUB_ENV

BUILD_LOGS="$RELEASE_DIR/build.log"
exec > >(tee -a "$BUILD_LOGS") 2>&1

trap 'echo "SCRIPT EXIT at $(date)" >> "$BUILD_LOGS"' EXIT
trap 'echo "[-] ERROR at line $LINENO: [[$BASH_COMMAND]]" >> "$BUILD_LOGS"' ERR
trap 'echo "[-] Received SIGTERM at $(date) - possible GitHub kill" >> "$BUILD_LOGS"' TERM
trap 'echo "[-] Received SIGINT at $(date)" >> "$BUILD_LOGS"' INT

log "Cloning kernel source from $(simplify_gh_url "$KERNEL_REPO")"
clone_kernel_source

cd $KSRC
LINUX_VERSION=$(make kernelversion)
verify_exact_kernel_version
enforce_version_policy
record_kernel_source
LINUX_VERSION_CODE=${LINUX_VERSION//./}
DEFCONFIG_FILE=$(find ./arch/arm64/configs -name "$KERNEL_DEFCONFIG")
echo "LINUX_VERSION=$LINUX_VERSION" >> $GITHUB_ENV
cd $WORKDIR

log "Setting Kernel variant"
case "$KSU" in
  "SKSU") VARIANT="SukiSU" ;;
  "KOWSU") VARIANT="KowSU" ;;
  "RKSU") VARIANT="RKSU" ;;
  "MAMBO") VARIANT="MamboSU" ;;
  "MIDORI") VARIANT="MidoriSU" ;;
  "BSU") VARIANT="BakaSU" ;;
  "KSUN") VARIANT="KernelSU-Next" ;;
  "FINA") VARIANT="FinaSU" ;;
  "KSU") VARIANT="KernelSU" ;;
  "no") VARIANT="Vanilla" ;;
  "vnlto") VARIANT="Vanilla+NoLTO" ;;
  *) VARIANT="Vanilla" ;;
esac

susfs_included && VARIANT+="+SuSFS"
SUSFS_URL="https://gitlab.com/simonpunk/susfs4ksu"
SUSFS_DIR="$WORKDIR/susfs"
SUSFS_PATCHES="${SUSFS_DIR}/kernel_patches"

SUSFS_BRANCH="$(resolve_susfs_branch "$KERNEL_VERSION")" || exit 1
SUSFS_PATCH="$SUSFS_BRANCH"

log "Changelog of repos"
clone_susfs 5
cd "$SUSFS_DIR"
git log --pretty=format:"- [%h](https://${SUSFS_URL#https://}/commit/%H) %s" -5 "$SUSFS_BRANCH" \
> "$RELEASE_DIR/susfs_changelog-${KERNEL_VERSION}.txt"
cd ..
record_patch_sources

if kernel_version_eq "$KERNEL_VERSION" "6.1" && [[ "$KERNEL_REPO" == https://github.com/* ]]; then
  generate_gh_changelog "$(simplify_gh_url "$KERNEL_REPO")" "$KERNEL_BRANCH" 10 "$RELEASE_DIR/android_kernel-6.1_changelog.txt"
else
  echo "No changelog generator wired up yet for $KERNEL_VERSION" \
    > "$RELEASE_DIR/android_kernel-${KERNEL_VERSION}_changelog.txt"
fi
generate_gh_changelog "maxsteeel/nomount" "master" 5 "$RELEASE_DIR/nomount_changelog.txt"
generate_gh_changelog "tiann/KernelSU" "main" 5 "$RELEASE_DIR/ksu_changelog.txt"
generate_gh_changelog "Baka-SU/BakaSU" "main" 5 "$RELEASE_DIR/BakaSU_changelog.txt"

echo "::group::[*] Installing the toolchain"
install_toolchain
export PATH="${CLANG_BIN}:$PATH"
echo "::endgroup::"

export CCACHE_DIR="$HOME/.ccache"
export CCACHE_BASEDIR="$WORKDIR"
export CCACHE_NOHARDLINK=true
export CCACHE_COMPILERCHECK=content
export CC="ccache clang"
export CXX="ccache clang++"

ccache --zero-stats
ccache --max-size=5G
ccache --set-config=sloppiness="pch_defines,time_macros,file_macro,include_file_mtime,include_file_ctime"
ccache --set-config=hash_dir=false
ccache --set-config=base_dir="$WORKDIR"
ccache --set-config=compiler_check=content

COMPILER_STRING=$(clang -v 2>&1 | head -n 1 | sed 's/(https..*//' | sed 's/ version//')
echo "COMPILER_STRING=$COMPILER_STRING" >> $GITHUB_ENV

cd $KSRC

echo "::group::[+] pahole installation"
build_and_install_pahole
echo "::endgroup::"

echo "::group::[+] Applied patches"

# The Duchamp source tree already carries the common patches and NetHunter. Every other source gets them here.
PREPATCHED=false
if kernel_version_eq "$KERNEL_VERSION" "6.1" && [[ "${KERNEL_REPO,,}" == *gki-duchamp* ]]; then
  PREPATCHED=true
fi

if [ "$PREPATCHED" = "false" ]; then
  apply_kernel_patches
  apply_force_load_module_patch
  apply_extract_cert_key_pass_patch
  cleanup_abi_gki_protected_exports
fi


apply_bbrv3
apply_extra_patches
apply_brutal


# GitHub sometimes answers with an error page; retry, and never hand that to patch as if it were one
apply_ntsync() {
  local data
  data="$(curl -fLSs --retry 5 --retry-delay 5 --retry-all-errors "https://github.com/WildKernels/kernel_patches/raw/main/common/ntsync/$1")" \
    && grep -q '^+++ ' <<<"$data" || error "Could not download $1; re-run the job"
  apply_patch_file <<<"$data"
}

if kernel_version_lt "$KERNEL_VERSION" "6.12"; then
  log "Applying NTSync patches..."
  apply_ntsync ntsync_base.patch

  if kernel_version_eq "$KERNEL_VERSION" "6.1"; then
    apply_ntsync ntsync_compat_android14-6.1.patch
  else
    apply_ntsync_compat_patch "$KERNEL_KMI"
  fi
  NTSYNC_PATCHED=1
  success "NTSync patches applied"
fi

log "BBG included"
wget -qO- "https://github.com/vc-teahouse/Baseband-guard/raw/main/setup.sh" | bash
BBG_SETUP_OK=1
BBG_VERSION="$(command git -C "$KSRC/Baseband-guard" describe --tags --abbrev=0 2>/dev/null || command git -C "$KSRC/Baseband-guard" rev-parse --short HEAD 2>/dev/null || true)"
sed -i '/^config LSM$/,/^help$/{ /^[[:space:]]*default/ { /baseband_guard/! s/selinux/selinux,baseband_guard/ } }' "security/Kconfig"

if [ "$KSU" = "no" ] || [ "$KSU" = "vnlto" ] || [ "$No_DS" = "true" ]; then
  export DROIDSPACES="false"
  export NH="false"
  warning "DroidSpaces/NetHunter doesn't supported in this builds"
  VARIANT+="+NoDS"
fi

if { [ "$DROIDSPACES" = "true" ] || [ "$NH" = "true" ]; } && kernel_version_lt "$KERNEL_VERSION" "6.12"; then
  log "Applying DroidSpaces/NetHunter sysvipc patch"
  apply_patch_file "$KERNEL_PATCHES/droidspaces/001.GKI-below-6.12-fix_sysvipc_kabi_6_7_8.patch"
  if kernel_version_eq "$KERNEL_VERSION" "5.10"; then
    apply_patch_file "$KERNEL_PATCHES/droidspaces/002.5.10_or_lower_use_android_abi_padding_for_posix_mqueue.patch"
  fi
elif [ "$DROIDSPACES" = "true" ] || [ "$NH" = "true" ]; then
  log "Applying DroidSpaces/NetHunter sysvipc patch"
  apply_patch_file "$KERNEL_PATCHES/droidspaces/001.GKI-6.12-or-above-fix_sysvipc_kabi.patch"
fi

if [ "$NH" = "true" ] && [ "$PREPATCHED" = "false" ] && [ "$No_DS" = "false" ]; then
  log "Applying NetHunter patches"
  apply_patch_file "$KERNEL_PATCHES/nethunter/0001-mac80211-cfg80211-Add-monitor-mode-and-packet-inject.patch"
  git clone --depth=1 "https://github.com/ahmed-alnassif/rtw88"
  rm -rf "drivers/net/wireless/realtek/rtw88"
  mv rtw88 "drivers/net/wireless/realtek/"

  if kernel_version_lt "$KERNEL_VERSION" "6.1"; then
    apply_patch_file "$KERNEL_PATCHES/nethunter/0001-wifi-rtw88-rtw8723x-avoid-shared-loop-variable-name-.patch"
  fi
fi

set -eo pipefail
if [ "$KSU" = "SKSU" ]; then
  log "SukiSU Nova included"
  install_ksu "${SKSU_REPO:-SukiSU-Nova/SukiSU-Nova}" "${SKSU_REF:-builtin}"
  if susfs_included; then
    clone_susfs
    apply_susfs_patches
  fi
  add_multi_managers
fi

if [ "$KSU" = "KOWSU" ] && susfs_included; then
  log "KowSU included (with SUSFS)"
  install_kowsu_susfs
  add_multi_managers
elif [ "$KSU" = "KOWSU" ]; then
  log "KowSU included"
  install_ksu "${KOWSU_REPO:-KOWX712/KernelSU}" "${KOWSU_REF:-master}"
fi

if [ "$KSU" = "MIDORI" ]; then
  log "MidoriSU included"
  install_midorisu
  add_multi_managers
fi

if [ "$KSU" = "RKSU" ] || [ "$KSU" = "MAMBO" ]; then
  resolve_root_fork "$KSU" || exit 1
  log "$ROOT_LABEL included from $ROOT_REPO@$ROOT_REF"
  install_ksu_direct "$ROOT_REPO" "$ROOT_REF"
  if susfs_included; then
    # a fork's own SUSFS pin wins over the global one: its KernelSU side is written for one SUSFS version
    [ -n "${ROOT_SUSFS_PIN:-}" ] && { log "$ROOT_LABEL uses its own SUSFS pin: $ROOT_SUSFS_PIN"; export SUSFS_COMMIT="$ROOT_SUSFS_PIN"; }
    clone_susfs
    ROOT_TREE="$(ksu_root_dir)"
    if ksu_tree_has_susfs "$ROOT_TREE"; then
      log "$ROOT_LABEL ships native SUSFS support"
    else
      (cd "$ROOT_TREE" && require_patch "$SUSFS_PATCHES/KernelSU/10_enable_susfs_for_ksu.patch")
    fi
    susfs_api_check "$ROOT_TREE"
    apply_susfs_patches
  fi
  add_multi_managers
fi

if susfs_included && [ "$KSU" = "BSU" ]; then
  log "BakaSU included"
  install_ksu "Baka-SU/BakaSU" "${BSU_REF:-main}"

  clone_susfs
  apply_susfs_patches
  bakasu_compat
  add_multi_managers

fi

if [ "$KSU" = "KSUN" ]; then
  log "KernelSU-Next included"
  install_ksun
  add_multi_managers
fi

if [ "$KSU" = "FINA" ]; then
  log "FinaSU included"
  install_finasu
  clone_susfs
  apply_susfs_patches
  finasu_selinux_hide_check
  add_multi_managers
fi

if [ "$KSU" = "KSU" ]; then
  log "KernelSU included"
  if ! susfs_included; then
    install_ksu "tiann/KernelSU" "main"
  fi

  if susfs_included; then
    VARIANT+="+Multiple-Managers"
    git clone "https://github.com/tiann/KernelSU" && echo "[+] Repository cloned."
    # KSU_REF pins KernelSU to a commit, tag or branch. Upstream main moves fast and the KernelSU patches below are written
    # against one revision of it, so pin it when a new upstream commit makes a patch stop applying.
    # Default: a3958a6a, the revision susfs4ksu 8e40074a (GKI_SUSFS_COMMIT in functions.sh) was written for. Move both together.
    # Set the repository variable KSU_REF=main to follow upstream again.
    KSU_REF="${KSU_REF:-a3958a6a5f0349feda5ee86e65cc95ad62e55f20}"
    if [ -n "${KSU_REF:-}" ]; then
      git -C KernelSU checkout -q "$KSU_REF" && echo "[+] KernelSU pinned to $KSU_REF" || { error "KSU_REF '$KSU_REF' not found in tiann/KernelSU"; exit 1; }
    fi
    clone_susfs

    cd KernelSU
    #git reset --hard "61c6313"
    git reset --soft HEAD~1
    apply_patch_file "$PATCHES_DIR/0001-feat-avc-log-spoofing.patch"
    apply_patch_file "$PATCHES_DIR/0001-feat-add-multiple-managers.patch"
    #apply_patch_file "$PATCHES_DIR/0001-feat-throne_tracker-offload-to-kthread.patch"
    apply_patch_file "$SUSFS_PATCHES/KernelSU/10_enable_susfs_for_ksu.patch"
    apply_optional_patch_file "$PATCHES_DIR/0001-feat-escape-persistent_allow_list-to-kthread.patch"
    apply_optional_patch_file "$PATCHES_DIR/0001-feat-supercalls-allow-userspace-to-pull-list-entries.patch"
    sed -i "/    git pull && echo \"\[+\] Repository updated.\"/d" "kernel/setup.sh"
    git config --global user.email "ci@localhost"
    git config --global user.name "hypercore-ci"
    git add .
    git commit -m "susfs patch"
    KSU_PATCHED="$(git rev-parse HEAD)"
    cd ..
    # setup.sh checks out what it is given; "main" would drop the pin and the commit above
    bash "KernelSU/kernel/setup.sh" "$KSU_PATCHED"

    apply_susfs_patches

  fi

fi

apply_extra_features
apply_lz4kd
apply_rekernel

if [ "$KSU_COMPAT" = "true" ]; then
  if [ "$C_LTO" = "true" ]; then
    VARIANT="Compat+${VARIANT}"
  else
    VARIANT="Compat+NoLTO+${VARIANT}"
  fi
fi

echo "VARIANT=$VARIANT" >> $GITHUB_ENV
echo "LTO_TAG=$(lto_zip_tag)" >> $GITHUB_ENV

if [ "$NM" = "true" ]; then
  log "Applying NoMount"
  curl "https://raw.githubusercontent.com/maxsteeel/nomount/refs/heads/dev/kernel/setup.sh" | bash -s master
  NOMOUNT_VERSION="$(command git -C "$KSRC/NoMount" describe --tags --abbrev=0 2>/dev/null || command git -C "$KSRC/NoMount" rev-parse --short HEAD 2>/dev/null || true)"
fi
echo "::endgroup::"
set +eo pipefail

AK3_ZIP_NAME="$(zip_name)"

log "Applying configs..."
report_skipped_patches

source "$WORKDIR/configs/gki_defconfig.sh"
enable_extra_configs

resolve_identity

if [ "${TODO:-kernel}" = "kernel" ]; then
  LATEST_COMMIT_HASH=$(git rev-parse --short HEAD)
  SUFFIX="${RUN_NUM}-${LATEST_COMMIT_HASH}"
  config --set-str CONFIG_LOCALVERSION "-${IDENT_RELEASE_SUFFIX}"
  config --disable CONFIG_LOCALVERSION_AUTO
  # /proc/version carries the compiler string. Neutron puts two long repository URLs in it; stock has none.
  # HyperOS may fail to read such a line ("Kernel version: Unavailable"), so drop the URL groups.
  if grep -qF '"${CC_VERSION}, ${LD_VERSION}"' "$KSRC/scripts/mkcompile_h"; then
    sed -i 's|"${CC_VERSION}, ${LD_VERSION}"|"$(echo "${CC_VERSION}, ${LD_VERSION}" \| sed -E "s# \\(https?://[^)]*\\)##g")"|' "$KSRC/scripts/mkcompile_h"
    log "Compiler string: repository URLs removed"
  else
    warning "scripts/mkcompile_h has an unexpected layout; compiler string left as it is"
  fi
  sed -i 's/echo "+"/# echo "+"/g' scripts/setlocalversion
fi

# The builder shown by uname -v comes from the identity (build-identity.json), not from the repository owner's login
USER="$IDENT_BUILD_USER"
HOST="$IDENT_BUILD_HOST"
export KBUILD_BUILD_USER="$USER"
export KBUILD_BUILD_HOST="$HOST"
brand_ksu_driver
resolve_build_timestamp
export KCFLAGS="-w"

LINK_CACHE_PATH="/dev/shm/thinlto-cache"
LINKER_SHIM="/tmp/clang-lto-linker"
MAKE_ARGS=(
  LLVM=1
  LLVM_IAS=1
  ARCH=arm64
  CROSS_COMPILE=aarch64-linux-gnu-
  CROSS_COMPILE_COMPAT=arm-linux-gnueabi-
  -j$(nproc --all)
  O="$OUTDIR"
  # set but empty: stops setlocalversion appending "+" to the release
  LOCALVERSION=
)

if [ "${LTO:-}" = "thinLTO" ] && [ "$CLEAN_LTO_CACHE" = "true" ]; then
  rm -rf "$LINK_CACHE_PATH"
  success "ThinLTO cache removed"
fi

if [ "${LTO:-}" = "thinLTO" ]; then
    log "ThinLTO cache enabled"
    mkdir -p "$LINK_CACHE_PATH"
    cat > "$LINKER_SHIM" << SHIM
#!/usr/bin/env bash
JOBCOUNT=\$(( \$(nproc --all) / 2 ))
exec ld.lld "\$@" --thinlto-cache-dir="$LINK_CACHE_PATH" --thinlto-jobs=\$JOBCOUNT
SHIM
    chmod +x "$LINKER_SHIM"
    MAKE_ARGS+=(LD="$LINKER_SHIM" HOSTLD="$LINKER_SHIM")
fi

KERNEL_IMAGE="$OUTDIR/arch/arm64/boot/Image"
MODULE_SYMVERS="$OUTDIR/Module.symvers"
KMI_CHECK="$WORKDIR/py/kmi-check-6.x.py"

echo "::group::[*] Generating config"
make ${MAKE_ARGS[@]} "$KERNEL_DEFCONFIG"
echo "::endgroup::"
record_feature_status

if susfs_included; then

  log "DEBUG: Checking defconfig for SUSFS"
  grep -i susfs ./arch/arm64/configs/gki_defconfig || error "SUSFS NOT FOUND in defconfig!"
  echo ""

  log "DEBUG: Checking .config for SUSFS"
  grep CONFIG_KSU_SUSFS $OUTDIR/.config || error "SUSFS NOT ENABLED in .config!"
  grep CONFIG_KSU_SUSFS_SUS_MAP $OUTDIR/.config || error "SUSFS_SUS_MAP not enabled!"
  echo ""

  if grep -q "CONFIG_KSU_SUSFS" ./arch/arm64/configs/gki_defconfig && ! grep -q "CONFIG_KSU_SUSFS=y" $OUTDIR/.config; then
    warning "SUSFS in defconfig but not in .config - checking dependencies..."
    grep "depends on" $(find . -name "Kconfig" -exec grep -l "KSU_SUSFS" {} \;) 2>/dev/null || error "No dependency info found"
  fi

fi

# Optional read-only probe of how the release string interacts with module loading (HYPERCORE_PROBE=true, see PROBE.md)
run_compat_probe

if [ "$TEST" = "yes" ]; then
  success "Pipeline test done"
  mkdir -p "$RELEASE_DIR"
  echo "test-${VARIANT}" > "$RELEASE_DIR/test-${VARIANT}$(lto_zip_tag).zip"
  exit 0
fi

if [[ $TODO == "defconfig" ]]; then
  log "Copying defconfig"
  mkdir -p "$RELEASE_DIR"
  cp "$OUTDIR/.config" "$RELEASE_DIR/config-${VARIANT}$(lto_zip_tag).txt"
  exit 0
fi

echo "::group::[*] Aggressive Resource Optimization for FullLTO"

info "Initial storage: $(df -h / | awk 'NR==2 {print $4}') available"
info "Initial memory: $(free -h | awk '/^Mem:/ {print $7}') available"

sudo apt-get clean -qq
sudo apt-get autoremove -y -qq
sudo apt-get autoclean -qq
sudo rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/* /var/cache/apt/*

for dir in \
    /usr/share/dotnet \
    /usr/local/lib/android \
    /usr/local/share/powershell \
    /usr/local/share/chromium \
    /usr/local/lib/node_modules \
    /opt/ghc \
    /usr/local/.ghcup \
    /opt/hostedtoolcache \
    /usr/local/share/boost \
    /usr/local/share/gradle-* \
    /usr/local/share/kotlin \
    /usr/local/share/sbt \
    /usr/share/swift \
    /usr/local/share/php \
    /usr/local/share/rust \
    /usr/local/share/go \
    /usr/local/julia* \
    /usr/share/az_* \
    /usr/share/miniconda \
    /opt/microsoft \
    /opt/google \
    /opt/az \
    /usr/lib/jvm \
    /usr/local/lib/heroku \
    /var/lib/containers \
    /var/lib/docker \
    /var/lib/gems \
    /var/lib/mysql \
    /var/lib/postgresql \
    /var/lib/snapd \
    /var/cache/* \
    /tmp/* \
    /home/runner/.cargo \
    /home/runner/.rustup \
    /home/runner/.npm \
    /home/runner/.cache \
    /home/runner/go \
    /home/runner/.local/share \
    /home/runner/.dotnet \
    /home/runner/.gradle \
    /home/runner/.m2 \
    /etc/skel \
    /home/packer \
    /opt/pipx; do
    if [ "$dir" = "${LINKER_SHIM:-/tmp/clang-lto-linker}" ]; then
        warning "Preserving active ThinLTO linker shim: $dir"
        continue
    fi
    if [ -e "$dir" ]; then
        SIZE=$(du -sh "$dir" 2>/dev/null | cut -f1 || echo "?")
        sudo rm -rf "$dir" 2>/dev/null || true
        success "Removed $dir ($SIZE)"
    fi
done

sudo docker system prune -af --volumes 2>/dev/null || true
sudo docker builder prune -af 2>/dev/null || true
sudo docker image prune -af 2>/dev/null || true

sudo journalctl --vacuum-size=1M 2>/dev/null || true
sudo find /var/log -type f \( -name "*.log" -o -name "*.gz" -o -name "*.1" -o -name "*.old" \) -delete 2>/dev/null || true
sudo rm -rf /var/log/journal/* 2>/dev/null || true

# Swap layout from LuminaireProtocol: compressed RAM (zram) first, disk second. A FullLTO link that swaps only to disk can
# stall the runner's own agent until GitHub drops the job ("lost communication").
for svc in docker.socket docker containerd snapd.socket snapd mysql postgresql apache2 nginx mono-xsp4; do
    sudo systemctl stop "$svc" 2>/dev/null || true
done
sudo swapoff -a 2>/dev/null || true
sudo rm -f /swapfile /mnt/swapfile

zram_ok=0
if sudo modprobe zram 2>/dev/null && [ -b /dev/zram0 ] && command -v zramctl >/dev/null 2>&1; then
    if [ -f /sys/module/zswap/parameters/enabled ]; then
        echo N | sudo tee /sys/module/zswap/parameters/enabled >/dev/null || true
    fi
    sudo zramctl --reset /dev/zram0 2>/dev/null || true
    if sudo zramctl --algorithm zstd --size 24G /dev/zram0 2>/dev/null || sudo zramctl --size 24G /dev/zram0 2>/dev/null; then
        sudo mkswap /dev/zram0 >/dev/null && sudo swapon -p 100 /dev/zram0 && zram_ok=1
    fi
fi
if [ "$zram_ok" = 0 ] && [ -f /sys/module/zswap/parameters/enabled ]; then
    warning "zram is not available; using zswap instead"
    echo zstd | sudo tee /sys/module/zswap/parameters/compressor >/dev/null 2>&1 || true
    echo 50 | sudo tee /sys/module/zswap/parameters/max_pool_percent >/dev/null 2>&1 || true
    echo Y | sudo tee /sys/module/zswap/parameters/enabled >/dev/null 2>&1 || true
fi

if sudo fallocate -l 24G /mnt/swapfile && sudo chmod 600 /mnt/swapfile && sudo mkswap /mnt/swapfile >/dev/null; then
    sudo swapon -p 10 /mnt/swapfile
else
    warning "Could not create the 24GB swapfile"
    sudo rm -f /mnt/swapfile
fi

sudo sysctl -w vm.swappiness=100
sudo sysctl -w vm.page-cluster=0 2>/dev/null || true
sudo sysctl -w vm.watermark_scale_factor=125 2>/dev/null || true
sync
sudo sysctl -w vm.drop_caches=3
swapon --show

success "Final storage: $(df -h / | awk 'NR==2 {print $4}') available"
success "Final memory:  $(free -h | awk '/^Mem:/ {print $7}') available | Swap: $(free -h | awk '/^Swap:/ {print $2}')"
echo "::endgroup::"

set -eo pipefail
echo "::group::[*] Building kernel"
if [ "${TOOLCHAIN_KIND:-}" = "kleaf" ]; then
  kleaf_build
else
  make ${MAKE_ARGS[@]} CC="ccache clang" CXX="ccache clang++"
fi
echo "::endgroup::"
verify_build_timestamp
verify_identity
set +eo pipefail

cd $WORKDIR

log "Cloning anykernel from $(simplify_gh_url "$ANYKERNEL_REPO")"
git clone -q --depth=1 $ANYKERNEL_REPO anykernel

sed -i \
  -e "s/kernel.string=.*/kernel.string=${IDENT_BRAND} ${RELEASE} ${LINUX_VERSION} ${VARIANT} (${USER})/g" \
  -e "s/supported_kernel=\".*\"/supported_kernel=\"${KERNEL_VERSION}\"/g" \
  $WORKDIR/anykernel/anykernel.sh

brand_anykernel

cd anykernel
log "Zipping anykernel"
if [ ! -f "$KERNEL_IMAGE" ];then
  error "$KERNEL_IMAGE not found."
  exit 1
fi

# Refuse to package a 6.1 kernel that the stock duchamp drivers cannot load (that bootloops). KMI_GATE=warn only reports.
if kernel_version_eq "$KERNEL_VERSION" "6.1"; then
  python3 "$WORKDIR/scripts/kmi/gate.py" "$WORKDIR/kmi/duchamp-os4.symvers" "$MODULE_SYMVERS" \
    || [ "${KMI_GATE:-}" = "warn" ] || error "Stock drivers would not load on this kernel (see the list above)"
fi
cp "$KERNEL_IMAGE" .
zip -r9 "$WORKDIR/$AK3_ZIP_NAME" ./*
cd $OLDPWD

echo "ZIP_NAME=$AK3_ZIP_NAME" >> $GITHUB_ENV
mkdir -p $RELEASE_DIR
mv $WORKDIR/*.zip $RELEASE_DIR
write_tg_meta "$AK3_ZIP_NAME"
