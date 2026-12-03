-- 마이그레이션 004: batch_run.status 길이 확장 varchar(10) → varchar(20) (2026-12-03)
-- 이유: 003의 CHECK 값 'not_modified'(12자)가 varchar(10)에 들어가지 않아
--       304 응답 기록이 실패했다.
-- varchar 길이를 늘리는 변경은 테이블을 다시 쓰지 않고 메타데이터만 바뀐다.

ALTER TABLE batch_run
  ALTER COLUMN status TYPE varchar(20);
