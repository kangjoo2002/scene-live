#!/bin/bash
set -euo pipefail
host=${SCENE_HOST:?}
# Only for a new dedicated directory. Never merge deployment credentials.
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" '
set -eu
umask 077
test -z "$(docker ps -aq --filter label=com.docker.compose.project=scene-v4)"
test -z "$(docker volume ls -q --filter name=scene-v4)"
test -z "$(docker network ls -q --filter name=scene-v4)"
test -z "$(ss -lntH sport = :18084)"
mkdir scene-live-v4
cd scene-live-v4
mkdir bench
touch bench/.scene-v4
echo "BENCH_PASSWORD=$(openssl rand -hex 32)" > bench/.env'
COPYFILE_DISABLE=1 tar -cf - Dockerfile .dockerignore build/libs/scene-live.jar bench/compose.yaml bench/db/Dockerfile \
 bench/seed.sql bench/v1b/host.py bench/v4/{compose.yaml,stack.sh,nginx.conf} |
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" 'cd scene-live-v4 && tar -xf - && sed "s/v1b/v4/g;s/18081/18084/g" bench/v1b/host.py > host.py && sh bench/v4/stack.sh 3'
cat bench/v2/generation.sql bench/v3/schema.sql bench/v3/fixture.sql |
 ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes "$host" 'cd scene-live-v4 && python3 host.py state >/dev/null && docker exec -i scene-v4-db-1 psql -Xq -U scene scene_bench -v ON_ERROR_STOP=1'
ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes "$host" 'cd scene-live-v4 && python3 host.py seed 100000 500'
