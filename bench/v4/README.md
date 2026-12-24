# V4 재현과 종료

전용 SSH 별칭을 SCENE_HOST에 지정한다. JDK 21, Docker와 Compose, Python 3.12 이상(최적화 끔), Chrome, Node와 playwright-core, k6 1.4.2를 사용한다. OCI 호스트에서 Docker, cgroup v2, 네 번째 논리 CPU, GNU timeout, 전송 잔여량과 기존 서비스 상태를 먼저 확인한다. Mac의 k6와 호스트의 ARM64 k6는 동일한 릴리스를 사용한다. 다른 부하와 겹치지 않게 한 단계씩 실행한다.

```sh
./gradlew clean build
python3 -m unittest discover bench/v1b
node --test bench/v2/client.test.cjs bench/v3/client.test.cjs bench/v4/client.test.cjs
python3 -m unittest discover bench/v4
bash bench/v4/deploy.sh
# 검증한 ARM64 실행 파일 경로를 K6_ARM64로 지정
scp "$K6_ARM64" "$SCENE_HOST:scene-live-v4/k6"
ssh "$SCENE_HOST" 'cd scene-live-v4 && chmod 700 k6 && ./k6 version'
python3 bench/v4/prepare.py
python3 bench/v4/ui.py
```

deploy는 새 디렉터리에서만 실행한다. 기존 볼륨은 재사용하거나 삭제하지 않는다. 로컬 원본은 results/raw/v4 아래 UTC 실행 ID별로 나뉜다. 앱 JAR, 프로젝트, 이미지, DB 볼륨, 루프백 응답과 무료 전송 조건이 일치해야 한다. 첫 실패와 수정 사이의 소스 차이는 6848cec와 92d6fdc을 참조한다. 이전 회차의 오류를 다시 만들기 위해 현재 환경에서 중단 횟수를 늘리지 않는다.

## 장애 시험

이번 측정에서 허용된 세 회차를 모두 사용했다. 아래는 별도 승인된 새 실험을 위한 순서다. 처음에는 c697a80의 nginx.conf를 쓰고 정상 종료 G 단독 시험을 했다. 연결 대기 변경 시 전용 프록시에서만 설정 검사 후 reload했다. 다음 두 회차는 f150b6b의 350ms 설정이다. 마지막 회차는 시작 전에 transfer-slot이 prism인지 확인한다.

```sh
python3 bench/v4/fault.py g
# 설정 변경 뒤
python3 bench/v4/fault.py g
python3 bench/v4/fault.py split
```

연결이 끊기면 원격 발생기의 표준 입력이 닫히고 별도 timeout도 동작한다. interrupt.py가 동일 ID를 다시 시작하고 별도 rescue 프로세스가 14초 후 확인한다. 비상시 실행 전 기록한 전체 ID를 TARGET_ID에 넣고 아래처럼 확인한다. ID가 다르면 진행하지 않는다. 건강 상태와 노드 매핑 검증 전에는 부하를 재개하지 않는다.

```sh
ssh "$SCENE_HOST" "cd scene-live-v4 && python3 interrupt.py rescue '$TARGET_ID'"
ssh "$SCENE_HOST" 'cd scene-live-v4 && python3 host.py state && docker inspect -f "{{.State.Health.Status}}" scene-v4-app-2'
```

## 측정과 정리

```sh
python3 bench/v4/perf.py
python3 bench/v4/diagnostic.py
python3 bench/v4/oracle.py
python3 bench/v4/cache_run.py
python3 bench/v4/verify.py
python3 bench/v4/chrome.py
python3 bench/v4/report.py
ssh "$SCENE_HOST" 'sh scene-live-v4/bench/v4/stack.sh stop'
```

diagnostic은 내부 100회 탐색이 발생기 한계에 닿은 이번 조건 전용이다. 더 낮은 단계에서 중단했다면 같은 부하로 조정한다. 상태 경보나 정답 불일치가 나오면 즉시 중단하고 복구를 우선한다. 성능 회차의 reason이 비어 있지 않으면 해당 회차를 통과로 세지 않는다. 종료 전 k6가 끝났는지, 세 앱의 실제 분산, 기존 서비스와 메모리를 확인한다. stop은 V4 컨테이너만 멈춘다. 이전 실험과 V4 볼륨을 보존한다. 집계는 원본을 덮어쓰지 않으며 같은 폴더에 중단 기록이 있으면 누락된 파일과 실행 ID도 검토한다.

T 비교는 1082592의 앱에서 cache_run.py를 실행한 후 8534602의 앱을 clean build하고 bash bench/v4/rebuild.sh로 전용 앱만 재배포했다. cache_run.py, verify.py, cache_run.py 순으로 실행해 재배포 직후와 회귀 후를 분리했다. 측정별 Git HEAD와 실제 JAR 해시는 runs.json에 있다. report.py는 동일 원본 폴더에서 실행한다. 최초와 마지막 UI 캡처를 비교하므로 수정 전 원본이 없는 환경에서는 이전 캡처와 구분한다.
