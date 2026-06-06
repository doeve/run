#!/usr/bin/env bash
# Build the per-language runtime images the worker launches.
set -euo pipefail
cd "$(dirname "$0")"

for lang in python node go c; do
  echo "==> building run/runtime-$lang:latest"
  docker build -t "run/runtime-$lang:latest" "$lang"
done
echo "runtime images ready"
