#!/usr/bin/env bash
# Pull latest code, rebuild runtime images + the stack, restart. Idempotent.
# Run from the repo root on the deploy host (dave-l).
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> git pull"
git pull --ff-only

echo "==> building runtime images"
./runtimes/build.sh

echo "==> building + starting the stack"
docker compose up -d --build

echo "==> pruning dangling images"
docker image prune -f >/dev/null || true

echo "deploy done"
docker compose ps
