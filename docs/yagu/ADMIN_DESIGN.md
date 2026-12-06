# 야구한줄 관리자 화면 설계 (2026-12-06 결정)

상태: **D1~D5 모두 추천안으로 결정 (2026-12-06 사용자).** klb 관리자 쓰기 방식도 같은 방식(`klb_admin` 역할)으로 맞춤.
구현은 klb 1단계 판정(12/12) 뒤 일정을 다시 정한다. 요약은 `docs/yagu/TECH_SPEC.md` 3장 원칙 6·8, `apps/yagu/CLAUDE.md`에 있다.

## 1. 목적과 근거

- PRD 4장 관리자 기능 (1인 운영 필수): 묶기 결과 검수, 카드 분리·합치기, 요약 수정, 숨김 처리, 이슈 생성, 경기 외 정보 등록.
- TECH_SPEC 로드맵 3단계 완료 기준 (klb TECH_SPEC 14장과 같음): **게시 후 5분 안에 공개 페이지 반영, 관리자 검수 흐름 완주.**
- 지금 남은 품질 문제를 사람이 고칠 수단이 필요하다: 같은 소식이 여러 카드로 나뉨(원태인 잔류 494·504 등), 15자 재현 검사 오탐으로 비운 요약(339·259·245).
- klb TECH_SPEC 9·10장에 같은 성격의 결정이 이미 있다 → **두 서비스가 같은 방식**을 쓰도록 맞춘다 (나중에 klb 관리자 화면을 만들 때 그대로 쓴다).

검수 부담 (실측, KST 날짜별 새 사건): 12/1 34, 12/2 52, 12/3 62, 12/4 67, 12/5 40. FA 성수기 기준 하루 40~70개 → 목록에서 훑고 **일괄 게시**하는 흐름이 핵심이다.

## 2. 범위

| 차수 | 화면 | 내용 |
| --- | --- | --- |
| 1차 (이번 설계) | 로그인 `/admin/login` | 이메일 매직 링크 |
| 1차 | 검수 목록 `/admin/stories` | 기본 draft·최근 순. 필터: 상태(draft/published/hidden), 구단, 요약 없음. 카드마다 요약·기사 수·구단·기사 제목 펼치기. **체크해서 일괄 게시·숨김** |
| 1차 | 사건 편집 `/admin/stories/[id]` | 요약 수정, 대표 기사(대표 제목) 바꾸기, 게시·숨김·draft로 되돌리기, 기사 골라 **새 사건으로 분리**, 다른 사건과 **합치기**(번호 입력 또는 최근 36시간 비슷한 사건 후보) |
| 2차 | 배치 현황 `/admin/batches`, 피드 상태 `/admin/feeds` | batch_run 최근 실행·실패·토큰, 피드 마지막 성공·연속 실패 (읽기만) |
| 4단계 | 이슈 생성, 경기 외 정보 등록 | 로드맵 4단계 기능과 함께 |

## 3. 결정 항목 (12/6 모두 추천안 채택)

### D1. 로그인 방식 [결정: 추천안]
- **추천: Supabase Auth 이메일 매직 링크 + `ADMIN_EMAILS` 허용 목록** (klb TECH_SPEC 10-2와 같음).
  - Supabase 대시보드에서 **새 가입을 끄고** 관리자 계정 1개를 직접 만든다 (허용 목록과 이중 보호).
  - 무료 플랜 기본 메일 발송은 시간당 몇 통으로 제한되지만 관리자 1명에는 충분하다.
  - 새 라이브러리 2개: `@supabase/supabase-js`, `@supabase/ssr` (로그인 세션 쿠키 처리, Next.js 서버에서 사용자 확인).
  - 환경 변수(이미 13장에 이름이 있음): `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `ADMIN_EMAILS`.
- 다른 안: 로컬 전용 기간에는 `.env` 비밀번호 하나로 막기. 간단하지만 배포 전에 다시 만들어야 하고 klb와 방식이 달라진다.

### D2. 관리자 쓰기용 DB 계정 [결정: 추천안]
- **추천: 새 역할 `yagu_admin` (마이그레이션), 웹 서버 코드(서버 액션)에서만 직접 SQL로 접속.** 환경 변수 `YAGU_ADMIN_DATABASE_URL`(새 이름, 13장에 추가).
  - 권한: story·article·story_team·team·source·audit_log 읽기, story INSERT·UPDATE, article UPDATE(story_id만), story_team INSERT, audit_log INSERT.
    batch_run·feed는 2차 화면용 읽기만. **DELETE 권한 없음** (분리·합치기 뒤 남는 구단 태그는 배치 합치기와 같이 지우지 않는다).
  - 이 역할만의 RLS 정책 (yagu_web과 같은 방식).
  - 읽기 전용 `yagu_web`(공개 화면)과 분리 → 공개 화면 코드의 실수로는 쓰기가 일어나지 않는다.
- 다른 안: klb TECH_SPEC 13장처럼 `SUPABASE_SERVICE_ROLE_KEY`(REST API). 모든 테이블·RLS를 우회하는 키라 범위가 넓고, 지금 코드(직접 SQL)와 방식이 다르다.
  → klb TECH_SPEC 10-3·13장도 같은 방식(`klb_admin` 역할, `KLB_ADMIN_DATABASE_URL`)으로 바꿨다 (12/6). `SUPABASE_SERVICE_ROLE_KEY`는 쓰지 않는다.

### D3. 게시 정책 [결정: 추천안]
- **추천: 처음에는 전건 검수 → 게시** (PRD 8장 "초기엔 직접 검수", klb 9장과 같음). 자동 게시는 검수 수정률을 2주 본 뒤 다시 정한다.
  - 공개 화면은 published만 보인다 (`yagu_web`의 story 정책을 published로 바꾸는 마이그레이션 — 012 주석의 예고).
  - 로컬 개발 중에는 관리자 화면에서 draft를 미리 본다. 공개 화면의 '개발용 · 검수 전 사건 포함' 표시는 이때 없앤다.
- 다른 안: 자동 게시 + 문제 있는 카드만 숨김. 검수 시간이 거의 없지만 오묶음·요약 오류가 그대로 공개된다.

### D4. 조작 이력 (audit_log) [결정: 추천안]
- **추천: 1차부터 작은 audit_log 테이블.** (야구한줄 TECH_SPEC 3장 원칙 6은 "MVP 이후"였지만 klb 9장은 처음부터 남기기로 함 → 맞춘다.)
  - 분리·합치기·요약 수정은 되돌릴 때 "무엇을 어떻게 바꿨는지"가 필요하다. 행 하나에 조작 전후 값을 jsonb로 남긴다.
- 다른 안: 이력 없이 시작. 테이블이 하나 줄지만 잘못 분리·합친 것을 되돌리기 어렵다.

### D5. 배치와 충돌 방지 [결정: 추천안 — 배치 코드도 바뀜]
관리자가 손댄 사건을 배치가 다시 바꾸지 않게 한다.

| 충돌 | 지금 배치 동작 | 추천 |
| --- | --- | --- |
| 관리자가 나눈 사건을 자동 합치기가 다시 합침 | Merger는 36시간 안 draft 사건끼리 합친다 | **관리자가 검수한 사건(`reviewed_at` 있음)은 합치기 후보·대상에서 뺀다** |
| 관리자가 고친 요약을 자동 재요약이 덮어씀 | 기사 3배·5건 늘면 다시 요약 | **`summary_by = 'admin'`이면 다시 요약하지 않는다** (관리자 편집 화면에 '자동 요약으로 되돌리기' 버튼) |
| 관리자 조작과 배치 저장이 동시에 일어남 | 기사당·묶음당 트랜잭션 | 관리자 조작도 사건 행을 `for update`로 잠그고 한 트랜잭션으로 (배치 save_merge와 같은 방식) |
| 게시된 사건에 새 기사가 붙음 | 묶기는 merged 아닌 사건에 붙인다 | 그대로 둔다 (게시된 카드의 기사 수가 늘어난다). 공개 화면에 바로 반영 |

## 4. 스키마 변경안 (D2~D5를 추천안대로 하면, 마이그레이션 013 하나)

| 대상 | 변경 | 이유 |
| --- | --- | --- |
| `story.published_at` | timestamptz, NULL 허용 | 게시 시각 ('게시 후 5분 반영' 측정, 게시 순 정렬) |
| `story.reviewed_at` | timestamptz, NULL 허용 | 관리자가 검수·편집한 시각. 배치 합치기 제외 기준 (D5) |
| `story.summary_by` | varchar(5) NOT NULL DEFAULT 'auto', CHECK ('auto','admin') | 관리자 수정 요약 보호 (D5). 값 길이 4·5자 ≤ 5 |
| `audit_log` (새 테이블) | log_id bigserial, at timestamptz default now(), actor varchar(254)(관리자 이메일), action varchar(20) CHECK ('publish','hide','unpublish','edit_summary','set_rep','split','merge'), story_id bigint, detail jsonb | 조작 이력 (D4). action 최장 'edit_summary' 12자 ≤ 20 |
| 역할 `yagu_admin` | 위 D2 권한 + RLS 정책 | 관리자 쓰기 전용 |
| `yagu_web` story 정책 | `using (status = 'published')` | 공개 화면은 게시된 사건만 (D3). **로컬에서 관리자 흐름을 확인한 뒤 적용** — 별도 번호(014)로 나눈다 |

배치(Python) 변경: `cluster.py` Merger 후보에서 `reviewed_at is not null` 제외, `store.pick_summary_targets`에서 `summary_by = 'admin'` 제외 + 테스트.

## 5. 화면별 동작 (1차)

- **검수 목록**: 한 쪽 50개, 최근 사건 순. 체크박스 + [게시] [숨김]. 일괄 조작은 한 트랜잭션, 사건마다 audit_log 한 행.
  사진 사건·요약 없음은 표시(뱃지). 같은 구단·36시간 안에 비슷한 사건이 있으면 '합치기 후보 있음' 표시 (배치 유사도와 같은 기준은 2차).
- **사건 편집**
  - 요약 수정: 한 줄, 최대 80자(summary_rules.yaml max_chars와 같게), 저장하면 `summary_by='admin'`.
  - 대표 기사 바꾸기: 소속 기사 중 하나 → `rep_article_id`, `headline` = 그 기사 제목.
  - 분리: 기사 체크 → 새 사건(draft, 요약 없음 → 다음 자동 요약 실행이 채움), 두 사건의 기사 수·첫/마지막 시각 다시 계산, 구단 태그는 기사 제목 태깅이 없으므로 원래 사건의 태그를 복사.
  - 합치기: 대상 사건 번호 → 배치 save_merge와 같은 규칙(흡수된 사건 status 'merged' + merged_into). 단, 관리자는 published 사건도 합칠 수 있다.
  - 모든 조작 후 `reviewed_at = now()`, 공개 경로 재검증 (Next.js `revalidatePath` — 지금은 요청마다 DB를 읽어 즉시 반영).
- 공개 화면 반영: 지금 공개 화면은 캐시 없이 요청마다 읽으므로 '게시 후 5분 안 반영'은 바로 충족된다. 캐시를 붙이면 게시 때 재검증한다.

## 5-1. 관리자 1회차 구현 (2026-12-06)

- `db/yagu/migrations/013_admin_foundation.sql`: story 컬럼 3개, audit_log(RLS 켜고 anon·authenticated 권한 회수), yagu_admin 역할·정책 13개
- 라이브러리: `@supabase/supabase-js` 2.120.0, `@supabase/ssr` 0.12.7 (버전 고정, 로그인 세션 쿠키)
- `web/proxy.ts`: `/admin/*` 세션 갱신만. 관리자 판단은 화면 서버 코드의 `requireAdmin()` (`lib/admin/auth.ts`, 요청마다 `getUser()` + ADMIN_EMAILS)
- `/admin/login`: 매직 링크 발송 (`shouldCreateUser: false`, 허용 목록에 없는 이메일은 보내지 않지만 같은 안내 문구)
- `/admin/auth/callback`: 링크 코드 → 세션. 실패하면 `/admin/login?error=link`
- `/admin`: 로그인 이메일, yagu_admin으로 센 사건 상태별 개수, 로그아웃. noindex
- `web/next.config.ts`: 최상위 .env를 빌드 때도 읽는다 (NEXT_PUBLIC_ 값)

Supabase 대시보드 설정 (사용자, 한 번):
1. Authentication → Sign In / Providers: **Allow new users to sign up 끄기**, Email 켜짐 확인
2. Authentication → Users → Add user → 관리자 이메일 1개 (Send invitation 또는 Create user)
3. Authentication → URL Configuration: Site URL `http://localhost:3000`, Redirect URLs에 `http://localhost:3000/admin/auth/callback`
4. `.env`: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`(Project Settings → API), `ADMIN_EMAILS`, `YAGU_ADMIN_DATABASE_URL`

## 5-2. 관리자 2회차 구현 (2026-12-06)

- 검수 목록 `/admin/stories`: 상태 탭(검수 전·게시·숨김), 요약 없음만, 구단(해외야구 포함), 50개씩. 카드에 #번호·기사 수·시각·구단·뱃지(사진·요약 없음·관리자 요약), 기사 제목 펼치기
- 일괄 조작(`lib/admin/stories.ts` bulkSetStatus): 게시 draft·hidden → published, 숨김 draft·published → hidden. 한 트랜잭션, for update, 바꿀 수 없는 상태는 건너뜀, audit_log {from, to}
- 배치(D5): Story.locked → Merger 후보·기준 제외, save_merge 저장 전 reviewed_at 확인, 요약은 summary_by = 'auto'만 (테스트 3개 추가)
- 014: yagu_web story 정책 → `status in ('published', 'merged')` (merged는 합쳐진 사건 주소 이동용)

## 6. 구현 회차 (예상, 하루 2시간 기준)

1. 013 마이그레이션(컬럼·audit_log·yagu_admin) + Supabase Auth 설정 + 로그인·`/admin` 접근 막기
2. 검수 목록 + 일괄 게시·숨김 + 배치 충돌 방지(Python, 테스트) → 014(공개 화면 published만) 적용
3. 사건 편집: 요약 수정·대표 기사·분리·합치기 + audit_log

## 7. 확인 방법 (구현 때)

- 관리자 아닌 이메일·로그아웃 상태로 `/admin` 접근 → 로그인 화면으로
- `yagu_admin`으로 DELETE·batch_run 쓰기 → 권한 오류
- 게시 → 공개 화면에 바로 보임, 숨김 → 사라짐, audit_log 행 확인
- 분리한 사건이 다음 자동 묶기 실행 뒤에도 다시 합쳐지지 않음, 관리자 요약이 재요약으로 덮이지 않음 (batch_run 확인)
