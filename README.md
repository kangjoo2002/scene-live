# SCENE LIVE

서울 공연 공지를 지도에서 보는 웹 앱입니다. 홍대에서는 라이브클럽데이 공연장 여섯 곳을 한눈에 보고, 을지로에서는 시간을 바꿔 가며 팝업과 공연 일정을 확인할 수 있습니다.

![홍대 라이브클럽데이 공연장 목록과 지도](docs/hongdae.png)

[을지로 화면](docs/euljiro.png) · [데모 영상](docs/portfolio/demo.mp4) · [기술 사례](docs/portfolio/case.md) · [포트폴리오 PDF](docs/portfolio/scene-live.pdf)

## 로컬 실행

JDK 21과 Docker Compose v2가 필요합니다. Docker를 실행한 뒤 저장소 루트에서 아래 두 명령을 실행하세요.

```sh
./gradlew clean build
docker compose up -d --build --wait
```

[localhost:18080](http://127.0.0.1:18080)에서 **을지로 시간 재생**을 열고 12월 12일 19시 59분과 20시를 비교해 보세요. 같은 장소에서 팝업이 끝나고 공연이 시작됩니다.

종료하려면 `docker compose down`을 실행하세요. DB 데이터는 볼륨에 남습니다.

## 지도 조회

Spring Boot와 PostgreSQL/PostGIS로 장소와 일정을 조회하고 MapLibre GL JS로 표시합니다. 기본 데이터는 [공연 공지 두 건](src/main/resources/sample/evidence.tsv)에서 가져온 고정 표본입니다.

| API | 동작 |
| --- | --- |
| `GET /api/v1/events/lcd85/guide` | 지도를 움직여도 행사에 참여하는 모든 장소를 반환합니다. |
| `GET /api/v1/map` | 지도 범위 안에서 지정한 시각에 진행 중인 일정만 반환합니다. |

## 공연장이 바뀌는 동안 지도를 읽으면?

지도를 두 영역으로 나눠 읽는 실험에서 첫 번째 조회와 두 번째 조회 사이에 공연장을 옮겼습니다. 읽는 순서에 따라 한 공연이 두 곳에 표시되거나 아예 사라졌습니다. [두 응답의 버전이 다를 때 전체를 다시 조회하자](docs/v3-consistency.md) 두 경우 모두 새 공연장 한 곳만 표시됐습니다. 기본 지도는 처음부터 화면 전체를 한 번에 조회합니다.

[OCI 부하 시험](docs/v4-verification.md)에서는 합성 데이터로 초당 75화면을 3분간 요청했습니다. 13,501건 모두 정답과 일치했고 화면 응답 p95는 21ms였습니다. 부하 발생기의 CPU 사용량이 먼저 안전 기준에 도달해 서버의 최대 처리량은 확인하지 못했습니다.

[API 예제와 개발 환경](docs/development.md) · [실험 재현](bench/v3/README.md) · [지도 데이터 © OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
