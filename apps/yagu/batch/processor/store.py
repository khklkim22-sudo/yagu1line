"""묶기 DB 읽기·쓰기 (2단계 4회차). 판정은 processor/cluster.py.

쓰는 것 (실제 실행만, --dry-run은 SELECT만):
  story          새 사건 insert (headline = 첫 기사 제목, rep_article_id = 첫 기사, status 'draft')
                 기사를 붙일 때 article_count·first_at·last_at 갱신
  article        story_id, status 'clustered' (status = 'new'인 행만 — 동시에 다른 실행이 묶었으면 건너뜀)
  story_team     구단 태그 (on conflict do nothing). 해외야구는 team_id 99 (migrations/009)
기사 하나마다 트랜잭션 하나: 중간에 실패해도 앞에서 묶은 기사는 남는다.
"""

from __future__ import annotations

from datetime import datetime

from psycopg import sql

from newscore.store import table
from processor.cluster import Decision, Story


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
    """
    rows = conn.execute(
        sql.SQL("""
            select s.story_id, s.headline, s.rep_article_id, s.first_at, s.last_at, a.title,
                   (select array_agg(tm.code) from {story_team} st join {team} tm using (team_id)
                     where st.story_id = s.story_id)
              from {story} s join {article} a on a.story_id = s.story_id
             where s.last_at >= %s
             order by s.story_id, a.published_at, a.article_id
        """).format(story=table(schema, "story"), article=table(schema, "article"),
                    story_team=table(schema, "story_team"), team=table(schema, "team")),
        (since,),
    ).fetchall()
    stories: dict[int, Story] = {}
    for sid, headline, rep, first_at, last_at, title, teams in rows:
        s = stories.get(sid)
        if s is None:
            s = stories[sid] = Story(key=sid, headline=headline, rep_article_id=rep, first_at=first_at, last_at=last_at,
                                     teams=set(teams or ()))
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
