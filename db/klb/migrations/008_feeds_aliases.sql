-- 마이그레이션 klb 008: Marca 새 주소·구단별 피드 추가, 이강인 이름 별칭 (2026-12-05, 데이터 변경)
--
-- 이유 (5회차 대체 소스 조사, TECH_SPEC 4-1)
--   - Marca: 옛 주소 e00-marca.uecdn.es는 갱신이 멈췄고 www.marca.com/rss/... 가 갱신 중 (12/5 확인,
--     robots.txt 허용). 라리가 피드(feed 29)는 주소를 바꿔 다시 켜고, 아틀레티코(이강인 소속) 피드를 추가한다.
--   - kicker 구단별: 마인츠(이재성)·아우크스부르크(설영우)·샬케(황희찬) 피드가 18~19건씩 갱신 중.
--     리그 피드보다 구단 소식이 많고 30분 주기라 비용이 거의 없다.
--   - 스페인 매체는 이강인을 이름만으로 쓴다 (Marca 제목 "Kang in: ..."). 성+이름 별칭만으로는 놓친다
--     → 'Kang-in', 'Kangin' 추가 (is_ambiguous = false, 12/5 결정). 매칭은 하이픈·공백을 같게 보므로 "Kang in"도 잡는다.
--   - GDELT·Bing 뉴스 RSS는 쓰지 않는다 (요청 제한·비상업 조건, TECH_SPEC 4-1).
--
-- 영향 범위: klb.feed 1행 수정 + 4행 추가, klb.player_alias 2행 추가. 야구한줄은 건드리지 않는다.
--   활성 피드 9 → 14. 다음 klb 수집 회차부터 새 피드를 수집한다 (워크플로 변경 없음).
--   GitHub Actions 실행 횟수는 그대로 (10분마다 1회), 1회 소요가 피드당 1~2초 늘어난다.
--
-- 확인 (조회만)
--   select feed_id, is_active, verify_status, league_id, left(feed_url, 60) from klb.feed
--    where feed_url like '%marca.com%' or feed_url like '%kicker.de/team/%' order by 1;
--   select count(*) filter (where is_active) as active from klb.feed;                    → 14
--   select alias, is_ambiguous from klb.player_alias pa join klb.player p using (player_id)
--    where p.slug = 'lee-kang-in' order by 1;                                            → Kang-in, Kangin 포함 8개

begin;

-- 1) Marca 라리가: 새 주소로 바꾸고 다시 켠다
update klb.feed
   set feed_url = 'https://www.marca.com/rss/futbol/primera-division.xml',
       is_active = true,
       verify_status = 'verified',
       verified_at = now(),
       etag = null,
       last_modified = null,
       fail_count = 0,
       memo = 'Marca 라리가 (2026-12-05 새 주소로 교체·재활성. 옛 주소 e00-marca.uecdn.es는 11/7 이후 갱신 멈춤)'
 where feed_url = 'https://e00-marca.uecdn.es/rss/futbol/primera-division.xml';

-- 2) 구단별 피드 추가 (리그는 구단의 리그를 따른다 → 수집 주기 판정)
insert into klb.feed (source_id, league_id, feed_url, feed_type, lang, verify_status, verified_at, is_active, memo)
select s.source_id, c.league_id, v.feed_url, 'rss', v.lang, 'verified', now(), true, v.memo
  from (values
    ('Marca',  'Atletico Madrid', 'https://www.marca.com/rss/futbol/atletico.xml',         'es', 'Marca 아틀레티코 구단별 (이강인, 2026-12-05 추가)'),
    ('kicker', 'Mainz 05',        'https://newsfeed.kicker.de/team/1-fsv-mainz-05',        'de', 'kicker 마인츠 구단별 (이재성, 2026-12-05 추가)'),
    ('kicker', 'Augsburg',        'https://newsfeed.kicker.de/team/fc-augsburg',           'de', 'kicker 아우크스부르크 구단별 (설영우, 2026-12-05 추가)'),
    ('kicker', 'Schalke 04',      'https://newsfeed.kicker.de/team/fc-schalke-04',         'de', 'kicker 샬케 구단별 (황희찬, 2026-12-05 추가)')
  ) as v(source_name, club_name, feed_url, lang, memo)
  join klb.source s on s.name = v.source_name
  join klb.club c on c.name_en = v.club_name
on conflict (feed_url) do nothing;

-- 3) 이강인 이름 별칭 (스페인 매체 표기)
insert into klb.player_alias (player_id, alias, lang, is_ambiguous)
select p.player_id, v.alias, null, false
  from (values ('Kang-in'), ('Kangin')) as v(alias)
  join klb.player p on p.slug = 'lee-kang-in'
on conflict (player_id, alias) do nothing;

-- 기대 결과가 아니면 전체 취소
do $$
declare n_active int; n_alias int;
begin
  select count(*) into n_active from klb.feed where is_active;
  select count(*) into n_alias from klb.player_alias pa join klb.player p using (player_id)
   where p.slug = 'lee-kang-in' and pa.alias in ('Kang-in', 'Kangin');
  if n_active <> 14 or n_alias <> 2 then
    raise exception '기대와 다릅니다 (활성 피드 %개, 이강인 새 별칭 %개). 변경을 취소합니다.', n_active, n_alias;
  end if;
end
$$;

commit;
