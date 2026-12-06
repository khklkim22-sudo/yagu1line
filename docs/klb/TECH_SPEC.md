# 코리안리거 브리핑 — 기술 설계서 (TECH SPEC)

- 작성: 2026-12-04
- 관련 문서: 기획 `docs/PRD.md`, DB 스키마 `docs/schema.sql`, 초기 데이터 `docs/seed.sql`
- 표기: **[결정]** 이 문서에서 확정한 규칙, **[검증]** 1단계에서 실제로 확인해야 하는 가정

## 1. 전체 구조

```
sports-news/                    # 모노레포 (야구한줄 + 코리안리거 브리핑)
├─ packages/newscore/           # 공통 Python 패키지
├─ apps/yagu/{batch,web}/       # 야구한줄
├─ apps/klb/
│  ├─ batch/                    # 선수 매칭, 후보 발견, 묶기, 요약, 일자별 페이지
│  └─ web/                      # Next.js (공개 화면 + 관리자 화면)
├─ db/{yagu,klb}/migrations/
├─ docs/
└─ .github/workflows/
```

| 영역 | 선택 | 비고 |
| --- | --- | --- |
| 웹 | Next.js (App Router) + Vercel | 서버 렌더링, 공개 페이지는 ISR |
| DB | PostgreSQL (Supabase), `klb` 스키마 | 야구한줄과 같은 프로젝트, 스키마로 분리 |
| 배치 | Python 3.11+ + GitHub Actions | klb 전용 워크플로, Supabase pg_cron이 10분마다 실행 요청 (11-1) |
| 요약 | Claude API (저가 모델) | `newscore.llm`을 야구한줄과 공유 |
| 관리자 인증 | Supabase Auth (이메일 매직 링크) | 허용 이메일 목록으로 1인 제한 |
| 분석·광고 | GA4, 구글 애드센스 | |

## 2. 데이터 흐름

```
[수집] RSS·키워드·선수별 피드
   → [정규화] URL 정규화·해시, 매체 판정, 차단 도메인 제외
   → [적재] article (url_hash 중복 무시)
   → [매칭] 선수 별칭 사전 → article_player / 후보 발견 → player_candidate
   → [묶기] 선수 + 기사 유형 + event_date → story (draft)
   → [요약] LLM → headline_ko, summary_line, story_type, is_rumor
   → [검수] 관리자 화면 (초기 전건) → published
   → [게시] 공개 페이지 재생성, daily_page 갱신
```

각 단계는 독립 작업(job)이며, 앞 단계가 남긴 `status`를 보고 처리 대상을 고른다. 한 단계가 실패해도 다음 실행 때 이어서 처리된다.

| job_name | 대상 | 결과 상태 |
| --- | --- | --- |
| collect | 지금 수집할 피드 (4-2) | article.status = `new` |
| match | `new` 기사 | `matched` / `candidate` / `excluded` |
| cluster | `matched` 기사 | `clustered`, story 생성·갱신 |
| summarize | 요약이 없거나 재생성이 필요한 story | story.summary_line 채움 |
| daily | 오늘·어제 게시 카드 | daily_page 갱신 |
| housekeeping (하루 1회) | 오래된 데이터 | rss_desc 비우기, batch_run 정리 |

## 3. 공통 모듈 `newscore`

### 3-1. 모듈 구성

| 모듈 | 역할 |
| --- | --- |
| `fetch.py` | 조건부 요청(ETag·Last-Modified), 타임아웃 15초, User-Agent 명시, HTTP 상태·실패 횟수 반환 |
| `parse.py` | RSS/Atom → `Item(url, title, desc, published_at, source_name, source_url, lang)` |
| `urlnorm.py` | URL 정규화·sha256, Google 뉴스 링크 처리 (6장) |
| `store.py` | article 적재 (`ON CONFLICT (url_hash) DO NOTHING`), feed 상태 갱신 |
| `pipeline.py` | `run_collect(conn, schema, classify)` 공통 수집 루프 |
| `batchlog.py` | batch_run 시작·종료 기록, 토큰 사용량 |
| `llm.py` | Claude API 호출, 재시도, JSON 검증, 일일 토큰 상한 |
| `notify.py` | 장애 알림 (텔레그램 봇 또는 이메일, 설정으로 선택) |

### 3-2. 서비스가 주입하는 것

```python
# 서비스가 구현해서 넘긴다
def classify(item: Item) -> Literal["keep", "candidate", "exclude"]: ...
```

- 야구한줄: KBO 키워드·구단·선수 사전으로 판정
- 코리안리거 브리핑 **[결정] (2026-12-05)**: 수집할 때는 판정하지 않는다. `blocklist` 도메인만 `exclude`, 나머지는 모두 `keep`(status `new`)으로 저장한다.
  선수 매칭·후보 발견(5장)은 2장의 별도 `match` 작업이 `new` 기사를 골라 `matched`/`candidate`/`excluded`로 바꾼다.
  - 이유: 수집을 먼저 켜서 7일 수집(14장)을 일찍 시작할 수 있고, 별칭 추가·후보 승인 뒤 다시 매칭하기 쉽다.
  - 대가: 선수와 무관한 기사도 일단 저장된다 → `excluded` 기사는 14일 뒤 삭제 (12장).

### 3-3. 공통 모듈 계약 (두 서비스 스키마가 같아야 하는 컬럼)

| 테이블 | 컬럼 |
| --- | --- |
| source | source_id, name, is_active |
| feed | feed_id, source_id, feed_url, feed_type, fetch_interval, etag, last_modified, last_fetched_at, last_success_at, last_http_status, fail_count, is_active |
| article | article_id, source_id, feed_id, url, url_hash, title, rss_desc, published_at, collected_at, status |
| batch_run | run_id, job_name, feed_id, started_at, ended_at, status, item_count, tokens_in, tokens_out, error_msg |

계약 컬럼의 이름·타입을 바꿀 때는 야구한줄 스키마도 함께 고친다. 서비스 전용 컬럼(lang, tier, origin 등)은 자유롭게 추가한다.

## 4. 수집

### 4-1. 피드 종류

| feed_type | 용도 | 예 |
| --- | --- | --- |
| `keyword` | 언어별 "한국 선수" 검색 (주력, 신규 선수 발견) | `"South Korean"`, `surcoreano`, `Südkoreaner`, `韓国人 選手` |
| `google_news` | 시드 선수별 이름 검색 (키워드 없이 이름만 쓴 기사 보완) | `"Lee Kang-in"` (스페인어권) |
| `rss` | 리그·구단·매체 RSS | ESPN MLB, Bundesliga.com, kicker, Sport Bild, Marca, MLB.com |
| `notice_page` | RSS 없는 공지 페이지 (MVP 미사용) | |

**피드 확인 현황 (2026-12-04)**

| 상태 | 피드 | seed.sql 반영 |
| --- | --- | --- |
| 직접 확인 | ESPN MLB, Bundesliga.com 영문 | `verified`, 활성 |
| 간접 확인 (피드 목록 사이트에서 작동 중) | MLB.com 전체, kicker 분데스리가·바이에른, Sport Bild 분데스리가, Marca 라리가 | `unverified`, 비활성, memo에 [간접 확인] |
| 미확인 | MLB.com 구단별, MLB Trade Rumors, AS·Mundo Deportivo, HLN·Het Nieuwsblad, LA Times·MLSsoccer.com, Daily Record·Stoke Sentinel, LPGA·PGA TOUR, Google 뉴스 응답 형식 | 구단별 MLB.com만 비활성으로 등록, 나머지는 확인 후 추가 |

- kicker는 `newsfeed.kicker.de`를 쓴다. 예전 주소 `rss.kicker.de`는 갱신이 멈췄다.
- ESPN의 pubDate는 `EST` 같은 시간대 약어로 온다. 파서는 약어(EST/EDT/PST/PDT/GMT)를 시차로 바꿔 UTC로 저장한다.
- Sport Bild는 `CET`(겨울)·`CEST`(여름)로 온다. 2회차 때 파서가 이 약어를 몰라 1시간 어긋났다
  → 3회차(12/5)에 newscore.dates의 약어 목록에 CET(+1)·CEST(+2)를 넣어 해결 (사실 정보라 서비스 주입 대신 공통 목록. 뜻이 여럿인 IST·BST 등은 넣지 않음).
- Bundesliga.com의 '미래 시각' 항목은 시간대 오류가 아니다. 기사 페이지의 datePublished도 같은 시각 → 발행 시각을 앞당겨 적는 예약 발행.
  12장 규칙(미래 시각이면 collected_at으로 대체)을 klb 수집(4회차)에서 적용한다.

**[결정] Google 뉴스 RSS 사용 중지 (2026-12-05)**
- 2회차 점검에서 `news.google.com/robots.txt`가 `User-agent: *`에 `Disallow: /`이고 `/rss/`를 허용하지 않음을 확인했다.
  키워드 피드 7개(`keyword`)와 선수별 피드 13개(`google_news`)가 모두 여기에 해당한다.
- 결정: **Google 뉴스 RSS는 수집하지 않는다.** 1단계는 매체·리그·구단 직접 RSS로 진행한다. 해당 20개 피드는 비활성 그대로 둔다 (seed에서 이미 비활성).
- 영향: 신규 선수 발견(5-2)과 다국어 커버리지가 줄어든다. 후보 발견은 직접 RSS 기사에서만 돈다.
- 후속 [검증]: 다국어 키워드 검색이 되고 이용 조건이 분명한 무료 대체 소스를 조사한다 (예: GDELT 등 공개 뉴스 색인. robots.txt·약관 확인 먼저).
  도입하면 `feed_type`·링크 처리 방식(6장)을 그 소스 기준으로 다시 정한다.
  → 5회차(12/5)에 조사함. 아래 '대체 소스 조사 결과'.

**피드 점검 결과 (2026-12-05, `tools/klb_inspect_feeds.py`)** — 31개 모두 HTTP 200

| 피드 | 항목 수 (범위) | 확인 내용 | 처리 |
| --- | --- | --- | --- |
| ESPN MLB | 16건 (약 3일) | `EST` 정상 해석, description 평균 117자, ETag 없음. **GitHub Actions에서는 HTTP 202**(봇 차단 추정, 로컬은 200) | 12/5 비활성 (006) |
| Bundesliga.com (활성) | 22건 (약 2일) | `/rss/en/rss-news.rss`로 리다이렉트, ETag·304 지원, 미래 시각 1~2건(예약 발행, 위 참고), 본문 필드 있음(읽지 않음) | feed_url을 새 주소로 변경 |
| MLB.com 전체·구단 4개 | 8~25건 | description 없음, 몇 년 된 상시 기사가 섞임, 구단 피드끼리 같은 기사 중복(url_hash로 걸러짐), 비시즌이라 건수 적음 | 활성화 |
| kicker 분데스리가·바이에른 | 19~20건 | robots.txt 없음, description 평균 190자, 본문 필드 있음(읽지 않음) | 활성화 |
| Marca 라리가 | 49건 | description에 HTML·이미지, 본문 필드 있음 → HTML 제거·200자 자르기로 처리됨. **최신 기사가 11/7 — 피드 갱신 멈춤** (2회차 때 최신 날짜를 안 봐서 놓침) | 12/5 비활성·broken (006). 새 주소는 5회차에 |
| Sport Bild 분데스리가 | 50건 (약 4.5일) | `CET` → 3회차에 해결 (위 참고), ETag 있으나 304 미지원 | 활성화 |
| Google 뉴스 키워드 7개·선수별 13개 | 키워드 3~54건/일, 선수별 0~27건/일 | robots.txt 금지 (위 결정) | 사용 안 함 |

- 활성화·주소 변경은 `db/klb/migrations/004_activate_feeds.sql` (6회차, 2026-12-05 적용, 활성 rss 11개).
- **수집 시작: 2026-12-05 14:54 KST** (첫 자동 회차, 11개 중 10개 성공·217건). 7일 집계(14장)는 이 시각부터.
- 첫 회차 결과로 ESPN·Marca를 비활성 (`006_deactivate_feeds.sql`) → 활성 9개.
- 교훈: 피드 점검은 **서버(GitHub Actions)에서의 응답**과 **최신 기사 날짜**까지 본다.

**대체 소스 조사 결과 (2026-12-05, 5회차)**

| 후보 | robots.txt | 이용 조건 | 실측 | 결정 |
| --- | --- | --- | --- | --- |
| GDELT DOC 2.0 API | 허용 (`/data/`만 금지) | 출처 표기 시 상업 이용 무료라는 2차 자료만 있음 (공식 문구 미확인) | 7회 중 6회 HTTP 429 (5초당 1회 제한, 7초 간격도 거절). "Lee Kang-in" 7일 1건(무관 기사). 발행 시각 대신 수집 시각(seendate), description 없음 | **도입 안 함** |
| Bing 뉴스 RSS (`/news/search?format=rss`) | 허용 | 피드 고지문이 "개인·비상업 용도" (2016 자료, 현재 문구 미확인). 광고 수익 사이트는 상업 용도 | 다국어 검색 11~12건, 링크의 `url=`에서 원문 주소 추출 가능, description 있음 | **사용 안 함** (서면 허가 또는 유료 API 필요) |
| 연합뉴스 영문 스포츠 RSS | 허용 | 미확인 | 2주 62건 중 해외파 이름이 제목에 2건 | **보류** (국내 매체 — 외신 범위인지 PRD 판단 필요) |
| Marca `www.marca.com/rss/futbol/primera-division.xml`·`atletico.xml` | 허용 | 기존 Marca와 같음 | 51·59건, 12/4~5까지 갱신 | **도입** (008: 주소 교체 + 아틀레티코 추가) |
| kicker 마인츠·아우크스부르크·샬케 (`newsfeed.kicker.de/team/...`) | robots.txt 없음 | 같음 | 18~19건씩 갱신 중, 2주간 한국 선수 이름 0건 | **도입** (008, 30분 주기라 비용 거의 없음) |

- 발견: 스페인 매체는 이강인을 이름만으로 쓴다 (Marca 제목 `Kang in: "..."`) → 별칭 `Kang-in`·`Kangin` 추가 (008, 바로 매칭).
- 발견: 연합뉴스 제목 "Kim Ha-seong signs with Detroit Tigers: reports" — seed는 Atlanta Braves. 소속 확인은 사용자 몫(seed '확인 필요' 항목).
- 결론: **무료로 쓸 수 있는 다국어 검색 소스는 없다.** 직접 RSS는 제목·설명에 한국 선수 이름이 드물어 매칭 수가 적다.
  7일 집계(12/12) 결과로 1단계 완료 기준과 범위(국내 영문 매체 포함, 유료 API 검토 등)를 다시 정한다 [결정 필요].

### 4-2. 수집 주기 [결정]

- 기본 주기는 `feed.fetch_interval`(30분)이다.
- 지금 KST 시각이 `league_window`에 들어가면 다음 피드는 그 창의 주기(10분)를 쓴다.
  - 그 리그에 연결된 피드 (`feed.league_id`)
  - 현재 소속이 그 리그인 선수의 선수별 피드
  - 키워드 피드 (열린 창이 하나라도 있으면)
- 자정을 넘는 창(start > end)의 요일은 시작 요일 기준이 아니라 **현재 시각의 요일**로 판정한다(단순화). 경기 종료 시간대가 넉넉하게 잡혀 있어 문제가 없다.

지금 수집할 피드 조회 (검증 완료). 구현은 `apps/klb/batch/klb/policy.py`의 `due_feeds_query`이고, 아래와 다른 점은 여유 2분이다:

```sql
WITH now_kst AS (SELECT (now() AT TIME ZONE 'Asia/Seoul') AS ts),
active AS (
  SELECT w.league_id, w.fetch_interval
    FROM klb.league_window w, now_kst n
   WHERE extract(dow FROM n.ts)::smallint = ANY (w.dow)
     AND CASE WHEN w.start_kst <= w.end_kst
              THEN n.ts::time BETWEEN w.start_kst AND w.end_kst
              ELSE n.ts::time >= w.start_kst OR n.ts::time <= w.end_kst END
),
eff AS (
  SELECT f.*,
         CASE
           WHEN f.feed_type = 'keyword' AND EXISTS (SELECT 1 FROM active)
             THEN (SELECT min(fetch_interval) FROM active)
           WHEN f.league_id IS NOT NULL
                AND EXISTS (SELECT 1 FROM active a WHERE a.league_id = f.league_id)
             THEN (SELECT min(a.fetch_interval) FROM active a WHERE a.league_id = f.league_id)
           WHEN f.player_id IS NOT NULL AND EXISTS (
                  SELECT 1 FROM klb.v_player_current v
                    JOIN klb.league l ON l.code = v.league_code
                    JOIN active a ON a.league_id = l.league_id
                   WHERE v.player_id = f.player_id)
             THEN interval '10 minutes'
           ELSE f.fetch_interval
         END AS eff_interval
    FROM klb.feed f
   WHERE f.is_active
)
SELECT * FROM eff
 WHERE last_fetched_at IS NULL OR last_fetched_at + eff_interval - interval '2 minutes' <= now()
 ORDER BY last_fetched_at NULLS FIRST;
```

- **여유 2분 [결정] (2026-12-05):** pg_cron은 10분마다 정확히 요청하지만 GitHub 실행 시작은 몇 초~몇 분 늦을 수 있다.
  여유가 없으면 10분 주기 피드가 한 회차씩 건너뛰어진다 (야구한줄은 같은 이유로 5분).

### 4-3. 실패 처리

- 성공: `last_success_at`, `etag`, `last_modified` 갱신, `fail_count = 0`
- 실패(타임아웃·4xx·5xx·파싱 오류): `fail_count + 1`, 5회 연속이면 알림
- 304 Not Modified는 성공으로 본다
- `blocklist`에 있는 도메인의 기사는 적재하지 않는다

## 5. 선수 매칭과 후보 발견

### 5-1. 매칭 규칙 [결정]

1. 제목 + 설명문을 유니코드 정규화(NFKC)하고 대소문자를 무시해 비교한다.
2. `player_alias`의 별칭을 **단어 경계** 기준으로 찾는다. 한·일 문자는 부분 일치를 허용한다.
3. `is_ambiguous = false`인 별칭이 나오면 바로 매칭한다 (`matched_by = 'alias'`).
4. `is_ambiguous = true`인 별칭은 그 선수의 현재 소속 클럽 이름·별칭이 같은 글에 함께 나올 때만 매칭한다 (`alias+club`).
5. 매칭된 선수가 하나라도 있으면 `article.status = 'matched'`.
6. 한 기사에 여러 선수가 나오면 모두 연결한다. 코리안 더비 등은 카드 하나에 선수 여럿이 붙는다.

구현 (2026-12-05, 7회차): `apps/klb/batch/klb/matcher.py`(DB 없는 엔진), `match_job.py`(`python -m klb match`).
- 정규화: NFKC + casefold, 곡선 따옴표 → `'`, 여러 하이픈 → `-`, 공백 정리. 라틴 별칭의 하이픈·공백은 서로 같게 본다 (`Kim Min-jae` = `Kim Min jae`).
- 현재 소속 = `player_club`에서 오늘이 `valid_from`~`valid_to`(NULL은 무기한) 안에 드는 것. `is_tracked = false` 선수는 매칭하지 않는다.
- 매칭 없는 기사는 바로 `excluded` (2026-12-05 결정). 8회차 후보 발견을 넣을 때 최근 `excluded`를 한 번 다시 본다.
- 한 회차 최대 500건(`policy.MATCH_LIMIT`), 한 트랜잭션, `batch_run.job_name = 'match'`(item_count = 처리 기사 수).
- 수집 워크플로(`klb-collect.yml`)의 다음 단계로 실행한다 (실행 횟수 그대로).
- 별칭 `Sonny`(손흥민)는 MLB의 Sonny Gray 등과 겹쳐 모호 별칭으로 바꿨다 (`db/klb/migrations/007`).
- 첫 확인 (12/5): 수집 기사 217건 중 매칭 0건 — 현재 피드가 리그·매체 전체 뉴스이고 비시즌이라서. 대체 소스(5회차)가 매칭 수를 좌우한다.

### 5-2. 후보 발견 [결정]

매칭된 선수가 없을 때만 후보를 찾는다.

1. **국적 단서**가 있는지 본다 (언어별 정규식):
   - en: `South Korean`, `Korean-born`, `Korea Republic`, `Korean international`, `of Korean descent`
   - es: `surcoreano/a`, `coreano/a`
   - de: `Südkoreaner(in)`, `südkoreanisch`
   - nl: `Zuid-Korea(an|aanse)`
   - fr: `sud-coréen(ne)`
   - ja: `韓国人`, `韓国出身`, `韓国代表`
2. 단서 문장 주변에서 **사람 이름 후보**를 뽑는다: 대문자로 시작하는 2~3단어, 그중 하나가 흔한 한국 성(Kim, Lee, Park, Choi, Jung, Kang, Cho, Yoon, Jang, Lim, Han, Oh, Seo, Shin, Kwon, Hwang, Ahn, Song, Yoo, Hong, Jeon, Ko, Moon, Yang, Son, Bae, Baek, Heo, Nam, Shim, Noh, Ha, Kwak, Seong, Cha, Joo, Woo, Ku, Min, Ryu, Na, Jin, Ji, Um, Chae, Won, Cheon, Bang, Gong, Hyun, Ham, Byun, Yeom, Yeo, Choo, Do, So, Seok, Sun, Seol, Ma, Gil, Yeon, Wi, Pyo, Myung, Ki, Ban, Wang, Geum, Ok, Yook, In, Maeng, Je, Mo, Tak, Kook, Eo, Eun, Pyeon, Yong, Ye)이거나 하이픈 이름(`Kang-in`) 형태인 것. 영어 성 뒤에 오는 한국계 선수는 단서만으로 후보에 올린다.
3. 후보는 `player_candidate`에 표기 그대로 upsert하고 `seen_count + 1`, `candidate_article`에 기사를 연결한다. 기사는 `status = 'candidate'`.
4. `rejected` 이름은 다시 올리지 않는다.
5. **검수 큐:** `seen_count >= 3`인 `pending` 후보 (`v_candidate_queue`).
6. **승인 시:** player·player_alias(표기 + 기본 변형)·player_club 생성 → 그 후보의 `candidate` 기사들을 다시 매칭 → `source_kind = 'discovered'`.

정규식만으로 애매한 경우가 많으면(1단계에서 측정) 후보 문장을 LLM에 "이 문장의 한국 출신 선수 이름은?"으로 물어 보강한다. 비용이 들므로 1단계에서는 규칙만 쓴다. [검증]

구현 (2026-12-05, 8회차): `apps/klb/batch/klb/candidates.py`(DB 없는 엔진), `match_job.py`가 매칭 없는 기사에 실행.
- 단서는 문장 단위로 찾고, 단서 표현 자리는 가린 뒤 이름을 뽑는다 (대문자 단서 `Sud-Coréen`·`Südkoreaner`가 이름에 붙지 않게).
- 영어·독일어 단어와 겹치는 성(`In, So, Do, Ma, Won, Sun, Song, Ban, Ok, Ha, Na, Ye, Je, Mo` + 구현 중 추가한 `Min`(독일어 'Min.' = 분)·`Um`)은 **하이픈 이름과 함께 나올 때만** 인정 (12/5 결정).
- ②의 "영어 성의 한국계 선수"는 **혈통 단서(`Korean-born`, `of Korean descent`) 바로 앞뒤에 붙은 2~3단어 이름**만 성과 무관하게 올린다 (12/5 결정).
- 일본어는 단서 문장의 가타카나 이름(`X・Y`).
- `hint` = 단서 표현 · 매체 이름 · feed 번호만 (12/5 결정). 설명문 문장은 저장하지 않는다(저작권). 근거는 기사 링크로 본다.
- 같은 기사를 다시 처리해도 `seen_count`는 한 번만 오른다(`candidate_article`에 처음 연결될 때만 +1). `rejected`·`approved` 이름은 연결하지 않는다.
- 후보가 붙은 기사는 `candidate`, 매칭·후보 모두 없으면 `excluded`.
- 재검사: `python -m klb match --recheck-excluded DAYS` — 최근 DAYS일 `excluded` 기사를 같은 규칙으로 다시 본다 (수동, 별칭 추가·후보 승인 뒤).

### 5-3. 별칭 표기 변형 규칙

새 선수를 등록할 때 다음 변형을 자동 생성한다 (`tools/gen_seed.py`의 `name_variants`와 같은 규칙).

- 대표 표기 `Lee Kang-in` → `Kang-in Lee`, `Kangin Lee`, `Lee Kangin`
- 한글 이름 (`lang = 'ko'`)
- 서양식 이름이 정착한 선수(Jung Hoo Lee, Tom Kim 등)는 수동으로 추가

## 6. URL 정규화와 Google 뉴스 링크 [검증]

**정규화 규칙 [결정]**
- 스킴을 https로 통일하고, 호스트는 소문자로 바꾸며 `www.`·`m.`·`amp.` 접두를 제거한다.
- 쿼리에서 `utm_*`, `fbclid`, `gclid`, `ocid`, `cmpid`, `ref`를 지운다.
- 경로 끝의 `/amp`, `/amp/`, `.amp`와 프래그먼트(#)를 제거한다.
- 해시는 `sha256(정규화된 URL)`이다.

**Google 뉴스 링크 — 시험 결과 (2026-12-05):** Google 뉴스 RSS를 쓰지 않기로 해서(4-1 결정) 아래는 기록용이다.
- ① 디코딩: 링크 353개 모두 base64로 풀어도 원문 URL이 없다 (2024년 이후 `CBMi…AU_yqL` 형식).
- ② 리다이렉트: 요청 1회 후에도 `news.google.com`에 머문다 (HTTP 200, 원문으로 넘어가지 않음). 원문 주소를 얻으려면 Google 내부 API를 더 호출해야 하는데, 이 역시 robots.txt 금지 경로다.
- 따라서 Google을 쓰게 되더라도 ③ 대안만 가능하다.

원래 계획 (기록용): Google 뉴스 RSS의 `<link>`는 원문이 아니라 Google을 거치는 인코딩된 주소다. 1단계 첫 주에 아래를 차례로 시험하고 결과를 이 문서에 기록한다.

1. 링크 디코딩: 인코딩된 경로에서 원문 URL을 복원할 수 있는지 확인한다.
2. 리다이렉트 추적: 요청 1회로 원문 URL을 얻을 수 있는지, 차단·지연은 없는지 확인한다.
3. **대안 (둘 다 불안정할 때):** RSS 항목의 `<source url="...">`로 매체 도메인만 얻는다. 원문 URL 자리에는 Google 링크를 그대로 저장하고, 중복 판정은 `(source_id, 정규화된 제목)`으로 한다. 화면의 원문 링크도 Google 링크로 연결된다.

어떤 방식이든 매체는 `<source>` 요소의 도메인으로 `source.domain`과 맞춘다. 등록되지 않은 도메인은 `tier = 3`, `needs_review = true`로 자동 등록한다.

## 7. 묶기 (story)

### 7-1. 기사 유형 1차 분류 (규칙) [결정]

요약 전에 제목 키워드로 `story_type`을 임시 판정한다. 확정은 LLM 요약 단계에서 한다.

| 유형 | 키워드 예 |
| --- | --- |
| transfer | transfer, sign, loan, deal, fichaje, traspaso, Wechsel, Transfer, 移籍 |
| injury | injury, injured, IL, lesión, Verletzung, 負傷, 故障 |
| match | 스코어 패턴(`\d+-\d+`), goal, assist, homer, RBI, start, lineup, gol, Tor, 本塁打, 得点 |
| interview | says, said, interview, entrevista, Interview, 語る |
| other | 그 외 |

### 7-2. event_date [결정]

- `event_date = ((묶음의 가장 이른 published_at) - interval '6 hours')`를 **리그 현지 시간대**(`league.tz`)로 바꾼 날짜로 정한다. 경기 직후~다음 날 아침 현지 기사가 같은 날짜로 모이게 하려는 것이다.
- 선수 소속 리그를 모르면 UTC를 쓴다.
- LLM이 기사에서 경기 날짜를 추출하면 그 값이 우선한다.

### 7-3. 묶기 규칙 [결정]

`matched` 기사마다 다음 조건을 모두 만족하는 기존 story를 찾고, 있으면 붙이고 없으면 새로 만든다.

- 같은 선수(`story_player`)
- 같은 `story_type` (transfer·injury는 7일, 나머지는 같은 event_date ±1일)
- `status <> 'hidden'`, `last_at`이 72시간 이내

여러 후보가 있으면 `last_at`이 가장 최근인 것을 고른다. 붙일 때 article_count, lang_count, last_at을 갱신한다. 이미 published인 카드에 기사가 붙으면 카드는 그대로 게시 상태를 유지하고, 요약 재생성 조건(8-4)만 확인한다.

같은 언어 안에서 제목이 매우 비슷한 기사(pg_trgm `similarity >= 0.6`)는 type이 달라도 같은 카드로 붙인다. 임계값은 1~2단계에서 조정한다. [검증]

### 7-4. 이슈 연결

transfer·injury 카드는 같은 선수의 열린 issue(`is_closed = false`, 같은 issue_type)가 있으면 `issue_story`로 연결한다. 이슈 생성과 종료는 관리자 화면에서 사람이 한다 (MVP).

## 8. 요약 (LLM)

### 8-1. 호출 규격 [결정]

- 모델: 환경변수 `LLM_MODEL` (기본값: 저가 모델 `claude-haiku-5-5`)
- 입력: 선수 한글 이름, 현재 소속·리그, 기사 최대 8건(매체명, 국가, 언어, 제목, 설명문 앞 300자)
  (2026-12-04 결정: 저장 길이를 200자로 시작하므로 당분간 실제 입력은 최대 200자. 1단계 1주 측정 후 재결정)
- 출력: JSON 하나. 형식이 틀리면 1회 재요청하고, 그래도 틀리면 카드를 `draft`로 두고 `batch_run.error_msg`에 기록한다.
- 재시도: 429·5xx는 지수 백오프로 최대 2회
- **일일 상한:** `v_tokens_today`의 합계가 `DAILY_TOKEN_LIMIT`을 넘으면 그날 요약을 멈추고 알림을 보낸다. 카드는 draft로 남아 다음 날 처리된다.

### 8-2. 출력 JSON

```json
{
  "headline_ko": "이강인, 교체 출전 25분 공격 전개 관여",
  "summary_line": "아틀레티코가 홈에서 패한 경기에서 이강인은 후반 교체로 약 25분을 뛰었다.",
  "story_type": "match",
  "is_rumor": false,
  "event_date": "2026-12-03",
  "players": ["lee-kang-in"]
}
```

| 필드 | 규칙 |
| --- | --- |
| headline_ko | 40자 이내, 사실 중심, 낚시성 표현 금지 |
| summary_line | 60자 이내 한 문장, 팬 친화적이되 과장 없음 |
| story_type | match / transfer / injury / interview / other |
| is_rumor | 이적설·루머성 보도면 true |
| event_date | 기사에서 확인되면 YYYY-MM-DD, 아니면 null |
| players | 입력에 준 선수 slug 중 실제로 다뤄진 선수만 |

### 8-3. 시스템 프롬프트 (초안)

```
너는 해외 스포츠 기사를 한국어로 짧게 정리하는 편집자다.
입력은 같은 사건을 다룬 여러 외신의 제목과 짧은 설명이다.

규칙:
1. 원문 문장을 번역하거나 옮기지 마라. 사실(누가, 언제, 무엇을, 기록)만 새 문장으로 써라.
2. 기자의 평가·표현·평점을 옮기지 마라. 인용문을 쓰지 마라.
3. 입력에 없는 내용을 추측해 넣지 마라. 확실하지 않으면 쓰지 마라.
4. 이적·계약 소식이 공식 발표가 아니면 is_rumor를 true로 하고 "~설", "~보도" 같은 표현을 써라.
5. headline_ko는 40자, summary_line은 60자 이내로 써라.
6. 지정한 JSON 형식 외에는 아무것도 출력하지 마라.
```

### 8-4. 재생성 조건 [결정]

- 카드 생성 후 첫 요약 1회
- `article_count >= summarized_count * 2`이고 `article_count >= 5`일 때 1회 재생성
- 관리자가 수정한 요약(`audit_log`에 `story.edit` 기록)은 자동 재생성하지 않는다

## 9. 게시와 검수

| 단계 | 규칙 |
| --- | --- |
| 초기 (베타 전후) | 모든 카드 draft → 관리자 검수 후 published |
| 자동 게시 전환 [제안] | 최근 2주 검수 수정률이 낮으면, 매칭이 `alias`이고 대표 매체가 tier 1~2인 카드부터 자동 게시 (`reviewed_by = 'auto'`) |
| 숨김 | hidden 카드는 공개 화면·sitemap에서 제외, 기사는 유지 |
| 게시 시 | `story.published_at = now()`, 해당 KST 날짜의 daily_page 갱신, 관련 경로 재검증(ISR) |

카드 합치기·분리, 요약 수정, 후보 승인·거절은 모두 `audit_log`에 남긴다.

## 10. 웹

### 10-1. 렌더링

| 페이지 | 방식 |
| --- | --- |
| `/`, `/daily/{date}`, `/player/{slug}`, `/story/{id}`, `/issue/{slug}` | ISR, 게시 시 해당 경로 on-demand 재검증 + 기본 10분 |
| `/admin/*` | 서버 렌더링, 로그인 필수 |

- **관심 선수:** `localStorage`에 slug 배열로 저장. 저장소를 쓸 수 없는 환경이면 기능만 숨긴다.

### 10-2. 관리자 인증 [결정]

- Supabase Auth 이메일 매직 링크로 로그인하고, `ADMIN_EMAILS`에 있는 이메일만 `/admin` 접근을 허용한다.
- 관리자 쓰기 작업은 서버 액션에서만 처리한다. 서비스 키는 브라우저에 노출하지 않는다.

### 10-3. DB 접근 권한 [결정]

| 역할 | 권한 | 사용처 |
| --- | --- | --- |
| `klb_batch` | klb 스키마 읽기·쓰기 | GitHub Actions 배치 |
| `klb_web` | 공개용 SELECT (published 카드, 선수, 이슈) | Next.js 공개 페이지 |
| `klb_admin` | klb 스키마 읽기 + 검수에 필요한 쓰기 (DELETE 없음, 역할 전용 RLS 정책) | `/admin` 서버 액션 (2026-12-06: 서비스 키 대신 역할로 변경, 야구한줄 `yagu_admin`과 같은 방식 — `docs/yagu/ADMIN_DESIGN.md` D2) |

야구한줄 역할과 분리해, 한쪽 실수가 다른 쪽 데이터를 건드리지 않게 한다.

### 10-4. SEO

- 선수 URL은 대표 영문 표기를 소문자 하이픈 형태로 쓴다 (`lee-kang-in`). 한 번 정하면 바꾸지 않고, 바꿔야 하면 301 리다이렉트를 건다.
- 페이지 제목 형식은 `이강인 최신 소식·현지 반응 | 코리안리거 브리핑`이다.
- sitemap에는 선수·이슈·일자별 페이지·게시 카드를 넣고, 네이버 서치어드바이저와 구글 서치콘솔에 등록한다.

## 11. 스케줄과 실행 시간

### 11-1. GitHub Actions [결정] (2026-12-04)

**결정:**
- 저장소는 이미 공개라 표준 러너 실행 시간 제한이 없다 (아래 선택지 1에 해당).
- GitHub schedule은 믿을 수 없다. 야구한줄에서 12/3~12/4 약 31시간 동안 예정 120회 이상 중 1회만 실행됐다.
  그래서 야구한줄처럼 **Supabase pg_cron이 GitHub API(workflow_dispatch)로 실행을 요청**한다 (야구한줄 `db/yagu/migrations/006` 참고).
- klb는 **전용 워크플로**를 두고 pg_cron이 **10분마다** 요청한다. 피드별 실제 주기(10분/30분)는 4-2의 수집 대상 조회가 정한다.
  - 구현 (2026-12-05, 6회차): `.github/workflows/klb-collect.yml` (workflow_dispatch만, 백업 schedule 없음, concurrency `klb-collect`),
    `db/klb/migrations/005_collect_dispatch_cron.sql` (작업 `klb-collect-dispatch`, 매시 4·14·24·34·44·54분 UTC — 야구한줄 7·22·37·52분과 겹치지 않게).
  - 토큰은 야구한줄과 같은 Vault `github_dispatch_token`(같은 저장소의 Actions 쓰기 권한)을 쓴다. Secret은 `KLB_DATABASE_URL`.
  - 실행 시간 영향: 하루 144회, 한 달 약 4,300회 (1회 약 1분이면 약 4,300분). 공개 저장소라 표준 러너 제한 없음.
- 야구한줄 워크플로와는 분리한다 (한쪽 실패·지연이 다른 쪽에 영향을 주지 않게). 아래 "작업 하나에 모두" 안과 11-2 cron 예시는 채택하지 않았다.
- 첫 주에 `batch_run`으로 실제 실행 시간을 측정한다.

**검토했던 내용 (기록용):**
- 두 서비스의 수집·후처리를 **워크플로 하나의 작업 하나**에서 차례로 실행한다 (`yagu collect → klb collect → klb match → klb cluster → klb summarize → klb daily`). 할 일이 없으면 각 단계가 바로 끝난다.
- **문제:** 비공개 저장소의 무료 실행 시간은 월 2,000분 수준이고, 작업마다 분 단위로 올림 계산된다(현재 정책 확인 필요). 10분 주기를 하루 종일 돌리면 한 달 약 4,300회 실행이라 한도를 넘는다.
- **선택지:**
  1. 저장소를 공개로 전환한다. 공개 저장소는 표준 러너 실행 시간 제한이 없다. 비밀값은 Secrets에만 두므로 노출되지 않지만, 코드는 공개된다.
  2. cron을 시간대별로 나눠 경기 종료 시간대만 10분, 나머지는 60분으로 돌린다. 실행 횟수가 하루 약 120회(한 달 3,600분 내외)라 여전히 빠듯하므로 15분 주기와 함께 써야 한다.
  3. 소형 VM이나 다른 스케줄러를 쓴다. 비용이 발생한다.
- 첫 주에 `batch_run`으로 실제 실행 시간을 측정한 뒤 정한다.

### 11-2. cron 예시 (UTC 기준, 선택지 2) — 채택 안 함 (11-1 결정 참고)

```yaml
on:
  schedule:
    - cron: "*/10 13-23 * * *"   # KST 22:00~08:59 유럽 축구
    - cron: "*/10 0-5 * * *"     # KST 09:00~14:59 MLB·MLS
    - cron: "0 6-12 * * *"       # 그 외 1시간마다
  workflow_dispatch:
concurrency:
  group: collect
  cancel-in-progress: false
```

GitHub Actions 스케줄은 정시보다 늦게 실행될 수 있다. `batch_run`의 실제 시작 간격을 매주 확인한다.

## 12. 시간·보관·알림

**시간 원칙 [결정]**
- DB 저장은 timestamptz(UTC)로 한다.
- 화면 표시와 일자별 페이지 날짜는 KST다.
- event_date는 리그 현지 날짜다 (7-2).
- `published_at`이 없거나 미래 시각인 기사는 `collected_at`으로 대체한다.
- 시간대가 없는 pubDate는 **UTC**로 본다 (2026-12-04 결정). 15장 점검에서 다른 시간대를 쓰는 피드가 나오면 그 피드만 따로 처리한다.
- description(rss_desc)은 HTML·기자명을 지운 뒤 **200자**까지 저장한다 (2026-12-04 결정, 1단계 1주 측정 후 재결정).

**보관 [결정]**

| 대상 | 규칙 |
| --- | --- |
| article.rss_desc | 수집 30일 후 NULL |
| batch_run | 90일 후 삭제 |
| excluded 기사 | 14일 후 삭제 |
| article 전체 | 행 수가 커지면 월 단위 파티셔닝 검토 |

**보관 구현 (2026-12-05)**
- 명령 `python -m klb retention [--dry-run]` (`apps/klb/batch/klb/retention.py`). 기간 값은 `policy.RETENTION_*`.
  한 트랜잭션, 기준은 DB `now()`와 `collected_at`(기사)·`started_at`(batch_run). 실행 기록은 batch_run `job_name = 'retention'`.
- **재저장 방지 [결정]:** 지운 excluded 기사가 피드에 남아 있으면 url_hash가 없어 다시 저장된다
  (12/5 점검: kicker 구단 피드 약 15일치, MLB.com은 몇 년 전 항목도 있음).
  → 수집 단계 classify에서 **발행 13일 넘은 항목은 저장하지 않는다** (`policy.MAX_ITEM_AGE`, 보관 14일보다 짧게).
  발행 시각을 해석하지 못한 항목은 저장한다.
- 적용 순서: 1단계 7일 측정(12/5~12/12) 동안 수집 규칙을 바꾸지 않으려고 `MAX_ITEM_AGE_ENABLED = False`로 둔다.
  12/12 판정 뒤 ① 스위치를 켜고 ② 워크플로에 하루 한 번 retention 단계를 붙인다 (11장 Actions 시간 영향을 그때 적는다).
  첫 삭제 대상은 12/19 (excluded 14일), rss_desc는 1/4, batch_run은 3/5부터 생긴다.
- 영향: 14장 ⑧ 누락 표본(excluded)과 ① 일별 excluded 수는 삭제 뒤에는 다시 뽑을 수 없다 → 1단계 판정은 12/19 전에 끝낸다.

**알림 조건 [결정]**
- 피드 연속 실패 5회
- 배치 작업 실패
- 일일 토큰 상한 도달
- 시즌 중 6시간 동안 신규 matched 기사 0건
- 후보 검수 큐 20건 초과

## 13. 환경변수

| 이름 | 사용처 | 설명 |
| --- | --- | --- |
| `KLB_DATABASE_URL` | 배치 | `klb_batch` 역할 접속 문자열 (풀러 주소) |
| `KLB_USER_AGENT` | 배치 | 수집 요청 User-Agent (기본 `klb-briefing-collector/0.1`). 야구한줄 `COLLECTOR_USER_AGENT`와 따로 둔다 (12/5) |
| `KLB_TIMEOUT` | 배치 | 수집 요청 제한 시간(초, 기본 15) |
| `YAGU_DATABASE_URL` | 배치 | 야구한줄 배치 접속 문자열 |
| `ANTHROPIC_API_KEY` | 배치 | Claude API 키 |
| `LLM_MODEL` | 배치 | 기본 `claude-haiku-5-5` |
| `DAILY_TOKEN_LIMIT` | 배치 | 입력+출력 토큰 일일 상한 (1단계에서 정함) |
| `ALERT_TELEGRAM_TOKEN`, `ALERT_TELEGRAM_CHAT_ID` | 배치 | 장애 알림 (이메일로 바꿀 수 있음) |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | 웹 | 관리자 로그인 |
| `KLB_WEB_DATABASE_URL` | 웹 | `klb_web` 역할 접속 문자열 |
| `YAGU_WEB_DATABASE_URL` | 야구한줄 웹 | `yagu_web` 역할(읽기 전용, rss_desc 권한 없음) 접속 문자열 (db/yagu/migrations/012, 2026-12-06) |
| ~~`SUPABASE_SERVICE_ROLE_KEY`~~ | — | 사용 안 함 (2026-12-06: 관리자 쓰기는 `klb_admin`·`yagu_admin` 역할로) |
| `KLB_ADMIN_DATABASE_URL` | 웹 서버 | `klb_admin` 역할 접속 문자열, 관리자 서버 액션 전용, 브라우저 노출 금지 |
| `YAGU_ADMIN_DATABASE_URL` | 야구한줄 웹 서버 | `yagu_admin` 역할 접속 문자열, 관리자 서버 액션 전용, 브라우저 노출 금지 (2026-12-06) |
| `ADMIN_EMAILS` | 웹 | 관리자 허용 이메일 (쉼표 구분). 두 서비스 공통 |
| `NEXT_PUBLIC_GA_ID`, `NEXT_PUBLIC_ADSENSE_CLIENT` | 웹 | 분석·광고 |

## 14. 단계별 완료 기준

| 단계 | 완료 기준 |
| --- | --- |
| 0. 모노레포·공통 모듈 | newscore 단위 테스트 통과, 리팩터링 전후 야구한줄 dry-run 수집 건수·url_hash 동일 |
| 1. 수집·매칭 | 7일 연속 수집. 일별 기사 수·매칭 수·후보 수 리포트. 무작위 100건 수동 확인에서 오매칭 5% 이하. Google 뉴스 링크 처리 방식 확정 → 12/5 Google 뉴스 미사용으로 해당 없음 (대체 소스를 도입하면 그 소스의 링크 처리 방식 확정) |
| 2. 묶기·요약 | 무작위 50개 카드 검수에서 잘못 묶인 카드 10% 이하, 요약 사실 오류 0건. 하루 토큰 사용량 측정 |
| 3. 웹·관리자 | 모바일 Lighthouse 성능 80 이상, 게시 후 5분 내 공개 페이지 반영, 관리자 검수 흐름 완주 |
| 4. 이슈 | 진행 중 이적설 3건 이상 타임라인 운영 |

**1단계 판정 방법 (2026-12-05, 9회차)** — `tools/klb_stage1_report.sql` (조회만, SQL Editor에서 블록 하나씩)
- 기간: 수집 시작 2026-12-05 14:54 KST부터 7일 (12/12 14:54 KST까지). 날짜는 KST, 기사 기준은 `collected_at`.
- 리포트: ① 일별 요약 ② 피드별 ③ 선수별 ④ 후보 ⑤ 수집 건강(회차·실패·소요 시간 → Actions 시간 [검증]) ⑥ description 길이(200자 재결정 [검증]).
- 오매칭 ⑦: matched 기사를 md5 순서로 고정해 최대 100건. **100건이 안 되면 전건 확인**, X 비율 5% 이하이면 통과 (12/5 결정, PRD '초기엔 전건 검수').
- 누락 ⑧: 구단별 피드(`feed.memo`에 '구단')의 excluded 50건에서 놓친 선수를 찾는다. 완료 기준 '빠짐없이'를 보기 위한 보조 지표 (12/5 결정, 통과 기준은 결과를 보고 정한다).
- 결과 기록: 12/12 집계 뒤 아래에 적는다.

| 항목 | 결과 (12/12 이후 기록) |
| --- | --- |
| 7일 연속 수집 (⑤ 회차 누락) | |
| 일별 기사·매칭·후보 수 (①) | |
| 오매칭 (⑦) | |
| 누락 (⑧) | |
| Actions 시간·description 길이 (⑤⑥) | |

## 15. 1단계에서 확인할 것 [검증]

- [x] Google 뉴스 링크 처리 방식 (6장) — 12/5: 디코딩·리다이렉트 불가, Google 뉴스 미사용 결정 (4-1)
- [x] 키워드 피드별 하루 항목 수, 피드당 최대 항목 수 → 12/5 측정 (3~54건/일), Google 뉴스 미사용으로 주기 조정 불필요
- [x] ~~키워드 피드의 한국 선수 적중률과 누락률~~ → 대체 소스 조사 (12/5, 5회차): GDELT 요청 제한·적중 낮음, Bing 비상업 조건 → 둘 다 미사용. 무료 다국어 검색 소스 없음 (4-1). 범위 재검토는 7일 집계 후
- [ ] 후보 발견 정규식의 정밀도 (후보 중 실제 한국 선수 비율)
- [x] 각 피드의 pubDate 시간대와 형식 — 12/5: ESPN 'EST' 정상, Sport Bild 'CET' 3회차에 해결, Bundesliga.com 미래 시각은 예약 발행 (4-1)
- [ ] 간접 확인·미확인 피드를 확인 후 활성화 — 12/5 seed 피드 11개 응답 확인 완료(4-1 점검 결과), 활성화는 6회차 직전. seed에 없는 후보(MLB Trade Rumors, AS, Mundo Deportivo, HLN, LA Times 등)는 남음
- [x] kicker 마인츠·아우크스부르크·샬케 구단별 피드, Marca 아틀레티코 구단별 피드 — 12/5 확인, 008로 추가 (Marca 라리가 새 주소 포함)
- [x] description에 본문·이미지가 들어 있는지 — 12/5: Marca만 HTML·이미지 포함(정리 후 200자 저장), 본문 필드는 Bundesliga·kicker·Marca에 있으나 읽지 않음. 200자 재결정은 1주 측정 후
- [ ] 매체 이용약관·robots.txt, Google 뉴스 RSS 이용 조건 — 12/5: seed 매체 피드 robots.txt 허용(kicker는 robots.txt 없음), Google 뉴스는 금지 → 미사용. 매체 이용약관은 남음
- [ ] GitHub Actions 실제 실행 시간 — 6회차(12/5)부터 klb.batch_run으로 측정 시작 (공개 저장소로 11-1 결정은 끝남)
- [ ] seed.sql의 '확인 필요' 소속 정보 정정
