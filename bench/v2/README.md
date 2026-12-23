# V2 실험 재현

저장소 루트에서 실행한다. 기존 V1B의 명령과 기본 앱은 유지한다. 전용 OCI 작업 공간에만 적재한다. 재현을 위해 새로 공인 포트를 열 필요가 없다.

## 사전 조건

- macOS, JDK 21, Docker, Python 3.12 이상, k6 1.4.2, Chrome, Playwright Core 1.66.1을 준비한다. 프로젝트 내부 도구를 쓰면 JAVA_HOME, GRADLE_USER_HOME, PATH, NODE_PATH를 해당 셸에서 지정한다. 검증된 SSH 별칭을 SCENE_HOST로 지정한다. Python 최적화 옵션은 끈다.
- SSH로 기존 서비스 상태와 부팅 시각, 여유 메모리와 디스크, Docker와 Compose, 루프백 포트를 확인한다. Family Trip 앱은 healthy, 웹은 running, Minecraft는 exited 상태여야 한다. 기존 서비스는 변경하지 않는다. 기존 V2 프로젝트가 있으면 신규 배포를 중단한다.
- OCI Usage API와 월간 무료 전송 구간을 확인한다. 외부 전송은 이번 실행 전체 3GB 이내로 계획했고 구간마다 최대 본문에 헤더 여유를 더해 1.5GB 미만인지 확인했다. 내부 발생기의 트래픽과 SSH를 통한 원본 회수량은 별개다. 무료 범위가 불확실하면 외부 대량 부하를 실행하지 않는다.
- Mac SSH 28082 → 서버 127.0.0.1 포트 18082를 쓴다. 터널 압축은 끈다. k6 내부 발생기도 같은 루프백으로 보낸다. Mac의 유휴 잠자기를 방지하려면 AC 전원에서 실행 명령 앞에 `caffeinate -is`를 붙인다.

## 순서

각 명령의 종료 코드와 안전선, 출력 디렉터리의 상태를 확인하고 다음으로 진행한다. 이미 적재한 전용 DB의 합성 행만 교체한다. 동일한 전용 공간에서 activate.sh는 한 번만 실행한다. 아래 배포는 처음부터 최종 JAR을 사용해도 된다. 정적 대조는 앱을 거치지 않는다.

```sh
./gradlew clean build
python3 -m unittest discover bench/v1b
node --test bench/v2/client.test.cjs
bench/v2/deploy.sh

# 공식 v1.4.2 linux-arm64 아카이브의 SHA-256을 배포 체크섬과 비교하고 k6만 전송한다.
ssh "$SCENE_HOST" 'cd scene-live-v2 && cat >k6 && chmod 700 k6 && ./k6 version' < "$K6_ARM64"
ssh "$SCENE_HOST" 'cd scene-live-v2 && python3 host.py seed 100000 500'
python3 bench/v2/run.py
bench/v2/activate.sh
python3 bench/v2/api.py 1 500
python3 bench/v2/edges.py
python3 bench/v2/chrome.py GT
python3 bench/v2/diagnostics.py 100000
ssh "$SCENE_HOST" 'sh scene-live-v2/bench/v2/stack.sh 3'
python3 bench/v2/api.py 3 500
python3 bench/v2/multi.py
ssh "$SCENE_HOST" 'sh scene-live-v2/bench/v2/stack.sh 1'
python3 bench/v2/boundary.py
python3 bench/v2/seed.py 100000 1500
python3 bench/v2/api.py 1 1500
python3 bench/v2/seed.py 10000 500
python3 bench/v2/chrome.py FGD
python3 bench/v2/seed.py 1000000 500
python3 bench/v2/diagnostics.py 1000000
ssh "$SCENE_HOST" 'sh scene-live-v2/bench/v2/stack.sh stop'
```

`python3 bench/v2/report.py`에 results/raw/v2 바로 아래의 검증된 폴더 이름을 시간순으로 전달한다. 기존 집계를 보존하려면 별도 작업 트리에서 실행한다. 원본에는 URL과 응답이 있으므로 Git에 넣지 않는다. 앱 실행 SHA-256은 각 상태 파일에서 로컬 JAR과 모든 실행 중인 컨테이너 사본을 비교한 값이다. 재빌드한 이미지 ID는 달라질 수 있다.

## 판정과 복구

- 의도한 도착률, 20~50 VU, 연결 재사용, 리다이렉트 없음, 요청 3초 제한을 사용한다. 각 창은 독립된 k6 프로세스다. 매초 수집한 cgroup 사용량, GC 시간, Hikari, 서비스 상태와 발생기 표본은 원본에 남긴다. CPU는 코어 하나가 100%다. OCI 발생기의 ps CPU는 프로세스 시작 이후 평균이다.
- HTTP 실패 1% 이상, p95 1초 이상, 미시작이 예정 수의 1% 올림 이상, 성공 99% 미만이면 다음 부하로 넘어가지 않는다. 가용 메모리 2GiB 미만, 컨테이너 사용량 90% 초과, 풀 크기 이상 대기, 발생기 CPU 600% 또는 RSS 1,500,000KiB 초과, 감시 단절과 서비스 이상도 중단 사유다. 100 RPS는 실행하지 않는다.
- 적재 실패 시 전용 DB와 서비스 상태를 재확인하고 같은 시드를 다시 적재한다. 이전 실험은 전용 호스트 스크립트가 매 순서마다 finally에서 합성 행사만 지운다. 강제 종료 시 transfer-event와 transfer-slot의 소유를 확인한 후에만 같은 정리 SQL을 사용한다.
- 최종 정지는 전용 Compose stop으로만 한다. 볼륨과 원본은 유지하고 SSH 포워딩과 k6 종료, 기존 컨테이너 상태를 확인한다.
