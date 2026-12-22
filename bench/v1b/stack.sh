#!/bin/sh
set -eu
cd "$HOME/scene-live-v1b/bench"
test -f .scene-v1b
export COMPOSE_PROJECT_NAME=scene-v1b COMPOSE_FILE=compose.yaml:v1b/compose.yaml
case "$1" in
  stop) exec docker compose stop ;;
  1) export APP_CPU=1.5 APP_RAM=1536m POOL=12 ;;
  3) export APP_CPU=0.5 APP_RAM=512m POOL=4 ;;
  *) exit 2 ;;
esac
if test -n "$(docker compose ps -q db)"; then
    docker compose up -d --no-build --no-deps --wait --scale app="$1" app
else
    docker compose up -d --build --wait --scale app="$1" db app
fi
mkdir -p v1b/log
head -c 66071 /dev/zero > v1b/log/payload
chmod 644 v1b/log/payload
docker compose ps -q app | xargs docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}:8080 {{.Name}};' |
  sed 's|/scene-v1b-app-|node|' > v1b/log/nodes.conf
if test -n "$(docker compose ps -q proxy)"; then
    docker compose exec -T proxy nginx -t
    docker compose exec -T proxy nginx -s reload
    sleep 1
else
    docker compose up -d --no-deps proxy
fi
curl --retry 8 --retry-all-errors --retry-delay 1 -fsS http://127.0.0.1:18081/__scene
