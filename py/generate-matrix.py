#!/usr/bin/env python3

import json
import os
import sys
from typing import Dict, List, Any
from copy import deepcopy

# Default template
DEFAULT = {
	"name": "Dummy",
	"KSU": "Dummy",
	"KSU_COMPAT": "false",
	"KSU_SUSFS": "false",
	"C_LTO": "false",
	"No_DS": "false"
}

def config(**overrides) -> Dict[str, Any]:
	"""Create config from default with overrides."""
	cfg = deepcopy(DEFAULT)
	cfg.update(overrides)
	return cfg

# Build configurations
BUILD_CONFIGS: Dict[str, List[Dict[str, Any]]] = {
	"BUILD_VANILLA": [
		config(name="Vanilla", KSU="no"),
		config(name="Vanilla+NoLTO", KSU="vnlto")
	],
	"BUILD_KSU": [
		config(name="KSU", KSU="KSU")
	],
	"BUILD_KSU_SUSFS": [
		config(name="KSU+SUSFS", KSU="KSU", KSU_SUSFS="true"),
		config(name="Compat+KSU+SUSFS", KSU="KSU", KSU_COMPAT="true", KSU_SUSFS="true"),
		config(name="Compat+NoDS+KSU+SUSFS", KSU="KSU", KSU_COMPAT="true", KSU_SUSFS="true", No_DS="true")
	],
	"BUILD_KOWSU": [
		config(name="KowSU", KSU="KOWSU"),
		config(name="KowSU+SUSFS", KSU="KOWSU", KSU_SUSFS="true"),
		config(name="Compat+KowSU+SUSFS", KSU="KOWSU", KSU_COMPAT="true", KSU_SUSFS="true")
	],
	"BUILD_KSUN_SUSFS": [
		config(name="KSUN+SUSFS", KSU="KSUN", KSU_SUSFS="true"),
		config(name="Compat+KSUN+SUSFS", KSU="KSUN", KSU_COMPAT="true", KSU_SUSFS="true")
	],
	"BUILD_SKSU_SUSFS": [
		config(name="SukiSU+SUSFS", KSU="SKSU", KSU_SUSFS="true"),
		config(name="Compat+SukiSU+SUSFS", KSU="SKSU", KSU_COMPAT="true", KSU_SUSFS="true")
	],
	"BUILD_BSU_SUSFS": [
		config(name="BSU+SUSFS", KSU="BSU", KSU_SUSFS="true"),
		config(name="Compat+BSU+SUSFS", KSU="BSU", KSU_COMPAT="true", KSU_SUSFS="true"),
		config(name="Compat+NoDS+BSU+SUSFS", KSU="BSU", KSU_COMPAT="true", KSU_SUSFS="true", No_DS="true")
	],
	"BUILD_FINA_SUSFS": [
		config(name="FINA+SUSFS", KSU="FINA", KSU_SUSFS="true"),
		config(name="Compat+FINA+SUSFS", KSU="FINA", KSU_COMPAT="true", KSU_SUSFS="true")
	],
	"BUILD_RKSU_SUSFS": [
		config(name="RKSU+SUSFS", KSU="RKSU", KSU_SUSFS="true"),
		config(name="Compat+RKSU+SUSFS", KSU="RKSU", KSU_COMPAT="true", KSU_SUSFS="true")
	],
	"BUILD_MAMBO_SUSFS": [
		config(name="MamboSU+SUSFS", KSU="MAMBO", KSU_SUSFS="true"),
		config(name="Compat+MamboSU+SUSFS", KSU="MAMBO", KSU_COMPAT="true", KSU_SUSFS="true")
	],
	"BUILD_MIDORI_SUSFS": [
		config(name="MidoriSU+SUSFS", KSU="MIDORI", KSU_SUSFS="true"),
		config(name="Compat+MidoriSU+SUSFS", KSU="MIDORI", KSU_COMPAT="true", KSU_SUSFS="true")
	]
}

# These do not build against current upstream; kernel-all skips them. Their own switch still builds them.
ON_HOLD = {"BUILD_RKSU_SUSFS", "BUILD_MAMBO_SUSFS"}

def registry_lines() -> List[str]:
	"""Kernel lines come from sources.json, so there is no second list to keep in sync."""
	sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
	import sources
	return sources.load().lines


ALL_KERNEL_VERSIONS: List[str] = registry_lines()

def get_env_bool(var_name: str, default: bool = False) -> bool:
	"""Read environment variable as boolean."""
	value = os.environ.get(var_name, "").strip().lower()
	if not value:
		return default
	return value in ("true", "1", "yes", "on")

def resolve_kernel_versions() -> List[str]:
	selected = os.environ.get("KERNEL_VERSION", "All").strip()
	# The prepare job's source gate lists the lines that may be built for the device. Without it (running this
	# script by hand) every configured line is used, as before.
	allowed = os.environ.get("ALLOWED_LINES", "").split()
	candidates = [v for v in ALL_KERNEL_VERSIONS if v in allowed] if allowed else ALL_KERNEL_VERSIONS

	if not selected or selected.lower() == "all":
		return candidates

	if selected not in ALL_KERNEL_VERSIONS:
		raise ValueError(
			f"Unknown KERNEL_VERSION='{selected}'. "
			f"Expected 'All' or one of: {', '.join(ALL_KERNEL_VERSIONS)}"
		)

	if allowed and selected not in allowed:
		raise ValueError(f"KERNEL_VERSION='{selected}' was not allowed by the source gate (allowed: {', '.join(allowed)})")

	return [selected]


LTO_MODES = ["fullLTO", "thinLTO", "noneLTO"]
LTO_SUFFIX = {"thinLTO": "-ThinLTO", "noneLTO": "-NoLTO"}


def expand_lto(variants: List[Dict[str, Any]], choice: str) -> List[Dict[str, Any]]:
	"""One entry per variant and LTO mode, listed manager by manager: all LTO modes of one variant, then the next one,
	and each manager's Compat builds after its other builds. Compat and Vanilla+NoLTO are always built without LTO
	(configs/gki_defconfig.sh), so they appear once, as noneLTO, instead of once per mode."""
	if choice != "All" and choice not in LTO_MODES:
		raise ValueError(f"Unknown LTO='{choice}'. Expected 'All' or one of: {', '.join(LTO_MODES)}")
	modes = LTO_MODES if choice == "All" else [choice]
	has_vanilla = any(v["KSU"] == "no" for v in variants)

	def fixed(v):
		return v["KSU_COMPAT"] == "true" or v["KSU"] == "vnlto"

	def manager(v):
		return "no" if v["KSU"] == "vnlto" else v["KSU"]

	managers = list(dict.fromkeys(manager(v) for v in variants))
	out = []
	for variant in sorted(variants, key=lambda v: (managers.index(manager(v)), fixed(v))):
		# Without LTO, Vanilla+NoLTO is the same build as Vanilla
		if variant["KSU"] == "vnlto" and has_vanilla and "noneLTO" in modes:
			continue
		for mode in (["noneLTO"] if fixed(variant) else modes):
			entry = deepcopy(variant)
			entry["LTO"] = mode
			# Job, artifact and ccache names have to differ between modes
			if choice == "All" and not fixed(variant):
				entry["name"] += LTO_SUFFIX.get(mode, "")
			out.append(entry)
	return out


def generate_matrix() -> Dict[str, List[Dict[str, Any]]]:
	variant_entries = []

	# BUILD_ALL (the workflow's "kernel-all" output) selects every variant, so that all of them come out of one run
	# and are posted together
	build_all = get_env_bool("BUILD_ALL")
	for env_var, configs in BUILD_CONFIGS.items():
		if (build_all and env_var not in ON_HOLD) or get_env_bool(env_var):
			variant_entries.extend(configs)

	# The NoDS variants only differ from their twin by having DroidSpaces switched off. With DroidSpaces
	# already off for the whole run they would be identical builds, so skip them.
	# (Unset keeps the old behaviour, so running this script by hand still lists everything.)
	if os.environ.get("DROIDSPACES", "").strip().lower() in ("false", "0", "no", "off"):
		variant_entries = [v for v in variant_entries if v.get("No_DS") != "true"]

	if not variant_entries:
		raise ValueError(
			"No build configurations selected! "
			"Set at least one BUILD_* environment variable to 'true'."
		)

	variant_entries = expand_lto(variant_entries, os.environ.get("LTO", "").strip() or "fullLTO")

	kernel_versions = resolve_kernel_versions()

	entries = []
	for kernel_version in kernel_versions:
		for variant in variant_entries:
			entry = deepcopy(variant)
			entry["kernel_version"] = kernel_version
			entry["name"] = f"{kernel_version}-{entry['name']}"
			entries.append(entry)

	return {"include": entries}

def main() -> None:
	try:
		matrix = generate_matrix()
		print(f"matrix={json.dumps(matrix)}")

		print(f"::notice::Generated {len(matrix['include'])} build configurations", file=sys.stderr)

	except Exception as e:
		print(f"::error::Failed to generate matrix: {str(e)}", file=sys.stderr)
		sys.exit(1)

if __name__ == "__main__":
	main()
