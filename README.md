# SCENE LIVE

공연 장소와 일정을 지도에서 검색하는 백엔드입니다. 전국 공연행사 10,774행을 검수하다가 **같은 공연장 주소에 최대 704km 떨어진 좌표**가 기록된 사례를 발견했습니다. 반대로 우천으로 공연 장소가 실제로 바뀌는 경우도 있습니다.

Java 21 · Spring Boot · PostgreSQL / PostGIS · MapLibre GL JS

[좌표 검수 지도](docs/venue-quality.md) · [멀티 인스턴스 실험](docs/portfolio/case.md) · [전체 데모](#전체-데모) · [포트폴리오 PDF](docs/portfolio/scene-live.pdf)

## 같은 주소에 기록된 좌표 6개

의성문화회관의 주소는 그대로인데 경도와 위도가 1도씩 커졌습니다. 국내를 감싸는 사각형 검사에서는 6행 중 2행이 통과했습니다. PostGIS로 주소에 해당하는 시군구 경계와 대조하자 6행 모두 경계 밖이었습니다. 원인을 확정할 수 없어 자동 보정은 하지 않았습니다.

공식 장소 변경 공지는 해당 회차에만 반영했습니다. 로컬 JVM 3대에서 합성 공연으로 재현한 결과, 다른 서버가 과거 목록을 다시 보내도 이전 장소로 돌아가지 않았습니다.

[의성 좌표 6개 보기](docs/uiseong.png) · [검사 비용과 한계](docs/venue-quality.md) · [정정 재현 코드](bench/quality/replay.py)

## 축제 두 회차가 같은 좌표에 찍혔습니다

성남에서는 운동장과 탄천 공연에 같은 주소가 적혀 있어 위치 안내를 보류했습니다. 안동에서는 같은 건물 안의 두 홀이어서 핀 하나에서 각각 선택할 수 있게 했습니다.

수작업으로 구분한 24쌍에서 이름 유사도 기준은 대공연장과 소공연장 등 4쌍을 잘못 합쳤습니다. 주소·거리·이름을 함께 확인하자 잘못 합친 사례는 없었지만 건물명을 생략한 2쌍을 놓쳤습니다.

[장소 판별 실험](docs/venue-identity.md) · [쌍별 결과](results/summary/venues/evaluated.csv) · [로컬 지도에서 보기](http://127.0.0.1:18080/?demo=venues)

## 공간 데이터 정합성

![두 타일의 공연 중복과 누락을 재현하고 버전 검사로 복구하는 12초 미리보기](docs/portfolio/preview.gif)

JVM 3대에서 두 타일의 조회와 위치 변경 순서를 제어했습니다. 6가지 순서 중 하나에서는 같은 공연이 두 위치에 표시되고, 다른 하나에서는 누락됐습니다. 각 요청은 성공했지만 두 응답이 서로 다른 시점의 데이터를 담고 있었습니다.

같은 조건에서 세 가지 조회 방식을 비교했습니다. 아래 지연 시간은 데이터 수정 중 초당 10화면씩 30초간 세 번 측정한 p95의 중앙값입니다.

| 조회 방식 | 화면 p95 | 관측 결과 |
| --- | ---: | --- |
| 화면 전체를 한 SQL로 조회 | 31ms | 요청 한 번으로 화면 완성 |
| 타일 버전이 다르면 전체 재조회 | 50ms | 903화면 중 8회 재조회 |
| 첫 타일의 스냅샷 버전 고정 | 43ms | 변경 확정 시점과 겹친 20화면 중 15화면에 이전 위치 표시 |

**기본 API는 단일 조회를 유지했습니다.** 세 방식 모두 중복과 누락을 막았고, 단일 조회가 가장 빨랐습니다. 클라이언트에서 버전을 맞추거나 서버에 이전 스냅샷을 보관할 필요도 없었습니다.

[조회 순서별 재현](docs/v3-consistency.md) · [측정 기록](results/summary/v3/groups.csv) · [버전 검증 코드](src/main/resources/static/screens.js)

## 성능과 장애 대응

- **공간 조회** — [GiST 인덱스와 `ST_Intersects`](src/main/java/live/scene/MapController.java)로 화면 안의 장소를 찾습니다. [변경분 전송](docs/v2-spatial.md)은 전체 압축보다 응답 크기를 81% 줄였지만 화면 표시 p95는 49.54ms에서 49.90ms로 개선되지 않았습니다.
- **동시 캐시 미스** — 한 JVM에 동일 타일 요청 4개가 동시에 들어올 때 [적재 작업을 공유](src/main/java/live/scene/TileLoads.java)해 데이터 조회를 3회에서 1회로 줄였습니다. 대기 시간이 생겨 화면 지연 개선은 확인하지 못했습니다.
- **장애 복구** — 앱 3대 중 1대를 종료하자 프록시가 연결을 기다리는 동안 클라이언트에서 시간 초과가 발생했습니다. [Nginx 연결 대기를 350ms로 제한](docs/v4-verification.md)한 전후로 최종 실패는 277건 중 2건에서 300건 중 0건으로 줄었습니다.

[OCI 부하 시험](results/summary/v4/windows.csv)에서는 합성 일정 10만 건을 대상으로 초당 75화면을 180초간 요청했습니다. 13,501건 모두 정답과 일치했고 JSON 해석까지 p95는 21ms였습니다. 부하 발생기가 CPU 안전선에 먼저 도달해 서버 최대 처리량은 확인하지 못했습니다.

[실험 구성과 트러블슈팅](docs/map-experiments.md) · [부하 시험 재현](bench/v4/README.md)

## 로컬 실행

JDK 21과 Docker Compose v2가 필요합니다.

```sh
./gradlew clean build
docker compose up -d --build --wait
```

[지도 열기](http://127.0.0.1:18080) · [API 예제](docs/development.md) · [표본 데이터 출처](src/main/resources/sample/evidence.tsv)

종료하려면 `docker compose down`을 실행하세요.

## 전체 데모

[원본 영상 · MP4, 72초](docs/portfolio/demo.mp4) · [공연 지도 화면](docs/hongdae.png)

![공연 지도와 타일 조회 실험, 버전별 복구 결과 및 응답 시간 비교](docs/portfolio/demo.gif)

[지도 © OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
