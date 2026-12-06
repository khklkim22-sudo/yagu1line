"""묶기 DB 읽기·쓰기 (2단계 4회차). 판정은 processor/cluster.py.

쓰는 것 (실제 실행만, --dry-run은 SELECT만):
  story          새 사건 insert (headline = 첫 기사 제목, rep_article_id = 첫 기사, status 'draft')
                 기사를 붙일 때 article_count·first_at·last_at 갱신
  article        story_id, status 'clustered' (status = 'new'인 행만 — 동시에 다른 실행이 묶었으면 건너뜀)
  story_team     구단 태그 (on conflict do nothing). 해외야구는 team_id 99 (migrations/009)
기사 하나마다 트랜잭션 하나: 중간에 실패해도 앞에서 묶은 기사는 남는다.
합치기(8회차, save_merge): 묶음 하나마다 트랜잭션 하나. 흡수된 사건은 status 'merged' + merged_into (migrations/010).
요약(11회차, save_summary): story.summary_line·summarized_at·summary_article_count (migrations/011). 사건 하나마다 트랜잭션 하나.
"""

from __future__ import annotations

from datetime import datetime

from psycopg import sql

from newscore.store import table
from processor.cluster import Decision, MergeGroup, Story
from processor.summary import SummaryArticle, SummaryRules, SummaryStory, needs_summary


def load_team_ids(conn, schema: str) -> dict[str, int]:
    rows = conn.execute(sql.SQL("select code, team_id from {}").format(table(schema, "team"))).fetchall()
    return {code: tid for code, tid in rows}


def load_new_articles(conn, schema: str, limit: int | None) -> list[tuple[int, str, datetime]]:
    """묶이지 않은 기사 (article_id, title, published_at), 발행 순."""
    return conn.execute(
        sql.SQL("""
            select article_id, title, published_at from {}
             where status = 'new' and story_id is null
             order by published_at, article_id
             limit %s
        """).format(table(schema, "article")),
        (limit,),
    ).fetchall()


def load_articles_between(conn, schema: str, start: datetime, end: datetime,
                          limit: int | None) -> list[tuple[int, str, datetime]]:
    """다시 묶기 시험용 (cluster --dry-run --replay): 기간 [start, end) 기사, 상태와 상관없이 발행 순."""
    return conn.execute(
        sql.SQL("""
            select article_id, title, published_at from {}
             where published_at >= %s and published_at < %s
             order by published_at, article_id
             limit %s
        """).format(table(schema, "article")),
        (start, end, limit),
    ).fetchall()


def load_idf_titles(conn, schema: str, days: int) -> list[tuple[int, str]]:
    return conn.execute(
        sql.SQL("select article_id, title from {} where published_at >= now() - make_interval(days => %s)")
           .format(table(schema, "article")),
        (days,),
    ).fetchall()


def load_window_stories(conn, schema: str, since: datetime) -> list[Story]:
    """last_at이 since 이후인 기존 사건과 소속 기사 제목·구단 코드 (벡터는 부르는 쪽이 채운다).

    구단 코드는 사건 합치기 후보 조건(구단 공유)에 쓴다 (7회차).
    locked = 게시·숨김이거나 관리자가 검수한 사건 (migrations/013 reviewed_at, 관리자 2회차) → 자동 합치기에서 뺀다.
    """
    rows = conn.execute(
        sql.SQL("""
            select s.story_id, s.headline, s.rep_article_id, s.first_at, s.last_at, a.title,
                   (select array_agg(tm.code) from {story_team} st join {team} tm using (team_id)
                     where st.story_id = s.story_id),
                   (s.status <> 'draft' or s.reviewed_at is not null) as locked
              from {story} s join {article} a on a.story_id = s.story_id
             where s.last_at >= %s and s.status <> 'merged'
             order by s.story_id, a.published_at, a.article_id
        """).format(story=table(schema, "story"), article=table(schema, "article"),
                    story_team=table(schema, "story_team"), team=table(schema, "team")),
        (since,),
    ).fetchall()
    stories: dict[int, Story] = {}
    for sid, headline, rep, first_at, last_at, title, teams, locked in rows:
        s = stories.get(sid)
        if s is None:
            s = stories[sid] = Story(key=sid, headline=headline, rep_article_id=rep, first_at=first_at, last_at=last_at,
                                     teams=set(teams or ()), locked=locked)
        s.titles.append(title)
    return list(stories.values())


class _AlreadyClustered(Exception):
    pass


def save_decision(conn, schema: str, d: Decision, story: Story, published_at: datetime,
                  team_ids: dict[str, int], key_to_id: dict[int, int]) -> bool:
    """판정 하나를 DB에 쓴다. 기사가 이미 묶여 있으면 아무것도 쓰지 않고 False."""
    if not d.clustered:
        return False
    st, ar, tm = table(schema, "story"), table(schema, "article"), table(schema, "story_team")
    new_id = None
    try:
        with conn.transaction():
            sid = story.key if story.key > 0 else key_to_id.get(story.key)
            if sid is None:
                sid = new_id = conn.execute(
                    sql.SQL("""insert into {} (headline, rep_article_id, article_count, first_at, last_at)
                               values (%s, %s, 0, %s, %s) returning story_id""").format(st),
                    (story.headline, story.rep_article_id, published_at, published_at),
                ).fetchone()[0]
            cur = conn.execute(
                sql.SQL("update {} set story_id = %s, status = 'clustered' "
                        "where article_id = %s and status = 'new' and story_id is null").format(ar),
                (sid, d.article_id),
            )
            if cur.rowcount != 1:
                raise _AlreadyClustered
            conn.execute(
                sql.SQL("""update {st} set article_count = (select count(*) from {ar} where story_id = %(sid)s),
                                          first_at = least(first_at, %(at)s), last_at = greatest(last_at, %(at)s)
                            where story_id = %(sid)s""").format(st=st, ar=ar),
                {"sid": sid, "at": published_at},
            )
            for code in d.teams:
                conn.execute(sql.SQL("insert into {} (story_id, team_id) values (%s, %s) on conflict do nothing")
                             .format(tm), (sid, team_ids[code]))
    except _AlreadyClustered:
        return False
    if new_id is not None:
        key_to_id[story.key] = new_id
    return True


def load_story_articles(conn, schema: str, min_count: int, limit: int,
                        story_ids: list[int] | None = None) -> list[tuple]:
    """검수용 (cluster-report): 사건과 소속 기사 제목. 기사 수 많은 사건부터 limit개.

    story_ids를 주면 그 사건만 (min_count·limit 무시).
    돌려주는 행: (story_id, article_count, headline, 구단 코드들, article_id, published_at, 매체, 제목)
    """
    t = {name: table(schema, name) for name in ("story", "story_team", "team", "article", "source")}
    if story_ids:
        where, params = sql.SQL("s.story_id = any(%(ids)s)"), {"ids": story_ids}
        limit_sql = sql.SQL("")
    else:
        where, params = sql.SQL("s.article_count >= %(min)s"), {"min": min_count, "limit": limit}
        limit_sql = sql.SQL("limit %(limit)s")
    return conn.execute(
        sql.SQL("""
            with picked as (
                select s.story_id, s.article_count, s.headline from {story} s
                 where {where}
                 order by s.article_count desc, s.story_id
                 {limit}
            )
            select p.story_id, p.article_count, p.headline,
                   (select string_agg(tm.code, ',' order by tm.code)
                      from {story_team} st join {team} tm using (team_id)
                     where st.story_id = p.story_id),
                   a.article_id, a.published_at, src.name, a.title
              from picked p
              join {article} a on a.story_id = p.story_id
              join {source} src on src.source_id = a.source_id
             order by p.article_count desc, p.story_id, a.published_at, a.article_id
        """).format(where=where, limit=limit_sql, **t),
        params,
    ).fetchall()


def save_merge(conn, schema: str, group: MergeGroup, key_to_id: dict[int, int]) -> str | None:
    """합치기 묶음 하나를 DB에 쓴다 (8회차, migrations/010). 트랜잭션 하나. 성공이면 None, 건너뛰면 이유.

    흡수된 사건의 기사를 남는 사건으로 옮기고, 구단 태그를 더하고, 남는 사건의 기사 수·첫/마지막 시각을 다시 계산한다.
    흡수된 사건 행은 지우지 않고 status 'merged' + merged_into + article_count 0 (12/5 사용자 결정).
    흡수된 사건의 story_team 행은 남겨 둔다 (merged는 화면에 안 나오므로 해가 없다, 배치가 DELETE를 하지 않게).
    draft 사건끼리만 합친다 — 공개(published) 사건이 섞이면 건너뛴다 (12/5 사용자 결정).
    관리자가 검수한 사건(reviewed_at)이 섞여도 건너뛴다 (관리자 2회차, 설계 D5).
    """
    def db_id(key: int) -> int | None:
        return key if key > 0 else key_to_id.get(key)

    target = db_id(group.target_key)
    absorbed = [db_id(k) for k in group.absorbed_keys]
    if target is None or None in absorbed:
        return "DB에 저장되지 않은 사건이 있음 (기사 저장을 건너뛴 사건)"
    st, ar, tm = table(schema, "story"), table(schema, "article"), table(schema, "story_team")
    ids = [target, *absorbed]
    with conn.transaction():
        rows = conn.execute(sql.SQL("select story_id, status, reviewed_at is not null from {} "
                                    "where story_id = any(%s) for update").format(st), (ids,)).fetchall()
        status = {sid: s for sid, s, _ in rows}
        if len(status) != len(ids):
            return "사건 행이 없음"
        not_draft = {sid: s for sid, s in status.items() if s != "draft"}
        if not_draft:
            return f"draft가 아닌 사건: {not_draft}"
        reviewed = [sid for sid, _, r in rows if r]
        if reviewed:   # 판정 뒤 관리자가 손댄 사건 (관리자 2회차, 설계 D5)
            return f"관리자가 검수한 사건: {reviewed}"
        conn.execute(sql.SQL("update {} set story_id = %s where story_id = any(%s)").format(ar), (target, absorbed))
        conn.execute(sql.SQL("""insert into {tm} (story_id, team_id)
                                select %s, team_id from {tm} where story_id = any(%s)
                                on conflict do nothing""").format(tm=tm), (target, absorbed))
        conn.execute(sql.SQL("""update {st} set article_count = a.n, first_at = a.first_at, last_at = a.last_at
                                  from (select count(*) n, min(published_at) first_at, max(published_at) last_at
                                          from {ar} where story_id = %(t)s) a
                                 where story_id = %(t)s""").format(st=st, ar=ar), {"t": target})
        conn.execute(sql.SQL("update {} set status = 'merged', merged_into = %s, article_count = 0 "
                             "where story_id = any(%s)").format(st), (target, absorbed))
    return None


def has_merged_column(conn, schema: str) -> bool:
    """migrations/010(story.merged_into)이 적용됐는지. 실제 실행 전에 확인한다."""
    return conn.execute(
        "select 1 from information_schema.columns where table_schema = %s and table_name = 'story' "
        "and column_name = 'merged_into'", (schema,)).fetchone() is not None


# --- 한 줄 요약 (10회차 읽기, 11회차 저장) ---

SUMMARY_STATUSES = ("draft", "published")    # 요약 대상 사건 상태. merged(흡수된 사건)·hidden은 요약하지 않는다


def has_summary_count_column(conn, schema: str) -> bool:
    """migrations/011(story.summary_article_count)이 적용됐는지. summarize 전에 확인한다."""
    return conn.execute(
        "select 1 from information_schema.columns where table_schema = %s and table_name = 'story' "
        "and column_name = 'summary_article_count'", (schema,)).fetchone() is not None


def pick_summary_targets(conn, schema: str, rules: SummaryRules, limit: int | None) -> list[int]:
    """요약할 사건 번호, 최근 기사가 있는 사건부터 (11회차).
    SQL은 '요약 안 함 또는 그 뒤 기사가 늘어난 사건'만 읽고, 다시 요약할지는 needs_summary(설정 기준)가 정한다."""
    rows = conn.execute(
        sql.SQL("""select story_id, article_count, summary_article_count from {}
                    where status = any(%s) and article_count > 0 and summary_by = 'auto'
                      and (summary_article_count is null or article_count > summary_article_count)
                    order by last_at desc, story_id""").format(table(schema, "story")),
        (list(SUMMARY_STATUSES),),
    ).fetchall()
    ids = [sid for sid, count, summarized in rows if needs_summary(count, summarized, rules)]
    return ids if limit is None else ids[:limit]


def save_summary(conn, schema: str, story_id: int, summary: str | None, article_count: int) -> bool:
    """요약을 저장한다 (11회차). 트랜잭션 하나. summary None = 요약을 비움(사진 사건·검사 실패)이어도
    summarized_at·summary_article_count는 기록해 다음 기준까지 다시 시도하지 않는다.
    article_count는 요약 입력을 읽을 때의 기사 수. 그 사이 사건이 합쳐졌거나(merged) 상태가 바뀌었으면 False.
    관리자가 고친 요약(summary_by = 'admin', migrations/013)은 덮어쓰지 않는다 (관리자 2회차, 설계 D5)."""
    with conn.transaction():
        cur = conn.execute(
            sql.SQL("""update {} set summary_line = %s, summarized_at = now(), summary_article_count = %s
                        where story_id = %s and status = any(%s) and summary_by = 'auto'""").format(table(schema, "story")),
            (summary, article_count, story_id, list(SUMMARY_STATUSES)),
        )
        return cur.rowcount == 1


def load_summary_stories(conn, schema: str, story_ids: list[int], with_desc: bool) -> list[SummaryStory]:
    """요약 입력: 사건(draft·published만)과 소속 기사(발행 순). with_desc면 rss_desc도 읽는다 (처리용, 화면 노출 금지)."""
    t = {name: table(schema, name) for name in ("story", "story_team", "team", "article", "source")}
    rows = conn.execute(
        sql.SQL("""
            select s.story_id, s.article_count, s.headline,
                   coalesce((select string_agg(tm.code, ',' order by tm.code)
                               from {story_team} st join {team} tm using (team_id)
                              where st.story_id = s.story_id), ''),
                   a.article_id, a.title, src.name, a.published_at,
                   case when %(with_desc)s then a.rss_desc end
              from {story} s
              join {article} a on a.story_id = s.story_id
              join {source} src on src.source_id = a.source_id
             where s.story_id = any(%(ids)s) and s.status = any(%(statuses)s)
             order by s.story_id, a.published_at, a.article_id
        """).format(**t),
        {"ids": story_ids, "with_desc": with_desc, "statuses": list(SUMMARY_STATUSES)},
    ).fetchall()
    stories: dict[int, SummaryStory] = {}
    for sid, count, headline, teams, aid, title, source, published_at, desc in rows:
        s = stories.get(sid)
        if s is None:
            s = stories[sid] = SummaryStory(sid, count, headline, teams)
        s.articles.append(SummaryArticle(aid, title, source, published_at, desc))
    order = {sid: i for i, sid in enumerate(story_ids)}
    return sorted(stories.values(), key=lambda s: order[s.story_id])
