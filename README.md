# SCENE LIVE

공연장이 바뀌는 순간에도 관객이 같은 공연을 지도에서 정확히 한 곳에만 볼 수 있도록 조회 결과를 검증한다.

[4쪽 포트폴리오](docs/portfolio/scene-live.pdf) · [72초 데모](docs/portfolio/demo.mp4) · [기술 사례와 근거](docs/portfolio/case.md) · [재현 방법](bench/v3/README.md)

[독립 타일 조회](results/summary/v2/orders.json)에서 한 공연이 두 곳에 나오거나 사라졌다. [버전 불일치 시 한 번 다시 읽자](results/summary/v3/orders.json) 같은 두 순서 모두 클럽 FF 한 곳만 표시됐다. 기본 지도는 영역 전체를 한 번에 조회한다.

[OCI 합성 부하 시험](docs/v4-verification.md)에서 목표 75화면/초를 180초 유지했다. 정답 13,501건, 화면 p95 21ms였다. 발생기 CPU 안전선에서 증량을 중단해 서버 최대 처리량은 미확정이다.

<img src="docs/hongdae.png" width="560" alt="홍대 공연장 여섯 곳을 연결한 실제 지도와 목록">

## 단계별 검증 기록

[V4 장애 복구와 처리 범위](docs/v4-verification.md) · [재현 및 종료](bench/v4/README.md) · [실측표](results/summary/v4)

[V3 한 화면의 버전 일관성](docs/v3-consistency.md) · [실험 재현](bench/v3/README.md) · [조회·게시 순서별 결과](results/summary/v3/orders.json)

[V2 공간 조회와 공연장 이전 실측](docs/v2-spatial.md) · [V2 재현](bench/v2/README.md) · [여섯 순서 원자료 요약](results/summary/v2/orders.json)

[춘천 OCI V1B 실측 보고서](docs/v1-oci.md) · [대표 비교 결과](results/summary/v1b/groups.csv)

공연 공지에 나온 장소와 시간을 서울 지도에서 확인한다. V0는 홍대 행사 안내와 을지로 기록 재생을 제공하는 단일 앱 기준선이다.

[V1A 실험 기록](docs/v1-baseline.md) · [회차별 결과](results/summary/runs.csv)

현재 기본 Compose 프로젝트는 `scene-native`(18080), 실험은 `scene-bench`(18081)다. 기존 V0(8080)와 볼륨을 공유하지 않는다.

## 성공 조건

- 지도를 이동해도 행사 안내에는 홍대 여섯 곳이 모두 남는다.
- 현재 영역 조회는 확인된 일정만 포함한다. 을지로 20시에는 팝업이 끝나고 공연이 시작된다.
- 같은 시각과 영역에서 장소와 프로그램 ID를 반복 검증할 수 있다.

[홍대 안내 화면](docs/hongdae.png) · [을지로 재생 화면](docs/euljiro.png)

## 실행과 종료

JDK 21과 Docker Compose v2 이상, 실행 중인 Docker 엔진이 필요하다. 첫 빌드는 Gradle, Maven Central, npm, Docker Hub에 접속한다. Node 설치는 필요 없다. 현재 브랜치는 PostgreSQL 17.12와 PostGIS 3.6.4를 네이티브로 빌드한다. 첫 DB 빌드는 Debian과 PGDG 보관 저장소에도 접속한다.

이 Mac처럼 OrbStack에 기본 Docker 소켓이 없으면 같은 셸에서 먼저 다음을 실행한다.

```sh
export DOCKER_HOST="unix://$HOME/.orbstack/run/docker.sock"
export TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock
```

저장소 루트에서 실행한다. Dockerfile은 빌드한 JAR을 복사하므로 코드 변경 후에도 빌드를 먼저 실행한다.

```sh
./gradlew clean build
docker compose up -d --build --wait
docker compose ps
curl -fsS http://127.0.0.1:18080/actuator/health
```

[지도 열기](http://127.0.0.1:18080) · WebGL을 지원하는 브라우저에서 핀이나 목록을 선택한다. 을지로 시간 재생에서 시각과 공연 유형을 바꾸거나 지도를 이동한다. 행사 전체 보기로 중심을 복원한다. 표시 시각은 Asia/Seoul이다.

종료는 `docker compose down`으로 한다. DB는 이름 있는 볼륨에 보존된다. 최초 빈 DB에서만 표본을 적재한다. 기본 비밀번호는 로컬 예시값이다. DB 포트는 호스트에 공개하지 않으며 앱은 루프백에만 바인딩한다.

## API와 정확성

```sh
curl -fsS 'http://127.0.0.1:18080/api/v1/events/lcd85/guide'
curl -fsS 'http://127.0.0.1:18080/api/v1/map?bbox=126.98,37.55,127.00,37.57&at=2026-12-12T11:00:00Z&kind=ALL'
./gradlew test --rerun-tasks
```

- 지도에는 서·남·동·북 순서의 일반 사각형이 필요하다. 서울을 포함하는 경도 126.7~127.3, 위도 37.4~37.75로 제한한다. 행정 경계 판정은 하지 않는다. ISO 8601 오프셋 시각의 +는 %2B로 인코딩한다. 생략하면 서버 Clock의 현재 시각을 한 번 읽는다. 유형은 ALL(기본), LIVE, POPUP이다.
- 한 SQL에서 SRID 4326 점과 사각형의 교차 여부를 검사하고 경계도 포함한다. GiST 공간 인덱스를 둔다. 프로그램은 시작 이상, 종료 미만이며 DB 정밀도에 맞춰 조회 시각의 마이크로초 미만을 버린다. 장소 ID별로 핀을 묶고 장소 ID, 시작 시각, 프로그램 ID 순으로 정렬한다.
- 행사 안내는 화면 범위와 무관하게 행사와 장소의 연결을 읽는다. LEFT JOIN으로 일정이 없는 장소를 보존한다. 세부 시간 미확인은 진행 중 조회에서 제외한다. 입장 가능 여부를 판단하지 않는다.

## 표본과 출처

[표본 TSV](src/main/resources/sample)는 두 행사, 일곱 장소, 일곱 연결, 두 프로그램으로 구성된다. evidence.tsv는 공지 해석을 기록한 검수 자료로 DB에 넣지 않는다. 주소와 좌표별 근거는 places.tsv에 있다.

- [멜론매거진](https://www.melon.com/musicstory/informView.htm?mstorySeq=17366)과 [Indiego](https://www.indiego.co.kr/events/1778-%EB%9D%BC%ED%81%B4%EB%8D%B0)의 홍대 행사 대표 시각으로 개별 무대 시간을 추정하지 않는다.
- [RA](https://ra.co/events/2597536)와 [Indiego](https://www.indiego.co.kr/events/1987-soar-%E5%8D%B5)의 을지로 축제(acs,kr)는 팝업과 공연으로 구분한다.
- 배경은 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) 제공이다. [타일 사용 정책](https://operations.osmfoundation.org/policies/tiles/)에 따라 화면 표시용으로만 사용한다. 외부 타일이 차단돼도 앱에 포함된 MapLibre GL JS 5.15.0과 로컬 핀·목록을 사용할 수 있다.

## 로컬 V1A 재현

빌드 후 저장소 루트에서 실행한다. 부하 시험에는 Python 3, k6 1.4.2가 필요하다. 브라우저 진단에는 Node, Playwright Core 1.66.1과 Chrome이 필요하다. 프로젝트 내부 JDK를 쓰면 `JAVA_HOME`을 해당 JDK 경로로 지정한다.

```sh
bench/up.sh 1
python3 bench/check.py sample
bench/seed.sh 10000 500 731
python3 bench/run.py
```

k6가 PATH에 없으면 `K6=.local/k6-v1.4.2-macos-arm64/k6 python3 bench/run.py`를 사용한다. 중단 기준에 닿으면 다음 부하로 올리지 않는다. 원인을 확인한 뒤 아래 진단을 별도로 수행한다.

```sh
bench/probe.sh
npm install --prefix .local --no-save playwright-core@1.66.1
NODE_PATH="$PWD/.local/node_modules" node bench/browser.cjs
# run.py가 출력한 해당 회차 경로로 대체한다.
python3 bench/summarize.py results/raw/YYYYMMDD-HHMMSS
docker compose -f bench/compose.yaml down
```

요약 명령은 results/summary 파일을 갱신하므로 다른 실험과 섞지 않는다. 앱 세 개는 `bench/up.sh 3`, 원복은 `bench/up.sh 1`이다. 전환 전 요청을 멈추고 전환 후 상태 확인을 기다린다. 측정은 단일 앱에서 진행했다.

## V0 검증 기록과 한계

Java 21, Gradle 8.14.3, Spring Boot 3.5.12, Spring JDBC, Flyway, PostgreSQL 17.11과 PostGIS 3.6.4로 위 빌드와 Compose 기동을 검증했다. ARM64 Mac에서 DB만 linux/amd64로 실행했다.

- JUnit 5와 Testcontainers [통합 테스트](src/test/java/live/scene/MapTest.java) 18건 통과, 실패·건너뜀 0건. 겹치는 일정과 같은 좌표의 별도 장소는 테스트 트랜잭션에서만 생성했다.
- 빈 DB 마이그레이션 2건 적용, 앱과 DB 모두 healthy. HTTP로 홍대 여섯 ID와 잘못된 범위 400, 없는 행사 404를 확인했다. 을지로 12월 12일 19:59:59에는 pop만, 20:00에는 show만 반환됐다. 13일 00:30에는 show가 있고 02:00에는 없다.
- Chrome 1400×920 및 모바일 화면 모의 실행 390×844에서 드래그, 핀·목록 선택, 시간과 유형 전환을 확인했다. 모바일에서는 외부 타일을 차단했다.
- 단일 앱과 DB, 고정된 소량의 기록 표본이다. 지도 이동이 끝날 때마다 해당 영역을 다시 조회하고 전체 결과를 전송한다. 넓은 영역의 응답 크기와 반복 이동에 따른 DB 비용, 대규모 처리량은 측정하지 않았다.
