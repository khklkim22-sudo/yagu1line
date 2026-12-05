# newscore 계약 (공통 모듈이 읽고 쓰는 것)

- 기준: `packages/newscore` 0.1.0 (2026-12-04, 0단계) + klb 1단계 3회차 확장 (2026-12-05)
- 관련: `docs/klb/TECH_SPEC.md` 3장(공통 모듈), 6장(URL 정규화), 13장(환경 변수)
- 이 문서의 컬럼·인터페이스를 바꾸면 **두 서비스 스키마와 이 문서를 함께 고친다** (최상위 CLAUDE.md 4번).

## 1. 인터페이스

```python
from newscore.pipeline import run_collect, CollectOptions

result = run_collect(conn, schema, classify, options=CollectOptions(...))
result.exit_code          # 연속 실패가 alert_fail_count 이상인 피드가 있으면 1
```

| 이름 | 내용 |
| --- | --- |
| `conn` | psycopg 3 연결. 서비스가 열고 닫는다 (`newscore.store.connect` 사용 가능) |
| `schema` | 서비스의 DB 스키마 이름. 모든 SQL에 `"스키마"."테이블"`로 붙는다 |
| `classify(item) -> 'keep' \| 'candidate' \| 'exclude'` | 서비스의 "우리 기사인가" 판단. keep → status `new`로 저장, candidate → status `candidate`로 저장, exclude → 저장하지 않고 건수만 기록 |

### CollectOptions

기본값이 **없는** 항목은 서비스의 원칙·운영 결정이라 서비스가 반드시 넘긴다.

| 항목 | 기본값 | 야구한줄 값 (`apps/yagu/batch/collector/policy.py`) |
| --- | --- | --- |
| `max_desc_len` | 없음 | 200 (본문 저장 금지 원칙) |
| `default_tz` | 없음 | KST (+9) |
| `url_rules` | 없음 | `apps/yagu/batch/config/url_rules.yaml` |
| `alert_fail_count` | 없음 | 3 |
| `due_grace` | 없음 | `'5 minutes'` |
| `user_agent`, `timeout` | 없음 | 환경 변수 `COLLECTOR_USER_AGENT`, `COLLECTOR_TIMEOUT` |
| `job_name` | `'collect'` | 기본값 |
| `feed_extra_columns` | `()` | `('needs_filter',)` |
| `dry_run`, `feed_id` | `False`, `None` | 명령줄 옵션 |
| `max_future` | `None` (대체 안 함) | 넘기지 않음. klb는 10분: 발행 시각이 수집 시각보다 10분 넘게 미래면 수집 시각으로 대체 (TECH_SPEC 12장) |
| `due_feed_ids` | `None` (기본 판정) | 넘기지 않음. klb는 `(conn, schema) → [feed_id…]` 함수로 league_window 주기(TECH_SPEC 4-2) 판정을 넘긴다. `feed_id`가 있으면 부르지 않는다 |
| `notifier` | `ConsoleNotifier` (로그 출력) | 기본값 (종료 코드 1 → GitHub 실패 메일) |

### Item (classify에 넘기는 기사 항목)

| 필드 | 계약(3-1) | 내용 |
| --- | --- | --- |
| url | ✔ | 저장용으로 정리한 링크 (추적 파라미터·#조각 제거) |
| title | ✔ | 제목 (HTML 제거) |
| desc | ✔ | 정리·길이 제한된 description |
| published_at | ✔ | UTC aware datetime. 해석 실패면 None (적재 시 DB 시각으로 대체) |
| source_name | ✔ | feed → source.name |
| source_url | ✔ | RSS `<source url>` (Google 뉴스 경유 피드의 원 매체). 없으면 None |
| lang | ✔ | 지금은 None. klb도 수집 단계에서는 쓰지 않고, 매칭 작업이 `feed.lang`을 조인해 읽는다 (12/5 결정). `article.lang` 저장이 필요해지면 다시 정한다 |
| categories | **추가** | RSS `<category>` 값. 야구한줄 일간스포츠 필터가 이 값으로 판정한다 |
| feed_id | **추가** | 수집 경로 |
| feed_attrs | **추가** | `feed_extra_columns`로 읽은 서비스 전용 feed 컬럼 (야구한줄: needs_filter) |

### llm (Claude API 호출, 2026-12-05 추가)

DB를 읽거나 쓰지 않는다. 선택 설치 항목: `pip install -e packages/newscore[llm]` (버전 고정은 서비스 requirements.txt, 야구한줄 `anthropic==2.17.0`).
`newscore/__init__`에서 불러오지 않으므로 수집 배치는 anthropic 없이 돈다.

| 이름 | 내용 |
| --- | --- |
| `make_client(api_key=None, timeout=60)` | Anthropic 클라이언트. 키가 없으면 SDK가 `ANTHROPIC_API_KEY` 또는 `ant auth login` 프로필을 찾는다 |
| `ask_json(client, *, model, system, user, schema, max_tokens, effort=None)` | 구조화 출력(JSON 스키마)으로 질문 하나 → `LlmResult(data, tokens_in, tokens_out, model, request_id)` |
| `LlmError` | 거부(`refusal`), 잘림(`max_tokens`), text 없음, JSON 아님 |

- 서비스가 넘기는 값 (기본값 없음): `model`, `max_tokens`, `effort`. 야구한줄은 `apps/yagu/batch/config/cluster_rules.yaml`.
- 재시도는 SDK 기본값(429·5xx·연결 오류 2회). `temperature` 등 sampling 값은 보내지 않는다 (Haiku 5.5는 400).
- 하루 토큰 상한(TECH_SPEC 8-1 `DAILY_TOKEN_LIMIT`)은 아직 없다 — 베타 테스트 이후 정한다 (2026-12-05 사용자 결정).
  토큰 기록은 호출한 서비스가 `batchlog.finish_batch_run(tokens_in=, tokens_out=)`으로 남긴다.

## 2. 읽고 쓰는 컬럼 (코드 기준)

| 테이블 | 읽기 | 쓰기 | 모듈 |
| --- | --- | --- | --- |
| source | source_id, name, is_active (LEFT JOIN) | - | store.fetch_due_feeds |
| feed | feed_id, source_id, feed_url, etag, last_modified, fail_count, is_active, last_success_at, fetch_interval (+ feed_extra_columns) | last_fetched_at(매 시도), last_success_at, last_http_status, etag, last_modified, fail_count | store |
| article | url_hash (dry-run 중복 확인) | source_id, feed_id, url, url_hash, title, rss_desc, published_at, status (`ON CONFLICT (url_hash) DO NOTHING`) | store |
| batch_run | - | job_name, feed_id, status, ended_at, item_count, error_msg, tokens_in, tokens_out | batchlog |

- 수집 대상: feed `is_active`, 매체가 있으면 source도 `is_active` (source_id NULL 피드 포함, LEFT JOIN).
  기본 판정은 `last_success_at is null or last_success_at + fetch_interval - due_grace <= now()` (야구한줄).
  서비스가 `due_feed_ids`를 넘기면 그 id 중 활성 피드만 고른다 (klb: TECH_SPEC 4-2).
- `feed.last_fetched_at`: 성공·실패 모두 시도 시각을 쓴다 (12/5부터). newscore 기본 판정에는 쓰지 않는다.
- pubDate 시간대 약어: newscore가 아는 비표준 약어는 KST(+9), CET(+1), CEST(+2). 미국 약어·GMT·UTC는 파이썬 표준 해석. 그 밖의 약어는 시간대 없음 → `default_tz`.
- batch_run.status 값: `running` → `success` / `not_modified`(304) / `failed`.

## 3. 계약(TECH_SPEC 3-3)과 야구한줄 스키마의 차이

0단계 결정(2026-12-04): **스키마를 바꾸지 않는다.** newscore는 두 스키마에 모두 있는 컬럼만 쓴다.

klb 1단계 전 결정(2026-12-04) — 구현은 klb 1단계에서 한다:

| 차이 | 결정 |
| --- | --- |
| feed.last_fetched_at | 야구한줄에 NULL 허용 컬럼 추가 (`db/yagu/migrations/007`, 적용됨). newscore가 두 서비스 모두 매 시도 시각을 기록 (**12/5 구현**). 야구한줄 수집 대상 판정(last_success_at)은 그대로 |
| batch_run.status | klb 스키마를 varchar(20) + `not_modified`로 고침 (`docs/klb/schema.sql` 반영). 야구한줄 변경 없음 |
| feed.source_id NULL | newscore 수집 대상 조회를 source와 LEFT JOIN으로 바꿈 (**12/5 구현**. 야구한줄은 NOT NULL이라 결과 같음, compare_collect로 확인) |
| 수집 대상 판정 | `CollectOptions.due_feed_ids`로 서비스가 넘김 (**12/5 구현**). 야구한줄은 넘기지 않음(기본 판정), klb는 TECH_SPEC 4-2(league_window) |

| 테이블.컬럼 | 야구한줄 (`db/yagu/migrations`) | 계약 / klb (`docs/klb/schema.sql`) | newscore 영향 |
| --- | --- | --- | --- |
| feed.last_fetched_at | 있음 (007, 적용됨) | 계약 컬럼, klb 수집 대상 판정에 사용 | 매 시도 기록 (12/5) |
| feed.feed_type | CHECK rss·google_news·notice_page | `keyword` 추가 | newscore는 읽지 않음 |
| feed.fetch_interval | 기본 15분 | 기본 30분 | 값만 다름, 영향 없음 |
| feed.source_id | NOT NULL | NULL 허용 (기사별로 매체를 정하는 피드) | LEFT JOIN으로 바꿈 (12/5). article.source_id에는 feed의 값(NULL 포함)을 넣는다 |
| feed.needs_filter | 있음 (야구한줄 전용) | 없음 | `feed_extra_columns`로만 읽음 |
| source.name | varchar(50) | varchar(80) | 영향 없음 |
| article.source_id | NOT NULL | NULL 허용 | 지금은 항상 feed의 source_id를 넣음 |
| article.status | CHECK new·clustered·excluded | matched·candidate 추가 | 야구한줄 classify는 candidate를 쓰지 않음 |
| batch_run.status | varchar(20), CHECK running·success·**not_modified**·failed | varchar(20), CHECK running·success·not_modified·partial·failed·skipped (12/4 수정) | klb 스키마를 varchar(20) + not_modified로 고침 (해결) |

## 4. URL 정규화 규칙 (서비스별)

엔진(`newscore.urlnorm`)은 공통이고 규칙은 서비스가 넘긴다. **규칙이 바뀌면 url_hash가 바뀐다.**

| 규칙 항목 | 야구한줄 | TECH_SPEC 6장 (klb 예정) |
| --- | --- | --- |
| tracking_params | utm_*, fbclid, gclid, dclid, msclkid, igshid, yclid, ref, ref_src, from, spm, _ga | utm_*, fbclid, gclid, ocid, cmpid, ref |
| host_aliases | 매체별 모바일·옛 도메인 → 기준 호스트 (www 유지) | 없음 |
| strip_host_prefixes | 없음 | www., m., amp. |
| strip_path_suffixes | 없음 | /amp, .amp |

공통 처리: https 통일, 호스트 소문자, 기본 포트·#조각 제거, 끝의 / 제거, 쿼리 정렬 (해시용 주소만. 저장용 url은 호스트를 바꾸지 않는다).

## 5. 변경 시 확인

1. `pytest packages/newscore` — 공통 모듈 단위 테스트 (URL 정규화 6장 사례, 파서, 적재 중복 무시)
2. `pytest apps/yagu/batch/tests` — 야구한줄 정책·흐름
3. `python tools/compare_collect.py` — 리팩터링 전(`before-monorepo`) 코드와 같은 피드 XML로 건수·url_hash·저장 값 비교
4. (선택) `TEST_DATABASE_URL`을 지정하면 실제 PostgreSQL에서 중복 무시를 확인 (임시 테이블만 쓰고 롤백)
