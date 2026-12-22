#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker compose exec -T db psql -X -U scene -d scene_bench \
  -v slots="${1:-10000}" -v hot="${2:-500}" -v seed="${3:-731}" < seed.sql
