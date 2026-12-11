#!/usr/bin/env bash
# Run once on a RunPod Pod that has the network volume attached (mounted at /workspace on Pods).
# Downloads every file in models.txt into <volume>/models/<folder>/, skipping files already there.
set -euo pipefail
ROOT="${1:-/workspace}/models"
here="$(cd "$(dirname "$0")" && pwd)"
grep -v '^\s*#' "$here/models.txt" | grep -v '^\s*$' | while IFS='|' read -r folder url; do
  folder="$(echo "$folder" | xargs)"; url="$(echo "$url" | xargs)"
  mkdir -p "$ROOT/$folder"
  f="$ROOT/$folder/$(basename "$url")"
  if [ -s "$f" ]; then echo "have  $f"; continue; fi
  echo "get   $f"
  wget -q --show-progress -O "$f.part" "$url" && mv "$f.part" "$f"
done
du -sh "$ROOT"
