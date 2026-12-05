-- 마이그레이션 klb 004: 매체 RSS 피드 활성화 (2026-12-05, 데이터 변경)
--
-- 이유 (TECH_SPEC 4-1 '피드 점검 결과', 2회차 tools/klb_inspect_feeds.py)
--   seed 매체 RSS 11개 모두 HTTP 200, robots.txt 허용(kicker는 robots.txt 없음)을 확인했다.
--   - Bundesliga.com: 새 주소로 리다이렉트됨 → feed_url을 새 주소로 바꾼다
--   - MLB.com 5개, kicker 2개, Marca: 활성화
--   - Sport Bild: 'CET' 시간대 처리를 3회차에 고쳐(newscore 8fc23a1) 활성화
--   - Google 뉴스 키워드·선수별 20개는 robots.txt 금지로 비활성 그대로 (12/5 결정)
--
-- 영향 범위: klb.feed의 9행 수정 + 1행 주소 변경. 다른 테이블·야구한줄은 건드리지 않는다.
--   수집은 005(pg_cron) 적용 뒤에 시작된다. 이 파일만으로는 아무것도 수집하지 않는다.
--
-- (선택) 실행 전 시험: 아래 본문의 begin을 그대로 두고 맨 끝 commit을 rollback으로 바꿔 실행하면
--   변경 건수만 보고 되돌릴 수 있다. 결과가 기대와 같으면 commit으로 다시 실행한다.
--
-- 확인 (조회만)
--   select feed_id, feed_type, is_active, verify_status, left(feed_url, 60) as url
--     from klb.feed where feed_type = 'rss' order by feed_id;
--     → rss 11개 모두 is_active = true, verified
--   select count(*) filter (where is_active) as active, count(*) as total from klb.feed;
--     → active 11, total 31

begin;

-- 1) Bundesliga.com 주소 변경 (이미 활성·verified)
update klb.feed
   set feed_url = 'https://www.bundesliga.com/rss/en/rss-news.rss',
       verified_at = now()
 where feed_url = 'https://www.bundesliga.com/en/news/rss';

-- 2) 활성화 (9개)
update klb.feed
   set is_active = true,
       verify_status = 'verified',
       verified_at = now(),
       memo = regexp_replace(coalesce(memo, ''), '^\[간접 확인\] ', '') || ' (2026-12-05 점검 후 활성화)'
 where feed_type = 'rss'
   and feed_url in (
     'https://www.mlb.com/feeds/news/rss.xml',
     'https://www.mlb.com/giants/feeds/news/rss.xml',
     'https://www.mlb.com/braves/feeds/news/rss.xml',
     'https://www.mlb.com/dodgers/feeds/news/rss.xml',
     'https://www.mlb.com/padres/feeds/news/rss.xml',
     'https://newsfeed.kicker.de/news/bundesliga',
     'https://newsfeed.kicker.de/team/fc-bayern-muenchen',
     'https://sportbild.bild.de/feed/bundesliga.xml',
     'https://e00-marca.uecdn.es/rss/futbol/primera-division.xml'
   );

-- 3) 기대 건수가 아니면 전체 취소
do $$
declare n int;
begin
  select count(*) into n from klb.feed where feed_type = 'rss' and is_active;
  if n <> 11 then
    raise exception '활성 rss 피드가 11개가 아닙니다 (%개). 변경을 취소합니다.', n;
  end if;
end
$$;

commit;
