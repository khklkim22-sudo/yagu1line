-- 마이그레이션 klb 007: 손흥민 별칭 'Sonny'를 모호 별칭으로 (2026-12-05, 데이터 변경)
--
-- 이유 (7회차 매칭, TECH_SPEC 5-1)
--   MLB 피드에 투수 Sonny Gray 등 'Sonny'가 흔하다. 단독으로 매칭하면 손흥민 오매칭이 난다.
--   is_ambiguous = true → 현재 소속 클럽(LAFC 등 이름·별칭)이 같은 글에 있을 때만 'alias+club'으로 매칭한다.
--   원본 docs/klb/seed.sql도 같이 고쳤다.
--
-- 영향 범위: klb.player_alias 1행. 다른 테이블·야구한줄은 건드리지 않는다.
--
-- 확인 (조회만)
--   select p.slug, pa.alias, pa.is_ambiguous from klb.player_alias pa join klb.player p using (player_id)
--    where pa.alias = 'Sonny';                       → son-heung-min, Sonny, true

begin;

update klb.player_alias pa
   set is_ambiguous = true
  from klb.player p
 where p.player_id = pa.player_id
   and p.slug = 'son-heung-min'
   and pa.alias = 'Sonny';

-- 기대 결과가 아니면 전체 취소
do $$
begin
  if not exists (select 1 from klb.player_alias pa join klb.player p using (player_id)
                  where p.slug = 'son-heung-min' and pa.alias = 'Sonny' and pa.is_ambiguous) then
    raise exception 'Sonny 별칭이 모호 별칭으로 바뀌지 않았습니다. 변경을 취소합니다.';
  end if;
end
$$;

commit;
