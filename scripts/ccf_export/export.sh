#!/usr/bin/env bash
# Export Cloud Carbon Footprint (Apache 2.0) coefficient tables to JSON.
# Usage: scripts/ccf_export/export.sh /path/to/cloud-carbon-footprint out.json
# Needs Node 18+. Downloads esbuild into a temp dir; nothing is installed globally.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
ccf="$(cd "$1" && pwd)"
out="$(realpath -m "$2")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"; rm -f "$here/ccf"' EXIT
ln -sfn "$ccf" "$here/ccf"
(cd "$tmp" && npm init -y >/dev/null && npm install --silent esbuild@0.24)
"$tmp/node_modules/.bin/esbuild" "$here/entry.ts" --bundle --platform=node \
  --alias:@cloud-carbon-footprint/core="$here/core-shim.ts" \
  --alias:@cloud-carbon-footprint/common="$here/common-shim.ts" \
  --outfile="$tmp/out.js" --log-level=warning
node "$tmp/out.js" > "$out"
echo "CCF commit: $(git -C "$ccf" rev-parse HEAD)" >&2
