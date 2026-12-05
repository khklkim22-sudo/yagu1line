"""공통 수집 루프: run_collect(conn, schema, classify, options=...)

서비스는 "우리 기사인가" 판단만 classify(item)로 넘긴다.
  'keep'      → 저장 (status 'new')
  'candidate' → 저장 (status 'candidate', 코리안리거 브리핑의 후보 발견용)
  'exclude'   → 저장하지 않고 건수만 센다

피드 하나의 처리 순서
  1. batch_run에 'running' 기록 후 바로 커밋 (도중에 죽어도 흔적이 남게)
  2. 조건부 요청으로 피드 받기 (304면 기사 처리 생략)
  3. 파싱 → 링크 정규화 → classify → 피드 안 중복 제거
  4. 한 트랜잭션으로: article INSERT, feed 성공 갱신, batch_run 완료 → 커밋
  실패하면 롤백하고, 새 트랜잭션으로 feed 실패 횟수 +1, batch_run 'failed' 기록

피드 하나가 실패해도 다음 피드는 계속 처리한다.
연속 실패가 alert_fail_count회 이상인 피드가 있으면 notifier로 알리고 exit_code 1을 돌려준다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from typing import Callable, Literal

from newscore import batchlog, store
from newscore.fetch import FetchError, fetch_feed
from newscore.notify import ConsoleNotifier, Notifier
from newscore.parse import Item, ParsedFeed, parse_feed
from newscore.urlnorm import clean_url, url_hash

Decision = Literal["keep", "candidate", "exclude"]
Classify = Callable[[Item], Decision]
# 서비스가 '지금 수집할 피드 id'를 고르는 함수 (conn, schema) → id 목록. klb: league_window 주기 (TECH_SPEC 4-2)
DueFeedIds = Callable[[object, str], list[int]]
_STATUS_BY_DECISION = {"keep": "new", "candidate": "candidate"}


@dataclass(frozen=True)
class CollectOptions:
    """서비스별 수집 설정. 원칙과 직결되는 값이라 기본값을 두지 않는 항목이 있다."""
    # 기본값 없음 (서비스가 반드시 정한다)
    max_desc_len: int              # description 저장 길이 (저작권 원칙)
    default_tz: tzinfo             # 시간대 없는 pubDate를 어느 시간대로 볼지
    url_rules: dict                # urlnorm.compile_url_rules 결과 (바뀌면 url_hash가 바뀜)
    alert_fail_count: int          # 연속 실패가 이 횟수 이상이면 알림·종료 코드 1
    due_grace: str                 # 수집 간격 여유 (interval 문자열, 예: '5 minutes')
    user_agent: str
    timeout: float
    # 선택
    job_name: str = "collect"
    feed_extra_columns: tuple[str, ...] = ()   # 함께 읽을 서비스 전용 feed 컬럼
    dry_run: bool = False                      # DB는 SELECT만
    feed_id: int | None = None                 # 이 피드만 (수집 간격 무시)
    due_feed_ids: DueFeedIds | None = None     # 없으면 newscore 기본 판정 (last_success_at + fetch_interval)
    max_future: timedelta | None = None        # 발행 시각이 수집 시각보다 이만큼 넘게 미래면 수집 시각으로 대체
                                               # (None = 대체 안 함, 야구한줄. klb는 10분 — TECH_SPEC 12장)
    dry_run_list_limit: int = 20               # dry-run에서 제목을 보여 줄 최대 건수
    notifier: Notifier = field(default_factory=ConsoleNotifier)


@dataclass
class PrepareStats:
    fetched: int = 0           # 피드 항목 수 (제목·링크 있는 것)
    invalid_link: int = 0      # http(s)가 아닌 링크
    excluded: int = 0          # classify가 'exclude'
    candidate: int = 0         # classify가 'candidate'
    dup_in_feed: int = 0       # 같은 피드 안에서 정규화 후 같은 주소
    no_date: int = 0           # pubDate 없음·해석 실패 → 수집 시각으로 대체
    future_date: int = 0       # pubDate가 max_future보다 미래 → 수집 시각으로 대체
    excluded_titles: list[str] = field(default_factory=list)


@dataclass
class CollectResult:
    feed_count: int = 0
    alert_feeds: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return 1 if self.alert_feeds else 0


def prepare_articles(parsed: ParsedFeed, feed: store.FeedRow, classify: Classify, *,
                     url_rules: dict, fallback_time: datetime,
                     lang: str | None = None,
                     max_future: timedelta | None = None) -> tuple[list[dict], PrepareStats]:
    """파싱 결과를 article 테이블에 넣을 형태로 바꾼다. DB를 쓰지 않는 순수 함수."""
    stats = PrepareStats(fetched=len(parsed.items))
    articles: list[dict] = []
    seen: set[str] = set()

    for fi in parsed.items:
        try:
            url = clean_url(fi.link, url_rules)
            h = url_hash(fi.link, url_rules)
        except ValueError:
            stats.invalid_link += 1
            continue

        item = Item(
            url=url, title=fi.title, desc=fi.description, published_at=fi.published_at,
            source_name=feed.source_name, source_url=fi.source_url, lang=lang,
            categories=tuple(fi.categories), feed_id=feed.feed_id, feed_attrs=dict(feed.attrs),
        )
        decision = classify(item)
        if decision not in ("keep", "candidate", "exclude"):
            raise ValueError(f"classify 결과는 keep/candidate/exclude 중 하나여야 합니다: {decision!r}")
        if decision == "exclude":
            stats.excluded += 1
            stats.excluded_titles.append(fi.title)
            continue

        if h in seen:
            stats.dup_in_feed += 1
            continue
        seen.add(h)
        if decision == "candidate":
            stats.candidate += 1

        published_at = fi.published_at
        if published_at is None:
            stats.no_date += 1
            published_at = fallback_time
        elif max_future is not None and published_at > fallback_time + max_future:
            stats.future_date += 1
            published_at = fallback_time

        articles.append({
            "url": url,
            "url_hash": h,
            "title": fi.title,
            "rss_desc": fi.description,
            "published_at": published_at,
            "status": _STATUS_BY_DECISION[decision],
        })
    return articles, stats


def _stats_text(stats: PrepareStats) -> str:
    parts = [f"항목 {stats.fetched}"]
    for label, n in (("필터 제외", stats.excluded), ("후보", stats.candidate),
                     ("피드 내 중복", stats.dup_in_feed),
                     ("잘못된 링크", stats.invalid_link), ("날짜 없음", stats.no_date),
                     ("미래 날짜", stats.future_date)):
        if n:
            parts.append(f"{label} {n}")
    return " · ".join(parts)


def _collect_one(conn, schema: str, feed: store.FeedRow, classify: Classify,
                 opt: CollectOptions) -> int | None:
    """피드 하나 수집. 실패했으면 갱신된 fail_count, 아니면 None을 돌려준다."""
    label = f"[{feed.feed_id}] {feed.source_name}"
    run_id = None
    if not opt.dry_run:
        run_id = batchlog.start_batch_run(conn, schema, opt.job_name, feed.feed_id)
        conn.commit()

    try:
        result = fetch_feed(feed.feed_url, etag=feed.etag, last_modified=feed.last_modified,
                            user_agent=opt.user_agent, timeout=opt.timeout)

        if result.not_modified:
            print(f"{label}: 변경 없음 (304)")
            if not opt.dry_run:
                store.mark_feed_success(conn, schema, feed.feed_id, 304, result.etag, result.last_modified)
                batchlog.finish_batch_run(conn, schema, run_id, "not_modified", item_count=0)
                conn.commit()
            return None

        parsed = parse_feed(result.content or b"", max_desc_len=opt.max_desc_len,
                            default_tz=opt.default_tz)
        if not parsed.items:
            # 200인데 항목이 하나도 없으면 주소가 바뀌었거나 피드가 깨졌을 가능성이 크다
            raise FetchError(f"항목 0건 ({parsed.warning or 'XML 경고 없음'})", status=result.status)

        articles, stats = prepare_articles(parsed, feed, classify, url_rules=opt.url_rules,
                                           fallback_time=store.utc_now(conn),
                                           max_future=opt.max_future)

        if opt.dry_run:
            known = store.existing_hashes(conn, schema, [a["url_hash"] for a in articles])
            new = [a for a in articles if a["url_hash"] not in known]
            conn.rollback()  # SELECT만 했지만 열린 트랜잭션을 닫는다
            print(f"{label}: 새 기사 {len(new)} · 이미 있음 {len(articles) - len(new)} · {_stats_text(stats)}")
            limit = opt.dry_run_list_limit
            for a in new[:limit]:
                print(f"    + {a['title']}")
            if len(new) > limit:
                print(f"    … 외 {len(new) - limit}건")
            for title in stats.excluded_titles[:5]:
                print(f"    - (제외) {title}")
            return None

        inserted = store.insert_articles(conn, schema, feed, articles)
        store.mark_feed_success(conn, schema, feed.feed_id, result.status, result.etag, result.last_modified)
        batchlog.finish_batch_run(conn, schema, run_id, "success", item_count=inserted)
        conn.commit()
        print(f"{label}: 새 기사 {inserted} · 이미 있음 {len(articles) - inserted} · {_stats_text(stats)}")
        return None

    except Exception as e:  # 피드 하나의 실패가 전체를 멈추지 않도록 모든 오류를 받는다
        conn.rollback()
        status = e.status if isinstance(e, FetchError) else None
        message = f"{type(e).__name__}: {e}"[:1000]
        if opt.dry_run:
            print(f"{label}: 실패 — {message}")
            return None
        fail_count = store.mark_feed_failure(conn, schema, feed.feed_id, status)
        batchlog.finish_batch_run(conn, schema, run_id, "failed", error_msg=message)
        conn.commit()
        print(f"{label}: 실패 (연속 {fail_count}회) — {message}")
        return fail_count


def run_collect(conn, schema: str, classify: Classify, *, options: CollectOptions) -> CollectResult:
    """수집 전체 실행. 접속(conn)은 서비스가 열어서 넘긴다."""
    opt = options
    mode = "DRY-RUN (DB에 쓰지 않음)" if opt.dry_run else "수집"
    result = CollectResult()

    due_ids = None
    if opt.feed_id is None and opt.due_feed_ids is not None:
        due_ids = opt.due_feed_ids(conn, schema)
    feeds = store.fetch_due_feeds(conn, schema, due_grace=opt.due_grace, feed_id=opt.feed_id,
                                  due_feed_ids=due_ids, extra_columns=opt.feed_extra_columns)
    conn.rollback()
    result.feed_count = len(feeds)
    print(f"{mode} 시작 · 대상 피드 {len(feeds)}개")
    if not feeds and opt.feed_id is not None:
        print(f"feed_id={opt.feed_id}인 활성 피드가 없습니다.")

    for feed in feeds:
        fail_count = _collect_one(conn, schema, feed, classify, opt)
        if fail_count is not None and fail_count >= opt.alert_fail_count:
            result.alert_feeds.append(f"[{feed.feed_id}] {feed.source_name} 연속 {fail_count}회")

    if result.alert_feeds:
        opt.notifier.alert("연속 실패 피드", result.alert_feeds)
    else:
        print("완료")
    return result
