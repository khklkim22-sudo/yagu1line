-- 마이그레이션 007: feed.last_fetched_at 추가 (newscore 공통 계약 맞추기) (2026-12-04 초안)
--
-- 이유
--   newscore 공통 계약(docs/klb/TECH_SPEC.md 3-3)의 feed 컬럼 중 last_fetched_at만 야구한줄에 없다.
--   klb는 이 컬럼(마지막 시도 시각, 성공·실패 무관)으로 수집 대상을 판정한다.
--   2026-12-04 결정: 야구한줄에도 추가하고, newscore가 두 서비스 모두에 매 시도 시각을 기록한다.
--   야구한줄의 수집 대상 판정은 지금처럼 last_success_at 기준이다 (동작 변경 없음).
--
-- 변경 내용
--   - public.feed에 last_fetched_at timestamptz (NULL 허용, 기본값 없음) 추가
--   - 기존 행은 NULL로 남는다. 값은 klb 1단계에서 newscore가 기록을 시작한 뒤부터 채워진다.
--   - NULL 허용·기본값 없는 컬럼 추가라 테이블을 다시 쓰지 않고 바로 끝난다.
--   - 이 파일을 적용하기 전에도, 후에도 지금 수집 코드는 그대로 동작한다 (이 컬럼을 읽지도 쓰지도 않음).
--
-- 확인 (적용 후, 조회만)
--   select column_name, data_type, is_nullable from information_schema.columns
--    where table_schema = 'public' and table_name = 'feed' and column_name = 'last_fetched_at';
--
-- 되돌리기 (필요할 때만, 승인 후)
--   alter table public.feed drop column last_fetched_at;

alter table public.feed add column if not exists last_fetched_at timestamptz;

comment on column public.feed.last_fetched_at is '마지막 수집 시도 시각 (성공·실패 무관, UTC). newscore 공통 계약 컬럼';
