#!/bin/bash
set -euo pipefail
dir=$1
test -f "$dir/after.json"
mkdir "$dir/probe"
cp "$dir/"{A,B}.sql "$dir/probe/"
unzip -oq build/libs/scene-live.jar 'BOOT-INF/*' -d "$dir/probe"
"$JAVA_HOME/bin/javac" -proc:none -cp "$dir/probe/BOOT-INF/classes:$dir/probe/BOOT-INF/lib/*" \
  -d "$dir/probe" bench/Probe.java
COPYFILE_DISABLE=1 tar -C "$dir/probe" -cf - A.sql B.sql live/scene/Probe.class |
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "${SCENE_HOST:-pdi}" '
set -eu
cd scene-live-v1b
mkdir -p probe
tar -xf - -C probe
python3 -m zipfile -e build/libs/scene-live.jar probe
cd bench
docker compose -p scene-v1b -f compose.yaml -f v1b/compose.yaml run --no-deps --rm -T \
 -v "$HOME/scene-live-v1b/probe:/probe:ro" --entrypoint java app \
 -cp "/probe:/probe/BOOT-INF/classes:/probe/BOOT-INF/lib/*" live.scene.Probe A B' > "$dir/cost.csv"
test "$(wc -l < "$dir/cost.csv")" -eq 241
