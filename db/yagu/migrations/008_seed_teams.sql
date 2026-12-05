-- 마이그레이션 yagu 008: KBO 10개 구단 (2026-12-05, 데이터만 추가, 스키마 변경 없음)
--
-- 2단계(묶기·요약) 1회차 "구단 기초". 구단 태그(story_team)가 참조할 team 행을 넣는다.
-- 별칭(LG·엘지·트윈스 등)은 테이블이 아니라 apps/yagu/batch/config/team_aliases.yaml에 둔다.
-- code는 team_aliases.yaml의 키와 같아야 한다 (tests/test_tagging.py가 확인).
--
-- 컬럼 길이: code varchar(10) — 가장 긴 'SAMSUNG' 7자 / name_ko varchar(30) / short_name varchar(10)
-- 해외야구는 PRD 9장 결정(2026-12-05: 태그로 보관만)에 따라 태깅 결과로만 구분한다.
-- 저장 방법(가짜 구단 행 / 별도 컬럼)은 묶기 구현(4회차) 때 정한다 → 여기서는 KBO 10개만 넣는다.
--
-- 실행 전 시험 (SQL Editor에서 이 블록만 선택해 실행 → 10행이 보이고 되돌려지는지 확인)
--   begin;
--   insert into team (team_id, code, name_ko, short_name) values
--     (1,'LG','LG 트윈스','LG'),(2,'DOOSAN','두산 베어스','두산'),(3,'KIWOOM','키움 히어로즈','키움'),
--     (4,'HANWHA','한화 이글스','한화'),(5,'LOTTE','롯데 자이언츠','롯데'),(6,'SAMSUNG','삼성 라이온즈','삼성'),
--     (7,'KIA','KIA 타이거즈','KIA'),(8,'KT','KT 위즈','KT'),(9,'NC','NC 다이노스','NC'),(10,'SSG','SSG 랜더스','SSG')
--   on conflict (team_id) do nothing;
--   select * from team order by team_id;
--   rollback;
--
-- 적용 후 확인
--   select team_id, code, name_ko, short_name from team order by team_id;   -- 10행
--
-- 되돌리기 (story_team이 아직 비어 있을 때만): 사용자가 직접 판단해서 실행
--   delete from team where team_id between 1 and 10;

INSERT INTO team (team_id, code, name_ko, short_name) VALUES
  (1,  'LG',      'LG 트윈스',     'LG'),
  (2,  'DOOSAN',  '두산 베어스',   '두산'),
  (3,  'KIWOOM',  '키움 히어로즈', '키움'),
  (4,  'HANWHA',  '한화 이글스',   '한화'),
  (5,  'LOTTE',   '롯데 자이언츠', '롯데'),
  (6,  'SAMSUNG', '삼성 라이온즈', '삼성'),
  (7,  'KIA',     'KIA 타이거즈',  'KIA'),
  (8,  'KT',      'KT 위즈',       'KT'),
  (9,  'NC',      'NC 다이노스',   'NC'),
  (10, 'SSG',     'SSG 랜더스',    'SSG')
ON CONFLICT (team_id) DO NOTHING;
