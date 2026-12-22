# V1A 측정 조건

이 디렉터리의 파일에 공통으로 적용한다. 2026-12-22~23 KST. 제품 소스는 v0-baseline 532779f와 동일하다.

| 대상 | 실행 커밋과 조건 |
|---|---|
| native.txt | c7f6e0e, DB·앱·Nginx 이미지 순서, 빈 DB Flyway 적용 후 경계 연산 1회 |
| 분산 | 1863248, 앱 3개로 lcd85 18회, 각 6회. 이후 1개로 전환 |
| runs, resources, medians, views, aborted | b2306106a963ecf8ed49c2c7f158c59df2c0c6d1, results/raw/20261222-235903, 23:59:03~00:03:14 |
| plan, probe | c0a3f8e1fcd44b15173f56bc03f55a6f5bb3bd1b, 각 SQL 4회 중 마지막, 별도 JVM 30회 워밍업 후 30회씩 3세트 |
| browser | 5ff7d2184dd39404a48adc1f71281fedd3c5b605, Chrome 159.0.8154.113, 1020×900, 이동 1회 예열 후 20회씩 3세트 |
| 재생성·집계·회귀 검사 | c420b4008fb0adcd1ea7aa5c60ec0bf8d9d52539, 1만 슬롯 재적재 및 좌표별 해시 일치, 19건 통과 |

MacBook Air M3 16GiB, macOS 26.6.2, OrbStack Docker 29.4.0 aarch64 8 CPU 8394457088 bytes, Compose 5.1.2. Java 21, Python 3.15.2, k6 1.4.2 darwin/arm64, Node 26.13.0, Playwright Core 1.66.1. 동일 Mac에서 부하 발생. V0 앱·DB 가동 유지.

단일 앱 1.5 CPU 1536MiB 풀 12, DB 2 CPU 2GiB, 프록시 0.5 CPU 128MiB. 731 시드, 2030-01-05 20시 KST ALL, 합성 슬롯 10000개 중 4750개 활성, 장소 5000개 중 500개 밀집, 행사 100개. 실제 공지 2개는 별도 ID·시각. H만 실제 홍대 행사 안내.

각 부하 단계마다 B 5초 예열(trial 0). B 15초, G 1초, 나머지 3초씩 3회. 시간 단위는 지연 ms, 시작·종료 Unix 초, 크기 byte. runs의 successRps는 성공 수/계획 초, k6SuccessRps는 k6 측정 시간 기준이다. medians는 완주 3회의 지표별 중앙값과 횟수 합계다. 100 RPS 첫 회차는 중단 JSON으로 분리했다. resources의 cpu와 rssKiB는 k6, Docker CPU는 한 코어가 100%, 힙은 byte, GC 시간은 초다. 짧은 구간의 미관측값은 빈 칸이다.

실행 명령과 중단 기준, 해석상 한계는 [실험 기록](../../docs/v1-baseline.md)과 [README](../../README.md)를 참조한다.
