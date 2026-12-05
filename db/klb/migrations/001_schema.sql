-- 마이그레이션 klb 001: 코리안리거 브리핑 스키마 생성 (2026-12-05)
--
-- 원본: docs/klb/schema.sql (2026-12-04 작성, 12/4 batch_run.status 수정 포함)의 본문을 그대로 옮겼다.
--   달라진 점: 트랜잭션으로 감쌈, search_path를 이 트랜잭션 안에서만 바꿈(set local),
--             pg_trgm은 야구한줄 001에서 이미 설치됨 → 없을 때만 extensions 스키마에 설치.
--   이후 스키마를 바꾸면 docs/klb/schema.sql과 새 번호 마이그레이션을 함께 고친다.
--
-- 영향 범위
--   - klb 스키마와 그 안의 객체만 만든다. 야구한줄(public)은 건드리지 않는다.
--   - klb 스키마가 이미 있으면 첫 줄에서 오류로 멈춘다 (두 번 실행 방지).
--   - 접속 권한(klb_batch 역할)은 003에서 준다. 이 파일만 실행하면 postgres만 접근할 수 있다.
--
-- 실행: Supabase SQL Editor에 이 파일 전체를 붙여 넣고 실행 → 002 → 003 순서
--
-- 확인 (조회만)
--   select table_type, count(*) from information_schema.tables
--    where table_schema = 'klb' group by table_type;
--     → BASE TABLE 22, VIEW 3
--   select count(*) from pg_indexes where schemaname = 'klb';
--     → 0보다 큼 (기본 키·UNIQUE 포함)

begin;

create schema klb;
set local search_path = klb, public, extensions;

create extension if not exists pg_trgm with schema extensions;

-- ---------------------------------------------------------------------
-- 1. 기준 정보
-- ---------------------------------------------------------------------

CREATE TABLE sport (
  sport_code  varchar(10) PRIMARY KEY,               -- SOCCER, BASEBALL, GOLF, ETC
  name_ko     varchar(20) NOT NULL,
  menu_order  smallint                               -- NULL = '기타 종목'으로 묶음
);

CREATE TABLE league (
  league_id   smallserial PRIMARY KEY,
  sport_code  varchar(10) NOT NULL REFERENCES sport,
  code        varchar(20) NOT NULL UNIQUE,           -- LALIGA, BUNDESLIGA, MLB, LPGA ...
  name_ko     varchar(40) NOT NULL,
  country     char(2) NOT NULL,                      -- ISO 3166-1 alpha-2 (국제 대회는 'XX')
  tz          varchar(40) NOT NULL                   -- IANA 시간대 (event_date 판정용)
);

CREATE TABLE club (
  club_id     serial PRIMARY KEY,
  league_id   smallint REFERENCES league,            -- 승강 시 갱신, 투어 종목은 NULL 가능
  name_en     varchar(80) NOT NULL,
  name_ko     varchar(60) NOT NULL,
  aliases     text[] NOT NULL DEFAULT '{}',          -- 매칭 보조: Atleti, Bayern ...
  UNIQUE (league_id, name_en)
);

CREATE TABLE player (
  player_id    serial PRIMARY KEY,
  sport_code   varchar(10) NOT NULL REFERENCES sport,
  slug         varchar(60) NOT NULL UNIQUE,          -- /player/lee-kang-in
  name_ko      varchar(40) NOT NULL,
  name_en      varchar(80) NOT NULL,                 -- 대표 영문 표기
  position     varchar(20),
  origin_tag   varchar(10) NOT NULL DEFAULT 'korean'
               CHECK (origin_tag IN ('korean','heritage')),   -- heritage = 한국계 외국 국적
  source_kind  varchar(10) NOT NULL DEFAULT 'seed'
               CHECK (source_kind IN ('seed','discovered')),
  is_tracked   boolean NOT NULL DEFAULT true,        -- false = 은퇴·귀국 등으로 수집 중단
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);

-- 별칭·표기 사전: 'Kang-in Lee', 'Kangin Lee', 'Lee Kang-in', '이강인', 'イ・ガンイン'
CREATE TABLE player_alias (
  player_id    int NOT NULL REFERENCES player ON DELETE CASCADE,
  alias        varchar(80) NOT NULL,
  lang         char(2),                              -- NULL = 언어 무관
  is_ambiguous boolean NOT NULL DEFAULT false,       -- 단독으로는 판정 불가(흔한 성 등)
  PRIMARY KEY (player_id, alias)
);

-- 소속 이력: 이적·임대·마이너 강등을 기간으로 관리
CREATE TABLE player_club (
  player_id   int NOT NULL REFERENCES player ON DELETE CASCADE,
  club_id     int NOT NULL REFERENCES club,
  kind        varchar(10) NOT NULL DEFAULT 'permanent'
              CHECK (kind IN ('permanent','loan','minor','tour')),
  valid_from  date NOT NULL,
  valid_to    date,                                  -- NULL = 현재 소속
  note        text,
  PRIMARY KEY (player_id, club_id, valid_from),
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

-- ---------------------------------------------------------------------
-- 2. 수집 (newscore 공통 계약 대상: source, feed)
-- ---------------------------------------------------------------------

CREATE TABLE source (
  source_id   serial PRIMARY KEY,
  name        varchar(80) NOT NULL UNIQUE,           -- MLB.com, Marca, kicker ...
  domain      varchar(120) UNIQUE,                   -- Google 뉴스 경유 기사 매체 판정용
  country     char(2) NOT NULL,
  lang        char(2) NOT NULL,                      -- en, es, de, ja, nl, fr, ko ...
  origin      varchar(10) NOT NULL DEFAULT 'foreign'
              CHECK (origin IN ('foreign','kr')),    -- kr = 한국 매체 영문판
  kind        varchar(10) NOT NULL
              CHECK (kind IN ('press','club','league','manual')),
  tier        smallint NOT NULL DEFAULT 3
              CHECK (tier BETWEEN 1 AND 4),          -- 1 공식 2 유력지 3 일반 4 루머성
  homepage    text,
  is_active   boolean NOT NULL DEFAULT true,
  needs_review boolean NOT NULL DEFAULT false        -- 자동 등록된 매체 = 검수 필요
);

CREATE TABLE feed (
  feed_id          serial PRIMARY KEY,
  source_id        int REFERENCES source,            -- Google 뉴스 피드는 NULL (기사별 판정)
  player_id        int REFERENCES player,            -- 선수별 검색 피드면 대상 선수
  league_id        smallint REFERENCES league,       -- 리그 전용 피드면 연결 (수집 주기 판정)
  feed_url         text NOT NULL UNIQUE,
  feed_type        varchar(15) NOT NULL
                   CHECK (feed_type IN ('rss','google_news','keyword','notice_page')),
  lang             char(2),
  memo             text,
  verify_status    varchar(15) NOT NULL DEFAULT 'unverified'
                   CHECK (verify_status IN ('unverified','verified','broken')),
  verified_at      timestamptz,
  fetch_interval   interval NOT NULL DEFAULT '30 minutes',
  etag             text,
  last_modified    text,
  last_fetched_at  timestamptz,
  last_success_at  timestamptz,
  last_http_status smallint,
  fail_count       int NOT NULL DEFAULT 0,
  is_active        boolean NOT NULL DEFAULT false
);

-- 경기 종료가 몰리는 시간대에는 해당 리그 관련 피드를 짧은 주기로 수집
CREATE TABLE league_window (
  league_id      smallint NOT NULL REFERENCES league,
  dow            smallint[] NOT NULL,                -- 적용 요일 (0=일 ... 6=토, KST 기준)
  start_kst      time NOT NULL,
  end_kst        time NOT NULL,                      -- start > end 이면 자정을 넘는 구간
  fetch_interval interval NOT NULL DEFAULT '10 minutes',
  note           text,
  PRIMARY KEY (league_id, start_kst)
);

-- ---------------------------------------------------------------------
-- 3. 콘텐츠
-- ---------------------------------------------------------------------

CREATE TABLE story (
  story_id        bigserial PRIMARY KEY,
  story_type      varchar(10) NOT NULL DEFAULT 'other'
                  CHECK (story_type IN ('match','transfer','injury','interview','other')),
  event_date      date,                              -- 경기·사건의 현지 날짜 (TECH_SPEC 5-2)
  headline_ko     text NOT NULL,                     -- 서비스가 쓴 한국어 제목
  summary_line    varchar(200),                      -- 한국어 한 줄 요약
  is_rumor        boolean NOT NULL DEFAULT false,
  rep_article_id  bigint,                            -- 대표 기사 (FK는 article 생성 후 추가)
  article_count   int NOT NULL DEFAULT 0,
  lang_count      smallint NOT NULL DEFAULT 1,
  first_at        timestamptz NOT NULL,
  last_at         timestamptz NOT NULL,
  status          varchar(10) NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','published','hidden')),
  summarized_at   timestamptz,
  summarized_count int,                              -- 요약 당시 article_count (재생성 판단)
  published_at    timestamptz,                       -- 게시 시각 (일자별 페이지 기준)
  reviewed_by     varchar(40),                       -- 'auto' 또는 운영자 계정
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE article (
  article_id    bigserial PRIMARY KEY,
  source_id     int REFERENCES source,               -- Google 뉴스 경유 시 도메인으로 판정
  feed_id       int NOT NULL REFERENCES feed,
  url           text NOT NULL,                       -- 정규화된 원문 URL
  url_hash      char(64) NOT NULL UNIQUE,            -- sha256(url)
  lang          char(2),
  title         text NOT NULL,                       -- 원문 제목 (화면 노출 가능)
  rss_desc      text,                                -- 처리용, 화면 노출 금지, 30일 후 NULL
  published_at  timestamptz NOT NULL,
  collected_at  timestamptz NOT NULL DEFAULT now(),
  story_id      bigint REFERENCES story ON DELETE SET NULL,
  status        varchar(10) NOT NULL DEFAULT 'new'
                CHECK (status IN ('new','matched','candidate','clustered','excluded'))
);

ALTER TABLE story
  ADD CONSTRAINT story_rep_article_fk
  FOREIGN KEY (rep_article_id) REFERENCES article (article_id) ON DELETE SET NULL;

CREATE TABLE article_player (
  article_id  bigint NOT NULL REFERENCES article ON DELETE CASCADE,
  player_id   int NOT NULL REFERENCES player,
  matched_by  varchar(12) NOT NULL
              CHECK (matched_by IN ('alias','alias+club','llm','manual')),
  PRIMARY KEY (article_id, player_id)
);

CREATE TABLE story_player (
  story_id   bigint NOT NULL REFERENCES story ON DELETE CASCADE,
  player_id  int NOT NULL REFERENCES player,
  PRIMARY KEY (story_id, player_id)
);

CREATE TABLE issue (
  issue_id    serial PRIMARY KEY,
  slug        varchar(80) NOT NULL UNIQUE,           -- /issue/{slug}
  title       text NOT NULL,                         -- 예: 오현규 이적설
  issue_type  varchar(10) NOT NULL DEFAULT 'other'
              CHECK (issue_type IN ('transfer','injury','contract','other')),
  status_line varchar(200),                          -- 현재 상태 한 줄
  is_closed   boolean NOT NULL DEFAULT false,
  started_at  date NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE issue_story (
  issue_id  int NOT NULL REFERENCES issue ON DELETE CASCADE,
  story_id  bigint NOT NULL REFERENCES story ON DELETE CASCADE,
  PRIMARY KEY (issue_id, story_id)
);

CREATE TABLE issue_player (
  issue_id   int NOT NULL REFERENCES issue ON DELETE CASCADE,
  player_id  int NOT NULL REFERENCES player,
  PRIMARY KEY (issue_id, player_id)
);

-- 기사에서 발견한 미등록 한국 선수 후보
CREATE TABLE player_candidate (
  candidate_id     serial PRIMARY KEY,
  name_raw         varchar(80) NOT NULL UNIQUE,      -- 기사에 쓰인 표기 그대로
  lang             char(2),
  hint             text,                             -- 판단 근거 (국적 표현, 소속팀 등)
  first_article_id bigint REFERENCES article ON DELETE SET NULL,
  last_article_id  bigint REFERENCES article ON DELETE SET NULL,
  seen_count       int NOT NULL DEFAULT 1,
  first_seen_at    timestamptz NOT NULL DEFAULT now(),
  last_seen_at     timestamptz NOT NULL DEFAULT now(),
  status           varchar(10) NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending','approved','rejected')),
  player_id        int REFERENCES player,            -- 승인 시 연결
  decided_at       timestamptz
);

CREATE TABLE candidate_article (
  candidate_id int NOT NULL REFERENCES player_candidate ON DELETE CASCADE,
  article_id   bigint NOT NULL REFERENCES article ON DELETE CASCADE,
  PRIMARY KEY (candidate_id, article_id)
);

-- 일자별 누적 페이지 캐시 (/daily/{date}). 원본은 story.published_at
CREATE TABLE daily_page (
  page_date     date PRIMARY KEY,                    -- KST 날짜
  story_ids     bigint[] NOT NULL DEFAULT '{}',
  story_count   int NOT NULL DEFAULT 0,
  refreshed_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 4. 운영 (batch_run은 newscore 공통 계약 대상)
-- ---------------------------------------------------------------------

CREATE TABLE batch_run (
  run_id      bigserial PRIMARY KEY,
  job_name    varchar(30) NOT NULL,                  -- collect / match / cluster / summarize / daily
  feed_id     int REFERENCES feed,
  started_at  timestamptz NOT NULL DEFAULT now(),
  ended_at    timestamptz,
  status      varchar(20) NOT NULL                    -- 2026-12-04: 10 → 20, not_modified 추가 (newscore가 304를 기록)
              CHECK (status IN ('running','success','not_modified','partial','failed','skipped')),
  item_count  int,
  tokens_in   int,
  tokens_out  int,
  error_msg   text
);

-- 카드 분리·합치기, 요약 수정, 선수 승인 등 운영 변경 이력
CREATE TABLE audit_log (
  audit_id    bigserial PRIMARY KEY,
  actor       varchar(40) NOT NULL,                  -- 'auto' 또는 운영자 계정
  action      varchar(30) NOT NULL,                  -- story.merge, story.split, story.edit, candidate.approve ...
  target      varchar(30) NOT NULL,                  -- 'story:123', 'player:45'
  detail      jsonb,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- 매체의 제외 요청 등 수집 차단 목록
CREATE TABLE blocklist (
  domain      varchar(120) PRIMARY KEY,
  reason      text,
  requested_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 5. 인덱스
-- ---------------------------------------------------------------------

CREATE INDEX ix_alias_trgm         ON player_alias USING gin (alias gin_trgm_ops);
CREATE INDEX ix_alias_lower        ON player_alias (lower(alias));
CREATE INDEX ix_player_club_cur    ON player_club (player_id) WHERE valid_to IS NULL;
CREATE INDEX ix_player_club_club   ON player_club (club_id);

CREATE INDEX ix_feed_due           ON feed (is_active, last_fetched_at);
CREATE INDEX ix_feed_league        ON feed (league_id) WHERE league_id IS NOT NULL;

CREATE INDEX ix_article_pub        ON article (published_at DESC);
CREATE INDEX ix_article_status     ON article (status, collected_at);
CREATE INDEX ix_article_story      ON article (story_id);
CREATE INDEX ix_article_feed       ON article (feed_id, collected_at DESC);
CREATE INDEX ix_article_title_trgm ON article USING gin (title gin_trgm_ops);
CREATE INDEX ix_ap_player          ON article_player (player_id, article_id);

CREATE INDEX ix_story_feed         ON story (status, published_at DESC);
CREATE INDEX ix_story_event        ON story (event_date, story_type);
CREATE INDEX ix_story_player       ON story_player (player_id, story_id);

CREATE INDEX ix_candidate_queue    ON player_candidate (status, seen_count DESC);
CREATE INDEX ix_batch_recent       ON batch_run (job_name, started_at DESC);

-- ---------------------------------------------------------------------
-- 6. 편의 뷰
-- ---------------------------------------------------------------------

-- 현재 소속
CREATE VIEW v_player_current AS
SELECT p.player_id, p.slug, p.name_ko, p.name_en, p.sport_code, p.origin_tag,
       c.club_id, c.name_ko AS club_ko, c.name_en AS club_en,
       l.code AS league_code, l.name_ko AS league_ko, pc.kind
  FROM player p
  LEFT JOIN player_club pc ON pc.player_id = p.player_id AND pc.valid_to IS NULL
  LEFT JOIN club c         ON c.club_id = pc.club_id
  LEFT JOIN league l       ON l.league_id = c.league_id;

-- 검수 큐에 올릴 후보 (3회 이상 등장, 미결정)
CREATE VIEW v_candidate_queue AS
SELECT *
  FROM player_candidate
 WHERE status = 'pending' AND seen_count >= 3
 ORDER BY seen_count DESC, last_seen_at DESC;

-- 오늘 LLM 토큰 사용량 (일일 상한 판정용, KST 기준)
CREATE VIEW v_tokens_today AS
SELECT coalesce(sum(tokens_in), 0)  AS tokens_in,
       coalesce(sum(tokens_out), 0) AS tokens_out
  FROM batch_run
 WHERE job_name = 'summarize'
   AND started_at >= (date_trunc('day', now() AT TIME ZONE 'Asia/Seoul') AT TIME ZONE 'Asia/Seoul');

commit;
