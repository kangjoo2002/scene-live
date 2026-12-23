#!/bin/bash
set -euo pipefail
ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes "${SCENE_HOST:?}" '
set -eu
cd scene-live-v3
test -f bench/.scene-v3
python3 host.py state >/dev/null
cat >build/libs/new.jar
mv build/libs/new.jar build/libs/scene-live.jar
sh bench/v3/stack.sh 3' <build/libs/scene-live.jar
