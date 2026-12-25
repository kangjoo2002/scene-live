# SCENE LIVE

서울 공연 지도입니다. 홍대 클럽데이에 참여하는 공연장 여섯 곳을 한눈에 보거나, 을지로에서 시간대별로 어떤 공연이 열리는지 확인할 수 있습니다.

[데모 영상](docs/portfolio/demo.mp4) · [백엔드 설계와 트러블슈팅](docs/map-experiments.md) · [포트폴리오 PDF](docs/portfolio/scene-live.pdf)

<img src="docs/hongdae.png" width="680" alt="홍대 클럽데이 공연장 여섯 곳과 지도">

## 한 공연이 지도에 두 번 뜨는 이유

지도 왼쪽을 읽었을 때 공연장은 프리즘홀이었습니다. 오른쪽을 읽기 직전, 공연장이 클럽 FF로 바뀌었습니다. 두 응답을 합치면 같은 공연이 양쪽에 뜹니다. 반대 순서로 읽으면 어느 쪽에도 뜨지 않습니다.

이 문제를 재현하려고 [공연장 이전 실험](docs/v3-consistency.md)에서 JVM 두 대가 각각 타일을 하나씩 읽고, 세 번째 JVM이 그 사이에 장소를 변경하도록 했습니다.

- **기본 지도**는 PostGIS에서 화면 전체를 SQL 한 번으로 읽습니다.
- **분할 조회 실험**에서는 두 타일의 버전이 다르면 둘 다 버리고 전체를 한 번 다시 읽습니다. 두 순서 모두 클럽 FF 한 곳만 남았습니다.

첫 타일의 버전을 고정하는 방법도 구현했습니다. 다시 읽을 필요는 없었지만, 공연장이 바뀐 뒤에도 관객에게 이전 장소를 보여줄 수 있어 기본 지도에는 적용하지 않았습니다.

## 성능과 장애 대응

- [지도 이동](docs/v2-spatial.md) — 변경분만 보내면 전체를 압축해 보낼 때보다 응답 크기가 약 81% 줄었습니다. 화면 표시 시간은 거의 같아 더 단순한 전체 조회를 유지했습니다.
- [타일 캐시](docs/map-experiments.md#트러블슈팅) — 같은 타일에 요청 4개가 몰리면 DB에서 같은 데이터를 3번 읽었습니다. 한 JVM 안에서 적재 작업을 공유해 한 번으로 줄였습니다.
- [앱 장애](docs/v4-verification.md) — 앱 3대 중 1대를 종료하자 277건 중 2건이 시간 초과로 실패했습니다. Nginx 연결 대기를 350ms로 줄인 뒤에는 300건 중 3건을 다른 앱이 재시도로 처리했고 모두 성공했습니다.

## 로컬 실행

JDK 21과 Docker Compose v2가 필요합니다.

```sh
./gradlew clean build
docker compose up -d --build --wait
```

[지도 열기](http://127.0.0.1:18080) → **을지로 시간 재생**에서 12월 12일 19시 59분과 20시를 비교해 보세요. 같은 장소에서 팝업이 끝나고 공연이 시작됩니다.

종료하려면 `docker compose down`을 실행하세요.

[API와 개발 환경](docs/development.md) · [공연 공지 출처](src/main/resources/sample/evidence.tsv) · [지도 © OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
