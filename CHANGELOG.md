# Changelog

## 2026-12-14

### Added
- **Several Telegram targets** (chats, channels, forum topics): `TELEGRAM_TARGETS` (one `chat_id` or `chat_id/thread_id` per line) and the
  secret pairs `CHAT_ID_2`/`TOPIC_ID_2` up to `_9`, besides the existing `CHAT_ID`/`TOPIC_ID`. Every target gets the same posts, a failing one
  does not stop the others, the state of one target (rich messages, colours) does not leak into the next, and no chat id is ever written
  whole to the log.

### Changed
- **A patch that does not apply now shows the hunk that fails.** The log used to show the first twelve lines of the dry run, which are the hunks
  that fit; in run 132898631476 the failure of `bbrv3.patch` came after them and was never printed. The report keeps only the file and the failed
  hunks, and the same report is printed when a required patch fails (RKSU and MidoriSU stopped at "REQUIRED patch does not apply" with no reason).
- **BBRv3 backport search says what it found**: the candidates in order, why each was skipped (not a complete backport, or does not apply, with
  its failed hunks), and, when the repository has no BBRv3 path at all, the top of its layout.
- **SUSFS API check** before the compile, for RKSU, MamboSU and MidoriSU: the SUSFS commands and functions the KernelSU tree uses that the
  kernel-side SUSFS does not define are listed in the log and the job summary, with the fix. MamboSU in run 132898631476 used
  `CMD_SUSFS_HIDE_SUS_MNTS_FOR_ALL_PROCS`, which susfs4ksu 2.4.0 renamed `..._FOR_NON_SU_PROCS`.
- **Per-fork SUSFS pins** `RKSU_SUSFS_COMMIT`, `MAMBOSU_SUSFS_COMMIT`, `MIDORISU_SUSFS_COMMIT` (win over `SUSFS_COMMIT` for that fork), and a pin may be
  written relative to a commit (`4abb488c0^`, `abc1234~2`).

### Fixed
- **BBRv3 candidate search matched every patch**: the clone directory is called `bbrv3-backport`, and the path filter was applied to the whole
  path, so every `.patch` in the repository counted as a BBRv3 candidate. It now matches paths inside the repository only.
- **"Request Entity Too Large"** (run 132898631476): a grouped message with all of a `kernel-all` run's zips was one request of well over
  200 MB, Telegram refused it, and every post fell back to plain files. Such a refusal (nothing is posted) now splits the group in halves,
  recursively, and rich messages stay rich.

## 2026-12-08

### Fixed
- **RKSU and MamboSU failed in run 128610776652.** My defaults were wrong: `rsuntk/KernelSU` has no `susfs-rksu-master` branch (only
  `master`), and MamboSU's own setup script cloned another repository and, when the branch was not there, quietly fell back to the
  default branch, after which the SUSFS patch could not apply. Both forks are now cloned directly at a branch that was looked up
  in the repository (`susfs-rksu-master` if it exists, else `master`, else `main`), their `setup.sh` is no longer used, a branch
  that does not exist is an error that lists the real ones, and a tree that already carries SUSFS is not patched again.
- Telegram messages of SukiSU, KowSU, RKSU and MamboSU had no root button, because their metadata had no root name.

### Changed
- **Telegram**: the root button opens the manager's Telegram channel when `managers.json` records one (RKSU's is recorded; the
  others fall back to GitHub until a channel is added). Kernels that differ only in what their root solution skipped are posted
  as one message.
- **`TODO=kernel-all`** builds every variant of the line in one run, so that all of them are posted together.
- **Workflow labels have no emojis.**
- **All managers (`MM`)** reads the signing certificate of every manager in `managers.json` from its release and adds it to the
  kernel's list (the previous fixed list stays as the base); failures are reported per manager.
- **Kernel identity** (`build-identity.json`): kernel release `6.1.193-android14-11-HyperCore`, builder `Sep @ MqDeadline`, the
  root manager's driver version name, and the installer banner, as specified. The kernel release is verified in the built image.
  This replaces `-<brand><run>-<commit>` in the kernel release and the repository owner's login as the builder, and it ends the
  previous scope boundary of the timestamp work (LOCALVERSION, user, host, installer and banner), as requested.

- **Installer, finished against the real template** (a v26.12.08-r53 SukiSU zip): its `banner` file was the old project's art and its
  `anykernel.sh` printed "GKID Supported", "Thank you for using GKID" and the previous maintainer's Telegram link. The banner file is
  replaced, the name becomes the brand (the status line keeps working), the maintainer's link becomes the community line
  (`community_url`, shipped as `https://t.me/MqDeadline`; without one, this repository), and nothing of the old name is left in the installer. The real files are test fixtures.
- **KMI generation**: variable, else the kernel source, else `kmi_generation_default` (11, the value of the requirement).
- **Banner art fixed**: the art in the requirement text spelled `HYPERSE`, not `HYPERCORE`. It is now HYPERCORE in the figlet "small"
  font (four rows, 48 columns); the rule under it and the tagline follow its width.
- **Manager channels** recorded: KernelSU, KowSU, KernelSU-Next, BakaSU, SukiSU, RKSU. SukiSU's manager is SukiSU Nova (its repository
  is read for the all-managers signatures, with SukiSU-Ultra's as a second source).
- **MidoriSU** (`midori01/KernelSU`) added as a root, handled like RKSU and MamboSU (branch looked up, SUSFS applied when the tree
  lacks it). No checkbox, because the form is at GitHub's limit of 25 inputs: it is built by `TODO=kernel-all` or by the variable
  `BUILD_MIDORI_SUSFS`.

### Tests
- New `tests/test_identity.py`, `tests/test_managers.py`; `tests/test_root_forks.py` rewritten around real branch discovery.

### Not done
- The driver version name of each fork (`KSU_VERSION_FULL`) is applied without having read every fork's `Kbuild`; SukiSU's image was
  seen to carry its version string (`v3.0.0-<commit>@builtin`), the others are checked after the build.

## 2026-12-03

### Fixed
- **Every 6.1 variant failed in the patch step** (run 124184462717). Two separate causes:
  - KernelSU+SuSFS variants: `0001-feat-escape-persistent_allow_list-to-kthread.patch` no longer applies to tiann/KernelSU `main`
    (upstream refactored `kernel/policy/allowlist.c`), and the build ran with errexit, so the first non-applying patch ended the job
    without any message.
  - BakaSU+SuSFS variants: `bbrv3.patch` does not apply to Linux 6.1.193, and the exact-version check then stopped the build.
- A patch that does not apply now prints the reason (`patch --dry-run` output: file and failed hunks) instead of only "skipped".
- Patch skip lists no longer hold duplicate entries.

### Changed
- **Optional patches** (`apply_optional_patch_file`): BBRv3 and two KernelSU extras (allowlist escape to kthread, supercalls list
  entries) no longer stop a build when they do not apply, **including an exact-version build**. The skip is recorded in
  `optional-skipped-patches.txt` (build artifacts), the job summary, the build metadata and the Telegram message. Every other
  patch stays required, and the exact-version stop for required patches is unchanged.
- **BBRv3** has no automatic substitute. The bundled patch is used; when it does not apply the kernel keeps stock BBR v1 and the
  patch is reported as skipped. A new `BBRV3_BACKPORT_URL` variable (empty by default) can name a patch repository to search for an
  adapted backport; if one is used, the release notes label it an adaptation.
- **Patch compatibility record**: `patch-compat.json` and `.github/scripts/patch_compat.py`. A patch declared for other kernels is
  refused; every patch still has to pass a dry run against the real source tree. Patches without a recorded verification for the
  built Linux version are counted in the job summary and listed in `patch-compat-report.txt`. No patch is recorded as verified yet.
- New `KSU_REF` repository variable pins tiann/KernelSU to a commit, tag or branch (a full commit SHA is preferred, see README).
- Telegram release messages use the Bot API button colours: green for enabled, red for disabled, skipped and NoLTO, blue for the
  root solution button. Feature chips link to their project and show the version when the build knows it (NoMount, Re:Kernel,
  Baseband Guard, BBRv3 source).
- **Feature states are recorded, not assumed.** NTSync, Baseband Guard, MGLRU and BBRv3 are written to the build metadata as
  `applied`, `skipped` or `not_attempted`, checked against the integration step, the resolved `.config` and the source tree
  (for example `tcp_plb.c` for BBRv3). Metadata from older builds has no record and shows `Unknown` instead of `Enable`.
- Telegram retry: the rich message is retried without button colours **only** when Telegram answers with a Bad Request that
  names the style field. Network errors, timeouts, rate limits and every other failure are not retried that way, so a message that
  may have been delivered is not posted twice. The plain-document fallback is unchanged. Style stripping touches only button
  objects.
- README: `ALLOW_SKIPPED_PATCHES` and `KSU_REF` documented; new "Optional patches" section. `PATCH_ORIGINS.md` is an initial
  inventory that marks every unverified origin.

### Added (second round, after the first real CI run)
- **One Telegram message per kernel.** Kernels with identical tables (same kernel, source, toolchain, LTO and feature results)
  are posted as one rich message: the tables once, then each root solution button followed by its zip. Kernels that differ get a
  message of their own. The first message notifies, the others are silent. Ambiguous failures are still never retried, and a
  failed group is first sent as separate rich messages when Telegram explicitly refused it, and then as one plain document per zip. Feature and project links are highlighted blue; a **Builder** row links
  to the building repository. The Source, Branch and Commit rows are unchanged and keep describing the kernel tree.
- **RKSU and MamboSU work without repository variables.** Defaults: `rsuntk/KernelSU` and `hzzmonetvn/MamboSU`, branch
  `susfs-rksu-master` when SUSFS is part of the build (`RKSU_REPO`, `RKSU_REF`, `MAMBOSU_REPO`, `MAMBOSU_REF` stay as optional
  overrides). A tree that already carries SUSFS is no longer patched a second time. A branch that does not exist is reported
  together with the branches that do.
- **Cleaner Run workflow form.** Same 25 keys and defaults; labels are grouped (Run, Kernel, Root, Feature), shorter, and
  free of notes that no longer apply. The old group tags and the pinned label text in `tests/test_workflow.py` were updated on purpose.
- **`TOOLCHAIN` input** (`toolchains.json`, `py/toolchain.py`): `neutron` (default, unchanged behaviour) or `aosp`. AOSP clang is
  pinned to an immutable AOSP tag and is only listed for 6.1 (`clang-r487747c`, 17.0.2); other lines are refused in the first job.
  The installed clang version is checked against the registry, recorded in the metadata and shown in the Telegram message.
- **BBRv3 on `-lts` sources.** The backport search now prefers the `-lts` variant on an `-lts` source branch, and the newest
  otherwise; the default `BBRV3_BACKPORT_URL` is `WildKernels/kernel_patches` (set `none` to turn it off). The root cause on
  Linux 6.1.193 is still unconfirmed: the log of that run never printed the failed hunk, which the build now does.
- **Build timestamp policy** (HC-REQ-BUILD-TIMESTAMP-001): `build-timestamp.json`, `py/build_timestamp.py`. Policies
  `source-derived` (default, the previous behaviour with an explicit record), `reproducible` and `build-time`; resolved before the
  compile, validated in the first job, recorded in the metadata (`build_timestamp`) and compared with the kernel's own version
  line afterwards. The previous implicit `git log` derivation (host-zone, `%z` format) is replaced; the value is now UTC in the
  format of `date`. No change to `LOCALVERSION`, user, host, installer or banner.

### Tests
- New `tests/test_toolchain.py`, `tests/test_root_forks.py`, `tests/test_build_timestamp.py`; extended `tests/test_telegram.py`,
  `tests/test_bbrv3.py` and `tests/test_workflow.py`.
- New `tests/test_optional_patches.py`, `tests/test_bbrv3.py`, `tests/test_patch_reporting.py`; extended `tests/test_telegram.py`
  (retry decisions, button-only style removal, feature states, legacy metadata).

### Not done
- No real kernel build has been run, so nothing here is validated against real kernel sources.

## 2026-11-07

### Added
- **Phase 0 of the move to a HyperCore-owned, ACK-based kernel tree** (`PHASE0.md`). Evidence gathering only; nothing that builds
  today changed. ACK is the upstream; GKID and Luminaire are read-only references.
  - `sources.json`: new source `aosp-ack-6.1` (Android Common Kernel, `android14-6.1-lts`). It is not the default during Phase 0
    and needs `KERNEL_SOURCE=aosp-ack-6.1` plus `ALLOW_UNVERIFIED=true`. Its Duchamp assessment is `needs-verification` with both
    build and boot `unverified`.
  - `phase0/delta_report.py` and the manual workflow `phase0-delta.yml`: a read-only report of what the GKID and Luminaire trees
    change over Android Common Kernel, sorted into Duchamp hardware/boot adaptation candidates, general performance and
    functionality patches, GKID-specific changes that are not demonstrably required, and a review of HyperCore's own patches
    against ACK. It runs in an isolated bare scratch repository with a private temporary index, compares lines by SHA-256, finds
    each tree's ACK base exactly (shared history) or approximately with a labelled confidence, audits the ACK version history
    instead of assuming it is monotonic, and treats the reverse-apply check as a heuristic.
  - `tests/test_phase0*.py` and `tests/phase0_helpers.py`: tests on generated repositories for base detection, version
    histories, patch analysis, isolation, signals from both trees, determinism and Markdown/JSON agreement.
  - The workflow writes both reports under `$RUNNER_TEMP` and the script refuses any `--out`, `--json` or `--workdir` inside the
    checkout, and any `--out` or `--json` inside the `--workdir` scratch repository, before anything is fetched or written, so
    a run leaves the checkout unchanged and cannot damage the scratch repository.
  - `--out` and `--json` must be different files (checked before any work), reports are written by atomic replacement so a
    hard-linked output target is never modified, and `--candidate-samples` below 2 is refused with a clear error instead of
    crashing.
  - The approximate ACK base states how many candidates were compared and that a sampled result is not guaranteed to be the best.
  - `PHASE0.md` and the report compare the patch check with the build's real method (`apply_patch_file`: git apply, then
    `patch --fuzz=3`, then a fuzzy reverse); `tests/test_phase0_buildmethod.py` runs the build's own functions against it.
- `tests/test_gate.py` and `tests/test_sources.py` were updated for the extra listed source. `gkid-duchamp-6.1` is still the
  asserted default of 6.1.

### Not changed
- The default source (kept only to avoid changing today's builds; a temporary measure, not a commitment to GKID), the Kernel
  Builder workflow, `build.sh`, the configs, the patches, and every verification state.
- A 6.1 build still skips `kernel-patches/common` and three related patch steps (written for GKID). `PHASE0.md` explains what that
  means for a build on ACK.

## 2026-10-29

### Fixed
- **KernelSU-Next builds failing with `Committer identity unknown`.** The two `git cherry-pick` calls that apply pershoot's susfs4ksu
  fixes need a git identity, and a CI runner has none. The build only ever set one inside the plain KernelSU branch, so
  every KernelSU-Next variant (including Compat) stopped there. This was already in your original code, not caused by the
  later changes. The build now gives itself an identity through the environment (`ensure_git_identity`), only when git has no
  identity of its own, and without modifying any git config file. The fixes moved into `apply_pershoot_susfs_fixes`, with the
  same source and the same two commits, so they can be tested.
- **All builds failing with `can't open file 'py/kernelver.py'`.** The exact-version path (`KERNEL_EXACT_VERSION`) calls two
  helper scripts that were never committed. Both are now in `py/`:
  - `py/kernelver.py` validates `KERNEL_VERSION` and `KERNEL_EXACT_VERSION`.
  - `py/resolve_kernel_commit.py` finds the last commit of the source branch that reports the requested version (a binary
    search over the Makefile history). If the version does not exist, the error names the nearest versions that do.
- **Release job failing with `size must be greater than or equal to 1`.** After every build failed, the job still created a
  release and uploaded empty checksum files. It now skips the upload when no zip was produced, and the Telegram message no
  longer links to a release that was not created.
- **ccache release race.** `build` now waits for `ensure-cache-release`, so the first cache restore and save no longer race its
  creation. A failure creating the cache release does not block the builds.
- `upload-all` and `release` no longer run when `build` never started, for example when input validation fails.
- **Duplicate jobs.** With `DROIDSPACES` off, the `NoDS` variants were identical to their twins and are no longer built.
- A failed SUSFS lookup in `build.sh` no longer carries on with an empty branch.

### Added
- **Read-only compatibility probe** (`py/module_probe.py`, guide in `PROBE.md`). Before the release string is changed, it reads the
  cloned source and `.config` and reports how module versioning works in that tree: `CONFIG_MODVERSIONS`, how the loader compares a
  module's version magic and whether the kernel release word is skipped for modules with symbol CRCs, the module signing
  settings and what the tree's own Kconfig help says about them, the release length limit, and the release string `build.sh`
  forms today against the proposed one. Every finding is `VERIFIED`, `COMPUTED`, `UNDETERMINED` or `NOT VERIFIABLE`, and a list of
  what CI cannot establish closes the report. Optionally it reads real `.ko` files for their vermagic, symbol CRCs and signature.
  It is opt-in (repository variable `HYPERCORE_PROBE=true`), changes nothing (no LOCALVERSION, no source edit, no commit) and cannot
  fail a build.
- **`MANAGED_SOURCES.md`**: the exact requirements for moving to a HyperCore-managed source, including merge-only syncing, conflict
  handling, upstream updates and preservation of authorship and history. Documentation only; no fork was created.
- **Version selection by release.** `KERNEL_EXACT_VERSION` also accepts `latest-stable` and `latest-lts`. Both stay inside the
  selected kernel line: the newest release of that line that kernel.org lists (stable or longterm, and longterm only for
  `latest-lts`). They read kernel.org's official `releases.json`, become one exact version in the first job, and are then
  found in the history of the selected source like any other version. If kernel.org cannot be read, or the source does not have
  that version, the run stops and names the nearest versions the source has. It never builds another version instead.
  (`py/kernel_versions.py`)
- **One resolution for the whole matrix.** The first job resolves the pin and passes the version and the full commit SHA to every
  build job (`KERNEL_PIN_COMMIT`), so a push that lands mid-run cannot give two variants different sources. Each build checks the
  tree reports the same version.
- **Build summary** records the requested selector, the resolved Linux version, the full commit SHA, whether the source is an
  external project or HyperCore-managed, and which upstream project it comes from.
- **Registry: provenance for HyperCore-managed sources.** Sources can declare `kind` (device or generic-gki), `role` (external or
  managed), `upstream`, `sync` (merge only) and `credits`. A managed source without its upstream, sync policy and credits is
  refused. Nothing is managed yet; the fields exist so that a fork can be adopted without another redesign.
- **Registry: supported versions.** An optional `versions` block per source: a supported range, and recorded build or boot results
  per version and device. A version outside the range is refused; a version without a record builds and says so.
- **Notifications.** Telegram tells apart `Source (HyperCore)` and `Source (upstream)`, shows the upstream project and branch of a
  managed source, a source replaced by a repository variable as `Source (custom)`, and the commit. The release metadata files carry
  the same information.
- **Kernel source registry.** `sources.json` and `py/sources.py` hold the kernel lines, sources, devices and what is known about
  each source on each device. The schema is validated, and every problem names the exact field. See `SOURCES.md`.
- **Build and boot verification are recorded separately.** `confirmed` is only accepted with boot evidence on the device. A
  successful build alone is rejected by the validator.
- **Compatibility gate.** It runs in the first job and again in `build.sh`, before any build job starts. Unsupported sources are
  blocked, an unverified source chosen explicitly needs `ALLOW_UNVERIFIED`, and the default source keeps building with a warning.
- **New inputs:** `KERNEL_SOURCE` (choose a registry source by id) and `ALLOW_UNVERIFIED`. Repository variable
  `HYPERCORE_DEVICE` targets another device configured in the registry.
- **Commit pins.** `KERNEL_EXACT_VERSION` also accepts a commit SHA (7 to 40 hex characters). The first job checks that the version or
  commit exists in the selected source, using a commit-only clone, so a wrong pin fails once and early.
- Build summaries name the registry source and what is known about it for the device.
- **Checks:** `validate_references.py` fails when a referenced helper script does not exist, and `validate_workflow_graph.py`
  checks `needs`, job outputs, step ids, inputs, the 25-input limit and local actions.
- **Tests** in `tests/`, run by `bash tests/run_all.sh` and by the Validate workflow on every push: registry, gate, pins, workflow, and a
  backward-compatibility test that runs a frozen copy of the pre-registry logic side by side with the current one.

### Changed
- **Release page: no blanket compatibility claim.** The release page said every line "supports all devices that shipped with the
  matching Linux version and Android release". It now says that GKI compatibility does not guarantee device compatibility, that
  sharing a Linux version and Android release does not make a kernel verified for a device, and sends readers to the
  device-specific verification status (the registry documentation, and the Device status line of the build summary).
  (`tests/test_release_page_claims.py`)
- **Form label of `KERNEL_EXACT_VERSION`** now names both selectors: `[Kernel] Version, commit, latest-lts or latest-stable`. The
  `(empty=default)` hint was dropped to stay within the 55-character limit of the form. A test fails if the label ever stops naming
  a selector the resolver supports.
- **Every report states who controls the kernel source.** The release page now has a "Kernel source" block per kernel line (it had
  none): upstream project or HyperCore-managed, the upstream project of a managed source, the commit and the requested version.
  The job summary sentence and the build log line follow the role. Telegram says `Source (HyperCore-managed)` for a managed source.
  A source replaced by a repository variable is called custom in every report. (`tests/test_report_provenance.py`)
- The form label of `KERNEL_EXACT_VERSION` now reads `[Kernel] Version, commit or latest-lts (empty=default)`. The key, type and default
  are unchanged. Build jobs receive the resolved pin from the first job instead of reading the raw input.
- `sources.json` was reformatted by the tooling (same data) and its sources gained `kind` and `credits`. No licence is claimed for
  the Duchamp source, because it has not been checked.
- **Workflow form cleaned up.** Inputs are grouped as Run, Kernel, Variant, Feature and zram, every label carries its group tag and
  is 55 characters or fewer, and `All` moved to the end of the kernel list. All original input keys, types and defaults are kept.
- Kernel lines, Android releases, KMI, SUSFS branches, the defconfig name and the default sources now come from `sources.json`
  instead of tables in `functions.sh`, `build.sh`, `generate-matrix.py` and `kernelver.py`.
- First-job input validation: a bad exact version, `All` with an exact version or source id, an unknown source id, RKSU or MamboSU
  selected without `RKSU_REPO` or `MAMBOSU_REPO` now give one clear error instead of one failure per build job.
- The repository variables that replace a kernel source are defined once, at workflow level.
- `KERNEL_VERSION=All` now means every kernel line that may be built for the device.
- README options table lists all inputs (SukiSU, KowSU, RKSU and MamboSU were missing), plus the new inputs and troubleshooting rows.

### Migration
- **Unsupported lines are blocked.** With the default registry, `KERNEL_VERSION` of 5.10, 5.15, 6.6 and 6.12 now fails in the first job:
  those are generic Android Common Kernel sources and duchamp is a 6.1 device. `All` builds 6.1 only. To build one of those lines
  anyway, set your own source with the `KERNEL_REPO_<base>` / `KERNEL_BRANCH_<base>` repository variables (the gate allows it with a
  warning), or add a device that runs that line to `sources.json`.
- Nothing else changes. `gh workflow run -f KEY=value` keeps working for every existing input, and the default build (6.1, NetHunter
  branch) selects the same repository and branch as before.
- `KERNEL_KMI` for 6.1 is now `android14-6.1` instead of empty. It is only read on the non-6.1 NTSync path.

### duchamp compatibility
| Source | Compatibility | Build | Boot |
|---|---|---|---|
| `gkid-duchamp-6.1` | needs-verification | reported (run #8 green, logs not inspected) | unverified |
| 5.10, 5.15, 6.6, 6.12 (Android Common Kernel) | unsupported (reasoned, not tested) | unverified | unverified |

### Tested here
- 285 Python tests and 230 shell checks pass, including mutation checks that confirmed the tests fail when a default or the gate is broken.
- The real prepare-job script was run for 12 input combinations, and the real `clone_kernel_source` against synthetic partial-clone repositories.
- All repository validators pass, and the patch applies cleanly on the previously delivered state.

### Not verified here (needs a real run)
- [ ] Reading kernel.org's real `releases.json` from a runner. Here it was tested against a fixture in the documented format, a
      local HTTP server, and failure cases only.
- [ ] A run with `KERNEL_EXACT_VERSION=latest-lts` on the real source. The Duchamp source usually trails upstream, so expect the
      "source does not have it" message, listing the nearest versions it has.
- [ ] **The probe on the real Duchamp tree.** It was tested against fixture trees and synthetic module files only. Its result on the
      real clone and `.config` is what decides the release string, and nothing about the real tree is claimed until it has run
      (see `PROBE.md`). The release string itself is unchanged.
- [ ] The stock vendor modules and the device: whether they carry symbol CRCs, which key signed them, what Settings shows, and
      whether they load. Only the module files and a boot can settle these (listed in the probe report).
- [ ] A KernelSU-Next build (and its Compat variant) past the point where it used to stop. Only the git identity step was reproduced and fixed here.
- [ ] Neutron clang: the newest toolchain tag asks for glibc 2.43 and the runner has 2.39. `antman` prints a warning and offers
      `--patch=glibc`. Clang did run for the `pahole` build, but the kernel compile has not been seen with it. If a compile fails
      with a `GLIBC_2.43 not found` message, that is the cause.
- [ ] A real **Kernel Builder** run on GitHub Actions with default inputs.
- [ ] A run with `KERNEL_EXACT_VERSION` set to a real version of `GKID-6.1`, to confirm the pre-flight against the real remote.
- [ ] A real duchamp build with its log inspected, then a boot test on the device. Only then can `gkid-duchamp-6.1` become `confirmed`.
- [ ] Delete the empty releases left by the earlier failed runs (for example `v26.10.28-r11`).
