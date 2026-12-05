"""코리안리거 브리핑 피드 점검 (klb 1단계 2회차, TECH_SPEC 15장). DB에 쓰지 않는다.

    python tools/klb_inspect_feeds.py                   # klb.feed 전체 (활성·비활성 모두)
    python tools/klb_inspect_feeds.py --feed-id 3       # 피드 하나
    python tools/klb_inspect_feeds.py --url https://as.com/rss/futbol/primera.xml   # seed에 없는 후보 주소 (DB 없이)
    python tools/klb_inspect_feeds.py --gn-samples 0    # Google 뉴스 링크 시험 생략
    python tools/klb_inspect_feeds.py --stale-hours 48  # '멈춘 피드' ⚠ 기준 (기본 24시간)

확인하는 것
  1. 피드별: HTTP 상태, 항목 수, 며칠치를 주는지, 시간당 건수(수집 주기 판단), ETag/304 지원,
     pubDate 형식(해석 실패·미래 시각), description 길이와 HTML·이미지·본문 필드, robots.txt,
     최신 항목 시각(KST)과 지금부터 몇 시간 전인지 — 응답은 200인데 갱신이 멈춘 피드를 찾는다
     (2026-12-05: Marca 옛 주소, 스포츠동아 RSS가 200을 주면서 새 기사가 없었다)
  ※ robots.txt가 금지한 피드는 요청하지 않고 '건너뜀'으로 표시한다 (2026-12-05~).
     Google 뉴스는 robots.txt 금지라 아래 2·3은 지금 실행되지 않는다 (TECH_SPEC 4-1, 미사용 결정).
  2. Google 뉴스 링크 처리 방식 (TECH_SPEC 6장)
     ① 인코딩된 경로를 base64로 풀어 원문 URL이 보이는지
     ② 링크에 한 번 요청하면 원문으로 리다이렉트되는지 (또는 응답 HTML에 원문 주소가 있는지)
  3. Google 뉴스 항목의 <source url> 도메인 중 klb.source에 없는 것 (자동 등록 대상 미리보기)

DB: KLB_DATABASE_URL(klb_batch 역할)로 접속해 읽기 전용 트랜잭션에서 SELECT만 한다.
요청 예절: 요청 사이에 1초 쉰다. User-Agent·제한 시간은 COLLECTOR_USER_AGENT·COLLECTOR_TIMEOUT.
klb 정책값: description 200자, 시간대 없는 pubDate는 UTC (TECH_SPEC 12장, 2026-12-04 결정).
"""

from __future__ import annotations

import argparse
import base64
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlsplit

import requests
from dotenv import load_dotenv
from newscore.fetch import FetchError, fetch_feed
from newscore.parse import parse_feed
from newscore.store import connect

REPO_ROOT = Path(__file__).resolve().parents[1]
KST = timezone(timedelta(hours=9), "KST")
MAX_DESC_LEN = 200                       # klb description 저장 길이 (1주 측정 후 재결정)
DEFAULT_TZ = timezone.utc                # klb: 시간대 없는 pubDate는 UTC
FUTURE_TOLERANCE = timedelta(minutes=10)
DEFAULT_STALE_HOURS = 24.0               # 최신 항목이 이보다 오래되면 ⚠ (점검 표시용, 운영 판정에는 쓰지 않음)
PAUSE_SEC = 1.0
ROBOTS_DENIED = "금지⚠"
_HTTP_IN_HTML_RE = re.compile(r'(?:href|data-n-au|content)="(https?://[^"]+)"')


@dataclass
class FeedRow:
    feed_id: int | None
    feed_type: str
    feed_url: str
    label: str                           # 매체 이름 또는 선수 slug 또는 memo
    is_active: bool = False
    verify_status: str = "-"


@dataclass
class Report:
    row: FeedRow
    status: str = "-"
    items: int = 0
    hours: float | None = None           # 가장 오래된 ~ 최신 항목 사이 시간
    per_hour: float | None = None
    newest: datetime | None = None       # 가장 최신 항목의 발행 시각 (UTC aware)
    cond: str = "-"                      # 304 지원 여부
    pub_formats: list[str] = field(default_factory=list)
    unparsed: int = 0
    future: int = 0
    desc_avg_raw: int = 0
    desc_max_raw: int = 0
    desc_html: int = 0
    desc_img: int = 0
    full_content: int = 0
    robots: str = "-"
    note: str = ""
    sample_titles: list[str] = field(default_factory=list)
    gn_links: list[str] = field(default_factory=list)          # Google 뉴스 기사 링크 (표본용)
    source_hosts: Counter = field(default_factory=Counter)     # <source url> 도메인


def _pause() -> None:
    time.sleep(PAUSE_SEC)


def _host(url: str | None) -> str:
    host = (urlsplit(url or "").hostname or "").lower()
    for prefix in ("www.", "m.", "amp."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


# ---------------------------------------------------------------------------
# 피드 목록
# ---------------------------------------------------------------------------

def load_feeds_from_db(feed_id: int | None) -> tuple[list[FeedRow], set[str]]:
    """klb.feed 목록과 klb.source 도메인 목록 (읽기 전용)."""
    url = os.getenv("KLB_DATABASE_URL")
    if not url:
        sys.exit("KLB_DATABASE_URL이 없습니다. .env를 확인하세요. (DB 없이 쓰려면 --url)")
    with connect(url, application_name="klb-inspect-feeds") as conn:
        conn.read_only = True
        rows = conn.execute(
            """
            select f.feed_id, f.feed_type, f.feed_url,
                   coalesce(s.name, p.slug, f.memo, '') as label,
                   f.is_active, f.verify_status
              from klb.feed f
              left join klb.source s on s.source_id = f.source_id
              left join klb.player p on p.player_id = f.player_id
             where %(fid)s::int is null or f.feed_id = %(fid)s::int
             order by f.feed_type, f.feed_id
            """,
            {"fid": feed_id},
        ).fetchall()
        domains = {r[0].lower() for r in conn.execute(
            "select domain from klb.source where domain is not null").fetchall()}
    return [FeedRow(*r) for r in rows], domains


# ---------------------------------------------------------------------------
# 피드 하나 점검
# ---------------------------------------------------------------------------

_robots_cache: dict[str, str] = {}


def check_robots(url: str, ua: str, timeout: float) -> str:
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        try:
            resp = requests.get(base + "/robots.txt", headers={"User-Agent": ua}, timeout=timeout)
            _pause()
        except requests.RequestException as e:
            _robots_cache[base] = f"확인 실패({type(e).__name__})"
            return _robots_cache[base]
        if resp.status_code == 404:
            _robots_cache[base] = "robots 없음"
        elif resp.status_code != 200:
            _robots_cache[base] = f"robots {resp.status_code}"
        else:
            rp = robotparser.RobotFileParser()
            rp.parse(resp.text.splitlines())
            _robots_cache[base] = rp  # type: ignore[assignment]
    cached = _robots_cache[base]
    if isinstance(cached, str):
        return cached
    return "허용" if cached.can_fetch(ua, url) else ROBOTS_DENIED


def inspect_feed(row: FeedRow, ua: str, timeout: float) -> Report:
    rep = Report(row=row)
    # robots.txt를 먼저 본다. 금지면 피드 자체를 요청하지 않는다 (Google 뉴스 등, TECH_SPEC 4-1).
    rep.robots = check_robots(row.feed_url, ua, timeout)
    if rep.robots == ROBOTS_DENIED:
        rep.status = "건너뜀"
        rep.note = "robots.txt 금지 → 피드를 요청하지 않음"
        return rep
    try:
        first = fetch_feed(row.feed_url, user_agent=ua, timeout=timeout)
    except FetchError as e:
        rep.status = f"실패 {e}"
        _pause()
        return rep
    _pause()
    rep.status = str(first.status)
    if first.final_url.rstrip("/") != row.feed_url.rstrip("/"):
        rep.note += f"리다이렉트 → {first.final_url} "

    if first.etag or first.last_modified:
        try:
            second = fetch_feed(row.feed_url, etag=first.etag, last_modified=first.last_modified,
                                user_agent=ua, timeout=timeout)
            rep.cond = "304" if second.not_modified else "매번 전체"
        except FetchError as e:
            rep.cond = f"재요청 실패({e.status})"
        _pause()
    else:
        rep.cond = "헤더 없음"

    feed = parse_feed(first.content or b"", max_desc_len=MAX_DESC_LEN, default_tz=DEFAULT_TZ)
    items = feed.items
    rep.items = len(items)
    if feed.warning:
        rep.note += f"XML 경고({feed.warning[:60]}) "
    if not items:
        return rep

    now = datetime.now(timezone.utc)
    dated = [i for i in items if i.published_at]
    rep.unparsed = sum(1 for i in items if i.published_raw and not i.published_at)
    rep.future = sum(1 for i in dated if i.published_at > now + FUTURE_TOLERANCE)
    # pubDate 형식: 시간대 부분(마지막 단어)이 다른 것끼리 하나씩
    seen: dict[str, str] = {}
    for i in items:
        if i.published_raw:
            seen.setdefault(i.published_raw.strip().split()[-1], i.published_raw.strip())
    rep.pub_formats = list(seen.values())[:3]
    if dated:
        rep.newest = max(i.published_at for i in dated)
    if len(dated) >= 2:
        oldest = min(i.published_at for i in dated)
        newest = max(i.published_at for i in dated)
        rep.hours = max((newest - oldest).total_seconds() / 3600, 0.01)
        rep.per_hour = len(dated) / rep.hours

    with_desc = [i for i in items if i.desc_raw_len]
    if with_desc:
        raw = [i.desc_raw_len for i in with_desc]
        rep.desc_avg_raw = sum(raw) // len(raw)
        rep.desc_max_raw = max(raw)
        rep.desc_html = sum(i.desc_had_html for i in with_desc)
        rep.desc_img = sum(i.desc_had_img for i in with_desc)
    rep.full_content = sum(i.has_full_content for i in items)

    ordered = sorted(items, key=lambda i: i.published_at or now, reverse=True)
    rep.sample_titles = [i.title for i in ordered[:3]]
    rep.gn_links = [i.link for i in items if _host(i.link) == "news.google.com"]
    rep.source_hosts = Counter(_host(i.source_url) for i in items if i.source_url)
    return rep


# ---------------------------------------------------------------------------
# Google 뉴스 링크 시험 (TECH_SPEC 6장)
# ---------------------------------------------------------------------------

def try_decode(link: str) -> str | None:
    """① /rss/articles/<인코딩> 부분을 base64로 풀어 http 주소가 보이면 돌려준다."""
    path = urlsplit(link).path
    token = path.rsplit("/", 1)[-1]
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (ValueError, base64.binascii.Error):
        return None
    m = re.search(rb"https?://[\x21-\x7e]+", raw)
    return m.group(0).decode("ascii", "replace") if m else None


def try_redirect(link: str, ua: str, timeout: float) -> str:
    """② 링크에 요청 1회: HTTP 리다이렉트로 원문에 도착하는지, 아니면 응답 HTML에 원문 주소가 있는지."""
    try:
        resp = requests.get(link, headers={"User-Agent": ua}, timeout=timeout, allow_redirects=True)
    except requests.RequestException as e:
        return f"요청 실패 {type(e).__name__}"
    hops = len(resp.history)
    final_host = _host(resp.url)
    if final_host and "google." not in final_host:
        return f"리다이렉트 {hops}회 → 원문 도착 {resp.url[:100]} ({resp.status_code})"
    found = [u for u in _HTTP_IN_HTML_RE.findall(resp.text or "")
             if "google." not in _host(u) and "gstatic" not in _host(u)]
    tail = f"응답 HTML 속 외부 주소 예: {found[0][:100]}" if found else "응답 HTML에 외부 주소 없음"
    return f"{resp.status_code}, 최종 {final_host or '?'} (리다이렉트 {hops}회). {tail}"


# ---------------------------------------------------------------------------
# 출력
# ---------------------------------------------------------------------------

def _fmt(v: float | None, spec: str) -> str:
    return "-" if v is None else format(v, spec)


def _age_hours(r: Report, now: datetime) -> float | None:
    """최신 항목이 지금부터 몇 시간 전인지."""
    return None if r.newest is None else (now - r.newest).total_seconds() / 3600


def _is_stale(r: Report, now: datetime, stale_hours: float) -> bool:
    age = _age_hours(r, now)
    return age is not None and age > stale_hours


def _newest_kst(r: Report) -> str:
    return "-" if r.newest is None else r.newest.astimezone(KST).strftime("%m-%d %H:%M")


def print_summary(reports: list[Report], now: datetime, stale_hours: float) -> None:
    print("\n■ 요약 (항목 범위 = 피드가 주는 가장 오래된~최신 항목 사이 시간, "
          f"최신(KST) = 가장 새 항목, 경과h = 그로부터 지금까지, ⚠ = {stale_hours:g}시간 넘게 새 항목 없음)")
    print(f"{'id':>3} {'종류':<11} {'활성':<2} {'이름':<22} {'상태':<6} {'항목':>4} {'최신(KST)':<11} "
          f"{'경과h':>6} {'범위h':>6} {'건/h':>5} {'조건부':<8} {'미해석':>3} {'미래':>3} {'desc평균':>6} "
          f"{'HTML':>4} {'img':>3} {'본문':>3} robots")
    for r in reports:
        row = r.row
        mark = " ⚠" if _is_stale(r, now, stale_hours) else ""
        print(f"{row.feed_id or '-':>3} {row.feed_type:<11} {'Y' if row.is_active else '-':<2} "
              f"{row.label[:22]:<22} {r.status[:6]:<6} {r.items:>4} {_newest_kst(r):<11} "
              f"{_fmt(_age_hours(r, now), '.1f'):>6} {_fmt(r.hours, '.1f'):>6} "
              f"{_fmt(r.per_hour, '.1f'):>5} {r.cond[:8]:<8} {r.unparsed:>3} {r.future:>3} "
              f"{r.desc_avg_raw:>6} {r.desc_html:>4} {r.desc_img:>3} {r.full_content:>3} {r.robots}{mark}")


def print_details(reports: list[Report], now: datetime, stale_hours: float) -> None:
    print("\n■ 피드별 상세")
    for r in reports:
        row = r.row
        print(f"\n[{row.feed_id or '-'}] {row.feed_type} · {row.label} · {row.verify_status}")
        print(f"  {row.feed_url}")
        if r.status != "200":
            print(f"  상태: {r.status}")
        if r.note:
            print(f"  참고: {r.note.strip()}")
        if r.newest is not None:
            stale = f" ⚠ {stale_hours:g}시간 넘게 새 항목 없음" if _is_stale(r, now, stale_hours) else ""
            print(f"  최신 항목: KST {_newest_kst(r)} ({_age_hours(r, now):.1f}시간 전){stale}")
        for raw in r.pub_formats:
            print(f"  pubDate 예: {raw!r}")
        if r.desc_max_raw:
            print(f"  description 원문 평균 {r.desc_avg_raw}자 · 최대 {r.desc_max_raw}자")
        for t in r.sample_titles:
            print(f"  - {t[:110]}")


def print_google(reports: list[Report], samples: int, ua: str, timeout: float,
                 domains: set[str] | None) -> None:
    links = [link for r in reports for link in r.gn_links]
    if not links:
        return
    print(f"\n■ Google 뉴스 링크 시험 (TECH_SPEC 6장) — 링크 {len(links)}개 중 표본 {samples}개")
    host_kinds = Counter(_host(link) for link in links)
    print(f"  링크 호스트: {dict(host_kinds)}")
    print(f"  ① base64 풀기로 원문 URL이 보인 링크: {sum(1 for l in links if try_decode(l))}/{len(links)}")
    step = max(len(links) // samples, 1) if samples else 0
    for link in (links[::step][:samples] if samples else []):
        print(f"  표본 {link[:90]}…")
        print(f"    ① {try_decode(link) or '원문 URL 없음'}")
        print(f"    ② {try_redirect(link, ua, timeout)}")
        _pause()

    hosts = Counter()
    for r in reports:
        hosts.update(r.source_hosts)
    print(f"\n■ Google 뉴스 <source> 매체 도메인 ({sum(hosts.values())}건, {len(hosts)}개 도메인)")
    if domains is None:
        print("  (DB 없이 실행 → 등록 여부 확인 생략)")
    for h, n in hosts.most_common(40):
        mark = "" if domains is None else ("등록" if h in domains else "미등록")
        print(f"  {n:4d}건  {h:<35} {mark}")
    if domains is not None:
        unknown = [h for h in hosts if h not in domains]
        print(f"  미등록 도메인 {len(unknown)}개 → 수집 시 tier 3·needs_review로 자동 등록될 대상")


def main() -> int:
    load_dotenv(REPO_ROOT / ".env")
    ap = argparse.ArgumentParser(description="klb 피드 점검 (DB 쓰기 없음)")
    ap.add_argument("--feed-id", type=int)
    ap.add_argument("--url", action="append", help="DB 없이 이 주소만 점검 (여러 번 지정 가능)")
    ap.add_argument("--gn-samples", type=int, default=3, help="Google 뉴스 링크 시험 표본 수")
    ap.add_argument("--stale-hours", type=float, default=DEFAULT_STALE_HOURS,
                    help="최신 항목이 이 시간보다 오래되면 ⚠ 표시 (기본 24)")
    args = ap.parse_args()

    ua = os.getenv("COLLECTOR_USER_AGENT") or "klb-feed-inspect/0.1"
    timeout = float(os.getenv("COLLECTOR_TIMEOUT") or 15)

    if args.url:
        feeds = [FeedRow(None, "google_news" if "news.google.com" in u else "rss", u, _host(u))
                 for u in args.url]
        domains = None
    else:
        feeds, domains = load_feeds_from_db(args.feed_id)
        print(f"DB에서 피드 {len(feeds)}개를 읽었습니다 (klb_batch, 읽기 전용).")

    reports = []
    for i, row in enumerate(feeds, 1):
        print(f"  점검 중 {i}/{len(feeds)}: {row.label[:40]}", flush=True)
        reports.append(inspect_feed(row, ua, timeout))

    now = datetime.now(timezone.utc)
    print_summary(reports, now, args.stale_hours)
    print_details(reports, now, args.stale_hours)
    print_google(reports, args.gn_samples, ua, timeout, domains)
    skipped = sum(1 for r in reports if r.status == "건너뜀")
    failed = sum(1 for r in reports if r.status not in ("200", "건너뜀"))
    stale = [r for r in reports if _is_stale(r, now, args.stale_hours)]
    print(f"\n끝: 피드 {len(reports)}개, robots 금지로 건너뜀 {skipped}개, 응답 실패 {failed}개, "
          f"{args.stale_hours:g}시간 넘게 새 항목 없음 {len(stale)}개")
    for r in stale:
        print(f"  ⚠ [{r.row.feed_id or '-'}] {r.row.label} — 최신 KST {_newest_kst(r)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
