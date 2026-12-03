"""DB 접근 (psycopg 3). SQL은 모두 이 파일에 모은다.

트랜잭션 방식
- psycopg는 기본적으로 첫 SQL에서 트랜잭션을 시작하고 commit()할 때까지 유지한다.
- 커밋은 호출하는 쪽(run.py)에서 단위를 정해 한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

# GitHub Actions 크론은 몇 분씩 늦게 도는 일이 잦다.
# 직전 실행이 늦고 이번 실행이 제때 돌면 간격이 15분보다 짧아져 피드를 건너뛰게 되므로 여유를 둔다.
DUE_GRACE = "5 minutes"


@dataclass
class FeedRow:
    feed_id: int
    source_id: int
    source_name: str
    feed_url: str
    needs_filter: bool
    etag: str | None
    last_modified: str | None
    fail_count: int


def connect(database_url: str) -> psycopg.Connection:
    # prepare_threshold=None: Supabase 풀러(특히 transaction 모드)는
    # 서버 측 prepared statement를 지원하지 않을 수 있어 끈다.
    return psycopg.connect(
        database_url,
        prepare_threshold=None,
        connect_timeout=15,
        application_name="yagu1line-collector",
    )


def fetch_due_feeds(conn: psycopg.Connection, feed_id: int | None = None) -> list[FeedRow]:
    """수집할 피드 목록.

    - 기본: 활성 피드 중 fetch_interval이 지난 것
    - feed_id 지정: 간격과 관계없이 그 피드만 (활성 피드여야 함)
    """
    sql = """
        select f.feed_id, f.source_id, s.name as source_name, f.feed_url,
               f.needs_filter, f.etag, f.last_modified, f.fail_count
          from feed f
          join source s on s.source_id = f.source_id
         where f.is_active
           and s.is_active
    """
    params: dict = {}
    if feed_id is not None:
        sql += " and f.feed_id = %(feed_id)s"
        params["feed_id"] = feed_id
    else:
        sql += f"""
           and (f.last_success_at is null
                or f.last_success_at + f.fetch_interval - interval '{DUE_GRACE}' <= now())
        """
    sql += " order by f.feed_id"

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [FeedRow(**row) for row in cur.fetchall()]


def existing_hashes(conn: psycopg.Connection, hashes: list[str]) -> set[str]:
    """이미 저장된 url_hash (dry-run에서 새 기사·중복을 구분하는 데 씀)."""
    if not hashes:
        return set()
    with conn.cursor() as cur:
        # url_hash가 char(64)라서 배열도 bpchar[]로 맞춰야 UNIQUE 인덱스를 탄다
        cur.execute("select url_hash from article where url_hash = any(%s::bpchar[])", (hashes,))
        return {row[0] for row in cur.fetchall()}


def insert_articles(conn: psycopg.Connection, feed: FeedRow, articles: list[dict]) -> int:
    """기사를 한 번에 넣고 새로 들어간 건수를 돌려준다. 이미 있는 url_hash는 건너뛴다.

    unnest로 배열 여러 개를 행으로 펼쳐서 INSERT 한 문장으로 처리한다 (왕복 1회).
    """
    if not articles:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into article (source_id, feed_id, url, url_hash, title, rss_desc, published_at)
            select %(source_id)s, %(feed_id)s, u.url, u.url_hash, u.title, u.rss_desc, u.published_at
              from unnest(%(urls)s::text[], %(hashes)s::text[], %(titles)s::text[],
                          %(descs)s::text[], %(pubs)s::timestamptz[])
                   as u(url, url_hash, title, rss_desc, published_at)
            on conflict (url_hash) do nothing
            """,
            {
                "source_id": feed.source_id,
                "feed_id": feed.feed_id,
                "urls": [a["url"] for a in articles],
                "hashes": [a["url_hash"] for a in articles],
                "titles": [a["title"] for a in articles],
                "descs": [a["rss_desc"] for a in articles],
                "pubs": [a["published_at"] for a in articles],
            },
        )
        return cur.rowcount


def mark_feed_success(conn, feed_id: int, http_status: int,
                      etag: str | None, last_modified: str | None) -> None:
    """200·304: 성공 시각·상태·조건부 요청 값 저장, 연속 실패 횟수 초기화."""
    with conn.cursor() as cur:
        cur.execute(
            """
            update feed
               set last_success_at  = now(),
                   last_http_status = %s,
                   etag             = %s,
                   last_modified    = %s,
                   fail_count       = 0
             where feed_id = %s
            """,
            (http_status, etag, last_modified, feed_id),
        )


def mark_feed_failure(conn, feed_id: int, http_status: int | None) -> int:
    """실패: 연속 실패 횟수 +1. 응답이 없던 오류(타임아웃 등)는 상태를 NULL로 둔다.
    갱신된 fail_count를 돌려준다."""
    with conn.cursor() as cur:
        cur.execute(
            """
            update feed
               set fail_count       = fail_count + 1,
                   last_http_status = %s
             where feed_id = %s
            returning fail_count
            """,
            (http_status, feed_id),
        )
        return cur.fetchone()[0]


def start_batch_run(conn, feed_id: int, job_name: str = "collect") -> int:
    with conn.cursor() as cur:
        cur.execute(
            "insert into batch_run (job_name, feed_id, status) values (%s, %s, 'running') returning run_id",
            (job_name, feed_id),
        )
        return cur.fetchone()[0]


def finish_batch_run(conn, run_id: int, status: str,
                     item_count: int | None = None, error_msg: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            update batch_run
               set ended_at = now(), status = %s, item_count = %s, error_msg = %s
             where run_id = %s
            """,
            (status, item_count, error_msg, run_id),
        )


def utc_now(conn) -> datetime:
    """DB 서버 시각 (pubDate가 없는 기사의 발행 시각 대신 사용)."""
    with conn.cursor() as cur:
        cur.execute("select now()")
        return cur.fetchone()[0]
