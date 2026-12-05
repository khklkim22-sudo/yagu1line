-- 코리안리거 1단계 리포트 (TECH_SPEC 14장, 9회차 2026-12-05)
--
-- 조회만 한다 (DB를 바꾸지 않음). Supabase SQL Editor에서 **블록 하나씩 선택해서** 실행한다
-- (SQL Editor는 여러 문장을 한 번에 돌리면 마지막 결과만 보여 준다).
--
-- 집계 기간: 각 블록 맨 위 `p` 한 줄. 기본값 = 수집 시작(2026-12-05 14:54 KST)부터 7일.
--   기간을 바꾸려면 모든 블록의 p 줄을 같이 바꾼다 (찾기·바꾸기: '2026-12-05 14:54+09').
-- 날짜는 KST, 기사 기준 시각은 collected_at (수집 시각).
--
-- ① 일별 요약          ② 피드별           ③ 선수별          ④ 후보
-- ⑤ 수집 건강(회차·실패·소요 시간)          ⑥ description 길이 (200자 재결정용)
-- ⑦ 오매칭 확인 표본 (matched 최대 100건)  ⑧ 누락 확인 표본 (구단별 피드 excluded 50건)
--
-- 판정 방법 (TECH_SPEC 14장)
--   ⑦: 결과를 시트로 옮겨 '판정' 열에 O(맞음)/X(오매칭)를 적는다. matched가 100건이 안 되면 전건 확인.
--       X 비율 5% 이하이면 통과.
--   ⑧: 원문을 열어 등록 선수(또는 한국 선수)가 나오는데 놓친 기사면 '판정'에 선수 이름을 적는다.
--       놓친 이유(별칭 없음, 이름만 표기 등)를 메모에 적으면 별칭 보강에 쓴다.
--   ⑦·⑧ 표본은 md5 순서로 고정 → 같은 기간이면 다시 실행해도 같은 기사가 나온다.


-- ① 일별 요약 (KST) -------------------------------------------------------------
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1),
a as (
  select a.*, (a.collected_at at time zone 'Asia/Seoul')::date as kst_date
    from klb.article a, p
   where a.collected_at >= p.t0 and a.collected_at < p.t1
)
select a.kst_date                                         as "날짜(KST)",
       count(*)                                           as "수집",
       count(*) filter (where a.status = 'matched')       as "matched",
       count(*) filter (where a.status = 'candidate')     as "candidate",
       count(*) filter (where a.status = 'excluded')      as "excluded",
       count(*) filter (where a.status = 'new')           as "new(미처리)",
       (select count(distinct ap.player_id)
          from klb.article_player ap join a a2 using (article_id)
         where a2.kst_date = a.kst_date)                  as "매칭 선수 수"
  from a
 group by a.kst_date
 order by a.kst_date;


-- ② 피드별 ----------------------------------------------------------------------
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1),
a as (select a.* from klb.article a, p where a.collected_at >= p.t0 and a.collected_at < p.t1),
fails as (
  select b.feed_id, count(*) as n
    from klb.batch_run b, p
   where b.job_name = 'collect' and b.status = 'failed' and b.started_at >= p.t0 and b.started_at < p.t1
   group by b.feed_id
)
select f.feed_id,
       coalesce(s.name, '-')                                         as "매체",
       left(f.feed_url, 60)                                          as "피드",
       f.is_active                                                   as "활성",
       count(a.article_id)                                           as "기사",
       count(*) filter (where a.status = 'matched')                  as "matched",
       count(*) filter (where a.status = 'candidate')                as "candidate",
       coalesce(max(fails.n), 0)                                     as "수집 실패",
       to_char(f.last_success_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as "마지막 성공(KST)"
  from klb.feed f
  left join klb.source s using (source_id)
  left join a on a.feed_id = f.feed_id
  left join fails on fails.feed_id = f.feed_id
 where f.feed_type = 'rss'
 group by f.feed_id, s.name, f.feed_url, f.is_active, f.last_success_at
 order by f.feed_id;


-- ③ 선수별 (추적 선수 전체, 0건 포함) --------------------------------------------
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1),
m as (
  select ap.*
    from klb.article_player ap join klb.article a using (article_id), p
   where a.collected_at >= p.t0 and a.collected_at < p.t1
)
select pl.name_ko                                          as "선수",
       pl.slug,
       count(m.article_id)                                 as "매칭 기사",
       count(*) filter (where m.matched_by = 'alias')      as "alias",
       count(*) filter (where m.matched_by = 'alias+club') as "alias+club"
  from klb.player pl
  left join m on m.player_id = pl.player_id
 where pl.is_tracked
 group by pl.player_id, pl.name_ko, pl.slug
 order by count(m.article_id) desc, pl.name_ko;


-- ④ 후보 (검수 큐 = pending 이고 3회 이상) ----------------------------------------
select c.candidate_id,
       c.name_raw                                              as "표기",
       c.lang,
       c.seen_count                                            as "등장",
       c.status,
       (c.status = 'pending' and c.seen_count >= 3)            as "검수 큐",
       c.hint                                                  as "근거",
       to_char(c.first_seen_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as "처음(KST)",
       to_char(c.last_seen_at  at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as "마지막(KST)"
  from klb.player_candidate c
 order by c.seen_count desc, c.last_seen_at desc;


-- ⑤ 수집 건강 (KST 일별) ----------------------------------------------------------
--   회차 수 = match 작업 행 수 (match는 매 회차 한 줄. collect는 수집할 피드가 없으면 행이 없다).
--   기대값: 하루 144회 (10분마다). 첫날·마지막 날은 기간이 잘려 적다.
--   소요 시간 = 회차 안 첫 시작 ~ 마지막 끝 (스크립트 시간만. Actions 과금 시간은 설치 시간 등 약 30~60초가 더 붙는다).
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1),
b as (
  select b.*, date_trunc('minute', b.started_at) as round_at
    from klb.batch_run b, p
   where b.started_at >= p.t0 and b.started_at < p.t1
),
r as (
  select round_at,
         extract(epoch from max(ended_at) - min(started_at)) as secs
    from b group by round_at
),
gaps as (
  select m.started_at,
         m.started_at - lag(m.started_at) over (order by m.started_at) as gap
    from b m where m.job_name = 'match'
)
select d.kst_date                                                           as "날짜(KST)",
       (select count(*) from b where b.job_name = 'match'
           and (b.started_at at time zone 'Asia/Seoul')::date = d.kst_date)  as "회차(match)",
       (select count(*) from b where b.job_name = 'collect'
           and (b.started_at at time zone 'Asia/Seoul')::date = d.kst_date)  as "피드 수집 횟수",
       (select count(*) from b where b.status = 'failed'
           and (b.started_at at time zone 'Asia/Seoul')::date = d.kst_date)  as "실패",
       (select round(avg(secs)::numeric, 1) from r
         where (r.round_at at time zone 'Asia/Seoul')::date = d.kst_date)   as "회차 평균 초",
       (select round(max(secs)::numeric, 1) from r
         where (r.round_at at time zone 'Asia/Seoul')::date = d.kst_date)   as "회차 최대 초",
       (select max(gap) from gaps
         where (gaps.started_at at time zone 'Asia/Seoul')::date = d.kst_date) as "최대 간격"
  from (select distinct (started_at at time zone 'Asia/Seoul')::date as kst_date from b) d
 order by d.kst_date;


-- ⑥ description 길이 (200자 재결정용, TECH_SPEC 12장) ---------------------------------
--   저장 규칙: 200자에서 자른 뒤 끝 공백 제거 → 195자 이상이면 잘렸을 가능성이 크다.
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1)
select coalesce(s.name, '-')                                               as "매체",
       count(*)                                                            as "기사",
       count(*) filter (where a.rss_desc is null)                          as "설명 없음",
       round(avg(length(a.rss_desc))::numeric, 0)                          as "평균 길이",
       max(length(a.rss_desc))                                             as "최대",
       round(100.0 * count(*) filter (where length(a.rss_desc) >= 195)
             / nullif(count(a.rss_desc), 0), 1)                            as "잘림 추정 %"
  from klb.article a
  left join klb.source s using (source_id), p
 where a.collected_at >= p.t0 and a.collected_at < p.t1
 group by rollup (s.name)
 order by s.name nulls last;


-- ⑦ 오매칭 확인 표본: matched 기사 최대 100건 (md5 순서 고정) ---------------------------
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1)
select a.article_id,
       to_char(a.collected_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI')          as "수집(KST)",
       (select string_agg(pl.name_ko || '(' || ap.matched_by || ')', ', ' order by pl.name_ko)
          from klb.article_player ap join klb.player pl using (player_id)
         where ap.article_id = a.article_id)                                       as "매칭 선수",
       coalesce(s.name, '-')                                                       as "매체",
       a.title                                                                     as "제목",
       a.url                                                                       as "원문",
       ''                                                                          as "판정(O/X)",
       ''                                                                          as "메모"
  from klb.article a
  left join klb.source s using (source_id), p
 where a.status = 'matched' and a.collected_at >= p.t0 and a.collected_at < p.t1
 order by md5(a.article_id::text)
 limit 100;


-- ⑧ 누락 확인 표본: 구단별 피드의 excluded 기사 50건 (md5 순서 고정) ----------------------
--   구단별 피드 = feed.memo에 '구단'이 들어간 피드 (MLB.com 구단 4개, kicker 구단 4개, Marca 아틀레티코).
with p as (select timestamptz '2026-12-05 14:54+09' as t0, timestamptz '2026-12-05 14:54+09' + interval '7 days' as t1)
select a.article_id,
       f.feed_id,
       coalesce(s.name, '-')                                                       as "매체",
       a.title                                                                     as "제목",
       a.url                                                                       as "원문",
       ''                                                                          as "판정(놓친 선수)",
       ''                                                                          as "메모(이유)"
  from klb.article a
  join klb.feed f using (feed_id)
  left join klb.source s on s.source_id = a.source_id, p
 where a.status = 'excluded' and f.memo like '%구단%'
   and a.collected_at >= p.t0 and a.collected_at < p.t1
 order by md5(a.article_id::text)
 limit 50;
