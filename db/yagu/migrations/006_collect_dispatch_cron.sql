-- 마이그레이션 006: 수집 워크플로를 DB 예약 작업으로 실행 요청 (2026-12-04)
--
-- 이유
--   GitHub Actions의 schedule이 거의 실행되지 않는다. 12/3 12:59 UTC cron 등록 후 약 31시간 동안
--   예정 120회 이상 중 1회만 실행됨 (저장소·워크플로 설정 정상, 같은 기간 GitHub 장애는 1.5시간뿐).
--   그래서 Supabase의 pg_cron이 15분마다 GitHub API(workflow_dispatch)로 collect 워크플로를 실행시킨다.
--   수집 코드와 워크플로는 그대로이고, "언제 실행할지"만 DB가 맡는다.
--   (workflow_dispatch 실행은 '60일 동안 커밋이 없으면 스케줄 중지' 규칙에도 걸리지 않는다)
--
-- 변경 내용 (public 테이블은 건드리지 않음)
--   - 확장 pg_cron (schema pg_catalog, 작업 정보는 cron 스키마), pg_net (schema extensions, 함수는 net 스키마)
--   - 예약 작업 'yagu-collect-dispatch' 하나: 매시 7·22·37·52분(UTC, 워크플로의 기존 cron과 같은 시각)
--
-- 실행 전에 할 일 (이 파일에는 토큰을 넣지 않는다. 토큰은 Git·코드·대화에 남기지 않는다)
--   1. GitHub Fine-grained personal access token 만들기
--      - Repository access: Only select repositories → yagu1line
--      - Repository permissions: Actions → Read and write (그 외 없음)
--      - Expiration: 1년 이내, 만료 전에 교체 (교체 방법은 맨 아래)
--   2. Supabase SQL Editor에서 이 줄만 따로 실행 (<토큰> 자리에 붙여 넣기, 실행 후 편집기 내용 지우기)
--        select vault.create_secret('<토큰>', 'github_dispatch_token', 'yagu1line collect workflow_dispatch');
--   3. 이 파일 전체를 SQL Editor에서 실행
--
-- 확인 (다음 예정 시각이 지난 뒤, 조회만)
--   select jobid, jobname, schedule, active from cron.job;
--   select status, return_message, start_time from cron.job_run_details order by start_time desc limit 5;
--   select status_code, left(content, 200) as content, created from net._http_response order by created desc limit 5;
--     → status_code 204 = GitHub가 실행 요청을 받음. Actions 탭에 event 'workflow_dispatch' 실행이 생긴다.
--     → 401/403 = 토큰 문제 (권한·만료), 404 = 저장소·워크플로 경로 또는 토큰의 저장소 선택 문제
--   (net._http_response는 pg_net이 약 6시간만 보관한다)
--
-- 되돌리기
--   select cron.unschedule('yagu-collect-dispatch');          -- 예약 작업만 중지 (확장은 남겨도 무방)
--
-- 토큰 교체
--   select vault.update_secret(
--            (select id from vault.secrets where name = 'github_dispatch_token'), '<새 토큰>');


-- 0) 토큰이 Vault에 없으면 여기서 멈춘다 (실행 전에 할 일 2번)
do $$
begin
  if not exists (select 1 from vault.secrets where name = 'github_dispatch_token') then
    raise exception 'Vault에 github_dispatch_token이 없습니다. 파일 위쪽 "실행 전에 할 일" 2번을 먼저 하세요.';
  end if;
end
$$;

-- 1) 확장 (Supabase 안내 방식)
create extension if not exists pg_cron with schema pg_catalog;
grant usage on schema cron to postgres;
grant all privileges on all tables in schema cron to postgres;

create extension if not exists pg_net with schema extensions;

-- 2) 예약 작업: 같은 이름이 있으면 내용만 바뀐다 (다시 실행해도 안전)
--    시각은 UTC 기준. inputs를 넘기지 않으므로 dry_run=false(실제 수집), feed_id 없음(수집 간격이 지난 활성 피드 전체).
select cron.schedule(
  'yagu-collect-dispatch',
  '7,22,37,52 * * * *',
  $job$
  select net.http_post(
    url := 'https://api.github.com/repos/khklkim22-sudo/yagu1line/actions/workflows/collect.yml/dispatches',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret
                                       from vault.decrypted_secrets
                                      where name = 'github_dispatch_token'),
      'Accept', 'application/vnd.github+json',
      'X-GitHub-Api-Version', '2022-11-28',
      'User-Agent', 'yagu1line-dispatch'
    ),
    body := jsonb_build_object('ref', 'main'),
    timeout_milliseconds := 10000
  );
  $job$
);
