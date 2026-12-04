"""수집 실행: python -m collector run [--dry-run] [--feed-id N]

피드 하나의 처리 순서
  1. batch_run에 'running' 기록 후 바로 커밋 (도중에 죽어도 흔적이 남게)
  2. 조건부 요청으로 피드 받기 (304면 기사 처리 생략)
  3. 파싱 → 링크 정규화 → (needs_filter면) 야구 필터 → 피드 안 중복 제거
  4. 한 트랜잭션으로: article INSERT, feed 성공 갱신, batch_run 완료 → 커밋
  실패하면 롤백하고, 새 트랜잭션으로 feed 실패 횟수 +1, batch_run 'failed' 기록

피드 하나가 실패해도 다음 피드는 계속 처리한다.
종료 코드: 연속 실패가 ALERT_FAIL_COUNT회 이상인 피드가 있거나 DB 접속이 안 되면 1
          → GitHub Actions가 실패로 표시하고 메일로 알려 준다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from collector import db
from collector.fetcher import FetchError, fetch_feed
from collector.filters import is_baseball_article
from collector.parser import ParsedFeed, parse_feed
from collector.settings import get_settings
from collector.urlnorm import clean_url, url_hash

ALERT_FAIL_COUNT = 3           # 연속 실패가 이 횟수가 되면 종료 코드 1
DRY_RUN_LIST_LIMIT = 20        # dry-run에서 제목을 보여 줄 최대 건수


@dataclass
class PrepareStats:
    fetched: int = 0           # 피드 항목 수 (제목·링크 있는 것)
    invalid_link: int = 0      # http(s)가 아닌 링크
    excluded: int = 0          # 야구 필터에서 제외
    dup_in_feed: int = 0       # 같은 피드 안에서 정규화 후 같은 주소
    no_date: int = 0           # pubDate 없음·해석 실패 → 수집 시각으로 대체
    excluded_titles: list[str] = field(default_factory=list)


def prepare_articles(parsed: ParsedFeed, needs_filter: bool,
                     fallback_time: datetime) -> tuple[list[dict], PrepareStats]:
    """파싱 결과를 article 테이블에 넣을 형태로 바꾼다. DB를 쓰지 않는 순수 함수."""
    stats = PrepareStats(fetched=len(parsed.items))
    articles: list[dict] = []
    seen: set[str] = set()

    for item in parsed.items:
        try:
            url = clean_url(item.link)
            h = url_hash(item.link)
        except ValueError:
            stats.invalid_link += 1
            continue

        if needs_filter:
            result = is_baseball_article(item.link, item.title, item.categories)
            if not result.keep:
                stats.excluded += 1
                stats.excluded_titles.append(item.title)
                continue

        if h in seen:
            stats.dup_in_feed += 1
            continue
        seen.add(h)

        published_at = item.published_at
        if published_at is None:
            stats.no_date += 1
            published_at = fallback_time

        articles.append({
            "url": url,
            "url_hash": h,
            "title": item.title,
            "rss_desc": item.description,
            "published_at": published_at,
        })
    return articles, stats


def _stats_text(stats: PrepareStats) -> str:
    parts = [f"항목 {stats.fetched}"]
    for label, n in (("필터 제외", stats.excluded), ("피드 내 중복", stats.dup_in_feed),
                     ("잘못된 링크", stats.invalid_link), ("날짜 없음", stats.no_date)):
        if n:
            parts.append(f"{label} {n}")
    return " · ".join(parts)


def _collect_one(conn, feed: db.FeedRow, settings, dry_run: bool) -> int | None:
    """피드 하나 수집. 실패했으면 갱신된 fail_count, 아니면 None을 돌려준다."""
    label = f"[{feed.feed_id}] {feed.source_name}"
    run_id = None
    if not dry_run:
        run_id = db.start_batch_run(conn, feed.feed_id)
        conn.commit()

    try:
        result = fetch_feed(feed.feed_url, etag=feed.etag, last_modified=feed.last_modified,
                            user_agent=settings.user_agent, timeout=settings.timeout)

        if result.not_modified:
            print(f"{label}: 변경 없음 (304)")
            if not dry_run:
                db.mark_feed_success(conn, feed.feed_id, 304, result.etag, result.last_modified)
                db.finish_batch_run(conn, run_id, "not_modified", item_count=0)
                conn.commit()
            return None

        parsed = parse_feed(result.content or b"")
        if not parsed.items:
            # 200인데 항목이 하나도 없으면 주소가 바뀌었거나 피드가 깨졌을 가능성이 크다
            raise FetchError(f"항목 0건 ({parsed.warning or 'XML 경고 없음'})", status=result.status)

        articles, stats = prepare_articles(parsed, feed.needs_filter, db.utc_now(conn))

        if dry_run:
            known = db.existing_hashes(conn, [a["url_hash"] for a in articles])
            new = [a for a in articles if a["url_hash"] not in known]
            conn.rollback()  # SELECT만 했지만 열린 트랜잭션을 닫는다
            print(f"{label}: 새 기사 {len(new)} · 이미 있음 {len(articles) - len(new)} · {_stats_text(stats)}")
            for a in new[:DRY_RUN_LIST_LIMIT]:
                print(f"    + {a['title']}")
            if len(new) > DRY_RUN_LIST_LIMIT:
                print(f"    … 외 {len(new) - DRY_RUN_LIST_LIMIT}건")
            for title in stats.excluded_titles[:5]:
                print(f"    - (제외) {title}")
            return None

        inserted = db.insert_articles(conn, feed, articles)
        db.mark_feed_success(conn, feed.feed_id, result.status, result.etag, result.last_modified)
        db.finish_batch_run(conn, run_id, "success", item_count=inserted)
        conn.commit()
        print(f"{label}: 새 기사 {inserted} · 이미 있음 {len(articles) - inserted} · {_stats_text(stats)}")
        return None

    except Exception as e:  # 피드 하나의 실패가 전체를 멈추지 않도록 모든 오류를 받는다
        conn.rollback()
        status = e.status if isinstance(e, FetchError) else None
        message = f"{type(e).__name__}: {e}"[:1000]
        if dry_run:
            print(f"{label}: 실패 — {message}")
            return None
        fail_count = db.mark_feed_failure(conn, feed.feed_id, status)
        db.finish_batch_run(conn, run_id, "failed", error_msg=message)
        conn.commit()
        print(f"{label}: 실패 (연속 {fail_count}회) — {message}")
        return fail_count


def run_collect(dry_run: bool = False, feed_id: int | None = None) -> int:
    """수집 전체 실행. 반환값은 종료 코드."""
    settings = get_settings()
    if not settings.database_url:
        print("DATABASE_URL이 없습니다. .env 파일(로컬)이나 GitHub Secrets를 확인하세요.")
        return 1

    mode = "DRY-RUN (DB에 쓰지 않음)" if dry_run else "수집"
    try:
        conn = db.connect(settings.database_url)
    except Exception as e:
        print(f"DB 접속 실패: {type(e).__name__}: {e}")
        return 1

    alert_feeds = []
    with conn:
        feeds = db.fetch_due_feeds(conn, feed_id)
        conn.rollback()
        print(f"{mode} 시작 · 대상 피드 {len(feeds)}개")
        if not feeds and feed_id is not None:
            print(f"feed_id={feed_id}인 활성 피드가 없습니다.")

        for feed in feeds:
            fail_count = _collect_one(conn, feed, settings, dry_run)
            if fail_count is not None and fail_count >= ALERT_FAIL_COUNT:
                alert_feeds.append(f"[{feed.feed_id}] {feed.source_name} 연속 {fail_count}회")

    if alert_feeds:
        print("⚠ 연속 실패 피드: " + ", ".join(alert_feeds))
        return 1
    print("완료")
    return 0
