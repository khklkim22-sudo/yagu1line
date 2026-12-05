-- 마이그레이션 klb 005: klb 수집 워크플로를 10분마다 실행 요청 (2026-12-05)
--
-- 이유 (TECH_SPEC 11-1)
--   GitHub schedule은 거의 실행되지 않는다 (야구한줄 db/yagu/migrations/006 참고).
--   야구한줄과 같은 방식으로 Supabase pg_cron이 GitHub API(workflow_dispatch)로
--   klb 전용 워크플로(.github/workflows/klb-collect.yml)를 실행시킨다.
--   피드별 실제 주기(10분/30분)는 수집기가 정한다 → 할 일이 없으면 바로 끝난다.
--
-- 변경 내용 (klb·public 테이블은 건드리지 않음)
--   - 예약 작업 'klb-collect-dispatch' 하나: 매시 4·14·24·34·44·54분 (UTC). 야구한줄(7·22·37·52분)과 겹치는 분 없음.
--   - 확장 pg_cron·pg_net은 야구한줄 006에서 이미 설치했다.
--   - 토큰은 Vault의 기존 'github_dispatch_token'을 그대로 쓴다 (같은 저장소, Actions 쓰기 권한). 새 토큰 없음.
--
-- 실행 전에 할 일 (순서 중요)
--   1. klb-collect.yml이 main에 push되어 있어야 한다 (없으면 404)
--   2. GitHub 저장소 Settings > Secrets and variables > Actions에 KLB_DATABASE_URL 추가 (.env와 같은 값)
--   3. 시험 실행 (dry-run 1회, 아래 '수동 실행'에서 dry_run = true) → Actions 탭에서 klb-collect 성공 확인
--   4. 004(피드 활성화) 적용
--   5. 이 파일 전체를 SQL Editor에서 실행
--
-- 확인 (조회만, 다음 예정 시각이 지난 뒤)
--   select jobid, jobname, schedule, active from cron.job order by jobid;
--     → yagu-collect-dispatch, klb-collect-dispatch 두 개
--   select status_code, left(content, 200) as content, created from net._http_response order by created desc limit 5;
--     → 204 = GitHub가 실행 요청을 받음. Actions 탭에 klb-collect 실행이 생긴다.
--     → 404 = 워크플로가 main에 없음, 401/403 = 토큰 문제
--
-- 수동 실행 (필요할 때만, 이 줄만 따로 실행. 화면의 Run workflow 버튼은 실행이 안 생긴 이력이 있다)
--   select net.http_post(
--     url := 'https://api.github.com/repos/khklkim22-sudo/yagu1line/actions/workflows/klb-collect.yml/dispatches',
--     headers := jsonb_build_object(
--       'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'github_dispatch_token'),
--       'Accept', 'application/vnd.github+json',
--       'X-GitHub-Api-Version', '2022-11-28',
--       'User-Agent', 'klb-dispatch'),
--     body := jsonb_build_object('ref', 'main', 'inputs', jsonb_build_object('dry_run', 'true')),
--     timeout_milliseconds := 10000);
--   → dry_run을 'false'로 바꾸면 실제 수집. 'feed_id', '27'을 inputs에 넣으면 그 피드만.
--
-- 되돌리기
--   select cron.unschedule('klb-collect-dispatch');   -- 예약 작업만 중지 (야구한줄 작업은 그대로)


-- 0) 토큰이 Vault에 없으면 여기서 멈춘다
do $$
begin
  if not exists (select 1 from vault.secrets where name = 'github_dispatch_token') then
    raise exception 'Vault에 github_dispatch_token이 없습니다. 야구한줄 006의 "실행 전에 할 일"을 확인하세요.';
  end if;
end
$$;

-- 1) 예약 작업: 같은 이름이 있으면 내용만 바뀐다 (다시 실행해도 안전)
--    inputs를 넘기지 않으므로 dry_run=false(실제 수집), feed_id 없음(수집할 때가 된 활성 피드 전체).
select cron.schedule(
  'klb-collect-dispatch',
  '4,14,24,34,44,54 * * * *',
  $job$
  select net.http_post(
    url := 'https://api.github.com/repos/khklkim22-sudo/yagu1line/actions/workflows/klb-collect.yml/dispatches',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret
                                       from vault.decrypted_secrets
                                      where name = 'github_dispatch_token'),
      'Accept', 'application/vnd.github+json',
      'X-GitHub-Api-Version', '2022-11-28',
      'User-Agent', 'klb-dispatch'
    ),
    body := jsonb_build_object('ref', 'main'),
    timeout_milliseconds := 10000
  );
  $job$
);
