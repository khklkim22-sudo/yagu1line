"""피드 조회·상태 갱신 SQL 테스트 (DB 없이 가짜 연결로 SQL과 인자를 검사한다).

- 수집 대상 조회: source LEFT JOIN, 서비스가 고른 id(due_feed_ids), feed_id 우선
- 상태 갱신: 성공·실패 모두 last_fetched_at 기록 (klb 1단계 3회차, 2026-12-05)
"""

from __future__ import annotations

from newscore import store
from newscore.pipeline import CollectOptions, run_collect

from test_store import sql_text


class RecordingCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        self.conn.queries.append((sql_text(query), params))

    def fetchall(self):
        return self.conn.rows

    def fetchone(self):
        return (1,)


class RecordingConn:
    def __init__(self, rows=None):
        self.queries = []
        self.rows = rows or []

    def cursor(self, **kwargs):
        return RecordingCursor(self)

    def rollback(self):
        pass


def test_수집_대상_조회는_source를_LEFT_JOIN한다():
    conn = RecordingConn()
    store.fetch_due_feeds(conn, "klb", due_grace="5 minutes")
    text, params = conn.queries[0]
    assert 'left join "klb"."source" s' in text
    assert "(f.source_id is null or s.is_active)" in text
    assert "coalesce(s.name, '(매체 미지정)')" in text
    # 기본 판정은 그대로 (야구한줄)
    assert "f.last_success_at + f.fetch_interval - %(grace)s::interval <= now()" in text
    assert params == {"grace": "5 minutes"}


def test_서비스가_고른_id가_있으면_기본_간격_판정_대신_쓴다():
    conn = RecordingConn()
    store.fetch_due_feeds(conn, "klb", due_grace="5 minutes", due_feed_ids=[3, 8])
    text, params = conn.queries[0]
    assert "f.feed_id = any(%(ids)s::int[])" in text
    assert "fetch_interval" not in text
    assert params == {"ids": [3, 8]}


def test_빈_id_목록이면_아무_피드도_고르지_않는다():
    conn = RecordingConn()
    store.fetch_due_feeds(conn, "klb", due_grace="5 minutes", due_feed_ids=[])
    text, params = conn.queries[0]
    assert "any(%(ids)s::int[])" in text and params == {"ids": []}


def test_feed_id가_서비스_id보다_우선한다():
    conn = RecordingConn()
    store.fetch_due_feeds(conn, "klb", due_grace="5 minutes", feed_id=5, due_feed_ids=[3])
    text, params = conn.queries[0]
    assert "f.feed_id = %(feed_id)s" in text and "any(" not in text
    assert params == {"feed_id": 5}


def test_source_id가_NULL인_피드도_FeedRow가_된다():
    rows = [{"feed_id": 1, "source_id": None, "source_name": "(매체 미지정)",
             "feed_url": "https://x/rss", "etag": None, "last_modified": None, "fail_count": 0}]
    feeds = store.fetch_due_feeds(RecordingConn(rows), "klb", due_grace="5 minutes")
    assert feeds[0].source_id is None and feeds[0].source_name == "(매체 미지정)"


def test_성공하면_시도_시각과_성공_시각을_함께_기록한다():
    conn = RecordingConn()
    store.mark_feed_success(conn, "public", 6, 200, "e", "m")
    text, _ = conn.queries[0]
    assert "last_fetched_at = now()" in text and "last_success_at = now()" in text


def test_실패해도_시도_시각은_기록하고_성공_시각은_두지_않는다():
    conn = RecordingConn()
    store.mark_feed_failure(conn, "public", 6, 500)
    text, _ = conn.queries[0]
    assert "last_fetched_at = now()" in text and "last_success_at" not in text


def _options(**kw):
    return CollectOptions(max_desc_len=200, default_tz=None, url_rules={}, alert_fail_count=5,
                          due_grace="0 minutes", user_agent="t", timeout=1, **kw)


def test_run_collect는_서비스의_수집_대상_함수를_부른다(monkeypatch):
    calls = {}

    def due(conn, schema):
        calls["schema"] = schema
        return [3]

    def fake_fetch(conn, schema, **kw):
        calls["kw"] = kw
        return []

    monkeypatch.setattr(store, "fetch_due_feeds", fake_fetch)
    run_collect(RecordingConn(), "klb", lambda item: "keep", options=_options(due_feed_ids=due))
    assert calls["schema"] == "klb"
    assert calls["kw"]["due_feed_ids"] == [3]


def test_feed_id를_주면_서비스의_수집_대상_함수를_부르지_않는다(monkeypatch):
    def due(conn, schema):
        raise AssertionError("부르면 안 됨")

    captured = {}
    monkeypatch.setattr(store, "fetch_due_feeds", lambda conn, schema, **kw: captured.update(kw) or [])
    run_collect(RecordingConn(), "klb", lambda item: "keep",
                options=_options(due_feed_ids=due, feed_id=7))
    assert captured["feed_id"] == 7 and captured["due_feed_ids"] is None


def test_수집_대상_함수가_없으면_기본_판정(monkeypatch):
    captured = {}
    monkeypatch.setattr(store, "fetch_due_feeds", lambda conn, schema, **kw: captured.update(kw) or [])
    run_collect(RecordingConn(), "public", lambda item: "keep", options=_options())
    assert captured["due_feed_ids"] is None
