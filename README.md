<div align="center">

# HyperCore

<img src="https://raw.githubusercontent.com/sandtomatowich-hubexe/sandtomatowich-hubexe/main/HyperCore.svg" alt="HyperCore" width="92%">

**GKI kernels for Android, built in the cloud with GitHub Actions.**

KernelSU and its forks, SUSFS, Baseband Guard, BBRv3, NTSync, DroidSpaces, zram tuning and more.
Pick the options, run one workflow, get flashable zips, checksums, and GitHub Release.
<p align="center">

[![Build](https://img.shields.io/github/actions/workflow/status/sandtomatowich-hubexe/HyperCore/build.yml?label=build&logo=githubactions&logoColor=white)](https://github.com/sandtomatowich-hubexe/HyperCore/actions/workflows/build.yml)
[![Validation](https://img.shields.io/github/actions/workflow/status/sandtomatowich-hubexe/HyperCore/validate.yml?label=validation&logo=githubactions&logoColor=white)](https://github.com/sandtomatowich-hubexe/HyperCore/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/sandtomatowich-hubexe/HyperCore?include_prereleases&label=release&logo=github)](https://github.com/sandtomatowich-hubexe/HyperCore/releases)

[![Stars](https://img.shields.io/github/stars/sandtomatowich-hubexe/HyperCore?label=stars&logo=github)](https://github.com/sandtomatowich-hubexe/HyperCore/stargazers)
![License](https://img.shields.io/github/license/sandtomatowich-hubexe/HyperCore?label=license)
[![Last Commit](https://img.shields.io/github/last-commit/sandtomatowich-hubexe/HyperCore?label=last%20commit)](https://github.com/sandtomatowich-hubexe/HyperCore/commits/main)

[![Telegram](https://img.shields.io/badge/Telegram-Chat%20Topic-26A5E4?logo=telegram&logoColor=white)](https://t.me/MqDeadline)

</p>

</div>

---

## Contents

1. [Overview](#overview)
2. [How it works](#how-it-works)
3. [Features](#features)
4. [Which build do I pick?](#which-build-do-i-pick)
5. [Flashing](#flashing)
6. [Root managers](#root-managers)
7. [Build it yourself](#build-it-yourself)
8. [Workflow options](#workflow-options)
9. [Kernel source](#kernel-source)
10. [Exact kernel version](#exact-kernel-version)
11. [Toolchain](#toolchain)
12. [Build timestamp](#build-timestamp)
13. [Kernel identity](#kernel-identity)
14. [All managers](#all-managers)
15. [Optional patches](#optional-patches)
16. [Telegram releases](#telegram-releases)
17. [Troubleshooting](#troubleshooting)
18. [Repository layout](#repository-layout)
19. [FAQ](#faq)
20. [Credits](#credits)
21. [Star history](#star-history)
22. [Disclaimer](#disclaimer)

## Overview

HyperCore is a kernel build pipeline together with the kernels it produces. It targets Android devices that run a
Generic Kernel Image (GKI). You choose a root solution, a set of kernel options and a kernel line, run a single
GitHub Actions workflow, and receive:

- flashable AnyKernel3 zips, one per build variant, with SHA-256 and MD5 checksum files;
- a GitHub Release with generated notes (kernel version, compiler, SUSFS version, changelogs);
- a GitHub Pages site that lists every build by kernel line and root variant;
- an optional Telegram post per kernel, sent by your own bot.

The default target is the **Poco X6 Pro (duchamp)** on the **GKI 6.1** line, using the kernel source from
`ahmed-alnassif/GKI-Duchamp-6.1`. The pipeline can also build the 5.10, 5.15, 6.6 and 6.12 lines for other
devices that use the same GKI line. Set the repository variable `KERNEL_REPO` to use your own device source.

## How it works

```mermaid
flowchart LR
    A[Run workflow] --> B[prepare: build matrix]
    B --> C[build jobs, one per variant]
    C --> D[release job: checksums and notes]
    D --> E[GitHub Release]
    D --> F[Telegram bot]
    E --> G[Pages site]
```

1. **prepare** reads your inputs and expands them into a matrix, one entry per variant and kernel line.
2. Each **build job** runs `build.sh` on its own runner. It installs the Neutron clang toolchain, clones the kernel
   source, then applies patches in this order: BBRv3, NTSync, Baseband Guard, DroidSpaces fixes, the selected root
   solution, SUSFS, multi-manager signatures, zram options and Re:Kernel. After that it writes the defconfig from the
   config fragments in `configs/`, compiles, and packs an AnyKernel3 zip.
3. The **release job** collects every zip, writes checksums, builds the release notes, creates the GitHub Release and
   posts to Telegram.
4. The **Deploy site** workflow publishes `site/`, which reads the Release list from the GitHub API.

A build stops with a clear error when something it was asked to do cannot be done (an upstream branch is gone, a patch
does not apply). It does not silently skip the step and hand you a kernel that is missing a feature.

## Features

| Area | What you get |
|---|---|
| Root | KernelSU, KernelSU-Next (pershoot's SUSFS fork), BakaSU, FinaSU, or no root (Vanilla) |
| Hiding | SUSFS kernel and root-side support, with the compatibility fixes each fork needs |
| Managers | KernelSU builds accept several managers' signatures; BakaSU and KernelSU-Next try the same patch and fall back to their own support; FinaSU trusts its own manager |
| Network | TCP BBRv3, BBR as the default congestion control |
| Scheduler and memory | 300 Hz tick, MGLRU enabled by default, ThinLTO or Full LTO |
| Feature | Optional LZ4 + ZSTD, optional LZ4K / LZ4KD with an upgraded LZ4 and a NEON decompressor |
| Protection | Baseband Guard |
| Compatibility | NTSync, DroidSpaces, NetHunter, NoMount, Re:Kernel |

### Root solutions

- **KernelSU** (tiann): the original. Builds apply the multi-manager patch from this repository.
- **KernelSU-Next**: built from pershoot's `dev-susfs` fork, which already ships SUSFS, plus two SUSFS fixes.
- **BakaSU**: built from its `main` branch (formerly ReSukiSU lineage). Kbuild and SUSFS compatibility fixes are applied.
- **FinaSU**: integrated into the kernel tree by hand because its own setup script clones upstream KernelSU. Its
  manager certificate is added to a second trust slot so the official FinaSU manager is recognised. FinaSU on 6.1 is
  experimental.

### SUSFS

SUSFS has a kernel part and a root part. The kernel part always comes from susfs4ksu. The root part is applied only to
forks that do not already ship it (KernelSU), and skipped for forks that do (KernelSU-Next dev-susfs, BakaSU, and FinaSU
when it ships SUSFS natively). The SUSFS version used is shown in every release.

### zram options

- **ZSTD** adds ZSTD next to LZ4. LZ4 stays the default. zram and the crypto algorithms are built in, because GKI ships
  them as modules from the ROM.
- **LZ4KD** upgrades the in-kernel LZ4 library, adds an ARM64 NEON decompressor, and adds the LZ4K, LZ4KD and LZ4K_OPLUS
  algorithms using the zram patches from SukiSU_patch. It needs network access to that repository at build time.

### Other kernel features

- **Baseband Guard** is a small LSM that protects baseband-related partitions.
- **NTSync** is a backport of the NT synchronisation driver used by Wine-based tools.
- **DroidSpaces** enables the namespace, cgroup and filesystem options container runtimes need.
- **NoMount** adds kernel support for the NoMount project. It is off by default.
- **Re:Kernel** builds the Re-Kernel driver into the kernel. It reports activity of frozen apps to userspace freezer
  apps.
- **NetHunter** support is enabled by default, with Realtek USB Wi-Fi drivers in the WirelessKSU module.

## Which build do I pick?

Start with a **Compat** build if you are not sure. It disables LTO and adds extra netfilter and filesystem options, and
it fixes most boot problems.

| Build | Root | SUSFS | Use it when |
|---|---|---|---|
| `Vanilla` | none | no | You want the tuned kernel without root |
| `Vanilla+NoLTO` | none | no | Vanilla, but safer to boot |
| `KSU` | KernelSU | no | Plain KernelSU |
| `KSU+SUSFS` | KernelSU | yes | KernelSU with hiding |
| `Compat+KSU+SUSFS` | KernelSU | yes | The standard build does not boot |
| `Compat+NoDS+KSU+SUSFS` | KernelSU | yes | Compat without DroidSpaces and NetHunter, the most conservative build |
| `BSU+SUSFS`, `Compat+BSU+SUSFS`, `Compat+NoDS+BSU+SUSFS` | BakaSU | yes | You use the BakaSU manager |
| `KSUN+SUSFS`, `Compat+KSUN+SUSFS` | KernelSU-Next | yes | You use the KernelSU-Next manager |
| `FINA+SUSFS`, `Compat+FINA+SUSFS` | FinaSU | yes | You use the FinaSU manager (experimental) |

LTO is `fullLTO` by default and can be changed per run. Compat and `Vanilla+NoLTO` builds always use no LTO.
Build names can carry tags such as `+MM`, `+ZSTD`, `+LZ4KD` and `+REKERNEL`, which tell you what is inside.

## Flashing

1. **Back up your stock `boot.img`.** A wrong kernel can bootloop the phone, and the backup is your way out.
2. Download the zip for your kernel line (for the Poco X6 Pro that is **6.1**) from
   [Releases](https://github.com/sandtomatowich-hubexe/HyperCore/releases) and check it against `checksums.txt`.
3. Flash the zip with Kernel Flasher or a custom recovery. It only touches the boot partition.
4. Reboot, then install the manager that matches your root build (see below).
5. If the phone bootloops or root is missing, flash a **Compat** build, or restore the stock `boot.img` with fastboot.

A kernel zip only fits devices on the **same GKI line and Android version**. The kernel version in the file name must
match what your phone runs.

## Root managers

Install the manager that belongs to the variant you flashed. They are not interchangeable: multi-manager support widens
what the kernel accepts, it does not turn one app into another.

| Root | Manager |
|---|---|
| KernelSU | [tiann/KernelSU](https://github.com/tiann/KernelSU) |
| KernelSU-Next | [KernelSU-Next/KernelSU-Next](https://github.com/KernelSU-Next/KernelSU-Next) |
| BakaSU | [Baka-SU/BakaSU](https://github.com/Baka-SU/BakaSU) |
| FinaSU | [LyraVoid/FinaSU](https://github.com/LyraVoid/FinaSU) |

SUSFS hides things through a userspace module on top of the kernel part. Any SUSFS module that matches your root manager
works.

## Build it yourself

1. Create a repository on your own account and push these files to it.
2. Settings, Pages, Source: **GitHub Actions**. This publishes the build site.
3. Optional repository variables (Settings, Secrets and variables, Actions, Variables):

   | Variable | Purpose |
   |---|---|
   | `KERNEL_REPO`, `KERNEL_BRANCH`, `KERNEL_BRANCH_NH` | Kernel source for the 6.1 base. See [Kernel source](#kernel-source) |
   | `KERNEL_REPO_<base>`, `KERNEL_BRANCH_<base>` | Kernel source for any base, written `5_10`, `5_15`, `6_1`, `6_6`, `6_12` |
   | `KERNEL_BRAND` | Prefix of the zip names (default `GKI`) |
   | `ANYKERNEL_REPO` | Your AnyKernel3 repository |
   | `KSU_REF` | Pins tiann/KernelSU, used by the KernelSU variants, to a commit, tag or branch. Prefer a full 40-character commit SHA: a tag or branch can move, a SHA cannot, so the build stays reproducible. Its purpose is to keep KernelSU on a revision the project's own KernelSU patches in `patches/` were written for. The build stops if the value does not exist in the repository |
   | `BSU_REF`, `KSUN_REF`, `KSUN_REPO`, `FINA_REF` | Pin another root fork to a branch, tag or repository |
   | `BBRV3_BACKPORT_URL` | Patch repository searched for an adapted BBRv3 backport when the bundled `bbrv3.patch` does not apply. Default `https://github.com/WildKernels/kernel_patches`; `none` turns the search off. See [Optional patches](#optional-patches) |
   | `RKSU_REPO`, `RKSU_REF`, `MAMBOSU_REPO`, `MAMBOSU_REF` | Optional. Override the repository or branch of RKSU (default `rsuntk/KernelSU`) and MamboSU (default `hzzmonetvn/MamboSU`). Without `_REF` the branch is looked up in the repository; a `_REF` that does not exist stops the build and lists the branches that do. Empty means the default |
   | `HYPERCORE_BRAND`, `HYPERCORE_BUILD_USER`, `HYPERCORE_BUILD_HOST`, `HYPERCORE_KMI_GENERATION`, `HYPERCORE_COMMUNITY_URL` | Override the matching field of `build-identity.json`. See [Kernel identity](#kernel-identity) |
   | `BUILD_MIDORI_SUSFS`, `MIDORISU_REPO`, `MIDORISU_REF` | MidoriSU (`midori01/KernelSU`) with SUSFS has no checkbox, because the form is at GitHub's limit of 25 inputs. It is built by `TODO=kernel-all`, or on every run when the variable `BUILD_MIDORI_SUSFS` is `true`. The other two override its repository and branch like RKSU's |
   | `MM_RELEASE_SIGNATURES` | `false` keeps the fixed manager list of the multiple-managers patch and does not read the managers' releases. See [All managers](#all-managers) |
   | `HYPERCORE_TIMESTAMP_POLICY`, `HYPERCORE_TIMESTAMP` | Kernel build timestamp policy and, for the `reproducible` policy, its fixed time. See [Build timestamp](#build-timestamp) |
   | `SUSFS_COMMIT` | Pin susfs4ksu to one commit for every variant (default: the branch tip) |
   | `RKSU_SUSFS_COMMIT`, `MAMBOSU_SUSFS_COMMIT`, `MIDORISU_SUSFS_COMMIT` | Pin the kernel-side SUSFS for one fork only; it wins over `SUSFS_COMMIT` for that fork. A fork's KernelSU side is written for one SUSFS version, and a mismatch fails the compile. A pin may be a commit or written relative to one: `4abb488c0^` is the commit before `4abb488c0`, `abc1234~2` goes back two. The build warns before compiling when the fork and the kernel-side SUSFS disagree (see the job summary) |
   | `ALLOW_SKIPPED_PATCHES` | `true` lets an exact-version build continue when a required patch does not apply. It has no effect on optional patches, see [Optional patches](#optional-patches) |
   | `BSU_ALLOW_SUSFS_MISMATCH` | `true` removes BakaSU's own SUSFS version guard. Off by default, because it can produce a kernel that builds but misbehaves |

4. Optional repository secrets for Telegram: `BOT_TOKEN`, `CHAT_ID`, `TOPIC_ID`, and for more chats `TELEGRAM_TARGETS` or `CHAT_ID_2`/`TOPIC_ID_2`... See [Telegram releases](#telegram-releases).
5. Actions, **Kernel Builder**, Run workflow. Choose your options and wait. The first test run, with seven 6.1 variants
   building in parallel, took about 33 minutes.
6. Download the zips from the run artifacts, the Release, or the Pages site.

Start with one variant when testing changes, then enable the rest. A failure in one variant does not stop the others.

## Workflow options

The Run workflow form lists the options in four groups. GitHub has no sections, so every label starts with its group: Run, Kernel, Root and Feature. The form uses all 25 inputs GitHub allows, and the keys never change, so `gh workflow run -f KEY=value` calls keep working.

| Group | Input | Default | What it does |
|---|---|---|---|
| Run | `TODO` | `kernel` | `kernel` builds the ticked variants; `kernel-all` builds **every** variant of the chosen line (same patches, whatever the checkboxes say), so that all of them come out of one run and are posted together in one Telegram message; `defconfig` exports the generated defconfig instead of building a kernel |
| Run | `TEST` | `no` | `yes` skips the compile and produces placeholder zips, to test the pipeline |
| Run | `CLEAN_LTO_CACHE` | on | Clears the ThinLTO cache to avoid a known `.config` bug |
| Kernel | `KERNEL_VERSION` | `6.1` | Kernel line: `6.1`, `5.10`, `5.15`, `6.6`, `6.12` or `All` |
| Kernel | `KERNEL_SOURCE` | empty | Id of a source in `sources.json`. Empty (or `default`) keeps the default source of the line. See [SOURCES.md](SOURCES.md) |
| Kernel | `KERNEL_EXACT_VERSION` | empty | Pin the Linux version: `6.1.180`, a commit SHA (7 to 40 hex characters), `latest-stable` or `latest-lts` (both scoped to the selected line). Empty keeps the branch default. See [Exact kernel version](#exact-kernel-version) |
| Kernel | `ALLOW_UNVERIFIED` | off | Lets you choose a source that is not verified for the device. Never unlocks an unsupported source |
| Kernel | `LTO` | `fullLTO` | `fullLTO`, `thinLTO` or `noneLTO`. Full LTO is the slowest and needs the most RAM |
| Kernel | `TOOLCHAIN` | `neutron` | The compiler: `neutron` (Neutron clang, the latest build) or `aosp` (the Android clang of the kernel line, pinned to an AOSP tag). See [Toolchain](#toolchain) |
| Root | `BUILD_VANILLA` | on | Vanilla and Vanilla+NoLTO |
| Root | `BUILD_KSU` | on | KernelSU without SUSFS |
| Root | `BUILD_KSU_SUSFS` | on | KernelSU and BakaSU with SUSFS, standard, Compat and NoDS |
| Root | `BUILD_KSUN_SUSFS` | off | KernelSU-Next with SUSFS |
| Root | `BUILD_SKSU_SUSFS` | off | SukiSU (`builtin` branch) with SUSFS |
| Root | `BUILD_FINA_SUSFS` | off | FinaSU with SUSFS |
| Root | `BUILD_KOWSU` | off | KowSU. Its integration does not support SUSFS, so it is a standalone variant |
| Root | `BUILD_RKSU_SUSFS` | off | RKSU (`rsuntk/KernelSU`) with SUSFS. The branch is looked up in the repository (`susfs-rksu-master` if it has one, else `master`); SUSFS is applied when the tree does not carry it. The `RKSU_REPO` and `RKSU_REF` variables are optional overrides |
| Root | `BUILD_MAMBO_SUSFS` | off | MamboSU (`hzzmonetvn/MamboSU`) with SUSFS, branch looked up the same way. The `MAMBOSU_REPO` and `MAMBOSU_REF` variables are optional overrides |
| Root | `MM` | on | All managers: the kernel also accepts the manager apps of the other KernelSU forks (see [All managers](#all-managers)) |
| Feature | `DROIDSPACES` | on | DroidSpaces container support. When off, the NoDS variants are not built, because they would be identical |
| Feature | `NH` | on | NetHunter support |
| Feature | `NM` | off | NoMount |
| Feature | `REKERNEL` | off | Re:Kernel, built in from Sakion-Team/Re-Kernel |
| Feature | `ZSTD` | off | zram with LZ4 and ZSTD |
| Feature | `LZ4KD` | off | zram LZ4K, LZ4KD and LZ4K_OPLUS, with an upgraded LZ4 and NEON decompressor |

Bad combinations are rejected by the first job, before any build job starts: an exact version or source id with `All`, a
version or commit that is not in the selected source, an exact version from another line, a malformed version, an unknown
source id, a source that is unsupported for the device, a toolchain that has no entry for a selected kernel line, and an invalid
timestamp policy.
You get one clear error on the run page instead of one failure per build job.

**`All` means every kernel line that may be built for the device.** Lines that are unsupported for the device are skipped
with a warning, so with the default registry `All` builds 6.1 only. See the compatibility policy in [SOURCES.md](SOURCES.md).

## Kernel source

HyperCore is the build and workflow repository. The kernel itself is fetched from an **external repository**, and the job
summary says so explicitly.

| Base | Default repository | Default branch |
|---|---|---|
| 6.1 | `ahmed-alnassif/GKI-Duchamp-6.1` (the device source) | `GKID-NH` when `NH` is on (the default), otherwise `GKID-6.1` |
| 5.10 | `android.googlesource.com/kernel/common` | `android12-5.10-lts` |
| 5.15 | `android.googlesource.com/kernel/common` | `android13-5.15-lts` |
| 6.6 | `android.googlesource.com/kernel/common` | `android15-6.6-lts` |
| 6.12 | `android.googlesource.com/kernel/common` | `android16-6.12-lts` |

The defaults live in `sources.json` (see [SOURCES.md](SOURCES.md)) and are not hardcoded into the workflow file or the scripts. To use your own source, set
repository variables. The most specific one wins:

1. `KERNEL_REPO_<base>` and `KERNEL_BRANCH_<base>` for any base, for example `KERNEL_REPO_5_10`.
2. For 6.1 only: `KERNEL_REPO`, and `KERNEL_BRANCH` (or `KERNEL_BRANCH_NH` for NetHunter builds).
3. The source of the registry: the default source of the line, or the one named by the `KERNEL_SOURCE` input.

`KERNEL_REPO` and `KERNEL_BRANCH` without a base suffix apply to 6.1 only. They are ignored, with a warning, for the other
bases, so a device repository can never be built as the wrong kernel line. A repository is an `https://` URL or
`owner/repo`; the branch is configured separately from the repository.

After cloning, the build reads the repository, branch, commit and tag back from the checked-out tree and compares them with
what was configured. If they differ, the build stops. The job summary then lists this repository and its commit, the kernel
source repository and where its value came from (built-in default or which variable), the branch, the resolved commit with
a link, the tag if any, the submodule commits, the kernel base, the requested exact version and the resulting Linux version.
It works together with [Exact kernel version](#exact-kernel-version): the exact version is searched on the configured
repository and branch. The summary also names the registry source and what is known about it for the device, for example
`needs-verification for duchamp (build: reported, boot: unverified)`.

**Device compatibility.** The registry records, per source and device, whether it is `confirmed`, `needs-verification` or
`unsupported`, and records the build and the boot result separately. The default 6.1 source still builds as before, with a
warning that it is not boot-verified. Sources that are unsupported for the device are blocked before any build job starts.
Setting a repository variable that replaces a source makes it your own source: it is allowed, with a warning, because the
registry's assessment no longer describes it. Set the repository variable `HYPERCORE_DEVICE` to target another device that
is configured in `sources.json`.

## Exact kernel version

`KERNEL_VERSION` selects the kernel line. `KERNEL_EXACT_VERSION` optionally pins one release inside it: a Linux version, a commit, or `latest-stable` / `latest-lts`.

| KERNEL_VERSION | KERNEL_EXACT_VERSION | Result |
|---|---|---|
| `6.1` | empty | The current branch tip, exactly as before |
| `6.1` | `6.1.180` | The source state that reports Linux 6.1.180 |
| `5.10` | `5.10.209` | The source state that reports Linux 5.10.209 |
| `5.10` | `6.1.180` | Rejected before anything is built: 6.1.180 belongs to the 6.1 line |
| `6.1` | `0123abc` (7 to 40 hex characters) | That commit, if it is on the selected source branch and its Makefile reports a 6.1 version |
| `6.1` | `latest-lts` | The newest 6.1 release that kernel.org lists as longterm, if the source has it |
| `6.6` | `latest-stable` | The newest 6.6 release that kernel.org lists as stable or longterm, if the source has it |
| `All` | `6.1.180` | Rejected: an exact version needs a single kernel line |

**`latest-stable` and `latest-lts`.** Both stay inside the selected line, so `6.1` never answers with a 6.6 release.
`latest-stable` is the newest release of the line that kernel.org lists as stable or longterm. `latest-lts` is the same, but
kernel.org must list the line as longterm, and it is refused for a line that is not an LTS series. The newest release comes from
kernel.org's official list (`https://www.kernel.org/releases.json`) and is turned into one exact version by the first job. Every
build then uses that same version and the same commit, and the summary records what was requested, what it resolved to, and
the full commit. If kernel.org cannot be read, or the selected source does not have that version yet (GKI sources lag
upstream), the run stops and names the nearest versions the source has. **It never builds another version instead.**
The spelling `Latest LTS` or `latest_lts` is accepted too.

**Where the source comes from.** GKI kernels need Android's patches (ABI, vendor hooks), so a plain kernel.org tag would
not be a GKI kernel. The exact version is therefore searched on the [configured kernel source](#kernel-source): by default the
device repository for 6.1, and the Android Common Kernel `-lts` branches for 5.10, 5.15, 6.6 and 6.12. Those branches merge every
upstream stable release, so each release appears in their history.

**Checked before the build.** The first job makes a commit-only clone of the selected source (no file contents) and resolves the pin, so a version or commit that does not exist fails once, in seconds, instead of in every build job. A commit pin must exist, be part of the history of the selected branch, and belong to the selected line. Its Linux version is read from that commit and has to match the checked-out tree.

**How the version is found.** The branch history is fetched without file contents, then a binary search over the
`VERSION`, `PATCHLEVEL` and `SUBLEVEL` lines of the top-level Makefile finds the last commit that still reports the
requested version. That is the branch state right before the next release was merged, so it contains the fixes that
landed for that release. After checkout, `make kernelversion` must report exactly the requested version or the build stops.
If the version does not exist on the branch, the error names the nearest versions that do.

**Supported versions.** A source in `sources.json` can declare the range of Linux versions it supports and which versions
were recorded as built or booted (see [SOURCES.md](SOURCES.md)). A version outside the range is refused. A version without a
record builds, and the summary says that no build was recorded.

**What is recorded.** Every build, with or without an exact version, writes the kernel repository, branch, resolved commit
and susfs4ksu commit to the job summary, and the release notes show the kernel and susfs4ksu commits.

**Compatibility.** The patch set is written against the current branch tips, so older releases can need extra care:

| Area | Behaviour with an exact version |
|---|---|
| SUSFS | The patch matches the susfs4ksu branch tip. For an older release, pin a matching revision with `SUSFS_COMMIT` |
| Kernel patches (NTSync, DroidSpaces, KernelSU hooks, BBRv3) | Every patch is dry-run against the real source tree before it is applied, and refused when `patch-compat.json` declares it for other kernels than the one being built. A required patch that does not apply is listed in the job summary and, with an exact version, the build then **stops**, so a feature is never silently missing. Set the variable `ALLOW_SKIPPED_PATCHES` to `true` to build without those patches. Optional patches are the exception, see [Optional patches](#optional-patches). No patch is treated as compatible with a kernel version only because it applies to another one |
| LZ4KD | Needs zram patches for that release in SukiSU_patch; the build stops with a message if they are missing |
| 6.1 | Built from the device repository, so only releases present in its history exist, and older ones may predate its device patches |
| Other lines | Android Common Kernel history; the first fetch is larger than a normal clone |

Default builds (empty `KERNEL_EXACT_VERSION`) behave exactly as before: skipped patches are only reported, not fatal.

## Toolchain

The `TOOLCHAIN` input picks the compiler. The choices live in [`toolchains.json`](toolchains.json); the first job refuses a
choice that has no entry for a selected kernel line, before any build job starts.

| Id | Compiler | How it is installed |
|---|---|---|
| `neutron` (default) | Neutron clang | Neutron's own installer, always the latest build |
| `aosp` | AOSP clang of the kernel line | One Android prebuilt per line from `android.googlesource.com`, pinned to an immutable AOSP tag so the build is reproducible |

`aosp` has an entry for 6.1 only (`clang-r487747c`, clang 17.0.2, tag `android-14.0.0_r2`), the one pairing that was verified.
Other lines are refused rather than guessed. To add a line or a compiler, add the entry to `toolchains.json` (kind `tarball`
takes a plain URL) and its id to the `TOOLCHAIN` options in `build.yml`; `py/toolchain.py validate` checks the file in CI. After
installing, the build compares the version clang reports with the one the registry names, and the Telegram message and the
metadata show the registry name with that version (for example `AOSP Clang 17.0.2`). The rest of the pipeline was written
against Neutron, so a first build with another compiler is the test of it.

## Build timestamp

The kernel build timestamp (`KBUILD_BUILD_TIMESTAMP`, the time in the kernel version line) follows a policy
([HC-REQ-BUILD-TIMESTAMP-001](build-timestamp.json)). It is resolved before the kernel is compiled; a policy that cannot be
resolved stops the build, and the host's current time is never used unless the `build-time` policy is selected.

| Policy | The timestamp is | Stable across equivalent builds |
|---|---|---|
| `source-derived` (default) | the commit time of the kernel source, recorded with its revision | yes |
| `reproducible` | the fixed UTC time in `build-timestamp.json` (`reproducible.timestamp`) | yes |
| `build-time` | the runner clock, read once when the build is planned | no |

Precedence, highest first: the repository variables `HYPERCORE_TIMESTAMP_POLICY` (and `HYPERCORE_TIMESTAMP` for the fixed
time of `reproducible`), then `build-timestamp.json`. There is no other source. The value is written in UTC in the format of
`date` (`Thu Nov 26 01:33:39 UTC 2026`). An unknown policy, a malformed time, an unsupported zone or format, or
`HYPERCORE_TIMESTAMP` with another policy is a validation error in the first job.

The build metadata (`build_timestamp`) keeps the configured policy and where it came from, the selected source, the resolved
and the effective value, the format and zone, and the source revision. After the compile, the kernel image is read and the
effective value is compared with the version line the kernel reports: `verified`, `mismatch` (the build stops) or
`unavailable` (nothing to inspect). So the record tells configured metadata apart from what the kernel actually contains.
The release, the builder and the installer banner are set by the [kernel identity](#kernel-identity).

## Kernel identity

A HyperCore kernel names itself in four places, from one file, [`build-identity.json`](build-identity.json):

| Where | Value (for the default file) |
|---|---|
| Kernel release (`uname -r`, "Kernel Version" in the manager) | `6.1.193-android14-11-HyperCore`: Linux version, the Android release, the KMI generation and the brand. The generation is `HYPERCORE_KMI_GENERATION` if set, else `KMI_GENERATION=` from the kernel source's `build.config` files, else `kmi_generation_default` of the file (11); with none of them that part is left out, not guessed |
| Builder (`uname -v`) | `Sep @ MqDeadline` (`KBUILD_BUILD_USER` and `KBUILD_BUILD_HOST`), followed by the build timestamp |
| Root manager "Kernel driver version" | `<tag>-HyperCore`, written into `KSU_VERSION_FULL` of the KernelSU fork's `kernel/Kbuild` for every fork that defines it on one line (BakaSU does). A fork that does not is left alone and the metadata says so |
| Installer banner | the HyperCore banner (art, `Android Kernel Engineering`, kernel release, device, builder, `#1 <timestamp>`), written as the `banner` file AnyKernel3 prints |

The repository variables `HYPERCORE_BRAND`, `HYPERCORE_BUILD_USER`, `HYPERCORE_BUILD_HOST` and `HYPERCORE_KMI_GENERATION`
override the file; invalid values are refused in the first job. After the compile the kernel image is read: a release that does
not match stops the build, and the driver name is reported as `verified`, `not_found` or `not_applied` in the metadata.

The installer template (`ANYKERNEL_REPO`) is another project's, and its `anykernel.sh` prints the old project's name and its
maintainer's Telegram link. The build writes the banner over the template's `banner` file, rewrites those print lines (the old
name becomes the brand, so the "Supported:" status line keeps working; the maintainer's link becomes the community line: the
link in `community_url` / `HYPERCORE_COMMUNITY_URL`, which ships as `https://t.me/MqDeadline`; without one, this repository), and then lists every mention that is left in the job
summary and in the metadata (`installer`), so a leftover is visible rather than silent.

## All managers

With `MM` on, the kernel accepts the manager app of the other KernelSU forks as well as its own. The fixed list of the
multiple-managers patch is extended at build time: for every manager in [`managers.json`](managers.json) that publishes an APK,
the newest release is downloaded, its signing certificate is read and added to the kernel's list. Nothing is taken from memory:
the certificate is whatever the manager's own release is signed with. A manager whose release cannot be fetched or read is
skipped and reported (job summary and the `managers` field of the metadata), never guessed. `MM_RELEASE_SIGNATURES=false` keeps
the fixed list only. `managers.json` also holds each manager's Telegram channel (`telegram`): KernelSU, KowSU, KernelSU-Next, BakaSU, RKSU and SukiSU
are recorded (the SukiSU channel was reported as gone). The root button of a release opens that channel, and the manager's GitHub
repository when none is recorded (FinaSU, MamboSU, MidoriSU, WildKSU). SukiSU's manager is SukiSU Nova; its signature is read from
`SukiSU-Nova/SukiSU-Nova` and `SukiSU-Ultra/SukiSU-Ultra`.

## Optional patches

Three patches add an extra and are not needed for a working kernel: `bbrv3.patch` (BBRv3; without it the kernel keeps stock
BBR v1) and, for the KernelSU variants, `0001-feat-escape-persistent_allow_list-to-kthread.patch` and
`0001-feat-supercalls-allow-userspace-to-pull-list-entries.patch`. Every other patch is required.

An optional patch that does not apply is skipped, the reason (the failed hunks) is printed in the log, and the skip is recorded
in `optional-skipped-patches.txt` (build artifacts, one entry per patch), in the job summary, in the build metadata, and in the
Telegram message (the rich message and the plain fallback). It does not stop the build, **also not with an exact kernel
version**: the exact-version stop applies to required patches only, and the skip is never silent. A required patch is not
affected by any of this.

BBRv3 is tried in this order: the bundled `bbrv3.patch` (Google's series); if it does not apply, an **adapted backport** from
the repository in `BBRV3_BACKPORT_URL` (default `WildKernels/kernel_patches`, which maintains kABI-adjusted backports and
separate `-lts` variants for `-lts` branches); and if nothing applies, stock BBR v1. A backport is only used whole (it has to touch
the same core TCP files as a complete one), only after a dry run against this source tree, preferring the `-lts` variant on an
`-lts` source branch and the newest otherwise, and the release notes call it an adaptation. Set the variable to `none` to use
only the bundled patch.

**Patch compatibility.** `patch-compat.json` records, per patch, its origin, the baseline it was written against and the kernel
range and exact Linux versions it is known for. `verified_versions` stays empty until a real build has confirmed a version.
A patch outside its declared range is refused; a listed patch without a verification for the kernel being built, and a patch
that is not listed, are applied only after the dry run passes and are counted in the job summary and in
`patch-compat-report.txt`. See [PATCH_ORIGINS.md](PATCH_ORIGINS.md).

## Telegram releases

When a run finishes, your bot posts every kernel as its own message.

**What a message contains**

- a table with the kernel version, a link to the kernel source and branch, the toolchain, and the LTO mode;
- When several kernels have identical tables (same kernel, source, toolchain, LTO and feature results), they are posted as
  **one message**: the tables once, then each root solution button followed by its zip. Kernels that differ (for example the
  NoLTO ones, or builds without DroidSpaces) get a message of their own. The first message notifies; the others are silent. If
  Telegram explicitly refuses a combined message, each kernel is sent as its own rich message instead.
- A **Builder** row links to the repository that builds and publishes the kernel (this one). The Source, Branch and Commit rows
  keep showing where the kernel tree itself comes from.
- a second table with the feature switches: Mountless Engine (NoMount), Droidspaces, Re:Kernel, NTSync, Baseband Guard,
  LZ4+ZSTD, LZ4KD, MGLRU and BBRv3. Enabled is green, disabled and skipped are red. A chip links to the project and shows its
  version when the build knows it. NTSync, Baseband Guard, MGLRU and BBRv3 are shown from what the build recorded (applied,
  skipped, not attempted), checked against the resolved kernel config and source tree. Metadata from older builds has no
  record, and those rows read Unknown instead of Enable. A "Skipped patches" row appears when an optional patch was left out;
- a button for the root solution with its version and the SUSFS version, linking to the project;
- buttons for the Release, the CI run and the commit;
- the kernel zip itself, attached as a file.

These are Telegram **rich messages** (Bot API 10.3). They need a recent Telegram client to display. If Telegram refuses
the rich message for any reason, the bot sends the same information as a normal file with a text caption, so the zip
always arrives. Only when Telegram explicitly rejects the button colours does the bot retry the rich message once without
them; a network error, timeout, rate limit or any other refusal is not retried that way, so a message that may already have
been delivered is not posted twice. If part of the build failed, an extra message tells you so and links to the run.

**Setup**

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Add the bot to your channel or group. For a channel, make it an **administrator** with permission to post.
3. Find the chat id. For a public channel use `@channelname`. For a group or private channel, send a message there and
   open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in your browser. The id is the `chat.id` value, which starts
   with `-100` for channels.
4. In the repository, Settings, Secrets and variables, Actions, New repository secret: add `BOT_TOKEN` and `CHAT_ID`.
   Add `TOPIC_ID` only if you post into a forum topic.

> Never put the token in a file, an issue or a chat message. If it leaks, revoke it in BotFather with `/revoke`.
> Telegram bots can upload files up to 50 MB. Larger zips are skipped and stay on the Release page.

**Several chats, channels or topics.** `CHAT_ID` and `TOPIC_ID` stay the first target. Every further target gets exactly the same
posts, and one that fails does not stop the others. Add them as repository secrets in either form:

| Secret | Content |
|---|---|
| `TELEGRAM_TARGETS` | one target per line (commas and semicolons also work): `chat_id` or `chat_id/thread_id`, for example `-1001234567890/55` for a forum topic, or `@mychannel` |
| `CHAT_ID_2` and `TOPIC_ID_2`, up to `_9` | the same as `CHAT_ID` and `TOPIC_ID` (the topic is optional) |

The same target twice counts once, and the same chat with another topic is another target. An entry that is not a chat id or a
thread number is reported by its position (never its value) and ignored. The log names a target by the last four characters of its
chat id, never the whole id. If any target fails, the step ends red and says which, after every other target has been served.

**Big posts.** All kernels with identical tables go in one message, but one request cannot carry unlimited zips. When Telegram
answers "Request Entity Too Large" (nothing was posted), the group is split in halves, recursively, until each part is accepted;
the first part notifies and the rest are silent. Rich messages stay rich.

## Troubleshooting

| Problem | What to try |
|---|---|
| Bootloop after flashing | Flash a `Compat` build, or restore the stock `boot.img` |
| Manager says "not installed" | The manager must match the variant (FinaSU needs its own manager, BakaSU its own, and so on) |
| `has no branch/tag 'x'` | That branch does not exist on the fork. Set `BSU_REF`, `KSUN_REF`, `KSUN_REPO` or `FINA_REF` |
| `duplicate symbol: my_...` or `undefined symbol: my_...` while linking BakaSU | The SUSFS hooks are classified from the real source at build time, so this should not happen any more. If it does, send the `BakaSU SUSFS hook check` table from the job summary |
| `BakaSU blocks this SUSFS revision` | BakaSU's maintainers refuse SUSFS revisions they have not caught up with. Pin `SUSFS_COMMIT` to a revision that works, or pin `BSU_REF` |
| `Committer identity unknown` / `empty ident name ... not allowed` while applying patches | A patch step needs to create a git commit and git has no identity. The build now sets one itself (`ensure_git_identity`). If you still see it, the script that failed was run outside `build.sh` |
| `latest-lts means Linux X on the 6.1 line, but the selected source does not have it` | The source has not merged that upstream release yet. Pin a version the error lists, or wait for the source to catch up |
| `Could not read the kernel.org release list` | `latest-*` needs kernel.org. Pin an exact version or commit to build without it |
| `... is below/above the lowest/highest version ... supports` | The source declares a supported range in `sources.json` and the version is outside it |
| `... is unsupported for duchamp: ...` | That kernel line has no source that supports the device. See the compatibility table in [SOURCES.md](SOURCES.md) |
| `Selecting a source that is not verified needs ALLOW_UNVERIFIED=true` | You named a source that nobody has verified for the device. Turn `ALLOW_UNVERIFIED` on if you accept that |
| `Unknown kernel source '...'. Did you mean ...` | `KERNEL_SOURCE` must be an id listed in `sources.json` for the selected line |
| `Commit '...' does not exist in the history of ...` | The commit is not on the selected source branch, or the SHA is wrong. The message shows the Linux version of the branch tip |
| `sources.json: ...` | The registry is invalid. Each message names the exact field. Run `python3 py/sources.py validate` |
| `X does not exist on ... Nearest versions` | That Linux release is not in the branch history. Use one of the versions named in the message |
| `belongs to the 6.1 line, but the selected kernel base is 5.10` | The exact version and `KERNEL_VERSION` must be the same line |
| `patches above do not apply to it` | The exact release is too old or too new for the patch set. Pin `SUSFS_COMMIT`, choose another release, or set `ALLOW_SKIPPED_PATCHES=true` |
| `does not apply` for a patch | An upstream fork changed. Open the failed job: the message names the patch and the step |
| `LZ4KD needs ... does not exist` | SukiSU_patch has no zram patches for that kernel line. Turn `LZ4KD` off for that line |
| `No ZIP artifacts were produced` warning in the release job | Every build failed, so no release is created. Fix the build errors first |
| `Can't open file ... py/<name>.py` | A helper script is referenced but missing from the repository. The **Validate** workflow now reports this on every push |
| Full LTO job is cancelled or runs out of memory | Use `thinLTO` |
| Pages deploy fails | Set the Pages source to **GitHub Actions** in the repository settings, then re-run **Deploy site** |
| Telegram step fails | Check that the bot is an admin of the channel and that `CHAT_ID` is correct |

Every build job uploads its build log and any rejected patches as artifacts. That is the first place to look. The
failing step in the job page shows a one-line error.

## Repository layout

| Path | Contents |
|---|---|
| `.github/workflows/` | `build.yml` (kernel builder), `pages.yml` (site), `validate.yml` (sanity checks) |
| `.github/scripts/` | Release notes, Telegram bot and workflow validators |
| `build.sh`, `functions.sh`, `functions-extra.sh` | Build logic |
| `configs/` | Kernel config fragments |
| `kernel-patches/`, `patches/` | Kernel and root-fork patches |
| `zram/` | Upgraded LZ4 library and NEON decompressor used by the LZ4KD option |
| `sources.json`, `SOURCES.md` | The kernel source registry and its documentation |
| `toolchains.json`, `py/toolchain.py` | The compilers the `TOOLCHAIN` input can select, and their validator |
| `build-timestamp.json`, `py/build_timestamp.py` | The kernel build timestamp policy, its resolver and the check of the built kernel |
| `build-identity.json`, `py/identity.py`, `scripts/anykernel/brand.py` | The kernel's release, builder, driver name and installer banner |
| `managers.json`, `scripts/managers/collect_signatures.py` | The root managers: Telegram channels and the all-managers signatures |
| `patch-compat.json`, `PATCH_ORIGINS.md`, `.github/scripts/patch_compat.py` | Where each patch comes from and which kernels it is known for |
| `PROBE.md`, `py/module_probe.py` | The read-only compatibility probe: how a release string interacts with module loading |
| `MANAGED_SOURCES.md` | Requirements for moving to a HyperCore-managed source (documentation only, nothing created) |
| `py/` | Build matrix, source registry (`sources.py`), exact-version helpers and KMI helpers |
| `tests/` | Registry, gate, pin, workflow and backward-compatibility tests (`bash tests/run_all.sh`) |
| `scripts/finasu/` | FinaSU manager certificate helper |
| `modules/WirelessKSU/` | Realtek USB Wi-Fi drivers for NetHunter |
| `site/` | The GitHub Pages site |

## FAQ

**Can I build for a different device?** Yes, if it runs a GKI kernel. Set `KERNEL_REPO` to your device's kernel source
and pick the matching `KERNEL_VERSION`. The kernel source branch is set in the workflow.

**Do I have to enable every option?** No. The defaults give a sensible set. Options marked off in the table above are
experimental or niche.

**Why are there Compat builds?** LTO and some config options can stop a kernel from booting on certain devices. Compat
builds drop LTO and add extra options so they boot more widely, at the cost of some performance.

**Why do some builds fail while others pass?** Each variant pulls different upstream code. A failure in one fork does not
affect the others, and the error message names the cause.

**Can I use my own AnyKernel3?** Yes. Set the `ANYKERNEL_REPO` variable.

## Credits

HyperCore stands on a lot of other people's work. Thank you to all of them.

**Build pipeline**

- [GKID-Kernels](https://github.com/ahmed-alnassif/GKID-Kernels) by Ahmed Al-Nassif: the workflow, build scripts,
  configs, kernel patches, WirelessKSU module and release tooling this repository started from. Also the device kernel
  source ([GKI-Duchamp-6.1](https://github.com/ahmed-alnassif/GKI-Duchamp-6.1)) and the AnyKernel3 config it uses.
- [GKI_KernelSU_SUSFS](https://github.com/WildKernels/GKI_KernelSU_SUSFS) by WildKernels and
  [GKI_KernelSU_SUSFS](https://github.com/zzh20188/GKI_KernelSU_SUSFS) by zzh20188: KernelSU-Next, BakaSU and FinaSU
  integration approaches, SUSFS compatibility fixes.
- [AnyKernel3](https://github.com/LingLuo17/AnyKernel3) by LingLuo17: FinaSU in-tree integration and manager
  certificate handling, Re:Kernel integration steps, and the upgraded LZ4 and NEON files in `zram/`.
- [SukiSU_patch](https://github.com/ShirkNeko/SukiSU_patch) by ShirkNeko: LZ4K, LZ4KD and LZ4K_OPLUS zram sources and patches.

**Root and hiding**

- [KernelSU](https://github.com/tiann/KernelSU) by tiann and its forks:
  [KernelSU-Next](https://github.com/KernelSU-Next/KernelSU-Next) (with pershoot's
  [SUSFS fork](https://github.com/pershoot/KernelSU-Next)), [BakaSU](https://github.com/Baka-SU/BakaSU) and
  [FinaSU](https://github.com/LyraVoid/FinaSU)
- [susfs4ksu](https://gitlab.com/simonpunk/susfs4ksu) by simonpunk

**Kernel features**

- [Baseband Guard](https://github.com/vc-teahouse/Baseband-guard) by vc-teahouse
- [NoMount](https://github.com/maxsteeel/nomount) by maxsteeel
- [NTSync patches](https://github.com/WildKernels/kernel_patches) by WildKernels
- [DroidSpaces](https://github.com/ravindu644/Droidspaces-OSS) by ravindu644
- [Re-Kernel](https://github.com/Sakion-Team/Re-Kernel) by Sakion-Team

**Toolchain**

- [AnyKernel3](https://github.com/osm0sis/AnyKernel3) by osm0sis
- [Neutron Clang](https://github.com/Neutron-Toolchains) by Neutron-Toolchains
- The Android Common Kernel by Google and the Linux kernel community

The full list, with what each project is used for, is in [CREDITS.md](CREDITS.md). If you maintain one of these projects
and want the credit changed, please open an issue.

**License.** HyperCore is derived from GKID-Kernels and is licensed under **GPL-3.0**, with the original copyright and
authorship notices kept. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for what changed.

## Star history

<a href="https://www.star-history.com/#sandtomatowich-hubexe/HyperCore&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=sandtomatowich-hubexe/HyperCore&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=sandtomatowich-hubexe/HyperCore&type=Date" />
    <img alt="Star history chart" src="https://api.star-history.com/svg?repos=sandtomatowich-hubexe/HyperCore&type=Date" />
  </picture>
</a>

## Disclaimer

Flashing a custom kernel can bootloop or brick your device and can break features that depend on a stock kernel. Back up
your boot image and your data first, and make sure you understand how to restore them. These builds come with no
warranty. You flash them at your own risk.

### Root implementation variants

The workflow can optionally build SukiSU (`builtin` branch) with SUSFS and KowSU as a standalone root variant. KowSU is deliberately kept separate because its current integration does not support SUSFS. RKSU and MamboSU are exposed as opt-in SUSFS variants; set the repository variables `RKSU_REPO` / `MAMBOSU_REPO` to the exact `owner/repository` and, if needed, `RKSU_REF` / `MAMBOSU_REF` to the desired branch before enabling them. These two integrations require a successful full kernel build to confirm compatibility with the selected upstream revision.
