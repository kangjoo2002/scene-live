#!/bin/bash
set -euo pipefail
host=${SCENE_HOST:-pdi}
# Only for a new dedicated directory. Never merge deployment credentials.
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" '
set -eu
umask 077
test -z "$(docker ps -aq --filter label=com.docker.compose.project=scene-v1b)"
test -z "$(docker volume ls -q --filter name=scene-v1b)"
test -z "$(docker network ls -q --filter name=scene-v1b)"
test -z "$(ss -lntH sport = :18081)"
mkdir scene-live-v1b
cd scene-live-v1b
mkdir bench
touch bench/.scene-v1b
echo "BENCH_PASSWORD=$(openssl rand -hex 32)" > bench/.env'
COPYFILE_DISABLE=1 tar -cf - Dockerfile .dockerignore build/libs/scene-live.jar bench/compose.yaml bench/db/Dockerfile \
 bench/seed.sql bench/v1b/{compose.yaml,stack.sh,nginx.conf} |
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$host" 'cd scene-live-v1b && tar -xf - && sh bench/v1b/stack.sh 1'
