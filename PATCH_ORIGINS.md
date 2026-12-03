# Patch origins

An initial inventory of where each patch comes from. It is a working record, not a claim: "verified" means checked against
a patch header in this repository or against a public upstream page, and everything else says **not verified**. Nothing here
replaces, removes or rewrites a patch. The GKID-related patches stay as they are, and the Phase 0 comparison workflow and the
future GKID-removal process are unchanged (any investigation or replacement goes through the project's normal approval).

The machine-readable counterpart is [`patch-compat.json`](patch-compat.json): per patch the origin, the baseline it was written
for, the kernel limits taken from its file name, and `verified_versions` (exact Linux versions confirmed by a real build, empty
for every patch today).

## How a patch is matched to a kernel

1. `build.sh` decides which patches belong to the selected kernel (by its version checks, as before).
2. `patch-compat.json` refuses a patch that is declared for other kernels (`kernel_min`, `kernel_below`, `kernel_max`).
   Today that covers the three Droidspaces patches, whose file names state their range.
3. The patch must pass a dry run against the real source tree. A patch is never applied on the strength of the record alone, and a
   passing dry run is not a verification: a patch is reported as applied "without a recorded verification" until its exact Linux
   version is added to `verified_versions` after a real build.
4. A patch that is not listed is applied on the dry run alone and reported as unlisted.

Selecting another kernel version therefore re-runs steps 1 to 3 against that source. Nothing carries over from 6.1.193.
When no patch fits, it is reported as skipped (required patches stop an exact-version build, optional patches are listed in the
release notes) instead of a different copy being applied. An adapted BBRv3 backport is only tried when `BBRV3_BACKPORT_URL` is
set, and is then labelled as an adaptation.

## Patches carrying their own upstream author

| Patch | Author in the header | Upstream reference |
|---|---|---|
| `kernel-patches/bbrv3/bbrv3.patch` | Mubashir Adnan Qureshi (Google), series of 20; committed by ahmed-alnassif | Google BBRv3. Upstream commit references: **not verified** |
| `kernel-patches/common/0003-kernel-module.c-Force-loading-...` | Pzqqt | **not verified** |
| `kernel-patches/droidspaces/001.GKI-below-6.12-...sysvipc...` | nullptr-t-oss | Droidspaces project, `ravindu644/Droidspaces-OSS` is the project's repository; that this exact patch comes from it is **not verified** |
| `kernel-patches/droidspaces/002.5.10_or_lower_...posix_mqueue` | lateautumn233 | **not verified** |
| `kernel-patches/droidspaces/001.GKI-6.12-or-above-...` | no author header | **not verified** |

## KernelSU patches (`patches/`)

All five were committed by Ahmed Al-Nassif (GKID). Two are backports of upstream pull requests; for the others no upstream PR was
found.

| Patch | Original upstream source | Adaptation | Target baseline |
|---|---|---|---|
| `0001-feat-throne_tracker-offload-to-kthread` (currently unused, commented out in `build.sh`) | tiann/KernelSU PR #2632 | backport into the KernelSU revision this repository builds | tiann/KernelSU revision: **not verified** |
| `0001-feat-supercalls-allow-userspace-to-pull-list-entries` (optional) | tiann/KernelSU PR #3040 | backport as above | **not verified** |
| `0001-feat-escape-persistent_allow_list-to-kthread` (optional) | no upstream PR found, **not verified** | n/a | tiann/KernelSU main after the allowlist refactor (PR #3418); exact commit **not verified** |
| `0001-feat-avc-log-spoofing` (required) | **not verified** | n/a | **not verified** |
| `0001-feat-add-multiple-managers` (required) | **not verified** | n/a | **not verified** |

PR numbers were read from public changelogs of forks that carry these changes and from the PR pages; commit hashes of the merged
changes were not checked. Why `0001-feat-escape-persistent_allow_list-to-kthread` stopped applying: tiann/KernelSU refactored
`kernel/policy/allowlist.c` (PR #3418) and keeps changing it. `KSU_REF` pins KernelSU to a revision these patches were written for.

## GKID-authored (header: Ahmed Al-Nassif), origin not verified

- `kernel-patches/common/`: `0001-ALSA-pcm-...`, `0001-ANDROID-mm-vmscan-force-MGLRU-...`, `0004` to `0024`
- `kernel-patches/nethunter/`
- `kernel-patches/susfs/`: four fixes to the SuSFS patches; the SuSFS patches themselves come from simonpunk's susfs4ksu, which
  the build clones. Whether those fixes are still needed against the current susfs4ksu was not tested.

## Fetched at build time

`ntsync_base.patch` and `ntsync_compat_android14-6.1.patch` are downloaded by `build.sh` from `WildKernels/kernel_patches`
(`common/ntsync`), so they are WildKernels' own files. Their original upstream commits are **not verified**.

## What this inventory does not settle

- No patch is recorded as verified for any Linux version, because no real build was run for this review.
- Nothing was substituted: the BBRv3 and KernelSU patches in use are the ones already in the repository.
- The Phase 0 workflow is the project's route for deciding which GKID patches are still needed against the Android Common Kernel.
