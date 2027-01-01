<div align="center">

# HyperCore

<img src="https://raw.githubusercontent.com/sandtomatowich-hubexe/sandtomatowich-hubexe/main/HyperCore.svg" alt="HyperCore" width="92%">

**GKI kernels for Android, built with GitHub Actions.**

[![Build](https://img.shields.io/github/actions/workflow/status/sandtomatowich-hubexe/HyperCore/build.yml?style=flat-square&labelColor=17130e&label=build)](https://github.com/sandtomatowich-hubexe/HyperCore/actions/workflows/build.yml)
[![Validation](https://img.shields.io/github/actions/workflow/status/sandtomatowich-hubexe/HyperCore/validate.yml?style=flat-square&labelColor=17130e&label=validation)](https://github.com/sandtomatowich-hubexe/HyperCore/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/sandtomatowich-hubexe/HyperCore?style=flat-square&labelColor=17130e&color=c4401a)](https://github.com/sandtomatowich-hubexe/HyperCore/releases)
[![Downloads](https://img.shields.io/github/downloads/sandtomatowich-hubexe/HyperCore/total?style=flat-square&labelColor=17130e&color=c4401a)](https://github.com/sandtomatowich-hubexe/HyperCore/releases)
[![License](https://img.shields.io/github/license/sandtomatowich-hubexe/HyperCore?style=flat-square&labelColor=17130e&color=c4401a)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-chat-c4401a?style=flat-square&labelColor=17130e&logo=telegram&logoColor=white)](https://t.me/MqDeadline)

</div>

Pick your options, run one workflow, get flashable AnyKernel3 zips. The default target is the
**Poco X6 Pro (duchamp)** on **GKI 6.1** (`android14-6.1-lts`); 5.10, 5.15, 6.6 and 6.12 are available too.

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

## Features

| Area | Included |
|---|---|
| Root | KernelSU, KernelSU-Next, BakaSU, SukiSU, KowSU, MidoriSU, FinaSU, or Vanilla |
| Hiding | SUSFS, multi-manager signatures |
| Network | TCP BBRv3, with BBR as the default |
| Memory | MGLRU, optional LZ4 + ZSTD and LZ4KD |
| Extras | Baseband Guard, NTSync, DroidSpaces, NetHunter, NoMount, Re:Kernel |
| Build systems | Make with Neutron (default), AOSP, Cirrus, WeebX or ZyC Clang; Kleaf (experimental, 6.1) |

## HyperCore patches

For 6.1. Set the repository variable `EXTRA_PATCHES` to `all`, or to a comma-separated list of the ids.

| Patch | Id | Patch | Id |
|---|---|---|---|
| BORE 7.0.1 | `bore` | Boeffla Wakelock Blocker | `boeffla` |
| le9uo 1.15 | `le9uo` | sss Governor | `sss` |
| Kcompressd 0.5 | `kcompressd` | Bypass Charging (Duchamp) | `bypass` |
| Reflex 0.4.0 | `reflex` | TCP Brutal | `brutal` |
| ADIOS 3.3.0 | `adios` | BBRv3 | `bbrv3` |
| Fixmap revert | `fixmap` | DS4 Clones | `ds4` |

Also built by the main options: BBG, MGLRU, LZ4 + ZSTD (`ZSTD`) and LZ4KD (`LZ4KD`).

## Flashing

1. Back up your stock `boot.img`.
2. Download the zip for your kernel line from [Releases](https://github.com/sandtomatowich-hubexe/HyperCore/releases) and verify its checksum.
3. Flash it with Kernel Flasher or a custom recovery, reboot, and install the matching root manager.

If it bootloops, try a **Compat** build or restore the stock `boot.img`.

## Build it yourself

Push this repository to your account, then open **Actions → Kernel Builder → Run workflow**.

| Group | Input | Default | What it does |
|---|---|---|---|
| Run | `TODO` | `kernel` | `kernel`, `kernel-all` or `defconfig` |
| Kernel | `KERNEL_VERSION` | `6.1` | Kernel line, or `All` |
| Kernel | `KERNEL_EXACT_VERSION` | empty | Pin the Linux version: `6.1.180`, a commit SHA (7 to 40 hex characters), `latest-stable` or `latest-lts` (both scoped to the selected line). Empty keeps the branch default. See [Exact kernel version](docs/GUIDE.md#exact-kernel-version) |
| Kernel | `LTO` | `thinLTO` | `fullLTO`, `thinLTO`, `noneLTO` or `All` |
| Kernel | `TOOLCHAIN` | `neutron` | `neutron`, `aosp`, `cirrus`, `weebx`, `zyc` or `kleaf` |
| Root | `BUILD_*` | varies | Which root variants to build |

All options, variables, Telegram setup and troubleshooting are in the **[guide](docs/GUIDE.md)**.

## Credits

Credits are in **[CREDITS.md](CREDITS.md)**.

## Star history

<a href="https://www.star-history.com/#sandtomatowich-hubexe/HyperCore&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=sandtomatowich-hubexe/HyperCore&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=sandtomatowich-hubexe/HyperCore&type=Date" />
    <img alt="Star history chart" src="https://api.star-history.com/svg?repos=sandtomatowich-hubexe/HyperCore&type=Date" />
  </picture>
</a>

## Disclaimer

Flashing a custom kernel can bootloop or brick your device. Back up first; you flash at your own risk.
