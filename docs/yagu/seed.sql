-- 야구한줄 초기 데이터 — 기준일 2026-12-03
-- ※ 처음 설계한 원본이다. 실제 등록된 피드(005 피드 5개 등)를 포함한 최신 상태는 db/yagu/migrations/ 참고.
-- 피드 주소의 원본은 feed 테이블. 주소를 확인한 피드만 넣고, 확인 후 verify_status·is_active를 갱신한다.

-- 매체
INSERT INTO source (name, kind, homepage) VALUES
  ('스포츠조선',  'press',  'https://sports.chosun.com'),
  ('스포츠동아',  'press',  'https://sports.donga.com'),
  ('스포츠서울',  'press',  'https://www.sportsseoul.com'),
  ('일간스포츠',  'press',  'https://isplus.com'),
  ('스포츠경향',  'press',  'https://sports.khan.co.kr'),
  ('마이데일리',  'press',  'https://www.mydaily.co.kr'),
  ('수동 등록',   'manual', NULL);             -- 경기 외 정보 직접 입력용

-- 피드
-- 확인 결과(2026-12-03): 스포츠조선·스포츠경향·마이데일리 = 야구 피드 있음
--                        스포츠동아·스포츠서울·일간스포츠 = 스포츠 전체 피드만 (needs_filter = true)
-- 아래는 주소가 확정된 마이데일리만 등록. 나머지는 실제 주소 확인 후 같은 형식으로 추가.
INSERT INTO feed (source_id, feed_url, feed_type, needs_filter)
SELECT source_id, 'https://mydaily.co.kr/kbo_rss.xml', 'rss', false
  FROM source WHERE name = '마이데일리';

-- 예시: 스포츠 전체 피드 등록 (주소는 확인 후 교체)
-- INSERT INTO feed (source_id, feed_url, feed_type, needs_filter)
-- SELECT source_id, '<확인한 피드 주소>', 'rss', true
--   FROM source WHERE name = '스포츠동아';

-- 확인 완료 시
-- UPDATE feed SET verify_status = 'verified', verified_at = now(), is_active = true
--  WHERE feed_url = '<확인한 주소>';
