-- 마이그레이션 yagu 012: 웹 화면 전용 읽기 역할 yagu_web (2026-12-06, 3단계 1회차)
--
-- 이유
--   야구한줄 웹(apps/yagu/web, Next.js)은 사건 카드를 읽기만 한다. 배치용 postgres 계정 대신
--   읽기만 되는 역할로 접속해, 웹 코드의 실수가 데이터를 바꾸지 못하게 한다 (klb 003 klb_batch와 같은 방식).
--   article.rss_desc(처리용, 화면 노출 금지)는 컬럼 권한에서 빼서 웹이 아예 읽을 수 없게 한다 (저작권 원칙 5).
--
-- 변경 내용
--   - 역할 yagu_web 생성 (이 파일에서는 로그인 불가 상태로 만든다)
--   - SELECT만: story, story_team, team, source 전체 컬럼 / article은 rss_desc·url_hash·feed_id·collected_at을 뺀 컬럼
--     INSERT·UPDATE·DELETE·DDL 권한은 주지 않는다. batch_run·feed·player·issue 등은 읽지 못한다.
--   - RLS 정책: public 테이블은 모두 RLS가 켜져 있고 정책이 0개다 (12/6 확인). 배치(postgres)는 RLS를 무시하지만
--     yagu_web은 정책이 없으면 0행을 본다 → 이 역할에만 적용되는 읽기 정책을 5개 테이블에 둔다.
--     story 정책은 지금 draft도 보이게 using (true)다 (로컬 개발 단계, 게시 흐름 없음).
--     **공개 배포 전에 status = 'published'만 보이도록 새 마이그레이션으로 바꾼다.**
--   - 화면 규칙(merged 사건 제외, 해외야구만 붙은 사건 제외)은 웹 조회 SQL(apps/yagu/web/lib/stories.ts)에서 지킨다.
--
-- 실행 순서 (비밀번호는 Git·코드·대화에 남기지 않는다)
--   0. 시험: 아래 '실행 전 시험' 블록을 선택해 실행 → 오류 없이 끝나고 되돌려지는지 확인
--   1. 이 파일 본문(begin ~ commit)을 SQL Editor에서 실행
--   2. 비밀번호를 정해 아래 한 줄만 따로 실행하고, 실행 후 편집기 내용과 저장된 스니펫을 지운다
--        alter role yagu_web with login password '<비밀번호>';
--   3. 저장소 최상위 .env에 추가 (호스트·포트는 DATABASE_URL과 같다. 사용자 이름이 'yagu_web.<프로젝트 ref>')
--        YAGU_WEB_DATABASE_URL=postgresql://yagu_web.<프로젝트 ref>:<비밀번호>@<풀러 호스트>:<포트>/postgres
--
-- 실행 전 시험 (이 블록만 선택해 실행, 마지막 rollback으로 아무것도 남지 않는다)
--   begin;
--   create role yagu_web nologin;
--   grant usage on schema public to yagu_web;
--   grant select on story, story_team, team, source to yagu_web;
--   grant select (article_id, source_id, url, title, published_at, story_id, status) on article to yagu_web;
--   create policy yagu_web_read on story for select to yagu_web using (true);
--   select has_column_privilege('yagu_web', 'public.article', 'rss_desc', 'select') as rss_desc_읽기,   -- false
--          has_column_privilege('yagu_web', 'public.article', 'title', 'select')    as title_읽기,      -- true
--          has_table_privilege('yagu_web', 'public.story', 'update')                as story_수정;      -- false
--   rollback;
--
-- 적용 후 확인 (조회만)
--   select rolname, rolcanlogin from pg_roles where rolname = 'yagu_web';          -- 1행 (비밀번호 설정 전 false, 후 true)
--   select has_column_privilege('yagu_web', 'public.article', 'rss_desc', 'select') as rss_desc_읽기,   -- false
--          has_table_privilege('yagu_web', 'public.batch_run', 'select')             as batch_run_읽기,  -- false
--          has_table_privilege('yagu_web', 'public.story', 'insert')                 as story_쓰기;      -- false
--   select tablename, policyname, roles, cmd from pg_policies
--    where schemaname = 'public' and policyname = 'yagu_web_read' order by 1;     -- 5행 (SELECT, {yagu_web})
--
-- 되돌리기 (필요할 때만, 사용자가 직접)
--   drop policy yagu_web_read on story; drop policy yagu_web_read on story_team; drop policy yagu_web_read on team;
--   drop policy yagu_web_read on source; drop policy yagu_web_read on article;
--   drop owned by yagu_web; drop role yagu_web;

begin;

-- 같은 이름의 역할이 이미 있으면 만들지 않는다
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'yagu_web') then
    create role yagu_web nologin;
  end if;
end
$$;

grant usage on schema public to yagu_web;

-- 사건 카드에 필요한 테이블만 읽기
grant select on story, story_team, team, source to yagu_web;

-- article: 화면에 쓰는 컬럼만 (rss_desc 제외 — 처리용, 화면 노출 금지)
grant select (article_id, source_id, url, title, published_at, story_id, status) on article to yagu_web;

-- RLS 읽기 정책 (yagu_web에만 적용). story는 공개 배포 전에 published만 보이도록 바꾼다
create policy yagu_web_read on story      for select to yagu_web using (true);
create policy yagu_web_read on story_team for select to yagu_web using (true);
create policy yagu_web_read on team       for select to yagu_web using (true);
create policy yagu_web_read on source     for select to yagu_web using (true);
create policy yagu_web_read on article    for select to yagu_web using (true);

commit;
