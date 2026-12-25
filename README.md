# SCENE LIVE

서울의 공연장과 시간대별 일정을 탐색하는 지도입니다. Spring Boot와 PostGIS로 지도 영역을 조회하고, MapLibre GL JS로 공연장과 일정을 표시합니다.

지도를 두 영역으로 나눠 읽으면 각 요청이 성공해도 같은 공연이 두 곳에 뜨거나 사라질 수 있습니다. JVM 세 대에서 공연장 이전과 조회 순서를 바꿔 이 현상을 재현하고, 버전 검사와 불변 스냅샷을 비교했습니다.

[72초 데모](docs/portfolio/demo.mp4) · [기술적 의사결정](#기술적-의사결정) · [트러블슈팅](#트러블슈팅) · [포트폴리오 PDF](docs/portfolio/scene-live.pdf) · [로컬 실행](#로컬-실행)

| 검증 항목 | 실측 결과 |
| --- | --- |
| [공연장 이전](docs/v3-consistency.md) | 중복과 누락이 발생한 두 순서 모두 전체 재조회 한 번으로 새 공연장 한 곳만 표시 |
| [지도 응답 압축](docs/v2-spatial.md) | gzip 적용 전후 화면당 응답 본문 66,212B → 6,656B |
| [동일 타일 동시 요청](results/summary/v4/cache.csv) | 한 JVM에 4개씩 3회 요청했을 때 데이터 SELECT 총 9회 → 3회 |
| [앱 3대 중 1대 종료](results/summary/v4/events.csv) | 프록시 연결 대기 조정 전 277건 중 2건 실패, 조정 후 300건 중 0건 실패 |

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

## 기술적 의사결정

기본 지도는 **현재 영역 전체를 한 번에 조회**합니다. 분할 조회와 캐시는 별도 실험 환경에서 같은 입력으로 비교했습니다.

| 선택지 | 얻은 효과와 비용 | 결정 |
| --- | --- | --- |
| [전체 압축과 변경분 전송](results/summary/v2/browser.csv) | 변경분만 보내면 본문이 6,656B에서 1,283B로 줄었습니다. Chrome 화면 표시 p95는 각각 49.54ms와 49.90ms로 비슷했습니다. | 이전 화면을 보관하고 복구하는 복잡성을 줄이기 위해 전체 응답을 유지했습니다. |
| [버전 검사와 스냅샷 고정](results/summary/v3/groups.csv) | 버전 검사는 수정 중 903화면에서 8회 재조회했습니다. 스냅샷은 재조회 없이 완료했지만, 게시 시점과 겹친 20화면 중 15화면에 이전 장소가 표시됐습니다. | 분할 조회가 필요할 때는 버전을 검사하고 불일치 시 한 번만 다시 읽습니다. |
| [타일 캐시와 DB 직접 조회](docs/v3-consistency.md) | 캐시 적중 시 데이터 조회를 생략할 수 있지만, 다른 지역만 수정해도 전역 변경 번호가 바뀌어 24개 타일 모두 다시 읽었습니다. | 캐시는 실험용 API에만 적용했습니다. |

## 트러블슈팅

<details open>
<summary><strong>두 요청이 모두 성공했는데 공연이 두 번 뜨거나 사라졌다</strong></summary>

프리즘홀은 서쪽 타일 A, 클럽 FF는 동쪽 타일 B에 있습니다. 두 JVM이 각자 타일을 읽는 사이에 세 번째 JVM이 공연장을 프리즘홀에서 클럽 FF로 옮겼습니다.

| 실행 순서 | A 응답 | B 응답 | 단순 병합 |
| --- | --- | --- | --- |
| A 조회 → 이전 → B 조회 | 프리즘홀 | 클럽 FF | 같은 공연이 두 곳에 표시 |
| B 조회 → 이전 → A 조회 | 없음 | 없음 | 공연 누락 |

공연 ID만으로는 어느 장소가 최신인지 알 수 없고, 두 응답이 모두 비면 복원할 데이터도 없습니다. [클라이언트](src/main/resources/static/screens.js)에서 버전이 다른 조각을 모두 버리고 전체 영역을 다시 읽도록 했습니다. 두 순서 모두 클럽 FF 한 곳만 남았고, 나머지 네 순서에서는 재조회가 필요 없었습니다.

[여섯 순서의 실행 기록](results/summary/v3/orders.json) · [스냅샷 게시 코드](src/main/java/live/scene/Publication.java) · [재현 방법](bench/v3/README.md)

</details>

<details>
<summary><strong>같은 타일에 요청 4개가 몰리자 DB에서 같은 데이터를 3번 읽었다</strong></summary>

첫 요청이 캐시를 채우기 전에 다른 요청도 캐시를 확인하고 같은 SQL을 실행했습니다. 응답 시간만으로는 중복을 구분하기 어려워 요청별로 세대 확인 쿼리와 데이터 조회 쿼리를 나눠 셌습니다.

같은 JVM에서 세대·시간대·타일이 일치하면 [하나의 적재 작업](src/main/java/live/scene/TileLoads.java)을 공유하도록 했습니다. 세 회차 모두 데이터 조회가 한 번으로 줄었습니다. 다만 뒤따르는 요청은 첫 요청을 기다려야 했고, 화면 지연 개선은 확인하지 못했습니다. 서로 다른 JVM은 여전히 각각 적재합니다.

[요청별 조회 횟수와 대기 시간](results/summary/v4/cache-requests.csv)

</details>

<details>
<summary><strong>앱 두 대가 살아 있는데도 클라이언트가 3초 뒤 연결을 끊었다</strong></summary>

앱 한 대를 정상 종료한 뒤 실패한 두 요청의 ID를 Nginx 로그와 대조했습니다. 두 건 모두 정지한 앱에서 응답을 받지 못한 채 클라이언트 제한 시간에 도달했고, 프록시에는 499가 남았습니다.

[Nginx 연결 대기](bench/v4/nginx.conf)를 350ms로 줄여 다른 앱에 재시도할 시간을 확보했습니다. 같은 경로로 다시 보낸 300건 중 297건은 첫 시도에, 3건은 다른 앱으로 재시도한 뒤 성공했습니다.

[요청별 노드와 응답 시간](results/summary/v4/attempts.csv) · [중단 및 복구 시점](results/summary/v4/events.csv)

</details>

<details>
<summary><strong>조회에 실패한 지도가 공연장 0곳으로 표시됐다</strong></summary>

Chrome에서 을지로 공연장 한 곳을 확인한 뒤 같은 지도 요청에 한 번만 503을 반환했습니다. 오류 처리 코드가 빈 목록을 렌더링하면서 기존 핀을 지우고 정상적인 빈 응답과 같은 문구를 표시했습니다.

이제 영역·시각·필터가 모두 같을 때만 이전 결과를 유지합니다. 조건이 바뀌었다면 기존 핀을 지우고 조회 실패와 재시도 버튼을 표시합니다. 정상 응답이 비어 있을 때만 0곳으로 표시합니다.

[수정 전](results/summary/v4/before.png) · [수정 후](results/summary/v4/after.png) · [조건 변경 후 실패](results/summary/v4/changed.png) · [Chrome 회귀 테스트](bench/v4/ui.cjs)

</details>

<details>
<summary><strong>초당 100화면에서 모든 요청이 성공했는데도 부하를 더 올리지 않은 이유</strong></summary>

8초간 801건이 모두 정답과 일치했지만 한 코어에 고정한 k6의 CPU 사용률 중앙값이 87.5%로 안전선인 85%를 넘었습니다.

같은 요청률에서 정적 응답만 처리하면 발생기 CPU 중앙값은 53.7%였습니다. 여기에 지도 표본 추출과 JSON 해석을 추가하자 99.4%까지 올랐고, 32건을 시작하지 못해 시험이 중단됐습니다. 발생기의 처리 여유가 부족했으므로 이 수치로 서버 최대 처리량을 판단하지 않았습니다.

[부하 발생기 대조 시험](bench/v4/diagnostic.py) · [회차별 측정값](results/summary/v4/windows.csv)

</details>

## 성능 검증

OCI 단일 호스트에서 합성 일정 10만 건을 적재하고, 지도 너비의 10%씩 이동하며 전체 조회를 반복했습니다. 목표 75화면/초로 30초씩 세 번 통과한 뒤 3분간 같은 부하를 유지했습니다.

| 유지 시간 | 정답 확인 | 실패 / 미시작 | p50 | p95 | p99 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 180초 | 13,501건 | 0건 / 0건 | 14ms | 21ms | 25ms |

지연 시간은 요청 시작부터 본문 대조와 JSON 해석까지입니다. 위의 Chrome 화면 표시 시간에는 핀과 목록을 그리는 시간도 포함됩니다. [측정 환경과 한계](docs/v4-verification.md) · [기술 사례 보고서](docs/portfolio/case.md)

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
