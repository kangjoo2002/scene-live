#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "${1:-1}" in
  1) cpu=1.5 ram=1536m pool=12 ;;
  3) cpu=0.5 ram=512m pool=4 ;;
  *) exit 2 ;;
esac
export APP_CPU=${APP_CPU:-$cpu} APP_RAM=${APP_RAM:-$ram} POOL=${POOL:-$pool}
docker compose up -d --wait --build --scale app="${1:-1}" db app
# Resolve all replica addresses only after scaling completes.
docker compose up -d --no-deps --force-recreate proxy
curl --retry 10 --retry-all-errors --retry-delay 1 -fsS http://127.0.0.1:18081/actuator/health
