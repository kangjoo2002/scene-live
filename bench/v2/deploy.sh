#!/bin/bash
set -euo pipefail
host=${SCENE_HOST:?}
# Only for a new dedicated directory. Never merge deployment credentials.
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" '
set -eu
umask 077
test -z "$(docker ps -aq --filter label=com.docker.compose.project=scene-v2)"
test -z "$(docker volume ls -q --filter name=scene-v2)"
test -z "$(docker network ls -q --filter name=scene-v2)"
test -z "$(ss -lntH sport = :18082)"
mkdir scene-live-v2
cd scene-live-v2
mkdir bench
touch bench/.scene-v2
echo "BENCH_PASSWORD=$(openssl rand -hex 32)" > bench/.env'
COPYFILE_DISABLE=1 tar -cf - Dockerfile .dockerignore build/libs/scene-live.jar bench/compose.yaml bench/db/Dockerfile \
 bench/seed.sql bench/v1b/host.py bench/v2/{compose.yaml,stack.sh,nginx.conf} |
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" 'cd scene-live-v2 && tar -xf - && sed "s/v1b/v2/g;s/18081/18082/g" bench/v1b/host.py > host.py && sh bench/v2/stack.sh 1'
