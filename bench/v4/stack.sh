#!/bin/sh
set -eu
cd "$HOME/scene-live-v4/bench"
test -f .scene-v4
export COMPOSE_PROJECT_NAME=scene-v4 COMPOSE_FILE=compose.yaml:v4/compose.yaml
case "$1" in
  stop) exec docker compose stop ;;
  1) export APP_CPU=1.5 APP_RAM=1536m POOL=12 ;;
  3) export APP_CPU=0.5 APP_RAM=512m POOL=4 ;;
  *) exit 2 ;;
esac
if test -n "$(docker compose ps -q db)"; then
    docker compose up -d --build --no-deps --wait --scale app="$1" app
else
    docker compose up -d --build --wait --scale app="$1" db app
fi
mkdir -p v4/log
head -c 66071 /dev/zero >v4/log/payload; chmod 644 v4/log/payload
docker compose ps -q app | xargs docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}:8080 {{.Name}};' |
  sed 's|/scene-v4-app-|node|' > v4/log/nodes.conf
sed -E "s/^([^ ]+) node([0-9]+);/upstream jvm\\2 { server \\1; }/" v4/log/nodes.conf >v4/log/servers.conf
if test -n "$(docker compose ps -q proxy)"; then
    docker compose exec -T proxy nginx -t
    docker compose exec -T proxy nginx -s reload
    sleep 1
else
    docker compose up -d --no-deps proxy
fi
curl --retry 8 --retry-all-errors --retry-delay 1 -fsS http://127.0.0.1:18084/__scene
