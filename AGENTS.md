# SCENE LIVE

- Java 21과 실행 중인 Docker에서 `./gradlew clean build`로 빌드와 통합 테스트를 수행한다.
- `docker compose up -d --build --wait`로 실행하고 `docker compose down`으로 종료한다.
- 공지 표본의 출처와 TSV 빈 열을 보존한다. 합성 자료는 테스트에 격리한다.
- 경도·위도 순서와 SRID 4326, 영역 경계 포함, [시작, 종료), Asia/Seoul 표시를 지킨다.
- 장소 ID로 구분하고 미확인 일정을 추정하지 않는다. 행사 안내는 화면 영역과 독립적이다.
