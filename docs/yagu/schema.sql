-- 야구한줄 DB 스키마 (PostgreSQL) — 기준일 2026-12-03
-- ※ 처음 설계한 원본이다. 이후 변경(003 CHECK, 004 status 길이 등)을 포함한 최신 상태는 db/yagu/migrations/ 참고.

-- 기준 정보
CREATE TABLE team (
  team_id     smallint PRIMARY KEY,
  code        varchar(10) NOT NULL UNIQUE,   -- LG, DOOSAN ...
  name_ko     varchar(30) NOT NULL,
  short_name  varchar(10) NOT NULL
);

CREATE TABLE player (
  player_id   bigserial PRIMARY KEY,
  team_id     smallint REFERENCES team,      -- 이적 시 갱신
  name_ko     varchar(30) NOT NULL,
  aliases     text[],                        -- 별명·영문 표기 (태깅 사전)
  position    varchar(10),
  is_active   boolean NOT NULL DEFAULT true
);

-- 수집: 매체(source) 1 : N 피드 주소(feed)
CREATE TABLE source (
  source_id   serial PRIMARY KEY,
  name        varchar(50) NOT NULL UNIQUE,   -- 스포츠조선, 마이데일리 ...
  kind        varchar(10) NOT NULL CHECK (kind IN ('press','club','manual')),
  homepage    text,
  is_active   boolean NOT NULL DEFAULT true
);

CREATE TABLE feed (
  feed_id          serial PRIMARY KEY,
  source_id        int NOT NULL REFERENCES source,
  feed_url         text NOT NULL UNIQUE,
  feed_type        varchar(15) NOT NULL
                   CHECK (feed_type IN ('rss','google_news','notice_page')),
  needs_filter     boolean NOT NULL DEFAULT false,  -- 스포츠 전체 피드면 야구 기사 필터
  verify_status    varchar(15) NOT NULL DEFAULT 'unverified'
                   CHECK (verify_status IN ('unverified','verified','broken')),
  verified_at      timestamptz,                     -- 사람이 마지막으로 확인한 날짜
  fetch_interval   interval NOT NULL DEFAULT '15 minutes',
  etag             text,                            -- 조건부 요청(If-None-Match)
  last_modified    text,                            -- 조건부 요청(If-Modified-Since)
  last_success_at  timestamptz,
  last_http_status smallint,
  fail_count       int NOT NULL DEFAULT 0,          -- 연속 실패 시 알림
  is_active        boolean NOT NULL DEFAULT false
);

-- 콘텐츠
CREATE TABLE story (
  story_id        bigserial PRIMARY KEY,
  headline        text NOT NULL,              -- 대표 제목
  summary_line    varchar(200),               -- 팬 친화적 한 줄 요약
  rep_article_id  bigint,                     -- 대표 기사
  article_count   int NOT NULL DEFAULT 0,
  first_at        timestamptz NOT NULL,
  last_at         timestamptz NOT NULL,
  status          varchar(10) NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','published','hidden')),
  summarized_at   timestamptz
);

CREATE TABLE article (
  article_id    bigserial PRIMARY KEY,
  source_id     int NOT NULL REFERENCES source,  -- 매체 (조회 편의용)
  feed_id       int NOT NULL REFERENCES feed,    -- 수집 경로
  url           text NOT NULL,
  url_hash      char(64) NOT NULL UNIQUE,        -- 정규화 URL의 sha256
  title         text NOT NULL,
  rss_desc      text,                            -- 처리용, 화면 노출 금지
  published_at  timestamptz NOT NULL,
  collected_at  timestamptz NOT NULL DEFAULT now(),
  story_id      bigint REFERENCES story,
  status        varchar(10) NOT NULL DEFAULT 'new'
                CHECK (status IN ('new','clustered','excluded'))
);

CREATE TABLE issue (
  issue_id    serial PRIMARY KEY,
  slug        varchar(80) NOT NULL UNIQUE,   -- /issue/{slug}
  title       text NOT NULL,
  status_line varchar(200),                  -- 현재 상태 한 줄
  is_closed   boolean NOT NULL DEFAULT false,
  started_at  date NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE issue_story  (issue_id int REFERENCES issue, story_id bigint REFERENCES story,
                           PRIMARY KEY (issue_id, story_id));
CREATE TABLE story_team   (story_id bigint REFERENCES story, team_id smallint REFERENCES team,
                           PRIMARY KEY (story_id, team_id));
CREATE TABLE story_player (story_id bigint REFERENCES story, player_id bigint REFERENCES player,
                           PRIMARY KEY (story_id, player_id));

CREATE TABLE offfield_item (
  item_id     bigserial PRIMARY KEY,
  team_id     smallint REFERENCES team,       -- NULL = 리그 전체
  category    varchar(10) NOT NULL CHECK (category IN ('ticket','goods','event','notice')),
  title       text NOT NULL,
  starts_at   timestamptz,                    -- 티켓 오픈·이벤트 시작
  ends_at     timestamptz,
  link_url    text NOT NULL,
  source_id   int REFERENCES source,          -- 수동 등록은 kind='manual'
  is_visible  boolean NOT NULL DEFAULT true
);

-- 운영
CREATE TABLE batch_run (
  run_id      bigserial PRIMARY KEY,
  job_name    varchar(30) NOT NULL,           -- collect / cluster / summarize
  feed_id     int REFERENCES feed,            -- 수집 작업이면 대상 피드
  started_at  timestamptz NOT NULL DEFAULT now(),
  ended_at    timestamptz,
  status      varchar(10) NOT NULL,
  item_count  int,
  tokens_in   int,                            -- API 사용량 추적
  tokens_out  int,
  error_msg   text
);

-- 주요 인덱스
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX ix_article_title_trgm ON article USING gin (title gin_trgm_ops);
CREATE INDEX ix_article_pub        ON article (published_at DESC);
CREATE INDEX ix_article_story      ON article (story_id);
CREATE INDEX ix_article_feed       ON article (feed_id, collected_at DESC);
CREATE INDEX ix_feed_due           ON feed (is_active, last_success_at);
CREATE INDEX ix_story_feed         ON story (status, last_at DESC);
CREATE INDEX ix_story_team_team    ON story_team (team_id, story_id);
CREATE INDEX ix_offfield_team      ON offfield_item (team_id, starts_at);
