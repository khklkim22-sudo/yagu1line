-- 야구한줄: 묶기 결과를 모두 지우고 기사를 '묶이지 않음'으로 되돌린다 (2026-12-05 8회차, 한 번만 실행)
--
-- 왜: 12/5 첫 묶기(batch_run 407·473, 320건)는 6·7회차 규칙(사슬 방지·사건 수명·사건 합치기) 전의 결과라
--     새 규칙으로 처음부터 다시 묶기로 했다 (사용자 결정 2026-12-05). 아직 공개된 사건이 없다.
-- 누가: 사용자가 Supabase SQL Editor에서 직접 실행한다 (Claude는 실행하지 않는다).
-- 다음: 적용 뒤 apps/yagu/batch에서 `python -m processor cluster` (사용자 확인 후).
--
-- ■ 실행 전 확인 — 아래 세 값이 모두 0이어야 한다. 하나라도 0이 아니면 실행하지 않는다.
--   select (select count(*) from issue_story)                       as issue_story,      -- 이슈 연결
--          (select count(*) from story_player)                      as story_player,     -- 선수 연결
--          (select count(*) from story where status <> 'draft')     as not_draft;        -- 공개·숨김·합쳐진 사건
--
-- ■ 1) 시험 실행: 아래 블록을 그대로 실행 → 건수 확인 → rollback으로 되돌려진다
-- ■ 2) 적용: 건수가 맞으면 마지막 rollback; 을 commit; 으로 바꿔 한 번 더 실행
--   12/5 21시 기준 예상 건수: article UPDATE 320, story_team DELETE 127, story DELETE 183,
--   마지막 select는 new 597 (+그 사이 수집된 기사), clustered 0

begin;

update article set story_id = null, status = 'new'
 where status = 'clustered';

delete from story_team;

delete from story;

select status, count(*) from article group by status order by status;
select count(*) as story_left from story;          -- 0

rollback;
