"""article 적재 테스트: url_hash가 이미 있으면 넣지 않는다 (ON CONFLICT DO NOTHING).

- 기본 테스트는 DB 없이 가짜 연결로 SQL과 인자를 검사한다.
- 실제 DB 테스트는 환경 변수 TEST_DATABASE_URL이 있을 때만 돈다.
  세션 전용 임시 테이블(pg_temp)만 만들고 마지막에 롤백하므로 실제 테이블은 건드리지 않는다.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from psycopg import sql

from newscore import store
from newscore.store import FeedRow

FEED = FeedRow(feed_id=6, source_id=5, source_name="테스트", feed_url="https://a.com/rss",
               etag=None, last_modified=None, fail_count=0)
PUB = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)


def article(h: str, title: str = "제목", status: str = "new") -> dict:
    return {"url": f"https://a.com/{h}", "url_hash": h.ljust(64, "0"), "title": title,
            "rss_desc": None, "published_at": PUB, "status": status}


# --- 가짜 연결: url_hash UNIQUE + ON CONFLICT DO NOTHING을 흉내 낸다 ---------------

class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.rowcount = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        self.conn.queries.append((query, params))
        inserted = 0
        for h in params["hashes"]:
            if h not in self.conn.stored:
                self.conn.stored.add(h)
                inserted += 1
        self.rowcount = inserted


class FakeConn:
    def __init__(self):
        self.queries = []
        self.stored: set[str] = set()

    def cursor(self, **kwargs):
        return FakeCursor(self)


def sql_text(query) -> str:
    """Composed SQL → 문자열 (식별자 인용 확인용, DB 연결 없이)."""
    def render(part):
        if isinstance(part, sql.Composed):
            return "".join(render(p) for p in part)
        if isinstance(part, sql.SQL):
            return part._obj
        if isinstance(part, sql.Identifier):
            return ".".join('"' + s.replace('"', '""') + '"' for s in part._obj)
        raise TypeError(type(part))
    return " ".join(render(query).split())


def test_빈_목록이면_DB를_부르지_않는다():
    conn = FakeConn()
    assert store.insert_articles(conn, "public", FEED, []) == 0
    assert conn.queries == []


def test_INSERT_문은_스키마를_붙이고_충돌을_무시한다():
    conn = FakeConn()
    store.insert_articles(conn, "public", FEED, [article("a")])
    text = sql_text(conn.queries[0][0])
    assert 'insert into "public"."article"' in text
    assert "on conflict (url_hash) do nothing" in text


def test_다른_스키마_이름을_그대로_쓴다():
    conn = FakeConn()
    store.insert_articles(conn, "klb", FEED, [article("a")])
    assert '"klb"."article"' in sql_text(conn.queries[0][0])


def test_인자에_피드와_기사_값이_들어간다():
    conn = FakeConn()
    store.insert_articles(conn, "public", FEED, [article("a", "가"), article("b", "나", "candidate")])
    params = conn.queries[0][1]
    assert params["source_id"] == 5 and params["feed_id"] == 6
    assert params["titles"] == ["가", "나"]
    assert params["statuses"] == ["new", "candidate"]


def test_이미_있는_url_hash는_건너뛰고_새로_들어간_건수를_돌려준다():
    conn = FakeConn()
    assert store.insert_articles(conn, "public", FEED, [article("a"), article("b")]) == 2
    assert store.insert_articles(conn, "public", FEED, [article("a"), article("b")]) == 0
    assert store.insert_articles(conn, "public", FEED, [article("b"), article("c")]) == 1


def test_스키마_이름의_따옴표도_안전하게_인용한다():
    conn = FakeConn()
    store.insert_articles(conn, 'x"; drop table article; --', FEED, [article("a")])
    assert '"x""; drop table article; --"."article"' in sql_text(conn.queries[0][0])


# --- 실제 PostgreSQL (선택) -------------------------------------------------

TEST_DB = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL이 없으면 건너뜀")
def test_실제_DB에서_중복은_무시된다():
    import psycopg

    with psycopg.connect(TEST_DB, prepare_threshold=None, connect_timeout=15) as conn:
        try:
            # 세션 전용 임시 테이블. 실제 article 테이블과 같은 핵심 제약만 둔다.
            conn.execute("""
                create temp table article (
                  article_id   bigserial primary key,
                  source_id    int not null,
                  feed_id      int not null,
                  url          text not null,
                  url_hash     char(64) not null unique,
                  title        text not null,
                  rss_desc     text,
                  published_at timestamptz not null,
                  collected_at timestamptz not null default now(),
                  status       varchar(10) not null default 'new'
                ) on commit drop
            """)
            assert store.insert_articles(conn, "pg_temp", FEED, [article("a"), article("b")]) == 2
            assert store.insert_articles(conn, "pg_temp", FEED, [article("a"), article("b")]) == 0
            assert store.insert_articles(conn, "pg_temp", FEED, [article("b"), article("c")]) == 1
            assert store.existing_hashes(conn, "pg_temp", [article("a")["url_hash"], "z" * 64]) \
                == {article("a")["url_hash"]}
            assert conn.execute("select count(*) from pg_temp.article").fetchone()[0] == 3
        finally:
            conn.rollback()
