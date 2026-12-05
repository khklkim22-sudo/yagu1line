"""선수 매칭 작업: python -m klb match [--dry-run] [--limit N]  (TECH_SPEC 3-2, 5-1)

- status = 'new' 기사를 오래된 순서로 최대 N건 읽어 matcher로 판정한다.
- 선수가 나오면 article_player에 연결하고 status = 'matched'.
- 안 나오면 status = 'excluded' (2026-12-05 결정. 8회차 후보 발견에서 최근 excluded를 다시 본다).
- 회차마다 batch_run에 job_name = 'match' 한 줄 (item_count = 처리한 기사 수).
- 한 회차가 한 트랜잭션: 중간에 실패하면 이번 회차 변경은 모두 취소되고 다음 회차에 다시 한다.

종료 코드: DB 접속 실패·처리 중 오류면 1 (GitHub Actions 실패 메일).
"""

from __future__ import annotations

from newscore import batchlog, store

from klb import policy
from klb.matcher import Matcher, PlayerTerms
from klb.settings import get_settings

JOB_NAME = "match"

# 추적 중인 선수의 별칭 + 현재 소속 클럽(오늘 날짜 기준) 이름·별칭
_DICT_SQL = """
select p.player_id,
       array_agg(distinct pa.alias)        filter (where not pa.is_ambiguous) as aliases,
       array_agg(distinct pa.alias)        filter (where pa.is_ambiguous)     as ambiguous,
       (select array_agg(distinct t)
          from klb.player_club pc
          join klb.club c using (club_id)
          cross join lateral unnest(array[c.name_en, c.name_ko] || c.aliases) as t
         where pc.player_id = p.player_id
           and pc.valid_from <= current_date
           and (pc.valid_to is null or pc.valid_to >= current_date))     as club_terms
  from klb.player p
  join klb.player_alias pa using (player_id)
 where p.is_tracked
 group by p.player_id
"""

_NEW_SQL = """
select article_id, title, rss_desc
  from klb.article
 where status = 'new'
 order by article_id
 limit %s
"""


def load_matcher(conn) -> Matcher:
    players = []
    for player_id, aliases, ambiguous, club_terms in conn.execute(_DICT_SQL).fetchall():
        pairs = [(a, False) for a in (aliases or [])] + [(a, True) for a in (ambiguous or [])]
        players.append(PlayerTerms(player_id, pairs, list(club_terms or [])))
    return Matcher(players)


def match_articles(conn, matcher: Matcher, limit: int) -> tuple[list[tuple], dict[int, dict[int, str]]]:
    """(읽은 기사 행들, {article_id: {player_id: matched_by}}). DB를 바꾸지 않는다."""
    rows = conn.execute(_NEW_SQL, (limit,)).fetchall()
    hits = {}
    for article_id, title, desc in rows:
        found = matcher.match(title, desc)
        if found:
            hits[article_id] = found
    return rows, hits


def save_results(conn, rows: list[tuple], hits: dict[int, dict[int, str]]) -> None:
    """연결·상태를 저장한다. 커밋은 호출하는 쪽에서 한다."""
    links = [(aid, pid, how) for aid, found in hits.items() for pid, how in found.items()]
    matched_ids = list(hits)
    excluded_ids = [r[0] for r in rows if r[0] not in hits]
    with conn.cursor() as cur:
        if links:
            cur.executemany(
                "insert into klb.article_player (article_id, player_id, matched_by) values (%s, %s, %s)"
                " on conflict (article_id, player_id) do nothing",
                links,
            )
        # status = 'new' 조건: 그 사이 다른 작업이 바꾼 기사는 건드리지 않는다
        if matched_ids:
            cur.execute("update klb.article set status = 'matched' where status = 'new' and article_id = any(%s)",
                        (matched_ids,))
        if excluded_ids:
            cur.execute("update klb.article set status = 'excluded' where status = 'new' and article_id = any(%s)",
                        (excluded_ids,))


def run_match(dry_run: bool = False, limit: int | None = None) -> int:
    """매칭 전체 실행. 반환값은 종료 코드."""
    limit = limit or policy.MATCH_LIMIT
    settings = get_settings()
    if not settings.database_url:
        print("KLB_DATABASE_URL이 없습니다. .env 파일(로컬)이나 GitHub Secrets를 확인하세요.")
        return 1
    try:
        conn = store.connect(settings.database_url, application_name="klb-match")
    except Exception as e:
        print(f"DB 접속 실패: {type(e).__name__}: {e}")
        return 1

    with conn:
        run_id = None
        if not dry_run:
            run_id = batchlog.start_batch_run(conn, policy.SCHEMA, JOB_NAME)
            conn.commit()
        try:
            matcher = load_matcher(conn)
            rows, hits = match_articles(conn, matcher, limit)
            names = dict(conn.execute("select player_id, slug from klb.player").fetchall()) if hits else {}
            if not dry_run:
                save_results(conn, rows, hits)
                batchlog.finish_batch_run(conn, policy.SCHEMA, run_id, "success", item_count=len(rows))
                conn.commit()
            else:
                conn.rollback()
        except Exception as e:
            conn.rollback()
            if run_id is not None:
                batchlog.finish_batch_run(conn, policy.SCHEMA, run_id, "failed",
                                          error_msg=f"{type(e).__name__}: {e}"[:500])
                conn.commit()
            print(f"매칭 실패: {type(e).__name__}: {e}")
            return 1

    title_of = {r[0]: r[1] for r in rows}
    for aid, found in hits.items():
        who = ", ".join(f"{names.get(pid, pid)}({how})" for pid, how in found.items())
        print(f"  {aid}: {who} | {title_of[aid][:80]}")
    prefix = "DRY-RUN " if dry_run else ""
    print(f"{prefix}매칭: 별칭 {matcher.alias_count}개, 기사 {len(rows)}건 → matched {len(hits)} / "
          f"excluded {len(rows) - len(hits)}" + (" (DB 변경 없음)" if dry_run else ""))
    return 0
