-- 마이그레이션 klb 003: 배치 전용 DB 역할 klb_batch (2026-12-05)
--
-- 이유 (TECH_SPEC 10-3, 13장)
--   klb 배치(GitHub Actions)는 klb 스키마만 읽고 쓰는 역할로 접속한다.
--   야구한줄 테이블(public)에는 권한을 주지 않아, klb 배치의 실수가 야구한줄 데이터를 건드리지 못하게 한다.
--
-- 변경 내용
--   - 역할 klb_batch 생성 (이 파일에서는 로그인 불가 상태로 만든다)
--   - klb 스키마 사용 + 모든 테이블·뷰 SELECT/INSERT/UPDATE/DELETE + 시퀀스 사용
--     (DELETE는 보관 규칙: excluded 기사 14일, batch_run 90일 삭제 — TECH_SPEC 12장)
--   - 테이블 생성·변경(DDL) 권한은 주지 않는다. 스키마 변경은 지금처럼 마이그레이션으로만 한다.
--   - 앞으로 postgres가 klb에 만드는 테이블·시퀀스에도 같은 권한이 자동으로 붙는다 (default privileges)
--
-- 실행 순서 (비밀번호는 Git·코드·대화에 남기지 않는다)
--   1. 이 파일 전체를 SQL Editor에서 실행 (001·002 다음)
--   2. 비밀번호를 정해 아래 한 줄만 따로 실행하고, 실행 후 편집기 내용과 저장된 스니펫을 지운다
--        alter role klb_batch with login password '<비밀번호>';
--      비밀번호는 비밀번호 관리자 등에 보관 → 6회차에 .env와 GitHub Secret KLB_DATABASE_URL에 넣는다
--   3. 접속 문자열 형식 (풀러, 6회차에 확인): 사용자 이름이 'klb_batch.<프로젝트 ref>'
--        postgresql://klb_batch.<프로젝트 ref>:<비밀번호>@<풀러 호스트>:<포트>/postgres
--      호스트·포트는 Supabase 대시보드 Connect 화면의 야구한줄 DATABASE_URL과 같은 값을 쓴다.
--
-- 확인 (조회만)
--   select rolname, rolcanlogin from pg_roles where rolname = 'klb_batch';
--     → 1단계 실행 직후 false, 2단계 후 true
--   select table_name, string_agg(privilege_type, ',' order by privilege_type) as privs
--     from information_schema.role_table_grants
--    where grantee = 'klb_batch' group by table_name order by table_name;
--     → klb 테이블·뷰 25개, 각각 DELETE,INSERT,SELECT,UPDATE
--   select has_table_privilege('klb_batch', 'public.article', 'select');
--     → false (야구한줄 테이블은 못 읽음)
--
-- 되돌리기 (필요할 때만, 사용자가 직접)
--   drop owned by klb_batch; drop role klb_batch;

begin;

-- 같은 이름의 역할이 이미 있으면 만들지 않고 권한만 다시 준다 (다시 실행해도 안전)
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'klb_batch') then
    create role klb_batch nologin;
  end if;
end
$$;

grant usage on schema klb to klb_batch;
grant select, insert, update, delete on all tables in schema klb to klb_batch;
grant usage, select on all sequences in schema klb to klb_batch;

alter default privileges for role postgres in schema klb
  grant select, insert, update, delete on tables to klb_batch;
alter default privileges for role postgres in schema klb
  grant usage, select on sequences to klb_batch;

commit;
