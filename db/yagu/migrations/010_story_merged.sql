-- 마이그레이션 yagu 010: 합쳐진 사건 표시 (2026-12-05, story 스키마 변경)
--
-- 2단계 7~8회차 "사건 합치기". 같은 소식이 여러 사건으로 쪼개지면 묶기 뒤에 한 사건으로 합친다
-- (apps/yagu/batch/processor/cluster.py Merger, store.save_merge).
-- 흡수된 사건 행은 지우지 않고 status 'merged' + merged_into(남는 사건)로 남긴다 (사용자 결정 2026-12-05):
-- 어느 사건으로 합쳐졌는지 남아 검수·되돌리기가 쉽다.
-- 사건을 보여 주는 화면·쿼리는 status 'merged'를 빼고 읽어야 한다 (공개 화면은 status = 'published'만).
--
-- 컬럼 길이: status varchar(10) — 'merged' 6자
-- 적용 전 상태 (12/5 확인): story 183행 모두 'draft', merged_into 없음 → 새 제약을 어기는 행이 없다.
--
-- 실행 전 시험 (SQL Editor에서 이 블록만 선택해 실행 → 오류 없이 끝나고 되돌려지는지 확인)
--   begin;
--   ALTER TABLE story DROP CONSTRAINT story_status_check;
--   ALTER TABLE story ADD CONSTRAINT story_status_check
--     CHECK (status IN ('draft','published','hidden','merged'));
--   ALTER TABLE story ADD COLUMN merged_into bigint REFERENCES story(story_id);
--   ALTER TABLE story ADD CONSTRAINT story_merged_into_check
--     CHECK ((status = 'merged') = (merged_into IS NOT NULL));
--   select conname, pg_get_constraintdef(oid) from pg_constraint where conrelid = 'story'::regclass;
--   rollback;
--
-- 적용 후 확인
--   select conname, pg_get_constraintdef(oid) from pg_constraint where conrelid = 'story'::regclass;
--     -- story_status_check에 'merged', story_merged_into_check, story_merged_into_fkey가 보여야 한다
--   select column_name, data_type from information_schema.columns
--    where table_schema = 'public' and table_name = 'story' and column_name = 'merged_into';   -- 1행 (bigint)
--
-- 되돌리기 (merged 사건이 아직 없을 때만): 사용자가 직접 판단해서 실행
--   ALTER TABLE story DROP CONSTRAINT story_merged_into_check;
--   ALTER TABLE story DROP COLUMN merged_into;
--   ALTER TABLE story DROP CONSTRAINT story_status_check;
--   ALTER TABLE story ADD CONSTRAINT story_status_check CHECK (status IN ('draft','published','hidden'));

ALTER TABLE story DROP CONSTRAINT story_status_check;
ALTER TABLE story ADD CONSTRAINT story_status_check
  CHECK (status IN ('draft','published','hidden','merged'));

ALTER TABLE story ADD COLUMN merged_into bigint REFERENCES story(story_id);   -- 합쳐진 사건만: 남는 사건 번호

ALTER TABLE story ADD CONSTRAINT story_merged_into_check
  CHECK ((status = 'merged') = (merged_into IS NOT NULL));
