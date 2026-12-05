-- 마이그레이션 klb 006: ESPN MLB·Marca 라리가 피드 비활성화 (2026-12-05, 데이터 변경)
--
-- 이유 (첫 자동 수집 회차 2026-12-05 14:54 KST 결과)
--   - ESPN MLB (https://www.espn.com/espn/rss/mlb/news): GitHub Actions 서버에서 요청하면 HTTP 202 Accepted
--     (로컬에서는 200). 데이터센터 IP 봇 차단으로 보인다. 그대로 두면 30분마다 실패하고,
--     연속 5회부터 회차마다 GitHub 실패 메일이 간다. → 비활성 (verify_status는 그대로, memo에 이유)
--   - Marca 라리가 (https://e00-marca.uecdn.es/rss/futbol/primera-division.xml): 응답은 200이지만
--     최신 기사가 2026-11-07 → 피드 갱신이 멈춤. → 비활성, verify_status = 'broken'.
--     새 주소는 5회차(대체 소스 조사)에서 아틀레티코 구단별 피드와 함께 찾는다.
--   - 이미 저장된 기사(Marca 49건)는 그대로 둔다.
--
-- 영향 범위: klb.feed 2행 수정. 다른 테이블·야구한줄은 건드리지 않는다.
--   다음 klb 수집 회차부터 이 두 피드를 건너뛴다 (수집기·워크플로 변경 없음).
--
-- 확인 (조회만)
--   select feed_id, is_active, verify_status, memo from klb.feed where feed_id in (27, 29);
--   select count(*) filter (where is_active) as active from klb.feed;   → 9

begin;

update klb.feed
   set is_active = false,
       memo = coalesce(memo, '') || ' [2026-12-05 비활성: GitHub Actions에서 HTTP 202(봇 차단 추정), 로컬은 200]'
 where feed_url = 'https://www.espn.com/espn/rss/mlb/news';

update klb.feed
   set is_active = false,
       verify_status = 'broken',
       memo = coalesce(memo, '') || ' [2026-12-05 비활성: 최신 기사가 2026-11-07, 피드 갱신 멈춤]'
 where feed_url = 'https://e00-marca.uecdn.es/rss/futbol/primera-division.xml';

-- 기대 결과가 아니면 전체 취소
do $$
declare n int;
begin
  select count(*) into n from klb.feed where is_active;
  if n <> 9 then
    raise exception '활성 피드가 9개가 아닙니다 (%개). 변경을 취소합니다.', n;
  end if;
end
$$;

commit;
