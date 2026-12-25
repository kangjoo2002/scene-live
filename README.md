# SCENE LIVE

서울의 공연장과 시간대별 일정을 탐색하는 지도입니다. Spring Boot와 PostGIS로 지도 영역을 조회하고, MapLibre GL JS로 공연장과 일정을 표시합니다.

**공연장을 옮겼는데 지도에 같은 공연이 두 번 뜨거나 아예 사라진다면?** 지도를 타일로 나눠 읽는 실험에서 이 문제를 재현했습니다. JVM 세 대에서 조회와 변경 순서를 제어하고, 한 화면에 서로 다른 시점의 데이터가 섞이지 않도록 두 가지 조회 방식을 비교했습니다.

[72초 데모](docs/portfolio/demo.mp4) · [기술 사례](docs/portfolio/case.md) · [포트폴리오 PDF](docs/portfolio/scene-live.pdf) · [로컬 실행](#로컬-실행)

| 실험 | 결과 |
| --- | --- |
| [공연장 이전 중 타일 조회](docs/v3-consistency.md) | 조회·변경 순서 6가지 중 2가지에서 중복과 누락을 재현했습니다. 버전이 다를 때 전체를 다시 읽어 두 경우 모두 새 공연장 한 곳을 표시했습니다. |
| [지도 이동 시 응답 압축](docs/v2-spatial.md) | gzip 적용 후 화면당 응답 본문이 66,212B에서 6,656B로 줄었습니다. |
| [동일 타일 동시 요청](results/summary/v4/cache.csv) | 한 JVM에 4개씩 3회 요청했을 때 중복 적재를 합쳐 데이터 조회를 총 9회에서 3회로 줄였습니다. |
| [앱 3대 중 1대 종료](results/summary/v4/events.csv) | Nginx 연결 대기를 350ms로 제한하기 전에는 277건 중 2건이 실패했고, 변경 후 300건은 모두 성공했습니다. |

![홍대 공연장 여섯 곳의 지도와 행사 안내](docs/hongdae.png)

[홍대 행사 안내](docs/hongdae.png)는 지도를 움직여도 참여 장소 전체를 보여줍니다. [을지로 시간 재생](docs/euljiro.png)은 선택한 시각에 화면 안에서 진행 중인 일정만 보여줍니다. 두 화면은 [실제 행사 공지](src/main/resources/sample/evidence.tsv)를, 아래 실험은 별도의 합성 데이터를 사용합니다.

## 공간 조회와 실험 환경

기본 앱은 브라우저에서 Spring Boot 한 대로 직접 요청합니다. 아래는 여러 JVM에서 같은 지도를 조회하기 위해 구성한 OCI 실험 환경입니다.

```mermaid
flowchart LR
    browser["MapLibre GL JS"] --> proxy["Nginx"]
    load["k6"] --> proxy
    proxy --> a["JVM 1 · 타일 A"]
    proxy --> b["JVM 2 · 타일 B"]
    writer["이전 실험 제어기"] --> c["JVM 3 · 변경 게시"]
    proxy --> c
    a --> db[("PostgreSQL + PostGIS")]
    b --> db
    c --> db
```

기본 [지도 API](src/main/java/live/scene/MapController.java)는 현재 화면의 경계 상자와 시각을 받아 SQL 한 번으로 조회합니다. 장소 좌표에는 GiST 인덱스를 두고, `ST_Intersects`로 화면 경계에 걸친 장소까지 포함합니다. 일정은 시작 시각을 포함하고 종료 시각은 제외합니다.

### 전송량을 더 줄이면 지도가 더 빨리 보일까?

지도를 화면 너비의 10%씩 옮기며 전체 응답과 변경분만 보내는 방식을 비교했습니다. Chrome에서 20개 위치를 세 번씩 이동하고, 지도 이동이 끝난 뒤 핀과 목록을 그리기까지 걸린 시간을 측정했습니다.

| 조회 방식 | 화면당 응답 본문 | 화면 표시 p95의 회차 중앙값 |
| --- | ---: | ---: |
| 전체 | 66,212B | 66.04ms |
| 전체 + gzip | 6,656B | 49.54ms |
| 변경분 + gzip | 1,283B | 49.90ms |

변경분 전송은 본문을 가장 많이 줄였지만 전체 압축보다 화면이 빨리 표시되지는 않았습니다. 이전 화면을 보관하고 버전이 어긋나면 복구해야 하는 비용도 있어 기본 API는 전체 조회를 유지했습니다. [Chrome 측정 기록](results/summary/v2/browser.csv)

## 공연장 이전과 타일 정합성

프리즘홀은 서쪽 타일 A, 클럽 FF는 동쪽 타일 B에 있습니다. 한 공연을 프리즘홀에서 클럽 FF로 옮기는 동안 두 JVM이 각자 맡은 타일을 읽었습니다.

| 실행 순서 | A 응답 | B 응답 | 단순 병합 |
| --- | --- | --- | --- |
| A 조회 → 이전 → B 조회 | 프리즘홀 | 클럽 FF | 같은 공연이 두 곳에 표시 |
| B 조회 → 이전 → A 조회 | 없음 | 없음 | 공연 누락 |

공연 ID로 중복을 제거해도 어느 장소가 최신인지 알 수 없습니다. 두 응답이 모두 비었다면 복원할 데이터도 없습니다.

- [버전 검사 후 전체 재조회](src/main/resources/static/screens.js)에서는 두 응답의 버전이 다르면 조각을 버리고 한 번만 다시 읽습니다. 수정 중 903화면에서 8회 재조회했습니다.
- [불변 스냅샷과 조건부 게시](src/main/java/live/scene/Publication.java)에서는 첫 응답의 버전으로 나머지 타일을 읽습니다. 게시 완료 시점과 겹친 20화면 중 15화면은 이전 장소로 일관되게 완성됐습니다.

두 방식 모두 중복과 누락을 막았지만 최신 장소가 필요한 관객에게는 차이가 있습니다. 분할 조회가 필요할 때는 버전 검사 후 전체 재조회를 우선합니다. [순서별 실행 기록](results/summary/v3/orders.json) · [비용 비교](results/summary/v3/groups.csv) · [재현 방법](bench/v3/README.md)

## 캐시와 장애 대응

[타일 캐시](src/main/java/live/scene/TileLoads.java)는 같은 JVM에서 세대·시간대·타일이 같은 요청끼리 적재 작업을 공유합니다. 데이터 조회는 줄었지만 대기 시간이 생겼고 화면 지연 개선은 확인하지 못했습니다. 이 방식은 실험용 타일 API에만 적용했습니다.

[앱 중단 시험](docs/v4-verification.md)에서는 연결 대기 중 클라이언트의 3초 제한이 먼저 끝났습니다. 프록시의 연결 대기를 줄인 뒤에는 300건 중 3건을 다른 앱이 재시도로 처리했습니다. 지도 갱신에 실패하면 조회 조건이 같을 때만 이전 결과를 유지하고 [다시 시도 버튼](results/summary/v4/after.png)을 표시합니다.

별도의 [OCI 내부 부하 시험](results/summary/v4/windows.csv)에서는 합성 일정 10만 건으로 초당 75화면을 180초간 요청했습니다. 13,501건 모두 정답과 일치했고 요청부터 JSON 해석까지 p95는 21ms였습니다. 초당 100화면 탐색에서 부하 발생기 CPU가 안전선을 넘어 서버 최대 처리량은 확인하지 못했습니다.

## 개발과 검증

AI 에이전트와 작업할 때 좌표 순서, 시간 경계, 표본 처리 규칙을 [AGENTS.md](AGENTS.md)에 명시했습니다. 이전 실험에서 관측한 누락과 중복은 [회귀 테스트](bench/v3/contract.py)로 고정하고, [별도 SQL로 구성한 정답](bench/v4/oracle.py)과 API 응답을 대조했습니다.

## 로컬 실행

JDK 21과 Docker Compose v2가 필요합니다. Docker를 실행한 뒤 저장소 루트에서 아래 두 명령을 실행하세요.

```sh
./gradlew clean build
docker compose up -d --build --wait
```

[localhost:18080](http://127.0.0.1:18080)에서 **을지로 시간 재생**을 열고 12월 12일 19시 59분과 20시를 비교해 보세요. 같은 장소에서 팝업이 끝나고 공연이 시작됩니다.

종료하려면 `docker compose down`을 실행하세요. DB 데이터는 볼륨에 남습니다.

[API 예제와 개발 환경](docs/development.md) · [부하 시험 재현](bench/v4/README.md) · [지도 데이터 © OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
