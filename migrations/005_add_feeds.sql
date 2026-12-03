-- 마이그레이션 005: 매체 피드 등록·활성화 (2026-12-03)
-- 모든 피드는 `python -m collector inspect <URL> --filter`로 점검을 마쳤다.
--   스포츠조선  : 도메인이 www.sportschosun.com으로 바뀜. index_bs = 야구 (index_bb는 농구라 쓰지 않음)
--   스포츠경향  : 야구 전체 피드 (국내+해외). 해외야구 처리는 2단계 태깅에서 결정
--   스포츠동아  : 야구 전용 피드가 있어 needs_filter = false (TECH_SPEC의 '전체 피드만'과 다름)
--   일간스포츠  : 전체 기사 피드 → needs_filter = true, config/filter_rules.yaml의 카테고리 규칙으로 판정
--   스포츠서울  : 공개 RSS를 찾지 못해 보류

-- 1) 마이데일리: 002 적용 후 별도로 실행했던 활성화를 기록 (이미 적용된 DB에서는 0행 갱신)
UPDATE feed
   SET feed_url = 'https://www.mydaily.co.kr/kbo_rss.xml',
       verify_status = 'verified', verified_at = now(), is_active = true
 WHERE feed_url = 'https://mydaily.co.kr/kbo_rss.xml';

-- 2) 스포츠조선 홈페이지 주소 갱신
UPDATE source
   SET homepage = 'https://www.sportschosun.com'
 WHERE name = '스포츠조선';

-- 3) 피드 4개 등록 (점검 완료 → verified, 활성)
INSERT INTO feed (source_id, feed_url, feed_type, needs_filter, verify_status, verified_at, is_active)
SELECT s.source_id, v.feed_url, 'rss', v.needs_filter, 'verified', now(), true
  FROM (VALUES
          ('스포츠조선', 'https://www.sportschosun.com/rss/index_bs.htm',   false),
          ('스포츠경향', 'https://sports.khan.co.kr/rss/baseball',          false),
          ('스포츠동아', 'https://rss.donga.com/sportsdonga/baseball.xml',  false),
          ('일간스포츠', 'https://isplus.com/rss',                          true)
       ) AS v(source_name, feed_url, needs_filter)
  JOIN source s ON s.name = v.source_name;
