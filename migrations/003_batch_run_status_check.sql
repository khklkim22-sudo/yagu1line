-- 마이그레이션 003: batch_run.status 값 제한 (2026-12-03)
-- 이유: status에 CHECK가 없으면 오타('sucess' 등)가 그대로 저장되어
--       실패 집계·알림 쿼리가 조용히 틀어질 수 있다.
--   running      : 실행 중 (시작할 때 넣고, 끝나면 아래 값 중 하나로 갱신)
--   success      : 정상 완료 (새 기사 0건이어도 성공)
--   not_modified : 조건부 요청 결과 304 (피드에 변경 없음)
--   failed       : HTTP 오류·타임아웃·파싱 실패 등

ALTER TABLE batch_run
  ADD CONSTRAINT ck_batch_run_status
  CHECK (status IN ('running','success','not_modified','failed'));
