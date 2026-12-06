# 야구한줄 — 서비스 규칙 (apps/yagu)

공통 규칙(사용자, 운영 DB 보호, 저작권, 비밀값, Git 등)은 저장소 최상위 `CLAUDE.md`에 있다. 이 파일은 야구한줄에만 해당하는 규칙이다.

KBO 뉴스를 RSS로 모아 사건 카드로 묶고 한 줄 요약을 붙이는 웹 서비스 (1인 운영, 광고 수익).
기획 `docs/yagu/PRD.md`, 설계 `docs/yagu/TECH_SPEC.md`, 스키마 원본 `docs/yagu/schema.sql`, `docs/yagu/seed.sql`
(원본은 처음 설계본이고, 최신 상태는 `db/yagu/migrations/`).

## 현재 범위: 1단계 "수집 기반" (완료, 운영 중) + 2단계 "묶기·요약" (완료 2026-12-06, 자동 운영 중) + 3단계 "웹" 1회차 (12/6~)
- 포함: 수집기(`apps/yagu/batch`), 마이그레이션(`db/yagu/migrations/`), pytest, GitHub Actions 수집 워크플로
- 2단계: 처리 패키지 `apps/yagu/batch/processor/` (수집기와 분리). 12/3 승인 계획의 10회차를 따른다
  (묶기 = 글자 2-gram TF-IDF 후보 + 애매할 때만 Claude Haiku 판정, 한 소식 = 한 카드, 요약·판정 입력은 제목만).
  - 1회차 구단 기초 (12/5): team 10개(008), `config/team_aliases.yaml`, `processor/tagging.py`, `python -m processor tag-report`
  - 2회차 유사도 (12/5): `processor/textnorm.py`·`similarity.py`(글자 2-gram TF-IDF), `config/cluster_rules.yaml`, `python -m processor sim-report`
  - 3회차 Claude 연결 (12/5): 공통 `newscore.llm`(ask_json), `anthropic==2.17.0`, `python -m processor llm-check [--send]`.
    모델·effort·max_tokens는 `config/cluster_rules.yaml` (claude-haiku-5-5, low, 2048).
  - 4회차 묶기 (12/5): `processor/cluster.py`(판정, DB 없음)·`processor/store.py`(story·article·story_team 쓰기, 기사당 트랜잭션),
    `python -m processor cluster [--dry-run] [--ai] [--limit N]`. 해외야구 = team 99 'OVERSEAS'(009, 가짜 구단 행), [포토]도 다른 기사처럼 묶기 (12/5 사용자 결정).
    첫 dry-run(589건): 바로 묶기 13% / 새 사건 17% / AI 판정 필요 70%. 첫 실제 실행 12/5 17:11 KST (batch_run 407). 결과는 5회차에서 검수.
  - 5회차 검수 (12/5, 진행 중): 407은 300건 묶은 뒤 20:24 DB 연결 끊김으로 중단(기사당 39초, 원인 미확인) → 수동으로 failed 처리.
    `cluster`에 재연결(저장 중 끊기면 새 연결로 한 번 더)·실패 시 batch_run failed 기록·10건마다 진행 출력(Claude·저장 시간) 추가,
    검수 명령 `cluster-report` 추가. `--limit 20` 측정(batch_run 473): 기사당 1.7초(Claude 평균 1.5초), 재시도·재연결 0.
    검수 결과: 사건이 줄줄이 이어져 커진다(구자욱 FA 전망 + 이적 확정, 서로 다른 김도영 시상식들, 스쿠발→메츠 영입 흐름).
    판정 질문에 최근 제목 3개만 넣어 사건의 원래 주제를 모름, 대표 제목 = 첫 기사. 남은 new 275건.
  - 6회차 묶기 규칙 조정 (12/5 승인): 점수 = 사건의 처음 3개 기사와의 최고값(`anchor_titles`), 사건 수명 36시간(`max_story_hours`),
    판정 질문 = 대표 제목·첫 기사 시각·최근 2개 + 다른 소식 기준(전망↔확정, 다른 날·행사, 같은 행사 다른 선수), 해설·여파는 원래 소식에.
    비교 도구 `cluster --dry-run [--ai] --replay 시작일 종료일` (기간 기사를 상태와 상관없이 처음부터, DB 읽기만).
    replay --ai 12/1~12/3(286건, Claude 212회, 6분): 사슬로 커지던 사건은 갈라짐(구자욱 전망↔확정, 김도영 시상식별, 직장폐쇄).
    대신 **같은 소식이 여러 사건으로 쪼개짐** (구자욱 SSG 이적 4개, 노시환 잔류 3개). 같은 행사 다른 선수 사진은 바로 묶기로 여전히 한 사건.
  - 7회차 사건 합치기 (12/5 승인, dry-run에서만): `cluster.py` Merger — 첫 기사 36시간 안 + (구단 공유 또는 전체 제목 점수 ≥ 0.08,
    `merge_threshold`), 최대 8개(`merge_max_candidates`)를 Claude에 "같은 소식 모두" 질문, 기사 많은 사건(같으면 먼저 생긴 사건)으로 합침.
    `load_window_stories`가 구단 코드도 읽는다. 실제 실행은 합치기를 건너뛴다고 출력.
    replay --ai 결과 **실패** (12/5): 합친 9묶음 중 1개가 146건(구자욱 이적+노시환+김도영 시상식들+KT 소프 등 54개 사건).
    원인: A=B·B=C → 한 묶음(전이)이라 잘못된 판정 하나가 큰 묶음을 이어 붙임, Claude도 관대(서로 다른 선수 결혼 3건을 같은 소식으로).
    잘된 것: 직장폐쇄+오타니 재활, 키움 고종욱, 밀러 연장.
  - 7회차 보완 (12/5 승인): 별 모양 합치기(기준 + 직접 고른 후보만, 한 사건은 묶음 하나에만), 판정 기록 출력(이유 포함),
    `merge_by_team: false`(구단 공유만으로는 후보 아님). 2차 시험: 초대형 사건은 없어졌지만 23묶음 중 ~13개 틀림, 이유와 번호가 모순.
    → 답 형식을 reason → matches 순서로, 합치기 질문에서 '반응·해설·여파' 조항을 빼고 "같은 흐름·맥락·주제·선수만으로는 같은 소식 아님" 추가
    (사용자 결정, 기사→사건 묶기의 해설·여파 규칙은 그대로). 3차 시험: 합친 7묶음 모두 맞음(노시환 13+4, 구자욱 이적 29+1, 직장폐쇄, 밀러,
    SSG 리스 영입, 김도영 은퇴선수의 날 2건). 반응·해설 기사는 따로 사건으로 남는다.
  - 8회차 합치기 DB 반영 (12/5 승인): migrations/010(story.status 'merged' + merged_into, merged ⇔ merged_into 제약),
    `store.save_merge`(묶음당 트랜잭션, draft끼리만, 흡수된 사건 행·story_team은 지우지 않음), 실제 실행도 묶기 뒤 합치기·저장,
    010이 없으면 실제 실행은 쓰기 전에 멈춤. 되돌리기 SQL `tools/yagu_cluster_reset.sql`(사용자 실행, 한 번만).
  - 다시 묶기 (12/5 22:14~22:37 KST): 010 적용·reset SQL 적용(사용자) 뒤 `python -m processor cluster` → batch_run 509 success,
    기사 598건(11/22~12/5) → 사건 311개 중 11개 합쳐져 draft 300개(1건 184 / 2~3건 86 / 4~9건 26 / 10건+ 4), merged 11.
    Claude 묶기 414회 + 합치기 273회, 토큰 입력 899,662 / 출력 132,119, 23분 28초, 재연결·보류·건너뜀 0.
    큰 사건: 구자욱 SSG 이적 42건(반응·해설 포함), 노시환 잔류 16건, [포토] 한일 레전드 경기 12건, MLB 직장폐쇄 11건.
  - 9회차 자동 묶기 (12/5 승인): `collect.yml`에 수집 다음 단계 '묶기 실행'(`cluster --limit 150`, `if: !cancelled()`), 제한 시간 5 → 15분.
    Secret `ANTHROPIC_API_KEY`(Actions 전용 키 권장). 새 기사가 없으면 batch_run 없이 바로 끝난다.
  - 9회차 보완: 판정 보류·합치기 판정 실패가 있으면 batch_run을 failed로 닫고 error_msg에 건수·첫 오류, 종료 코드 1
    (첫 자동 실행 530·536이 키 문제로 전부 보류인데 success로 남았던 것 때문).
  - 10회차 한 줄 요약 (12/6, dry-run 시험까지): `processor/summary.py`, `config/summary_rules.yaml`, `summarize --dry-run`.
    입력은 제목만(PRD 9장 rss_desc 항목은 상담 전까지 미결정 유지), 사진 기사만 모인 사건은 요약 안 함(결정 (가)).
    1차 비교(제목만 vs 제목+설명, 20개) → 프롬프트 보완(사건을 설명, 핵심 사건 하나, 숫자 뜻 유지) + 한 문장 검사 → 2차 20개 중 15개 통과·5개 사진 건너뜀.
    남은 약점: 제목에 이름이 없는 사건(394, 사실은 461 페덱과 같은 소식 — 합치기 누락)은 부정확하다.
  - 11회차 요약 저장 (12/6 승인, A~D 추천안): migrations/011(`story.summary_article_count`), `summarize`(dry-run 없이)가 저장,
    batch_run job_name 'summarize'. 대상 = 요약 안 한 사건 + 기사가 3배 이상·5건 이상 는 사건(`resummary_ratio`·`resummary_min_added`), 최근 사건부터.
    요약을 비운 사건(사진 사건·검사 실패)도 summarized_at·summary_article_count 기록(15분마다 다시 호출 안 함). 호출 오류는 저장 안 함 → 다음 실행에서 재시도, batch_run failed·종료 코드 1.
    저장하는 요약의 입력은 제목만(`--input desc·both`는 dry-run 전용). dry-run도 실제 대상(기본 20개)을 쓴다 (10회차 시험용 섞어 고르기는 없앰, 특정 사건은 `--story`).
    기존 사건 채우기 = 로컬 1회 실행(C), Actions `collect.yml` '요약 실행' 단계(`--limit 50`, `if: !cancelled()`)(D).
    011 적용(12/6) → dry-run 5개 통과 → 20개 저장(batch_run 823, 통과 20). 검수: '…짚은 기사다'(498)·'…보도다'(499)·'트럼프 전 대통령'(501, 제목에 없는 수식어).
    → 보완(사용자 결정 (가)): `banned_endings`(기사다·보도다·소식이다 등으로 끝나면 한 번 다시 요청), 프롬프트 규칙 1에 '제목에 없는 직함·전직/현직 수식어 금지'.
    498·499·501은 `--story`로 다시 저장(batch_run 824). 채우기 292개(batch_run 825, 12분): 통과 246(다시 요청 후 20), 사진 43,
    검사 실패 3(339·259·245 — 긴 행사·대회 이름이 15자 재현 검사에 걸린 오탐, 요약 비움), 호출 오류 0, Claude 272회. 남은 약점: 원태인 잔류처럼 합치기 누락 사건(494·509·504)은 비슷한 요약이 여러 카드에 붙는다.
    push 5330c17 뒤 Actions 정기 실행의 '요약 실행' 확인(사용자, 12/6) → **2단계 닫음.**
  - **12/6 결정: 11회차까지 마치고 2단계를 닫은 뒤 klb로 전환.** 이후 야구한줄은 자동 운영만 (묶기 검수·3단계 이후는 klb 다음에 다시 정함)
  - 유료 API 호출은 사용자 확인 후에만 한다 (`llm-check`도 `--send`를 줄 때만 호출).
  - **베타까지는 동작 여부만 확인하고 토큰 상한은 만들지 않는다** (2026-12-05 사용자 결정, 베타 테스트 이후 검토).
  - 인증: 로컬은 `ant auth login`(권장) 또는 `.env`의 `ANTHROPIC_API_KEY`. Actions는 Secret `ANTHROPIC_API_KEY` (9회차 자동 묶기).
- 3단계 웹 1회차 (12/6 승인, 결정 A~C): `apps/yagu/web/` Next.js 16(App Router, TypeScript, 일반 CSS, Cache Components 켜짐), 라이브러리 `postgres`(3.4.10).
  - **로컬 전용**(배포 안 함 — 저작권 정리는 베타 공개 전 조건). 화면 3개: 홈 `/`, 팀 피드 `/team/[code]`, 사건 상세 `/story/[id]`.
  - (A) 접속은 읽기 전용 역할 `yagu_web`(012, SELECT만, article.rss_desc 컬럼 권한 없음, 이 역할만의 RLS 읽기 정책) + 세션 read-only. 환경 변수 `YAGU_WEB_DATABASE_URL`(최상위 .env).
  - (B) 해외야구 태그'만' 붙은 사건은 숨김, KBO 구단 태그도 있으면 표시. (C) 홈 = 최근 24시간 사건 기사 많은 순 20 + 지난 소식 최근 순 30.
  - draft도 보인다 (게시 흐름 없음, 화면에 '개발용' 표시). **공개 배포 전에 story 정책을 published만으로 바꾼다** (새 마이그레이션).
  - merged 사건 주소는 남은 사건으로 이동(307), 없는 사건·구단은 not-found. 조회 SQL은 `web/lib/stories.ts`에만 둔다.
  - Cache Components: DB를 읽는 컴포넌트는 `<Suspense>` 안에서 `await connection()` 후 조회 (요청마다 새로 읽음). Next.js 16 문서는 `web/node_modules/next/dist/docs/`.
  - 확인(12/6, 012 적용 전이라 배치 계정 + 읽기 전용 세션으로 시험): 홈 카드 50, 삼성 피드, 494 상세(원문 24), 509→494 이동, 해외야구 184 숨김, build·lint 통과.
  - 012 적용·확인(12/6): yagu_web 접속으로 사건 326·기사 제목 645 읽기, rss_desc·batch_run 읽기와 수정은 InsufficientPrivilege. 홈 50·LG 10·494 원문 24.
  - 사진 사건(모든 제목이 [포토]·[사진]·[화보]): 홈에서 각 구역 맨 아래로 (12/6 결정 (가), 팀 피드·상세는 그대로). 머리말은 summary_rules.yaml과 같게 유지.
    구역마다 개수 제한(20·30)이 있어 사진 사건은 다른 사건이 충분하면 홈에서 사실상 안 보인다 (12/6 확인).
  - 남은 점: 스트리밍이라 not-found도 HTTP 200 (공개 전 SEO 작업 때 정리).
- 3단계 웹 2회차 응원팀 저장 (12/6 승인): (A) 브라우저 localStorage 키 `yagu.myTeam`에 구단 코드만 (서버·DB 저장 없음),
  (B) 홈은 구단 바로가기 맨 앞에 ★내 팀 + "★ ○○ 소식 보기 →" 링크 (DB 조회 추가 없음). 팀 피드 제목 옆 저장/해제 버튼.
  `web/lib/myTeam.ts`(useSyncExternalStore, 다른 탭 동기화), `components/MyTeamButton·MyTeamLink`, TeamNav는 브라우저 컴포넌트로 전환.
- 3단계 웹 3회차 (12/6 승인): 오류 화면 `app/error.tsx`(오류 내용은 화면에 안 냄), 더 보기(결정 A: `?page=N`, 지난 소식 30·팀 50씩,
  잘못된 값은 1쪽, 홈 2쪽부터는 지난 소식만), 페이지별 제목·설명(generateMetadata, getTeams·getStory는 React cache로 요청당 1회).
  - Lighthouse 모바일 (결정 B: `npx lighthouse` 1회, 의존성 추가 없음, 빌드 결과 `next start`, 12/6):
    홈 성능 88 / 팀 피드 91 / 사건 494 98, 접근성·권장사항 모두 100, SEO 홈 100·팀·상세 90 → **완료 기준(성능 80 이상) 충족**.
    SEO 90은 Next.js 스트리밍 메타데이터(설명이 `<body>` 쪽에 붙음) 때문. Googlebot은 읽고, JS를 못 읽는 로봇에게는 `<head>`로 준다 (Next 문서).
    공개 전 SEO 작업 때 not-found 200과 함께 다시 본다 (`htmlLimitedBots`로 끌 수 있지만 첫 화면이 늦어짐).
  - 오류 화면 시험: 존재하지 않는 DB 주소로 `next start`(3200) → headless Chrome에서 "소식을 불러오지 못했습니다" 확인, 화면에 접속 정보 없음.
- **관리자 화면 설계 결정 (12/6, `docs/yagu/ADMIN_DESIGN.md`, D1~D5 추천안)**: 매직 링크 + ADMIN_EMAILS, `yagu_admin` 역할(013 예정, DELETE 없음),
  전건 검수 후 게시(014에서 공개 화면 published만), audit_log 1차부터, 배치 충돌 방지(`reviewed_at` 사건은 자동 합치기 제외, `summary_by='admin'`은 재요약 제외).
  구현 약 3회차. 12/6 사용자 요청으로 1회차를 앞당겨 진행.
- 관리자 1회차 (12/6 승인): 013(story.published_at·reviewed_at·summary_by, audit_log, yagu_admin), `@supabase/supabase-js`·`@supabase/ssr`,
  `web/proxy.ts`(세션 갱신만), `lib/admin/`(supabase·auth·db), `/admin/login`·`/admin/auth/callback`·`/admin`. 관리자 판단은 `requireAdmin()`(요청마다).
  환경 변수 `YAGU_ADMIN_DATABASE_URL`·`NEXT_PUBLIC_SUPABASE_URL`·`NEXT_PUBLIC_SUPABASE_ANON_KEY`·`ADMIN_EMAILS`. 대시보드 설정은 ADMIN_DESIGN.md 5-1.
  확인(12/6): build·lint, 비로그인 `/admin` → `/admin/login` 이동(데이터 안 보냄), 코드 없는 callback → `?error=link`.
  013 적용(12/6, SQL Editor 1·2차는 실제로 실행되지 않음 → 배치 계정 rollback 시험으로 파일 정상 확인 후 3차 적용).
  yagu_admin 접속 시험: 읽기 정상, 삭제·rss_desc 읽기·제목 수정·batch_run 쓰기·audit_log 삭제는 권한 없음, 허용 쓰기(되돌림) 정상.
  매직 링크 로그인 확인(사용자, 12/6). 주의: `.env`를 고치면 dev 서버를 다시 켠다 (설정 없으면 로그인 화면에 안내).
  `NEXT_PUBLIC_SUPABASE_URL`은 `https://<ref>.supabase.co`까지만 (`/rest/v1` 붙이면 안 됨).
- 관리자 2회차 (12/6 승인): 검수 목록 `/admin/stories`(상태·구단·요약 없음 필터, 50개씩, 기사 제목 펼치기, 체크 → 일괄 게시·숨김).
  게시 = draft·hidden → published(처음만 published_at), 숨김 = draft·published → hidden, 모두 reviewed_at = now(), 한 트랜잭션·for update,
  merged 등은 건너뜀, 사건마다 audit_log. 코드 `web/lib/admin/stories.ts`, `app/admin/stories/`.
  배치 충돌 방지(D5): `load_window_stories`가 locked(= status <> 'draft' 또는 reviewed_at 있음)를 읽어 Merger 후보·기준에서 뺌
  (게시 사건을 후보로 Claude에 묻던 헛된 판정도 없어짐), `save_merge`는 저장 직전 reviewed_at 재확인, 요약 대상·저장은 `summary_by = 'auto'`만.
  014(yagu_web story 정책 → published·merged만)는 사용자가 사건을 게시해 본 뒤 적용, 그때 `lib/stories.ts`도 published만으로 바꾼다.
- 묶기 판정 범위 밖 답 (12/6, 사용자 결정 (가)): 후보 1개인데 Claude가 2라고 답한 article 51328이 13:07부터 15분마다 보류·failed 반복.
  → 범위 밖 번호는 `OutOfRangeAnswer` → 새 사건(action `ai_bad`, 출력에 표시, 실행은 success). 정수가 아닌 답 등 다른 오류는 그대로 보류.
- **제외**: 배포·광고·GA (공개 전 5단계).
- 개발 일정(TECH_SPEC 로드맵 기간)은 유지한다. 저작권 확인은 병행하며 베타 공개 전 조건으로만 둔다.

## 야구한줄 원칙 (공통 저작권 원칙에 더해)
- 저장: 제목, 링크, 발행 시각, RSS description(처리용, 화면 노출 금지).
- description은 HTML·맨 앞 기자명을 지우고 **앞 200자만** 저장한다
  (`apps/yagu/batch/collector/policy.py` MAX_DESC_LEN → newscore에 넘김).
  피드에 따라 description이 사실상 본문이기 때문이다 (마이데일리 평균 1,200자 이상, 2026-12-03 확인).
- **미결정 사항**(`docs/yagu/PRD.md` 9장)은 임의로 정하지 않는다. 관련 작업이 나오면 해당 항목을 알려 주고 묻는다.
  특히 매체 이용 조건(스포츠동아·스포츠경향의 상업적 이용 사전 허락)과 rss_desc 사용 범위.

## DB
- PostgreSQL (Supabase 무료), 확장 pg_trgm. 접속은 Session pooler(IPv4) URL → `DATABASE_URL`
  (TECH_SPEC 13장의 `YAGU_DATABASE_URL`이 아니라 운영 중인 이름을 유지한다).
- 스키마: `public` (설정 `YAGU_DB_SCHEMA`, 기본 public, 2026-12-04 확인).
- 마이그레이션: `db/yagu/migrations/` 001~007 적용됨. 008(KBO 10개 구단, 데이터만) 적용됨 (12/5).
  009(해외야구 가짜 구단 행 team_id 99, 데이터만) 적용됨 (12/5). 010(story 'merged' + merged_into) 적용됨 (12/5).
  011(story.summary_article_count) 적용됨 (12/6). 012(웹 읽기 전용 역할 yagu_web + RLS 읽기 정책) 적용됨 (12/6). 013(관리자 기반: story 컬럼 3개·audit_log·yagu_admin) 적용됨 (12/6). 새 번호는 014부터.
  - 구단 목록을 읽는 화면·쿼리는 team_id 99(OVERSEAS)를 뺀다.
  - 사건을 읽는 화면·쿼리는 status 'merged'(합쳐진 사건, 010)를 뺀다.
  - 006은 확장 pg_cron·pg_net과 예약 작업 `yagu-collect-dispatch` (public 테이블 변경 없음).
  - 007은 `feed.last_fetched_at` 추가 (newscore 계약 컬럼). 12/5 newscore 변경 이후 수집을 시도할 때마다 기록된다 (성공·실패 모두, 판정에는 쓰지 않음).
  - 003의 'not_modified'가 varchar(10)을 넘어 004로 고친 일이 있다 → 새 CHECK 값은 컬럼 길이부터 확인.
- newscore 계약과 다른 컬럼은 `docs/newscore-contract.md` 참고 (0단계에서는 스키마를 바꾸지 않기로 함).

## 수집기 규칙
- 공통 수집 루프는 `packages/newscore`, 야구한줄 값과 판단은 `apps/yagu/batch/collector/policy.py`.
- 대상 피드: `feed.is_active = true`이고 `last_success_at + fetch_interval - 5분`이 지난 것 (Actions 지연 대비 여유 5분).
- 조건부 요청(ETag / Last-Modified). 200·304 = 성공 → `last_success_at`, `last_http_status` 갱신, `fail_count = 0`.
  실패 → `fail_count + 1`. 성공·실패 모두 `last_fetched_at` = 시도 시각. 피드 하나가 실패해도 나머지는 계속 수집한다. 연속 3회 실패면 종료 코드 1.
- 중복 방지: URL 정규화(추적 파라미터 제거, 호스트 별칭) → sha256 → `url_hash`, `ON CONFLICT DO NOTHING`.
  규칙은 `apps/yagu/batch/config/url_rules.yaml` (www 유지 방식). **바꾸면 url_hash가 바뀌어 기사가 다시 저장된다** → 제안 먼저.
- `needs_filter = true` 피드: `apps/yagu/batch/config/filter_rules.yaml` 규칙(URL 섹션 경로·RSS 카테고리)으로 야구 기사만 남긴다
  (`policy.classify` → keep / exclude). 야구가 아닌 기사는 **저장하지 않고** 건수만 로그에 남긴다. 후보(candidate)는 쓰지 않는다.
- 날짜: pubDate → aware datetime(timestamptz). `KST`·시간대 없는 값은 KST로 본다.
- 실행 기록: 피드당 `batch_run` 한 행(job_name='collect', feed_id 포함).
- `--dry-run`: DB는 SELECT만 한다.
- 필터·URL 규칙처럼 자주 바뀌는 값은 코드가 아니라 `apps/yagu/batch/config/` 파일에 둔다.

## 피드별 메모 (2026-12-03 점검, migrations/005로 등록)
| feed_id | 매체 | 주소 | filter | 메모 |
| --- | --- | --- | --- | --- |
| 2 | 마이데일리 | www.mydaily.co.kr/kbo_rss.xml | - | 100건≈67h, desc 평균 1,200자(본문), 서버 2대라 304는 약 60% |
| 3 | 스포츠조선 | www.sportschosun.com/rss/index_bs.htm | - | 100건≈33h, 304 지원. `index_bb`는 **농구** |
| 4 | 스포츠경향 | sports.khan.co.kr/rss/baseball | - | 30건≈49h, 조건부 요청 없음, 국내+해외 |
| 5 | 스포츠동아 | rss.donga.com/sportsdonga/baseball.xml | - | 100건≈11일, desc에 HTML·이미지 |
| 6 | 일간스포츠 | isplus.com/rss | ✔ | 전체 기사 100건≈**5.7h**, pubDate 시간대 없음(KST), `<category>프로야구`로 판정 |
- 스포츠서울: 공개 RSS를 찾지 못해 보류 (Google 뉴스 RSS는 원문 URL 변환 기능이 먼저 필요).
- 해외야구: 야구 피드는 해외야구까지 그대로 수집한다. 2026-12-05 결정: **태그로 보관만** (태깅 범위 `overseas`, 공개 화면 제외).
  저장 방법(가짜 구단 행 / 별도 컬럼)은 묶기 구현(4회차) 때 정한다.
- 키워드 필터는 놓치는 기사가 많다(스포츠동아 야구 피드에서 29%만 통과). 경로·카테고리 규칙을 우선한다.

## 폴더 (apps/yagu)
```
batch/
├─ collector/      __main__(명령), run(실행·종료 코드), policy(야구한줄 값·classify),
│                  filters(야구 필터), inspect_feed(피드 점검), settings(.env·환경 변수)
├─ processor/      2단계 처리 (수집기와 분리): __main__(명령), tagging(구단 태깅),
│                  textnorm(제목 정규화), similarity(TF-IDF 유사도·묶기 규칙 읽기),
│                  cluster(묶기 판정·Claude 판정기), summary(한 줄 요약·검사), store(묶기·요약 DB 쓰기)
├─ config/         filter_rules.yaml, url_rules.yaml, team_aliases.yaml(구단 별칭·해외야구 용어),
│                  cluster_rules.yaml(묶기 임계값·시간창), summary_rules.yaml(요약 길이·검사·다시 요약 기준)
├─ tests/          야구한줄 pytest (공통 모듈 테스트는 packages/newscore/tests)
└─ requirements.txt  고정 버전 (Python 3.12)
```

## 명령 (Windows PowerShell, 가상환경 `.venv`는 저장소 최상위)
```powershell
.\.venv\Scripts\Activate.ps1                      # 가상환경 켜기 (최상위에서)
cd apps\yagu\batch                                # 수집기는 이 폴더에서 실행
python -m collector inspect <URL> [--filter]      # DB 없이 피드 하나 점검
python -m collector run --dry-run [--feed-id N]   # DB 쓰기 없이 확인
python -m collector run [--feed-id N]             # 실제 수집
python -m processor tag-report [--days N]         # 쌓인 기사에 구단 태깅을 적용해 결과만 출력 (DB 읽기만)
python -m processor sim-report [--days N]         # 제목 유사도 분포·표본 쌍·묶기 결과 추정 (DB 읽기만)
python -m processor llm-check [--send]            # Claude 연결 확인 (--send 없으면 보낼 내용만, 있으면 1회 호출·소액 과금)
python -m processor cluster --dry-run [--ai] [--limit N]   # 묶기 결과만 출력 (DB 읽기만, --ai면 Claude 판정 호출)
python -m processor cluster [--limit N]           # 실제 묶기 (운영 DB 쓰기 + Claude 판정, 사용자 확인 후)
python -m processor cluster-report [--min N] [--limit N] [--story ID ...]  # 묶인 사건의 기사 제목 (검수용, DB 읽기만)
python -m processor summarize --dry-run [--limit 20] [--story ID ...] [--input title|desc|both]  # 한 줄 요약 시험 (DB 읽기만, Claude 호출)
python -m processor summarize [--limit N] [--story ID ...]   # 요약 저장 (운영 DB 쓰기 + Claude, 사용자 확인 후. 011 필요)
python -m processor cluster --dry-run [--ai] --replay 2026-12-01 2026-12-03   # 그 기간을 처음부터 다시 묶어 보기 (규칙 비교, DB 읽기만, 합치기 포함)
```
- 자동 수집: `.github/workflows/collect.yml` (매시 7·22·37·52분 + 수동 실행, Secret `DATABASE_URL`).
  수집 다음 단계로 사건 묶기·합치기를 한다 (9회차, Secret `ANTHROPIC_API_KEY`, 한 번에 최대 150건, 제한 시간 15분).
  그다음 단계로 한 줄 요약 (11회차, 한 번에 최대 50개 사건).
  - 실행 요청은 Supabase pg_cron이 한다 (006). GitHub schedule은 거의 실행되지 않아 백업으로만 둔다.
  - 토큰은 Vault `github_dispatch_token` (Fine-grained, yagu1line만, Actions: Read and write). 만료되면 수집이 멈춘다.
  - 응답 확인: `net._http_response.status_code` — 204 정상, 401 토큰 값, 403 권한·저장소 선택, 404 경로.
  - 토큰을 SQL Editor에 붙여 넣으면 줄바꿈이 섞일 수 있다. 넣은 뒤 길이(Fine-grained 93자)와 공백 여부를 확인한다.
