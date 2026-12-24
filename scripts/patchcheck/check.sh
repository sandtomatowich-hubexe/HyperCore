#!/usr/bin/env bash
# Dry-run every candidate patch against a clean kernel tree. Usage: check.sh <kernel tree> <output dir> <patch dir or file>...
# Writes report.txt, and copies the current version of each file a failing patch touches, so the patch can be rebased.
set -u
tree="$(cd "$1" && pwd)"; mkdir -p "$2"; out="$(cd "$2" && pwd)"; shift 2
: > "$out/report.txt"
find "$@" -type f -name '*.patch' | sort | while IFS= read -r p; do
    p="$(realpath "$p")"
    if log="$(cd "$tree" && patch -p1 --fuzz=0 --batch --forward --dry-run < "$p" 2>&1)"; then
        echo "APPLIES  ${p}" >> "$out/report.txt"
        continue
    fi
    { echo "FAILS    ${p}"; printf '%s\n' "$log" | grep -E 'checking file|FAILED|can.t find' | sed 's/^/    /'; } >> "$out/report.txt"
    sed -n 's#^+++ b/\([^[:space:]]*\).*#\1#p' "$p" | while IFS= read -r f; do
        [ -f "$tree/$f" ] && mkdir -p "$out/source/$(dirname "$f")" && cp "$tree/$f" "$out/source/$f"
    done
done
cat "$out/report.txt"
