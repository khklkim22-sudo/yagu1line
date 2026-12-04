# 야구한줄 저장소 현황 (2026-12-04 점검)

> **0단계(모노레포 전환) 이전 상태의 기록이다.** 아래 경로(`collector/`, `config/`, `migrations/` 등)는 전환 전 위치다.
> 현재 구조는 최상위 `README.md`, 계약 차이는 `docs/newscore-contract.md`를 본다.

기준 커밋 `3ce64e5` (작업 트리 깨끗함). `docs/klb/`는 Git에 아직 추가되지 않은 상태(미추적).

## 1. 폴더 구조와 역할

| 경로 | 역할 |
| --- | --- |
| `collector/` | RSS 수집기 패키지 (`python -m collector`) |
| `config/` | 자주 바뀌는 규칙 YAML: `filter_rules.yaml`(야구 필터), `url_rules.yaml`(추적 파라미터·호스트 별칭) |
| `migrations/` | 번호 SQL 001~005 (Supabase SQL Editor에서 수동 적용, 모두 적용됨) |
| `tests/` | pytest 단위 테스트 5개 파일 (DB·네트워크 없음) |
| `.github/workflows/` | `collect.yml` 수집 배치 1개 |
| `docs/` | 야구한줄 PRD·TECH_SPEC·schema/seed 원본, 매체 문의·저작권 상담 문서 |
| `docs/klb/` | 코리안리거 브리핑 PRD·TECH_SPEC·schema·seed·CLAUDE 초안 (미추적) |
| 최상위 | `requirements.txt`, `pyproject.toml`(pytest 설정만), `.env.example`, `README.md`, `CLAUDE.md` |

## 2. 수집 배치 실행 흐름

진입점: `python -m collector run [--dry-run] [--feed-id N]` → `collector/__main__.py: main()` → `collector/run.py: run_collect()`

```
run_collect
 ├ settings.get_settings()          # .env(PROJECT_ROOT/.env) → DATABASE_URL, UA, timeout
 ├ db.connect()                     # psycopg 3, prepare_threshold=None (풀러 대응)
 ├ db.fetch_due_feeds()             # 활성 feed+source, last_success_at + fetch_interval - 5분 <= now()
 └ 피드마다 _collect_one()
    ├ db.start_batch_run() → commit                 # 'running' 먼저 기록
    ├ fetcher.fetch_feed()                          # ETag/Last-Modified 조건부 요청, 200·304 외 FetchError
    │   └ 304 → mark_feed_success + batch_run 'not_modified' → commit
    ├ parser.parse_feed()                           # feedparser, desc HTML·기자명 제거 후 200자, 날짜는 dates.parse_pub_date
    │   └ 항목 0건 → FetchError(실패 처리)
    ├ run.prepare_articles()                        # urlnorm.clean_url / url_hash
    │                                               # needs_filter면 filters.is_baseball_article
    │                                               # 피드 내 중복 제거, 날짜 없으면 DB now()
    ├ (dry-run) db.existing_hashes() → rollback, 목록 출력만
    └ db.insert_articles(ON CONFLICT DO NOTHING) + mark_feed_success + batch_run 'success' → commit
       실패 시: rollback → mark_feed_failure(fail_count+1) + batch_run 'failed' → commit
종료 코드: DB 접속 실패, 또는 연속 실패 3회(ALERT_FAIL_COUNT) 이상 피드가 있으면 1
```
보조 명령: `python -m collector inspect <URL> [--filter] [--limit N]` (`inspect_feed.py`, DB 없음)

## 3. DB 스키마·테이블·컬럼 (코드 기준)

- 스키마: 코드에 스키마 이름이 없음 → 접속 역할의 `search_path` 기본값 **`public`** 사용 (추정, DB에서 직접 확인은 안 함)
- SQL은 모두 `collector/db.py`에 있음

| 테이블 | 읽기 | 쓰기 |
| --- | --- | --- |
| feed | feed_id, source_id, feed_url, needs_filter, etag, last_modified, fail_count, is_active, last_success_at, fetch_interval | UPDATE last_success_at, last_http_status, etag, last_modified, fail_count |
| source | source_id, name, is_active | - |
| article | url_hash (dry-run 중복 확인) | INSERT source_id, feed_id, url, url_hash, title, rss_desc, published_at (collected_at·status는 기본값) |
| batch_run | - | INSERT job_name('collect'), feed_id, status('running') / UPDATE ended_at, status, item_count, error_msg |

batch_run.status: varchar(20), CHECK `running·success·not_modified·failed` (003·004).

## 4. docs/klb/TECH_SPEC.md 3-3 '공통 모듈 계약'과 다른 점

기준: 야구한줄 `migrations/001~005` ↔ 계약 표 + `docs/klb/schema.sql`

| 테이블 | 컬럼 | 야구한줄 | 계약/klb |
| --- | --- | --- | --- |
| feed | **last_fetched_at** | **없음** | 계약 컬럼. klb는 수집 대상 판정에 사용 (야구한줄은 last_success_at 사용) |
| feed | feed_type | CHECK rss·google_news·notice_page | `keyword` 추가 |
| feed | fetch_interval | 기본 15분 | 기본 30분 |
| feed | source_id | NOT NULL | NULL 허용 (Google 뉴스 피드) |
| feed | needs_filter | 있음, 코드가 사용 | 계약에 없음 (야구한줄 전용 컬럼으로 분류 필요) |
| source | name | varchar(50) | varchar(80) |
| article | source_id | NOT NULL | NULL 허용 |
| article | status | CHECK new·clustered·excluded | matched·candidate 추가 |
| batch_run | status | **varchar(20)**, CHECK running·success·**not_modified**·failed | **varchar(10)**, CHECK running·success·**partial**·failed·**skipped** |

- 계약 컬럼 이름은 `feed.last_fetched_at` 하나만 없고, 나머지 차이는 타입·CHECK·NULL 허용.
- klb의 batch_run.status는 varchar(10)이라 야구한줄의 'not_modified'(12자)가 들어가지 않는다 (003→004 때와 같은 문제).
- 정리 방향은 스키마 변경이므로 이 문서에서는 정하지 않는다 (별도 제안 → 승인 → 006).

## 5. GitHub Actions

| 워크플로 | 트리거 | 스케줄(UTC) | Secrets |
| --- | --- | --- | --- |
| `.github/workflows/collect.yml` (name: collect) | schedule + workflow_dispatch(dry_run, feed_id) | `7,22,37,52 * * * *` (15분 간격) | `DATABASE_URL` 하나 |

- ubuntu-latest, timeout 5분, `concurrency: collect`(취소 안 함), `permissions: contents: read`
- checkout@v7, setup-python@v7(3.12, pip 캐시) → `pip install -r requirements.txt` → `python -m collector run`
- 공개 저장소, 60일 커밋 없으면 스케줄 자동 중지

## 6. 테스트

- 있음: `tests/` 5개 파일 (dates, filters, parser, run, urlnorm). DB·네트워크를 쓰지 않음. 실제 `config/*.yaml`도 읽어 검사.
- 실행: 가상환경 켠 뒤 `pytest -v` (`pyproject.toml`: testpaths=tests, pythonpath=.)
- 결과 (2026-12-04): **72 passed in 1.90s**
- 없는 것: db.py·fetcher.py·run_collect 전체 흐름(통합 테스트), CI에서의 pytest 실행(워크플로는 수집만)

## 7. 의존성과 로컬 실행

- Python 3.12 (로컬 `.venv` 3.12.10, Actions 3.12)
- `requirements.txt` (모두 고정 버전): feedparser 6.0.11, requests 2.32.3, psycopg[binary] 3.2.3, python-dotenv 1.0.1, PyYAML 6.0.2, pytest 8.3.4
- 환경 변수 (`.env.example`): `DATABASE_URL`(Session pooler), `COLLECTOR_USER_AGENT`, `COLLECTOR_TIMEOUT`

```powershell
.\.venv\Scripts\Activate.ps1              # 가상환경 켜기
pip install -r requirements.txt           # 처음 한 번
Copy-Item .env.example .env               # 처음 한 번, DATABASE_URL 채우기
pytest -v
python -m collector run --dry-run         # DB에 쓰지 않고 확인
python -m collector run --feed-id 6       # 피드 하나만 실제 수집
```

## 8. 0단계(모노레포 전환) 때 깨질 위험

**경로**
1. `collector/__init__.py`의 `PROJECT_ROOT = 파일 위치의 두 단계 위` → `apps/yagu/batch/collector/`로 옮기면 `.env`·`config/`를 `apps/yagu/batch/`에서 찾는다. `.env`를 못 읽으면 DATABASE_URL 없음으로 종료.
2. `pyproject.toml`의 `testpaths=["tests"]`, `pythonpath=["."]` → 최상위에서 `pytest`가 테스트를 못 찾거나 `import collector` 실패.
3. 워크플로가 최상위 기준(`requirements.txt`, `python -m collector`, pip 캐시 키) → working-directory·경로 지정 필요.
4. `.venv`는 옮기면 동작하지 않음 (가상환경은 절대 경로를 기억) → 새 위치에서 다시 만들기.
5. 문서 안 경로(CLAUDE.md, README, `migrations/` → `db/yagu/migrations/`), `docs/PRD.md` ↔ `docs/klb/PRD.md` 같은 이름 충돌.

**저장소·배치**
6. 새 저장소(`sports-news`)로 옮기면 Secrets·스케줄·Actions 이력이 따라오지 않음. 계획상 Secret 이름도 `DATABASE_URL` → `YAGU_DATABASE_URL`.
7. 비공개 저장소로 만들면 Actions 무료 시간 제한 (klb TECH_SPEC 11-1, 미결정). 현재 15분 주기는 공개 저장소라 무제한.
8. 두 서비스를 작업 하나로 합치면 timeout 5분·concurrency 그룹·실패 종료 코드 판정이 서로 영향을 줌.

**공통 모듈(newscore)과의 동작 차이 — "리팩터링 전후 dry-run 건수·url_hash 동일" 기준에 직접 걸림**
9. **URL 정규화 규칙이 다름**: 야구한줄은 `url_rules.yaml`의 호스트 별칭(예: `mydaily.co.kr`→`www.mydaily.co.kr`, www 유지), 추적 파라미터에 `from·spm·_ga` 등 포함. klb 6장은 `www.·m.·amp.` 제거, `/amp` 제거, `ocid·cmpid` 제거. klb 규칙을 그대로 쓰면 기존 기사의 url_hash가 바뀌어 **이미 저장된 기사가 다시 들어간다**. → 규칙을 서비스별 설정으로 받아야 함.
10. **필터 인터페이스가 다름**: 계약 `classify(item) -> keep/candidate/exclude`, `Item`에 categories 필드가 없음. 일간스포츠(feed 6)는 `<category>프로야구`로 판정하므로 categories가 빠지면 필터가 전부 제외/키워드 판정으로 바뀜. 또한 야구한줄은 `needs_filter` 피드에만 필터를 적용.
11. **description 길이**: 야구한줄 200자(본문 저장 금지 원칙), klb 요약 입력은 300자. 공통 parse의 기본값이 바뀌면 원칙 위반.
12. **날짜 해석**: 야구한줄은 KST·시간대 없는 값(일간스포츠) 처리, klb는 EST 등 약어 처리 추가. 합칠 때 기존 `test_dates.py`가 그대로 통과해야 함.
13. **수집 대상 판정**: 야구한줄 `last_success_at` + 5분 여유, klb `last_fetched_at` + league_window. 실패 피드 재시도 간격이 달라짐. `source` JOIN은 klb의 source_id NULL 피드를 빠뜨림.
14. **스키마 지정**: 현재 SQL은 스키마 이름 없이 `public`에 의존. `run_collect(conn, schema, …)`로 바꿀 때 스키마 지정 누락 시 klb 배치가 public 테이블에 쓸 위험.
15. **batch_run.status 값**: 'not_modified'가 klb CHECK·길이에 맞지 않음 (4장).
16. **알림 기준**: 야구한줄 연속 실패 3회, klb 5회 → 공통 상수로 묶으면 야구한줄 알림이 늦어짐.

**검증 방법 자체의 위험**
17. dry-run 결과는 실시간 피드에 따라 바뀌므로, 전후 비교는 저장해 둔 피드 XML(고정 입력)로 `prepare_articles` 결과(url_hash 목록)를 비교해야 의미가 있다.

## 확인이 필요한 미결정 사항
- klb TECH_SPEC 11-1 (저장소 공개/비공개, Actions 실행 시간) — 0단계 저장소 구성에 영향
- 4장 계약 차이를 어느 쪽에 맞출지 (야구한줄 스키마 변경 여부)
