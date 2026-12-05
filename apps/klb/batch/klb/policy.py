"""코리안리거 브리핑 수집 정책: newscore에 넘기는 서비스별 값, classify, 수집 대상 조회.

여기 있는 값은 klb의 원칙·운영 결정이다. 바꾸면 동작이 바뀐다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlsplit

from newscore.parse import Item
from newscore.urlnorm import load_url_rules
from psycopg import sql

from klb import CONFIG_DIR

SCHEMA = "klb"

# description 저장 최대 글자 수 (2026-12-04 결정: 200자로 시작, 1단계 1주 측정 후 재결정)
MAX_DESC_LEN = 200

# 시간대 없는 pubDate는 UTC로 본다 (2026-12-04 결정, TECH_SPEC 12장)
DEFAULT_TZ = timezone.utc

# 발행 시각이 수집 시각보다 이만큼 넘게 미래면 수집 시각으로 대체 (TECH_SPEC 12장)
# Bundesliga.com은 발행 시각을 앞당겨 적는 예약 발행이 있다 (2026-12-05 확인)
MAX_FUTURE = timedelta(minutes=10)

# 연속 실패가 이 횟수가 되면 알림·종료 코드 1 (TECH_SPEC 4-3)
ALERT_FAIL_COUNT = 5

# 수집 간격 여유. pg_cron은 10분마다 정확히 요청하지만 GitHub 실행 시작은 몇 초~몇 분 늦을 수 있어,
# 여유가 없으면 10분 주기 피드가 한 회차씩 건너뛰어진다 (2026-12-05 결정, TECH_SPEC 4-2)
DUE_GRACE = "2 minutes"

# 매칭 작업이 한 회차에 처리하는 new 기사 최대 건수 (TECH_SPEC 5-1). 밀린 기사는 다음 회차에 이어서 한다.
MATCH_LIMIT = 500

URL_RULES_PATH = CONFIG_DIR / "url_rules.yaml"

# 보관 기간 (TECH_SPEC 12장 [결정]). python -m klb retention 이 쓴다. 기준은 collected_at / started_at.
RETENTION_EXCLUDED_DAYS = 14      # excluded 기사 삭제
RETENTION_RSS_DESC_DAYS = 30      # article.rss_desc → NULL
RETENTION_BATCH_RUN_DAYS = 90     # batch_run 삭제

# 수집할 때 발행된 지 이 기간이 넘은 항목은 저장하지 않는다 (2026-12-05 결정, TECH_SPEC 12장).
# excluded 기사를 14일 뒤 지워도 피드에 남아 있으면 url_hash가 없어 다시 저장되기 때문에,
# 보관 기간보다 짧게 잡아 "삭제 → 재저장" 고리를 끊는다 (kicker 구단 피드 ~15일치, MLB.com은 몇 년 전 항목도 있음).
MAX_ITEM_AGE = timedelta(days=13)
# 1단계 7일 측정(12/5~12/12) 도중 수집 규칙을 바꾸지 않으려고 꺼 둔다. 12/12 판정 뒤 True로 바꾼다.
MAX_ITEM_AGE_ENABLED = False


def url_rules() -> dict:
    """klb URL 정규화 규칙 (TECH_SPEC 6장: 접두·/amp 제거 방식). 바꾸면 url_hash가 바뀐다."""
    return load_url_rules(URL_RULES_PATH)


# ---------------------------------------------------------------------------
# classify: 수집 단계에서는 차단 도메인과 (켜져 있으면) 너무 오래된 항목만 뺀다
#           (TECH_SPEC 3-2, 12장, 2026-12-05 결정). 선수 매칭·후보 발견은 별도 match 작업이 한다.
# ---------------------------------------------------------------------------

def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def is_blocked(url: str, blocked_domains: set[str]) -> bool:
    """기사 주소의 호스트가 차단 도메인이거나 그 하위 도메인이면 True.
    예: 차단 'example.com' → www.example.com, sports.example.com 모두 차단. 'notexample.com'은 아님."""
    host = _host(url)
    return any(host == d or host.endswith("." + d) for d in blocked_domains)


def is_too_old(item: Item, now: datetime, max_age: timedelta) -> bool:
    """발행 시각이 now보다 max_age 넘게 이전이면 True. 발행 시각이 없으면(해석 실패) False → 저장한다."""
    return item.published_at is not None and item.published_at < now - max_age


def make_classify(blocked_domains: set[str], *, now: datetime | None = None,
                  max_age: timedelta | None = None) -> Callable[[Item], str]:
    """수집 시작 때 읽은 차단 목록으로 classify를 만든다.

    max_age를 주면 그보다 오래된 항목도 exclude (저장하지 않음). 기본은 MAX_ITEM_AGE_ENABLED일 때만 MAX_ITEM_AGE.
    now는 시험용. 기본은 classify를 만드는 시각(수집 시작)이다.
    """
    blocked = {d.lower().strip() for d in blocked_domains if d and d.strip()}
    if max_age is None and MAX_ITEM_AGE_ENABLED:
        max_age = MAX_ITEM_AGE
    now = now or datetime.now(timezone.utc)

    def classify(item: Item) -> str:
        if is_blocked(item.url, blocked):
            return "exclude"
        if max_age is not None and is_too_old(item, now, max_age):
            return "exclude"
        return "keep"

    return classify


def load_blocklist(conn, schema: str = SCHEMA) -> set[str]:
    rows = conn.execute(sql.SQL("select domain from {}").format(sql.Identifier(schema, "blocklist"))).fetchall()
    return {r[0] for r in rows}


# ---------------------------------------------------------------------------
# 수집 대상: league_window 주기 (TECH_SPEC 4-2)
# ---------------------------------------------------------------------------

def due_feeds_query(schema: str = SCHEMA) -> sql.Composed:
    """지금 수집할 피드 id 조회. TECH_SPEC 4-2 쿼리 + 여유(DUE_GRACE).

    - 기본 주기는 feed.fetch_interval(30분), 열린 league_window가 있으면 창의 주기(10분)
    - 판정 기준은 last_fetched_at(마지막 시도). 실패한 피드도 주기마다 다시 시도한다.
    - 비활성 피드·매체도 여기서는 거르지 않는다 → newscore가 활성 여부를 다시 본다.
    """
    t = lambda name: sql.Identifier(schema, name)  # noqa: E731
    return sql.SQL("""
        with now_kst as (select (now() at time zone 'Asia/Seoul') as ts),
        active as (
          select w.league_id, w.fetch_interval
            from {league_window} w, now_kst n
           where extract(dow from n.ts)::smallint = any (w.dow)
             and case when w.start_kst <= w.end_kst
                      then n.ts::time between w.start_kst and w.end_kst
                      else n.ts::time >= w.start_kst or n.ts::time <= w.end_kst end
        ),
        eff as (
          select f.feed_id, f.last_fetched_at,
                 case
                   when f.feed_type = 'keyword' and exists (select 1 from active)
                     then (select min(fetch_interval) from active)
                   when f.league_id is not null
                        and exists (select 1 from active a where a.league_id = f.league_id)
                     then (select min(a.fetch_interval) from active a where a.league_id = f.league_id)
                   when f.player_id is not null and exists (
                          select 1 from {v_player_current} v
                            join {league} l on l.code = v.league_code
                            join active a on a.league_id = l.league_id
                           where v.player_id = f.player_id)
                     then interval '10 minutes'
                   else f.fetch_interval
                 end as eff_interval
            from {feed} f
           where f.is_active
        )
        select feed_id from eff
         where last_fetched_at is null
            or last_fetched_at + eff_interval - %(grace)s::interval <= now()
         order by last_fetched_at nulls first, feed_id
    """).format(league_window=t("league_window"), v_player_current=t("v_player_current"),
                league=t("league"), feed=t("feed"))


def due_feed_ids(conn, schema: str) -> list[int]:
    """newscore CollectOptions.due_feed_ids에 넘기는 함수."""
    rows = conn.execute(due_feeds_query(schema), {"grace": DUE_GRACE}).fetchall()
    return [r[0] for r in rows]
