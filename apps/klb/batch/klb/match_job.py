"""선수 매칭·후보 발견 작업: python -m klb match [--dry-run] [--limit N] [--recheck-excluded DAYS]
(TECH_SPEC 3-2, 5-1, 5-2)

- status = 'new' 기사를 오래된 순서로 최대 N건 읽는다.
- 등록 선수가 나오면 article_player에 연결하고 'matched'.
- 안 나오면 후보 발견(candidates.py): 후보가 있으면 player_candidate upsert + candidate_article 연결, 'candidate'.
  rejected·approved 이름은 다시 올리지 않는다 (approved는 이미 선수로 등록돼 매칭된다).
- 둘 다 아니면 'excluded'.
- --recheck-excluded DAYS: 최근 DAYS일에 수집한 'excluded' 기사를 같은 규칙으로 다시 본다 (수동 실행).
  별칭을 추가하거나 후보를 승인한 뒤에 쓴다.
- 회차마다 batch_run에 job_name = 'match' 한 줄 (item_count = 처리한 기사 수).
- 한 회차가 한 트랜잭션: 중간에 실패하면 이번 회차 변경은 모두 취소되고 다음 회차에 다시 한다.

종료 코드: DB 접속 실패·처리 중 오류면 1 (GitHub Actions 실패 메일).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from newscore import batchlog, store

from klb import policy
from klb.candidates import Candidate, find_candidates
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

# 대상 기사 + hint에 쓸 매체 이름
_TARGET_SQL = """
select a.article_id, a.title, a.rss_desc, coalesce(s.name, '(매체 미지정)') || ' feed ' || a.feed_id
  from klb.article a
  left join klb.source s on s.source_id = a.source_id
 where a.status = %(status)s
   and (%(days)s::int is null or a.collected_at >= now() - make_interval(days => %(days)s::int))
 order by a.article_id
 limit %(limit)s
"""


@dataclass
class Outcome:
    """한 회차 판정 결과 (DB 변경 전)."""
    rows: list[tuple] = field(default_factory=list)                   # (article_id, title, desc, where)
    hits: dict[int, dict[int, str]] = field(default_factory=dict)     # article_id → {player_id: matched_by}
    cands: dict[int, list[Candidate]] = field(default_factory=dict)   # article_id → 후보 (매칭 없는 기사만)


def load_matcher(conn) -> Matcher:
    players = []
    for player_id, aliases, ambiguous, club_terms in conn.execute(_DICT_SQL).fetchall():
        pairs = [(a, False) for a in (aliases or [])] + [(a, True) for a in (ambiguous or [])]
        players.append(PlayerTerms(player_id, pairs, list(club_terms or [])))
    return Matcher(players)


def judge_articles(conn, matcher: Matcher, limit: int, source_status: str = "new",
                   days: int | None = None) -> Outcome:
    """대상 기사를 읽어 매칭·후보 판정만 한다. DB를 바꾸지 않는다."""
    out = Outcome()
    out.rows = conn.execute(_TARGET_SQL, {"status": source_status, "days": days, "limit": limit}).fetchall()
    for article_id, title, desc, _where in out.rows:
        found = matcher.match(title, desc)
        if found:
            out.hits[article_id] = found
            continue
        cands = find_candidates(title, desc)
        if cands:
            out.cands[article_id] = cands
    return out


def _link_candidate(cur, article_id: int, c: Candidate, where: str) -> bool:
    """후보 upsert + 기사 연결. 연결했으면 True (rejected·approved 이름이면 False).
    같은 기사를 다시 처리해도 seen_count는 한 번만 오른다."""
    cur.execute(
        "insert into klb.player_candidate (name_raw, lang, hint, first_article_id, last_article_id)"
        " values (%s, %s, %s, %s, %s) on conflict (name_raw) do nothing returning candidate_id",
        (c.name, c.lang, f"{c.cue} · {where}", article_id, article_id),
    )
    row = cur.fetchone()
    if row:                                            # 새 후보 (seen_count 기본값 1)
        cur.execute("insert into klb.candidate_article (candidate_id, article_id) values (%s, %s)",
                    (row[0], article_id))
        return True
    candidate_id, status = cur.execute(
        "select candidate_id, status from klb.player_candidate where name_raw = %s", (c.name,)).fetchone()
    if status != "pending":
        return False
    cur.execute("insert into klb.candidate_article (candidate_id, article_id) values (%s, %s)"
                " on conflict do nothing returning candidate_id", (candidate_id, article_id))
    if cur.fetchone():                                 # 이 기사로는 처음 → 횟수 +1
        cur.execute("update klb.player_candidate set seen_count = seen_count + 1,"
                    " last_article_id = %s, last_seen_at = now() where candidate_id = %s",
                    (article_id, candidate_id))
    return True


def save_results(conn, out: Outcome, source_status: str = "new") -> tuple[int, int, int]:
    """연결·상태를 저장한다. 커밋은 호출하는 쪽에서 한다. (matched, candidate, excluded) 건수를 돌려준다."""
    where_of = {r[0]: r[3] for r in out.rows}
    links = [(aid, pid, how) for aid, found in out.hits.items() for pid, how in found.items()]
    candidate_ids: list[int] = []
    with conn.cursor() as cur:
        if links:
            cur.executemany(
                "insert into klb.article_player (article_id, player_id, matched_by) values (%s, %s, %s)"
                " on conflict (article_id, player_id) do nothing",
                links,
            )
        for aid, cands in out.cands.items():
            linked = [_link_candidate(cur, aid, c, where_of[aid]) for c in cands]
            if any(linked):
                candidate_ids.append(aid)
        matched_ids = list(out.hits)
        excluded_ids = [r[0] for r in out.rows if r[0] not in out.hits and r[0] not in candidate_ids]
        # 원래 상태 조건: 그 사이 다른 작업이 바꾼 기사는 건드리지 않는다
        for new_status, ids in (("matched", matched_ids), ("candidate", candidate_ids), ("excluded", excluded_ids)):
            if ids and new_status != source_status:
                cur.execute("update klb.article set status = %s where status = %s and article_id = any(%s)",
                            (new_status, source_status, ids))
    return len(matched_ids), len(candidate_ids), len(excluded_ids)


def run_match(dry_run: bool = False, limit: int | None = None, recheck_days: int | None = None) -> int:
    """매칭 전체 실행. 반환값은 종료 코드."""
    limit = limit or policy.MATCH_LIMIT
    source_status = "excluded" if recheck_days else "new"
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
            out = judge_articles(conn, matcher, limit, source_status, recheck_days)
            names = dict(conn.execute("select player_id, slug from klb.player").fetchall()) if out.hits else {}
            if not dry_run:
                n_m, n_c, n_x = save_results(conn, out, source_status)
                batchlog.finish_batch_run(conn, policy.SCHEMA, run_id, "success", item_count=len(out.rows))
                conn.commit()
            else:
                n_m, n_c = len(out.hits), len(out.cands)
                n_x = len(out.rows) - n_m - n_c
                conn.rollback()
        except Exception as e:
            conn.rollback()
            if run_id is not None:
                batchlog.finish_batch_run(conn, policy.SCHEMA, run_id, "failed",
                                          error_msg=f"{type(e).__name__}: {e}"[:500])
                conn.commit()
            print(f"매칭 실패: {type(e).__name__}: {e}")
            return 1

    title_of = {r[0]: r[1] for r in out.rows}
    for aid, found in out.hits.items():
        who = ", ".join(f"{names.get(pid, pid)}({how})" for pid, how in found.items())
        print(f"  매칭 {aid}: {who} | {title_of[aid][:80]}")
    for aid, cands in out.cands.items():
        who = ", ".join(f"{c.name}[{c.cue}]" for c in cands)
        print(f"  후보 {aid}: {who} | {title_of[aid][:80]}")
    prefix = "DRY-RUN " if dry_run else ""
    target = f"excluded 재검사(최근 {recheck_days}일)" if recheck_days else "new"
    print(f"{prefix}매칭: 별칭 {matcher.alias_count}개, {target} 기사 {len(out.rows)}건 → "
          f"matched {n_m} / candidate {n_c} / excluded {n_x}" + (" (DB 변경 없음)" if dry_run else ""))
    return 0
