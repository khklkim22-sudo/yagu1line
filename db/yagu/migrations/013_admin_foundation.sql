-- 마이그레이션 yagu 013: 관리자 화면 기반 (2026-12-06, 관리자 1회차)
--
-- 설계: docs/yagu/ADMIN_DESIGN.md (D2 쓰기 역할, D3 게시, D4 이력, D5 배치 충돌 방지 — 12/6 결정)
--
-- 변경 내용
--   1. story 컬럼 3개 (기존 행·배치 동작에 영향 없음: NULL 허용 또는 기본값)
--      - published_at  timestamptz  게시 시각 (게시 후 5분 반영 측정, 게시 순 정렬)
--      - reviewed_at   timestamptz  관리자가 검수·편집한 시각. 배치 자동 합치기에서 뺄 기준 (D5, 배치 코드는 관리자 2회차)
--      - summary_by    varchar(5) NOT NULL DEFAULT 'auto', CHECK ('auto','admin')  관리자가 고친 요약 보호 (D5)
--        컬럼 길이: 'auto' 4자, 'admin' 5자 ≤ varchar(5)
--   2. audit_log 테이블 (D4): 게시·숨김·요약 수정·분리·합치기 이력. action 최장 'edit_summary' 12자 ≤ varchar(20)
--      Supabase는 public의 새 테이블에 anon·authenticated 권한을 자동으로 준다 (pg_default_acl, 12/6 확인)
--      → RLS를 켜고 그 권한을 회수한다 (공개 키로는 읽을 수도 쓸 수도 없게).
--   3. 역할 yagu_admin (D2): 관리자 서버 코드 전용. DELETE 권한 없음, article.rss_desc 읽기 없음.
--      읽기: story·story_team·team·source·audit_log, article(화면용 컬럼), feed·batch_run(2차 현황 화면용)
--      쓰기: story INSERT·UPDATE(분리·게시·요약 수정), article UPDATE(story_id만, 분리·합치기), story_team INSERT, audit_log INSERT
--      RLS 정책은 이 역할에만 적용 (yagu_web 012와 같은 방식)
--
-- 실행 순서 (비밀번호는 Git·코드·대화에 남기지 않는다)
--   0. 시험: 아래 '실행 전 시험' 블록을 선택해 실행 → 오류 없이 끝나고 되돌려지는지 확인
--   1. 이 파일 본문(begin ~ commit)만 선택해 SQL Editor에서 실행 (012 때처럼 주석 블록만 실행하지 않도록 주의)
--   2. 비밀번호를 정해 아래 한 줄만 따로 실행하고, 실행 후 편집기 내용과 저장된 스니펫을 지운다
--        alter role yagu_admin with login password '<비밀번호>';
--   3. 저장소 최상위 .env에 추가 (호스트·포트는 DATABASE_URL과 같다. 사용자 이름이 'yagu_admin.<프로젝트 ref>')
--        YAGU_ADMIN_DATABASE_URL=postgresql://yagu_admin.<프로젝트 ref>:<비밀번호>@<풀러 호스트>:<포트>/postgres
--
-- 실행 전 시험 (이 블록만 선택해 실행, 마지막 rollback으로 아무것도 남지 않는다)
--   begin;
--   alter table story add column summary_by varchar(5) not null default 'auto'
--     constraint story_summary_by_check check (summary_by in ('auto', 'admin'));
--   create table audit_log (log_id bigserial primary key, at timestamptz not null default now(),
--     actor varchar(254) not null, action varchar(20) not null, story_id bigint, detail jsonb);
--   create role yagu_admin nologin;
--   grant select on story to yagu_admin;
--   select count(*) filter (where summary_by = 'auto') as auto_요약, count(*) as 전체 from story;   -- 두 값이 같다
--   select has_table_privilege('yagu_admin', 'public.story', 'delete') as story_삭제;            -- false
--   rollback;
--
-- 적용 후 확인 (조회만)
--   select column_name, data_type, character_maximum_length, column_default from information_schema.columns
--    where table_schema = 'public' and table_name = 'story'
--      and column_name in ('published_at', 'reviewed_at', 'summary_by') order by 1;               -- 3행
--   select rolname, rolcanlogin from pg_roles where rolname = 'yagu_admin';                       -- 1행 (비밀번호 설정 후 true)
--   select has_table_privilege('yagu_admin', 'public.story', 'delete')            as story_삭제,      -- false
--          has_column_privilege('yagu_admin', 'public.article', 'rss_desc', 'select') as rss_desc_읽기, -- false
--          has_column_privilege('yagu_admin', 'public.article', 'title', 'update') as 제목_수정,       -- false
--          has_column_privilege('yagu_admin', 'public.article', 'story_id', 'update') as 소속_수정,    -- true
--          has_table_privilege('yagu_admin', 'public.batch_run', 'insert')         as batch_run_쓰기,  -- false
--          has_table_privilege('anon', 'public.audit_log', 'select')               as anon_이력읽기;   -- false
--   select tablename, cmd from pg_policies
--    where schemaname = 'public' and policyname like 'yagu_admin_%' order by 1, 2;              -- 13행
--
-- 되돌리기 (관리자 화면을 쓰기 전에만, 사용자가 직접 판단)
--   drop policy ... (pg_policies에서 yagu_admin_% 이름 확인 후 하나씩); drop owned by yagu_admin; drop role yagu_admin;
--   drop table audit_log;
--   alter table story drop column summary_by, drop column reviewed_at, drop column published_at;

begin;

-- 1. story 컬럼
alter table story add column published_at timestamptz;   -- 게시 시각
alter table story add column reviewed_at  timestamptz;   -- 관리자 검수·편집 시각 (배치 자동 합치기 제외 기준)
alter table story add column summary_by   varchar(5) not null default 'auto'
  constraint story_summary_by_check check (summary_by in ('auto', 'admin'));   -- 요약 작성 주체

-- 2. 조작 이력
create table audit_log (
  log_id    bigserial primary key,
  at        timestamptz not null default now(),
  actor     varchar(254) not null,                 -- 관리자 이메일
  action    varchar(20)  not null
            constraint audit_log_action_check
            check (action in ('publish', 'hide', 'unpublish', 'edit_summary', 'set_rep', 'split', 'merge')),
  story_id  bigint references story (story_id),    -- 대상 사건 (분리·합치기는 기준 사건)
  detail    jsonb                                  -- 조작 전후 값 (되돌리기용)
);
create index audit_log_story_idx on audit_log (story_id, at desc);

alter table audit_log enable row level security;
revoke all on audit_log from anon, authenticated;
revoke all on sequence audit_log_log_id_seq from anon, authenticated;

-- 3. 관리자 쓰기 역할 (같은 이름이 있으면 만들지 않는다)
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'yagu_admin') then
    create role yagu_admin nologin;
  end if;
end
$$;

grant usage on schema public to yagu_admin;

grant select on story, story_team, team, source, audit_log, feed, batch_run to yagu_admin;
grant select (article_id, source_id, url, title, published_at, story_id, status) on article to yagu_admin;  -- rss_desc 제외

grant insert, update on story to yagu_admin;
grant update (story_id) on article to yagu_admin;
grant insert on story_team, audit_log to yagu_admin;
grant usage on sequence story_story_id_seq, audit_log_log_id_seq to yagu_admin;

-- RLS 정책 (yagu_admin에만 적용)
create policy yagu_admin_select on story      for select to yagu_admin using (true);
create policy yagu_admin_insert on story      for insert to yagu_admin with check (true);
create policy yagu_admin_update on story      for update to yagu_admin using (true) with check (true);
create policy yagu_admin_select on article    for select to yagu_admin using (true);
create policy yagu_admin_update on article    for update to yagu_admin using (true) with check (true);
create policy yagu_admin_select on story_team for select to yagu_admin using (true);
create policy yagu_admin_insert on story_team for insert to yagu_admin with check (true);
create policy yagu_admin_select on team       for select to yagu_admin using (true);
create policy yagu_admin_select on source     for select to yagu_admin using (true);
create policy yagu_admin_select on feed       for select to yagu_admin using (true);
create policy yagu_admin_select on batch_run  for select to yagu_admin using (true);
create policy yagu_admin_select on audit_log  for select to yagu_admin using (true);
create policy yagu_admin_insert on audit_log  for insert to yagu_admin with check (true);

commit;
