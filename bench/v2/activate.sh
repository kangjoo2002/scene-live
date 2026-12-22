#!/bin/bash
set -euo pipefail
host=${SCENE_HOST:?}
ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes "$host" '
set -eu
cd scene-live-v2
python3 host.py state >/dev/null
docker exec -i scene-v2-db-1 psql -Xq -v ON_ERROR_STOP=1 -U scene scene_bench' <bench/v2/generation.sql
ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes "$host" '
set -eu
cd scene-live-v2
test -f bench/.scene-v2
cat >build/libs/scene-live.jar.new
mv build/libs/scene-live.jar.new build/libs/scene-live.jar
sh bench/v2/stack.sh 1' <build/libs/scene-live.jar
