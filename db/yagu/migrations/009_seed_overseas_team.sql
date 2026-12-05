-- 마이그레이션 yagu 009: 해외야구 표시용 가짜 구단 행 (2026-12-05, 데이터만 추가, 스키마 변경 없음)
--
-- 2단계 4회차 "묶기". PRD 9장 결정(해외야구 = 태그로 보관만)의 저장 방법으로
-- 사용자가 '가짜 구단 행'을 골랐다 (2026-12-05). 해외야구 사건은 story_team에 team_id 99로 연결한다.
-- 묶기 코드는 code 'OVERSEAS'로 찾는다 (apps/yagu/batch/processor/cluster.py OVERSEAS).
-- 구단 목록을 보여 주는 화면·쿼리는 team_id 99를 빼고 읽어야 한다 (예: where team_id <> 99).
--
-- 컬럼 길이: code varchar(10) — 'OVERSEAS' 8자 / name_ko varchar(30) — '해외야구' 4자 / short_name varchar(10) — '해외' 2자
--
-- 실행 전 시험 (SQL Editor에서 이 블록만 선택해 실행 → 11행이 보이고 되돌려지는지 확인)
--   begin;
--   insert into team (team_id, code, name_ko, short_name) values (99, 'OVERSEAS', '해외야구', '해외')
--   on conflict (team_id) do nothing;
--   select * from team order by team_id;
--   rollback;
--
-- 적용 후 확인
--   select team_id, code, name_ko, short_name from team order by team_id;   -- 11행 (마지막이 99 OVERSEAS)
--
-- 되돌리기 (story_team에 99가 아직 없을 때만): 사용자가 직접 판단해서 실행
--   delete from team where team_id = 99;

INSERT INTO team (team_id, code, name_ko, short_name) VALUES
  (99, 'OVERSEAS', '해외야구', '해외')
ON CONFLICT (team_id) DO NOTHING;
