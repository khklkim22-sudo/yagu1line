# 야구한줄 — 프로젝트 규칙

KBO 뉴스를 RSS로 모아 사건 카드로 묶고 한 줄 요약을 붙이는 웹 서비스 (1인 운영, 광고 수익).
기획 `docs/PRD.md`, 설계 `docs/TECH_SPEC.md`, 스키마 원본 `docs/schema.sql`, `docs/seed.sql`.

## 사용자
- DBA(Oracle, PostgreSQL). DB·SQL은 익숙하고 Python·웹은 바이브코딩으로 배우는 중.
- 평일 하루 약 2시간 작업 → 한 번에 끝낼 수 있는 작은 단위로 나눈다.
- 설명·주석·커밋 메시지는 **한국어**.
- 명령을 실행하기 전에 무엇을 하는 명령인지 한 줄로 설명한다.
- 각 단계를 마치면 만든 것과 직접 확인할 명령을 알려 준다.

## 현재 범위: 1단계 "수집 기반"
- 포함: 저장소 구성, migrations/, RSS 수집기(collector), pytest, GitHub Actions 워크플로
- **제외**: 사건 묶기, 요약(Claude API), 웹 화면(Next.js) — 요청이 없으면 만들지 않는다.

## 절대 원칙
- 기사 **본문은 수집·저장하지 않는다**. 저장: 제목, 링크, 발행 시각, RSS description(처리용, 화면 노출 금지).
  - description은 HTML·맨 앞 기자명을 지우고 **앞 200자만** 저장한다 (`collector/parser.py` MAX_DESC_LEN).
    피드에 따라 description이 사실상 본문이기 때문이다 (마이데일리 평균 1,200자 이상, 2026-12-03 확인).
  - `<content:encoded>` 등 본문 필드는 읽지 않는다.
- 비밀값(DB 접속 정보, API 키)은 코드·Git에 넣지 않는다. 로컬 `.env`, 배치 GitHub Secrets.
- **스키마 변경은 바로 하지 않는다.** 이유와 함께 먼저 제안하고, 승인되면 새 번호의 마이그레이션 파일로 추가한다.
  이미 적용된 마이그레이션 파일은 고치지 않는다.
- 비용: 베타까지 무료 플랜만 사용한다.
- **미결정 사항**(`docs/PRD.md` 9장)은 임의로 정하지 않는다. 관련 작업이 나오면 해당 항목을 알려 주고 사용자에게 묻는다.
  특히 매체 이용 조건(스포츠동아·스포츠경향의 상업적 이용 사전 허락)과 rss_desc 사용 범위.
- 개발 일정(TECH_SPEC 로드맵 기간)은 유지한다. 저작권 확인은 병행하며 베타 공개 전 조건으로만 둔다.

## 기술 스택
- DB: PostgreSQL (Supabase 무료), 확장 pg_trgm. 접속은 Session pooler(IPv4) URL → `DATABASE_URL`.
- 배치: Python 3.12, GitHub Actions (공개 저장소, 15분 주기 + 수동 실행).
- 패키지: feedparser, requests, psycopg 3, python-dotenv, PyYAML, pytest.
- 마이그레이션 적용: Supabase SQL Editor에서 `migrations/` 번호 순서대로 수동 실행. 현재 001~005 적용됨.
  - 새 CHECK 값·컬럼 값을 정할 때는 **컬럼 길이**도 확인한다 (003의 'not_modified'가 varchar(10)을 넘어 004로 고침).
  - 확인용 INSERT·UPDATE를 안내할 때는 `begin; … rollback;`으로 감싼다.

## 수집기 규칙
- 대상 피드: `feed.is_active = true`이고 `fetch_interval`이 지난 것.
- 조건부 요청(ETag / Last-Modified). 200·304 = 성공 → `last_success_at`, `last_http_status` 갱신, `fail_count = 0`.
  실패 → `fail_count + 1`. 피드 하나가 실패해도 나머지는 계속 수집한다.
- 중복 방지: URL 정규화(추적 파라미터 제거 등) → sha256 → `url_hash`, `ON CONFLICT DO NOTHING`.
- `needs_filter = true` 피드: `config/filter_rules.yaml` 규칙(기사 URL 섹션 경로)으로 야구 기사만 남긴다.
  야구가 아닌 기사는 **저장하지 않고** 건수만 로그에 남긴다.
- 날짜: pubDate → aware datetime(timestamptz). `KST`·시간대 없는 값 처리에 주의.
- 실행 기록: 피드당 `batch_run` 한 행(job_name='collect', feed_id 포함).
- `--dry-run`: DB는 SELECT만 한다.
- 필터·URL 규칙처럼 자주 바뀌는 값은 코드가 아니라 `config/` 파일에 둔다.

## 피드별 메모 (2026-12-03 점검, migrations/005로 등록)
| feed_id | 매체 | 주소 | filter | 메모 |
| --- | --- | --- | --- | --- |
| 2 | 마이데일리 | www.mydaily.co.kr/kbo_rss.xml | - | 100건≈67h, desc 평균 1,200자(본문), 서버 2대라 304는 약 60% |
| 3 | 스포츠조선 | www.sportschosun.com/rss/index_bs.htm | - | 100건≈33h, 304 지원. `index_bb`는 **농구** |
| 4 | 스포츠경향 | sports.khan.co.kr/rss/baseball | - | 30건≈49h, 조건부 요청 없음, 국내+해외 |
| 5 | 스포츠동아 | rss.donga.com/sportsdonga/baseball.xml | - | 100건≈11일, desc에 HTML·이미지 |
| 6 | 일간스포츠 | isplus.com/rss | ✔ | 전체 기사 100건≈**5.7h**, pubDate 시간대 없음(KST), `<category>프로야구`로 판정 |
- 스포츠서울: 공개 RSS를 찾지 못해 보류 (Google 뉴스 RSS는 원문 URL 변환 기능이 먼저 필요).
- 해외야구: 야구 피드는 해외야구까지 그대로 수집하고, 노출 여부는 2단계 태깅에서 정한다.
- 키워드 필터는 놓치는 기사가 많다(스포츠동아 야구 피드에서 29%만 통과). 경로·카테고리 규칙을 우선한다.

## 폴더
- `migrations/` 번호 붙인 SQL · `config/` 규칙 YAML · `collector/` 수집기 · `tests/` pytest · `.github/workflows/`

## 명령 (Windows PowerShell, 가상환경 `.venv`)
- `.\.venv\Scripts\Activate.ps1` → 가상환경 켜기
- `pytest -v`
- `python -m collector inspect <URL> [--filter]` / `python -m collector run [--dry-run] [--feed-id N]`

## Git
- 커밋·push는 사용자가 요청할 때만 한다. `.env`는 절대 커밋하지 않는다.
