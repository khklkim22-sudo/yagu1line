"""DB 접근 (psycopg 3): feed 조회·상태 갱신, article 적재. batch_run은 batchlog.py.

스키마
- 모든 테이블 이름 앞에 서비스의 스키마를 붙인다 (예: "public"."feed", "klb"."feed").
  접속 역할의 search_path에 기대지 않으려는 것이다.
- 스키마·컬럼 이름은 psycopg.sql.Identifier로 감싸 SQL 주입을 막는다.

트랜잭션 방식
- psycopg는 기본적으로 첫 SQL에서 트랜잭션을 시작하고 commit()할 때까지 유지한다.
- 커밋은 호출하는 쪽(pipeline.py)에서 단위를 정해 한다.

읽고 쓰는 컬럼 목록은 docs/newscore-contract.md에 정리되어 있다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import psycopg
from psycopg import sql
from psycopg.rows import dict_row


def table(schema: str, name: str) -> sql.Identifier:
    """"스키마"."테이블" 식별자."""
    return sql.Identifier(schema, name)


@dataclass
class FeedRow:
    feed_id: int
    source_id: int | None                       # klb는 NULL 가능 (매체를 기사별로 정하는 피드)
    source_name: str
    feed_url: str
    etag: str | None
    last_modified: str | None
    fail_count: int
    attrs: dict = field(default_factory=dict)   # 서비스 전용 컬럼 (야구한줄: needs_filter)


def connect(database_url: str, application_name: str) -> psycopg.Connection:
    # prepare_threshold=None: Supabase 풀러(특히 transaction 모드)는
    # 서버 측 prepared statement를 지원하지 않을 수 있어 끈다.
    return psycopg.connect(
        database_url,
        prepare_threshold=None,
        connect_timeout=15,
        application_name=application_name,
    )


def fetch_due_feeds(
    conn: psycopg.Connection,
    schema: str,
    *,
    due_grace: str,
    feed_id: int | None = None,
    due_feed_ids: list[int] | None = None,
    extra_columns: tuple[str, ...] = (),
) -> list[FeedRow]:
    """수집할 피드 목록.

    - 기본: 활성 피드 중 last_success_at + fetch_interval - due_grace가 지난 것
      (GitHub Actions 크론이 늦게 도는 일이 잦아 due_grace만큼 여유를 둔다)
    - due_feed_ids 지정: 서비스가 고른 피드 id 중 활성인 것 (수집 간격 판정은 서비스가 이미 함)
      klb는 league_window 주기(TECH_SPEC 4-2)로 고른 목록을 넘긴다.
    - feed_id 지정: 간격과 관계없이 그 피드만 (활성 피드여야 함). due_feed_ids보다 우선
    - extra_columns: 함께 읽을 서비스 전용 feed 컬럼 → FeedRow.attrs
    - source는 LEFT JOIN: source_id가 NULL인 피드(klb)도 포함한다. 매체가 있으면 매체도 활성이어야 한다.
    """
    extra = sql.SQL("").join(
        sql.SQL(", f.{}").format(sql.Identifier(c)) for c in extra_columns
    )
    query = sql.SQL("""
        select f.feed_id, f.source_id, coalesce(s.name, '(매체 미지정)') as source_name, f.feed_url,
               f.etag, f.last_modified, f.fail_count{extra}
          from {feed} f
          left join {source} s on s.source_id = f.source_id
         where f.is_active
           and (f.source_id is null or s.is_active)
    """).format(extra=extra, feed=table(schema, "feed"), source=table(schema, "source"))
    params: dict = {}
    if feed_id is not None:
        query += sql.SQL(" and f.feed_id = %(feed_id)s")
        params["feed_id"] = feed_id
    elif due_feed_ids is not None:
        query += sql.SQL(" and f.feed_id = any(%(ids)s::int[])")
        params["ids"] = list(due_feed_ids)
    else:
        query += sql.SQL("""
           and (f.last_success_at is null
                or f.last_success_at + f.fetch_interval - %(grace)s::interval <= now())
        """)
        params["grace"] = due_grace
    query += sql.SQL(" order by f.feed_id")

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(query, params)
        rows = cur.fetchall()
    return [
        FeedRow(
            feed_id=r["feed_id"], source_id=r["source_id"], source_name=r["source_name"],
            feed_url=r["feed_url"], etag=r["etag"], last_modified=r["last_modified"],
            fail_count=r["fail_count"], attrs={c: r[c] for c in extra_columns},
        )
        for r in rows
    ]


def existing_hashes(conn: psycopg.Connection, schema: str, hashes: list[str]) -> set[str]:
    """이미 저장된 url_hash (dry-run에서 새 기사·중복을 구분하는 데 씀)."""
    if not hashes:
        return set()
    with conn.cursor() as cur:
        # url_hash가 char(64)라서 배열도 bpchar[]로 맞춰야 UNIQUE 인덱스를 탄다
        cur.execute(
            sql.SQL("select url_hash from {} where url_hash = any(%s::bpchar[])")
               .format(table(schema, "article")),
            (hashes,),
        )
        return {row[0] for row in cur.fetchall()}


def insert_articles(conn: psycopg.Connection, schema: str, feed: FeedRow, articles: list[dict]) -> int:
    """기사를 한 번에 넣고 새로 들어간 건수를 돌려준다. 이미 있는 url_hash는 건너뛴다.

    unnest로 배열 여러 개를 행으로 펼쳐서 INSERT 한 문장으로 처리한다 (왕복 1회).
    articles의 각 항목: url, url_hash, title, rss_desc, published_at, status
    """
    if not articles:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("""
            insert into {article} (source_id, feed_id, url, url_hash, title, rss_desc, published_at, status)
            select %(source_id)s, %(feed_id)s, u.url, u.url_hash, u.title, u.rss_desc, u.published_at, u.status
              from unnest(%(urls)s::text[], %(hashes)s::text[], %(titles)s::text[],
                          %(descs)s::text[], %(pubs)s::timestamptz[], %(statuses)s::text[])
                   as u(url, url_hash, title, rss_desc, published_at, status)
            on conflict (url_hash) do nothing
            """).format(article=table(schema, "article")),
            {
                "source_id": feed.source_id,
                "feed_id": feed.feed_id,
                "urls": [a["url"] for a in articles],
                "hashes": [a["url_hash"] for a in articles],
                "titles": [a["title"] for a in articles],
                "descs": [a["rss_desc"] for a in articles],
                "pubs": [a["published_at"] for a in articles],
                "statuses": [a["status"] for a in articles],
            },
        )
        return cur.rowcount


def mark_feed_success(conn, schema: str, feed_id: int, http_status: int,
                      etag: str | None, last_modified: str | None) -> None:
    """200·304: 시도·성공 시각, 상태, 조건부 요청 값 저장, 연속 실패 횟수 초기화."""
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("""
            update {feed}
               set last_fetched_at  = now(),
                   last_success_at  = now(),
                   last_http_status = %s,
                   etag             = %s,
                   last_modified    = %s,
                   fail_count       = 0
             where feed_id = %s
            """).format(feed=table(schema, "feed")),
            (http_status, etag, last_modified, feed_id),
        )


def mark_feed_failure(conn, schema: str, feed_id: int, http_status: int | None) -> int:
    """실패: 시도 시각 기록, 연속 실패 횟수 +1. 응답이 없던 오류(타임아웃 등)는 상태를 NULL로 둔다.
    갱신된 fail_count를 돌려준다."""
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("""
            update {feed}
               set last_fetched_at  = now(),
                   fail_count       = fail_count + 1,
                   last_http_status = %s
             where feed_id = %s
            returning fail_count
            """).format(feed=table(schema, "feed")),
            (http_status, feed_id),
        )
        return cur.fetchone()[0]


def utc_now(conn) -> datetime:
    """DB 서버 시각 (pubDate가 없는 기사의 발행 시각 대신 사용)."""
    with conn.cursor() as cur:
        cur.execute("select now()")
        return cur.fetchone()[0]
