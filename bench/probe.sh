#!/bin/sh
set -eu
python3 bench/plans.py
dir="$PWD/results/raw/probe"
mkdir -p "$dir"
cp results/raw/?.sql "$dir/"
unzip -oq build/libs/scene-live.jar 'BOOT-INF/*' -d "$dir"
cp="$dir/BOOT-INF/classes:$dir/BOOT-INF/lib/*"
"$JAVA_HOME/bin/javac" -proc:none -cp "$cp" -d "$dir" bench/Probe.java
docker compose -f bench/compose.yaml run --rm --no-deps -T \
  -v "$dir:/probe:ro" --entrypoint java app \
  -cp '/probe:/probe/BOOT-INF/classes:/probe/BOOT-INF/lib/*' live.scene.Probe > results/raw/cost.csv
