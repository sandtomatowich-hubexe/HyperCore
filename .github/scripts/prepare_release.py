#!/usr/bin/env python3

import glob
import os
import re

KERNEL_VERSION_ORDER = ["5.10", "5.15", "6.1", "6.6", "6.12"]


def read_or_default(path, default="*No changelog available*"):
	if os.path.isfile(path):
		return open(path).read().rstrip("\n")
	return default


def slugify(text):
	text = text.lower()
	text = re.sub(r"[^\w\s-]", "", text)
	text = re.sub(r"\s+", "-", text.strip())
	return text


def parse_env_file(path):
	env = {}
	with open(path) as f:
		for line in f:
			line = line.strip()
			if "=" in line:
				key, value = line.split("=", 1)
				if key:
					env[key] = value
	return env


def load_build_envs():
	env_files = sorted(glob.glob("release-artifacts/build-env-*.txt"))
	if not env_files:
		raise SystemExit("ERROR: no build-env-*.txt files found in release-artifacts/")

	all_builds = [parse_env_file(f) for f in env_files]

	shared_env = {}
	for key in ("RELEASE_REPO", "RELEASE", "RELEASE_NAME", "KERNEL_NAME"):
		values = {b[key] for b in all_builds if b.get(key)}
		if not values:
			raise SystemExit(f"ERROR: missing required build-env value: {key}")
		shared_env[key] = sorted(values)[0]

	return all_builds, shared_env


def kernel_versions_present(all_builds):
	present = {b.get("KERNEL_VERSION") for b in all_builds if b.get("KERNEL_VERSION")}
	ordered = [v for v in KERNEL_VERSION_ORDER if v in present]
	ordered += sorted(present - set(ordered))
	return ordered


def variant_zip_name(build):
	"""The zip filename build.sh reported for this job."""
	return build.get("ZIP_NAME") or None


LTO_HEADINGS = (("fullLTO", "Full LTO"), ("thinLTO", "ThinLTO"), ("noneLTO", "NoLTO"))


def variant_link(display_name, filename, repo, tag):
	return f"- [{display_name}](https://github.com/{repo}/releases/download/{tag}/{filename})"


def display_variant_name(build):
	name = build.get("BUILD_VARIANT", "")
	kver = build.get("KERNEL_VERSION", "")
	prefix = f"{kver}-"
	return name[len(prefix):] if name.startswith(prefix) else name


def commit_link(origin, sha):
	if "github.com" in origin:
		return f"{origin.rstrip('/').removesuffix('.git')}/commit/{sha}"
	return f"{origin.rstrip('/').removesuffix('.git')}/+/{sha}"


def kernel_source_lines(build):
	"""Where the kernel came from and who controls it.

	A source HyperCore manages and the upstream project it tracks are always named separately, an external project is
	never presented as HyperCore's, and a source replaced by a repository variable is called custom. Builds that did not
	record the origin say so instead of guessing.
	"""
	repo, branch = build.get("KERNEL_SOURCE_REPO", ""), build.get("KERNEL_SOURCE_BRANCH", "")
	if not repo:
		return ["- Kernel source: not recorded"]
	origin = build.get("KERNEL_SOURCE_URL") or f"https://github.com/{repo}"
	role = build.get("KERNEL_SOURCE_ROLE", "")
	if build.get("KERNEL_SOURCE_OVERRIDDEN") == "true":
		label = "Kernel source (custom, set by a repository variable, not assessed)"
	elif role == "managed":
		label = "Kernel source (HyperCore-managed)"
	elif role == "external":
		label = "Kernel source (upstream project, not managed by HyperCore)"
	else:
		label = "Kernel source (origin not recorded)"
	lines = [f"- {label}: [{repo}]({origin}) @ `{branch}`"]

	up_repo, up_branch = build.get("KERNEL_UPSTREAM_REPO", ""), build.get("KERNEL_UPSTREAM_BRANCH", "")
	if role == "managed" and up_repo and build.get("KERNEL_SOURCE_OVERRIDDEN") != "true":
		lines.append(f"- Upstream project: [{up_repo.removeprefix('https://github.com/')}]({up_repo}) @ `{up_branch}`")
	commit = build.get("KERNEL_COMMIT", "")
	if commit:
		lines.append(f"- Kernel commit: [`{commit[:12]}`]({commit_link(origin, commit)})")
	requested = build.get("KERNEL_EXACT_REQUESTED", "")
	if requested:
		lines.append(f"- Requested version: `{requested}`")
	return lines


def build_kernel_section(kernel_version, builds, repo, tag, existing_zips, inputs):
	android_release = builds[0].get("ANDROID_RELEASE", "unknown")
	label = f"Android{android_release}-{kernel_version}-LTS"
	anchor_title = f"{label} Files"

	representative = next((b for b in builds if b.get("KSU_SUSFS") == "true"), builds[0])

	listed = []
	for b in sorted(builds, key=lambda b: display_variant_name(b)):
		zip_name = variant_zip_name(b)
		if zip_name and zip_name in existing_zips:
			listed.append((b.get("LTO", ""), variant_link(display_variant_name(b), zip_name, repo, tag)))
	if len({lto for lto, _ in listed}) > 1:
		# One list per LTO mode
		file_lines = []
		for mode, heading in LTO_HEADINGS:
			links = [line for lto, line in listed if lto == mode]
			if links:
				file_lines += ([""] if file_lines else []) + [f"*{heading}*", ""] + links
	else:
		file_lines = [line for _, line in listed]
	files_block = "\n".join(file_lines) if file_lines else "- *No build artifacts found*"

	wireless_prefix = f"WirelessKSU-{kernel_version}-"
	wireless_zips = sorted(z for z in existing_zips if z.startswith(wireless_prefix))
	if inputs["nh"] != "true":
		wireless_block = "None (NetHunter disabled for this run)"
	elif wireless_zips:
		wireless_block = "\n".join(
			f"- [{z[:-4]}](https://github.com/{repo}/releases/download/{tag}/{z})"
			for z in wireless_zips
		)
	else:
		wireless_block = "*Built-in driver, no separate module needed*"

	susfs_changelog_file = f"release-artifacts/susfs_changelog-{kernel_version}.txt"
	susfs_version = representative.get("SUSFS_VERSION", "Not included")

	source_block = "\n".join(kernel_source_lines(representative))

	anchor_id = slugify(label)
	section = f"""<a name="{anchor_id}"></a>
## {anchor_title}

**Downloads:**
{files_block}

**Kali NetHunter KernelSU modules:**
{wireless_block}

**Build details:**
- Linux version: {representative.get('LINUX_VERSION', 'unknown')}
{source_block}
- Compiler: {representative.get('COMPILER_STRING', 'unknown')}
- SuSFS: {susfs_version}

**SuSFS changelog for this line (last 5 commits):**

{read_or_default(susfs_changelog_file)}
"""
	return label, section


def build_release_body():
	all_builds, shared_env = load_build_envs()
	repo = shared_env["RELEASE_REPO"]
	tag = shared_env["RELEASE"]
	release_name = shared_env["RELEASE_NAME"]

	existing_zips = {os.path.basename(p) for p in glob.glob("release-artifacts/*.zip")}
	versions = kernel_versions_present(all_builds)

	inputs = {
		"nh": os.environ.get("NH_INPUT", ""),
		"nm": os.environ.get("NM_INPUT", ""),
		"droidspaces": os.environ.get("DROIDSPACES_INPUT", ""),
		"lto": os.environ.get("LTO_INPUT", ""),
		"test": os.environ.get("TEST_INPUT", ""),
	}
	status_map = {"true": "Enabled", "false": "Disabled"}
	cap_first = lambda s: s[0].upper() + s[1:] if s else s

	warning = (
		"> [!Warning]\n> This is a test release for pipeline debugging - please do not download or install.\n\n"
		if inputs["test"] == "yes"
		else ""
	)

	toc_entries = []
	sections = []
	for kv in versions:
		builds_for_version = [b for b in all_builds if b.get("KERNEL_VERSION") == kv]
		label, section = build_kernel_section(kv, builds_for_version, repo, tag, existing_zips, inputs)
		toc_entries.append(f"- [{label}](#{slugify(label)})")
		sections.append(section)

	toc_block = "\n".join(toc_entries)
	sections_block = "\n\n---\n\n".join(sections)

	body = f"""{warning}### {release_name}

**Run settings:**
- LTO optimizations: {cap_first(inputs['lto']) or 'Unknown'}
- Kali NetHunter: {status_map.get(inputs['nh'], 'Disabled')}
- DroidSpaces: {status_map.get(inputs['droidspaces'], 'Disabled')}
- NoMount: {status_map.get(inputs['nm'], 'Disabled')}

> [!Important]
> These are **GKI** kernels, not custom kernels. **GKI compatibility does not guarantee device compatibility.** Sharing a Linux version and Android release with a device does not make a kernel verified for it. Check the device-specific verification status in the [source registry documentation](https://github.com/{repo}/blob/HEAD/docs/SOURCES.md#duchamp-compatibility) and the *Device status* line of the build summary before you flash.

## 🧭 Which variant should I flash?

| Variant | Root | SuSFS | LTO | Compat |
|---------|------|-------|-----|--------|
| Vanilla | ❌ | ❌ | Full | ❌ |
| Vanilla+NoLTO | ❌ | ❌ | ❌ | ❌ |
| KernelSU | ✅ | ❌ | Full | ❌ |
| KernelSU+SuSFS | ✅ | ✅ | Full | ❌ |
| KSU+SuSFS+MM | ✅ | ✅ | Full | ❌ |
| BakaSU+SuSFS | ✅ | ✅ | Full | ❌ |
| KernelSU-Next+SuSFS | ✅ | ✅ | Full | ❌ |
| FinaSU+SuSFS | ✅ | ✅ | Full | ❌ |
| Compat+KSU+SuSFS | ✅ | ✅ | ❌ | ✅ |
| Compat+BakaSU+SuSFS | ✅ | ✅ | ❌ | ✅ |

**Not sure? Use a `Compat` variant first**: it fixes most boot issues. Full feature breakdown, LTO explanation, and troubleshooting live in the [guide](https://github.com/{repo}/blob/HEAD/docs/GUIDE.md).

## Contents
{toc_block}

---

{sections_block}

---

>[!Note]
>- **Bootloop?** Flash a **Compat** variant first.
>- **Issues?** Check [Discussions](https://github.com/{repo}/discussions) before opening an issue.

---

### Community & Support
- **Have questions?** Start a [Discussion](https://github.com/{repo}/discussions)
- **Found a bug?** Open an [Issue](https://github.com/{repo}/issues) with logs
- **Enjoying the kernel?** Star the [repo](https://github.com/{repo})

---

**Performance & battery optimizations**
Engineered for smoother UI, better multitasking, and gaming on Poco X6 Pro:

**Performance**
- 300Hz timer -> lower input lag, snappier feel
- MGLRU -> better multitasking & battery life
- Faster memory ops -> up to 50% faster string/memory handling
- mq-deadline I/O -> low-latency on UFS 4.0 storage
- CPU governors: schedutil + ondemand -> efficient & responsive
- NTSync driver -> faster Windows games/apps on Winlator/GameHub

**Network**
- TCP BBRv3 + Westwood+ -> better WiFi/mobile data speeds
- IPv6 NAT + IP Set -> better tethering & VPN

**Battery life**
- Wakelock cap: 500ms -> prevents battery drain
- Freeze timeout: 20s -> 1s -> faster deadlock detection
- ext4 commit age: 30s -> fewer disk writes
- Minimized alarm wakeups -> less standby drain

**Storage & filesystem**
- F2FS tuning: reduced GC sleep (50ms) -> smoother I/O
- ext4 optimization -> extended commit age

**Security**
- Baseband Guard (BBG) -> blocks unauthorized writes to critical partitions

---

### Credits
Built with patches and tools from many projects, see [CREDITS](https://github.com/{repo}/blob/HEAD/CREDITS.md).

---

>[!Tip]
>This kernel includes **TCP BBRv3** (default) and **Westwood+** congestion control algorithms.
>You can switch between them - changes are temporary and reset after reboot.

**Switch to Westwood+ (better for some networks):**
```bash
su -c "sysctl -w net.ipv4.tcp_congestion_control=westwood"
```

**Restore BBRv3 (default):**
```bash
su -c "sysctl -w net.ipv4.tcp_congestion_control=bbr"
```

Test both and use whichever performs better on your network.
> **Note:** to make the change permanent, create a script in `/data/adb/service.d/` with the sysctl command.

---
**NoMount changelog (last 5 commits):**

{read_or_default("release-artifacts/nomount_changelog.txt")}

**Full commit history:** [Browse all commits](https://github.com/maxsteeel/nomount/commits/master)

---
**KernelSU changelog (last 5 commits):**

{read_or_default("release-artifacts/ksu_changelog.txt")}

**Full commit history:** [Browse all commits](https://github.com/tiann/KernelSU/commits/main)

---
**BakaSU changelog (last 5 commits):**

{read_or_default("release-artifacts/BakaSU_changelog.txt")}

**Full commit history:** [Browse all commits](https://github.com/Baka-SU/BakaSU/commits/main)

---
> [!Tip]
> **Checksums:**
> SHA256 checksums for all files in this release are available in [`checksums.txt`](https://github.com/{repo}/releases/download/{tag}/checksums.txt), attached below.
"""
	return body, versions, shared_env, all_builds
	return body, versions, shared_env, all_builds


def export_github_env(versions, shared_env, all_builds):
	github_env = os.environ.get("GITHUB_ENV")
	if not github_env:
		return

	multi_kernel = "true" if len(versions) > 1 else "false"
	with open(github_env, "a") as f:
		f.write(f"RELEASE_REPO={shared_env['RELEASE_REPO']}\n")
		f.write(f"RELEASE={shared_env['RELEASE']}\n")
		f.write(f"RELEASE_NAME={shared_env['RELEASE_NAME']}\n")
		f.write(f"MULTI_KERNEL={multi_kernel}\n")
		f.write(f"KERNEL_VERSIONS={','.join(versions)}\n")
		if len(versions) == 1:
			# Kept for the single-line Telegram caption path.
			single = versions[0]
			build = next(b for b in all_builds if b.get("KERNEL_VERSION") == single)
			f.write(f"KERNEL_VERSION={single}\n")
			f.write(f"ANDROID_RELEASE={build.get('ANDROID_RELEASE', 'unknown')}\n")


def main():
	body, versions, shared_env, all_builds = build_release_body()
	with open("release_body.md", "w") as f:
		f.write(body)
	export_github_env(versions, shared_env, all_builds)
	print(f"[+] release_body.md written for lines: {', '.join(versions)}")


if __name__ == "__main__":
	main()
