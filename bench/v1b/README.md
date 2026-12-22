# V1B 재현

Mac에서 저장소 루트 기준으로 실행한다. 이 도구는 전용 시험 서버에서만 사용한다. 승인된 SSH 별칭을 `SCENE_HOST`에 지정한다. 포워딩은 로컬 28081에서 서버 루프백 18081로만 연결된다. V1A의 공용 run.py, summarize.py를 OCI 실험에 사용하지 않는다.

## 사전 확인과 준비

- 기존 서비스와 포트, 저장 공간, CPU, 가용 메모리, V0 보존 여부를 확인한다. OCI Usage API에서 이번 달 비용과 Outbound Data Transfer를 조회한다. 무료 범위와 잔여량이 불확실하면 외부 대량 요청을 생략한다. 매 구간 전에 최대 본문과 헤더 여유, 도착률, 예열과 반복 시간을 곱하고 검증 및 재시도 여유를 더한다.
- JDK 21, Gradle Wrapper, Docker, Compose 2.24.4 이상, Python 3.12 이상, k6 1.4.2, Chrome, Playwright Core 1.66.1을 사용했다. 프로젝트 내부 도구라면 JAVA_HOME, PATH, NODE_PATH, GRADLE_USER_HOME을 해당 셸에 설정한다.
- `./gradlew clean build` 후 `python3 -m unittest discover bench/v1b`를 실행한다. V1A 중단 재현은 Mac 전용 Compose를 단일 앱으로 열고 1만·500·731을 적재한 뒤 `python3 bench/v1b/local.py`를 실행한다. 마치면 `docker compose -f bench/compose.yaml stop`으로 해당 프로젝트만 멈춘다.
- 새 전용 공간은 `bench/v1b/deploy.sh`로 만든다. 기존 작업 공간과 볼륨이 있으면 중단한다. 이전에 구성한 전용 공간을 재사용할 때는 SHA·이미지와 프로젝트 소유권을 먼저 대조한다. 자동으로 원격 코드를 덮어쓰지 않는다.

```sh
# 첫 배포 후 서버 내부 진단 코드와 동일 경로만 전달
ssh "$SCENE_HOST" 'cd scene-live-v1b && cat >host.py' < bench/v1b/host.py
PYTHONPATH=bench/v1b python3 -c 'from measure import setup; print(setup("trace"))'
# 위에서 출력한 디렉터리를 TRACE_DIR로 설정
ssh "$SCENE_HOST" 'cd scene-live-v1b && cat >routes.json && python3 host.py state' < "$TRACE_DIR/routes.json"
PYTHONPATH=bench/v1b python3 - <<'PY'
from oci import tunnel,check,marker
with tunnel():
    print(marker())
    check.verify()
PY
```

서버의 작업 디렉터리와 .env는 최초 배포 시에만 생성한다. DB의 scene 사용자와 scene_bench, 프로젝트명, 볼륨 이름 및 소유 라벨을 확인한다. `--seed`는 기존 sim- 데이터를 교체한다. 합성 자식 행 삭제 뒤 중단되면 재적재하고 검증하기 전까지 측정하지 않는다. 서비스 스키마와 실제 공지는 수정하지 않는다.

저장과 정지가 승인된 환경에서만 접속자 수를 확인하고 Minecraft 정상 종료 후 진행한다. 측정 중 기존 서비스 상태와 종료 상태가 달라지면 중단한다. Minecraft는 자동 재시작하지 않는다.

Mac에서 유휴 잠자기와 유지보수 잠자기가 측정 도중 발생할 수 있다. 실제 실행 중에는 AC 전원에서만 일시적으로 `caffeinate -is`를 사용했다. 전역 전원 설정은 변경하지 않는다. 모니터가 끊기면 해당 회차를 종료하고 로그·서비스·감시 복구를 확인한 후 새 폴더에서 다시 측정한다.

## 측정 명령

`oci.py 슬롯수 밀집장소수 앱수 유형:RPS:초:반복:사전VU [--seed]` 형식이다. 쉼표로 구간을 잇는다. 구간마다 15초 예열이 선행된다. 같은 조건을 다시 실행해도 UTC 시각과 임의 접미사가 붙은 새 폴더를 만든다. 각 단계 결과와 한도를 확인한 뒤 다음 단계로 진행한다.

```sh
python3 bench/v1b/oci.py 10000 500 1 B:10:30:3:20 --seed
python3 bench/v1b/browser.py
python3 bench/v1b/oci.py 100000 500 1 B:10:30:3:20 --seed
python3 bench/v1b/oci.py 1000000 500 1 B:10:30:3:20 --seed
python3 bench/v1b/oci.py 100000 100 1 B:10:30:3:20 --seed
python3 bench/v1b/oci.py 100000 1500 1 B:10:30:3:20 --seed
```

각 규모에서 다음 재적재 전에 `python3 bench/v1b/extent.py 실행폴더명 슬롯수`로 Chrome 실제 좌표를 서버 DB와 HTTP에서 대조한다. 폴더명은 results/raw/v1b 바로 아래 이름만 쓴다. 10만·100만의 이 검사는 Chrome 렌더링을 실행하지 않는다. JDBC 진단은 단일 앱 상태에서 현재 데이터와 일치하는 경로를 인수로 `bench/v1b/probe.sh results/raw/v1b/실행폴더명`을 사용한다.

앱 전환은 부하가 끝난 뒤 `ssh "$SCENE_HOST" 'sh scene-live-v1b/bench/v1b/stack.sh 3'`으로 실행한다. 같은 명령에서 1로 전환할 수 있다. DB·프록시는 유지하고 새 upstream을 다시 읽는다. 시나리오 B는 고정 이동, D는 인기 영역 90%, G는 1초 진입이다. S는 실험 Nginx의 66071바이트 정적 진단이며 제품 API 통계에서 제외한다.

```sh
# 종료 후 전용 프로젝트만 정지한다. 네트워크·볼륨·자료를 보존한다.
ssh "$SCENE_HOST" 'sh scene-live-v1b/bench/v1b/stack.sh stop'
python3 bench/v1b/report.py 실행폴더명1 실행폴더명2
```

요약에는 같은 실험에 속한 폴더만 명시한다. 워밍업, 탐색, 중단은 windows에 보존하며 정상 3회만 groups에 들어간다. 서버 작업 폴더에는 전용 비밀번호가 있으므로 통째로 복사하지 않는다. 실험 종료 후 기존 서비스 상태와 로컬 터널 종료를 확인한다.

## 실제 앱 비교와 탐색 순서

아래는 당시 구간별 입력 기록이다. 이미 중단된 상위 부하를 자동 재개하지 않는다. 직전 구간의 안전성과 전송 예산을 먼저 확인한다. seed는 앱 비교 전 한 번만 교체한다. 중단으로 재시도할 때는 기존 데이터가 맞는지 확인하고 --seed를 생략한다.

| 앱 | 10만 슬롯, 밀집 500에서의 구간 인수 |
|---|---|
| 1 | `B:10:30:3:20,B:50:30:3:20` |
| 3 | `B:10:5:1:20,B:50:30:3:20,B:10:30:3:20` |
| 1 복귀 | `D:10:30:3:20,G:10:1:3:20,B:10:15:1:20,S:10:15:1:20,B:50:15:1:50` |
| 1 추가 탐색 | `B:75:15:1:50,B:100:15:1:50` (100 예열 중단) |

실행된 회차 폴더 이름은 results/summary/v1b/runs.json의 키와 같다. 원본 파일은 실험 Mac에만 남는다. k6의 points.json.gz에는 실제 요청 URL이 포함되므로 외부에 공유하지 않는다.
