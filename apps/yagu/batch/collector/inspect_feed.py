"""피드 하나 점검 (DB 사용 안 함).

TECH_SPEC.md '개발 중 추가 확인 항목'을 확인하기 위한 리포트를 출력한다.
  - ETag·Last-Modified 지원 (조건부 재요청에 304가 오는지)
  - 피드가 몇 건, 며칠치를 주는지 → fetch_interval 결정
  - pubDate 형식과 시간대 → 미래 시각이면 시간대 표기가 틀린 것
  - description에 본문·이미지가 있는지
  - 기사 URL의 섹션 경로 분포 → filter_rules.yaml 작성
  - 해외야구 기사가 섞이는지
  - robots.txt가 피드 수집을 막는지

파일 이름이 inspect.py가 아닌 이유: 파이썬 표준 모듈 inspect와 이름이 겹치지 않게 하려고.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib import robotparser
from urllib.parse import urlsplit

import requests
from newscore.fetch import FetchError, fetch_feed
from newscore.parse import parse_feed
from newscore.urlnorm import canonical_url, clean_url, url_hash

from collector.filters import is_baseball_article
from collector.policy import KST, MAX_DESC_LEN, url_rules
from collector.settings import get_settings

# 해외야구 기사인지 짐작하는 단어 (점검용, 판정 기준 아님)
OVERSEAS_HINTS = ("MLB", "메이저리그", "빅리그", "NPB", "일본프로야구",
                  "다저스", "양키스", "샌디에이고", "샌프란시스코", "요미우리", "한신")
FUTURE_TOLERANCE = timedelta(minutes=10)


def _kst(dt: datetime | None) -> str:
    return dt.astimezone(KST).strftime("%Y-%m-%d %H:%M") if dt else "(없음)"


def _section(url: str, depth: int = 2) -> str:
    """URL 경로 앞부분 몇 단계. 예: /baseball/article/1234 → /baseball/article"""
    parts = [p for p in urlsplit(url).path.split("/") if p]
    # 숫자뿐인 조각(날짜·기사번호)은 섹션이 아니므로 * 로 표시
    shown = ["*" if p.isdigit() else p for p in parts[:depth]]
    return "/" + "/".join(shown)


def _print_header(title: str) -> None:
    print(f"\n■ {title}")


def _check_robots(feed_url: str, user_agent: str, timeout: float) -> str:
    parts = urlsplit(feed_url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        resp = requests.get(robots_url, headers={"User-Agent": user_agent}, timeout=timeout)
    except requests.RequestException as e:
        return f"robots.txt 확인 실패 ({type(e).__name__})"
    if resp.status_code == 404:
        return "robots.txt 없음 → 제한 없음"
    if resp.status_code != 200:
        return f"robots.txt 응답 {resp.status_code} → 직접 확인 필요"
    rp = robotparser.RobotFileParser()
    rp.parse(resp.text.splitlines())
    allowed = rp.can_fetch(user_agent, feed_url)
    return f"{robots_url} → 이 피드 수집 {'허용' if allowed else '금지 ⚠'}"


def run_inspect(url: str, use_filter: bool = False, limit: int = 15) -> int:
    """점검 리포트를 출력한다. 반환값은 프로세스 종료 코드 (0 = 정상)."""
    settings = get_settings()
    ua, timeout = settings.user_agent, settings.timeout
    print(f"피드 점검: {url}")

    # 1. 첫 요청 -------------------------------------------------------------
    _print_header("HTTP 응답")
    try:
        first = fetch_feed(url, user_agent=ua, timeout=timeout)
    except FetchError as e:
        print(f"  요청 실패: {e}")
        return 1
    print(f"  상태 {first.status} · {first.elapsed_ms}ms · {len(first.content or b''):,} bytes · {first.content_type}")
    if first.final_url != url:
        print(f"  리다이렉트됨 → {first.final_url}  (feed_url을 이 주소로 바꾸는 것을 검토)")
    print(f"  ETag          : {first.etag or '(없음)'}")
    print(f"  Last-Modified : {first.last_modified or '(없음)'}")

    # 2. 조건부 재요청 ----------------------------------------------------------
    if first.etag or first.last_modified:
        try:
            second = fetch_feed(url, etag=first.etag, last_modified=first.last_modified,
                                user_agent=ua, timeout=timeout)
            verdict = "지원함 ✔ (304)" if second.not_modified else f"지원 안 함 (다시 {second.status}, 매번 전체를 받음)"
        except FetchError as e:
            verdict = f"재요청 실패: {e}"
        print(f"  조건부 요청   : {verdict}")
    else:
        print("  조건부 요청   : 불가 (ETag·Last-Modified 없음 → 매번 전체를 받음)")
    print(f"  {_check_robots(url, ua, timeout)}")

    # 3. 파싱 ----------------------------------------------------------------
    feed = parse_feed(first.content or b"", max_desc_len=MAX_DESC_LEN, default_tz=KST)
    items = feed.items
    _print_header("피드 내용")
    print(f"  피드 제목 : {feed.title}")
    print(f"  항목 수   : {len(items)}건 (제목·링크 없어 건너뜀 {feed.skipped}건)")
    if feed.warning:
        print(f"  XML 경고  : {feed.warning}")
    if not items:
        print("  항목이 없어 점검을 끝냅니다.")
        return 1

    # 4. 발행 시각 ------------------------------------------------------------
    _print_header("발행 시각 (pubDate)")
    now = datetime.now(timezone.utc)
    dated = [i for i in items if i.published_at]
    missing = [i for i in items if not i.published_raw]
    unparsed = [i for i in items if i.published_raw and not i.published_at]
    future = [i for i in dated if i.published_at > now + FUTURE_TOLERANCE]

    # 형식 예시: 시간대 부분(마지막 단어)이 다른 것끼리 하나씩
    samples: dict[str, str] = {}
    for i in items:
        if i.published_raw:
            samples.setdefault(i.published_raw.strip().split()[-1], i.published_raw)
    for raw in list(samples.values())[:3]:
        item = next(i for i in items if i.published_raw == raw)
        print(f"  원문 '{raw}' → KST {_kst(item.published_at)}")
    print(f"  pubDate 없음 {len(missing)}건 · 해석 실패 {len(unparsed)}건")
    for i in unparsed[:3]:
        print(f"    해석 실패 예: {i.published_raw!r}")
    if dated:
        oldest = min(i.published_at for i in dated)
        newest = max(i.published_at for i in dated)
        hours = max((newest - oldest).total_seconds() / 3600, 0.01)
        print(f"  범위 : {_kst(oldest)} ~ {_kst(newest)} (KST, 약 {hours:.1f}시간치)")
        print(f"  시간당 약 {len(dated) / hours:.1f}건 → 피드가 {hours:.1f}시간치만 주므로 그보다 자주 수집해야 누락이 없음")
    if future:
        print(f"  ⚠ 현재보다 미래인 항목 {len(future)}건 → 시간대 표기가 틀렸을 가능성 (예: KST인데 GMT로 표기)")
        for i in future[:3]:
            print(f"    {i.published_raw!r} → KST {_kst(i.published_at)}")
    else:
        print("  미래 시각 항목 없음 ✔")

    # 5. description ----------------------------------------------------------
    _print_header("description (본문 저장 금지 원칙 확인)")
    with_desc = [i for i in items if i.desc_raw_len]
    print(f"  description 있음 {len(with_desc)}/{len(items)}건")
    if with_desc:
        raw_lens = [i.desc_raw_len for i in with_desc]
        clean_lens = [len(i.description or "") for i in with_desc]
        print(f"  원문 길이   평균 {sum(raw_lens) // len(raw_lens)}자 · 최대 {max(raw_lens)}자")
        print(f"  정리 후     평균 {sum(clean_lens) // len(clean_lens)}자 · 최대 {max(clean_lens)}자 (상한 {MAX_DESC_LEN}자)")
        print(f"  HTML 포함 {sum(i.desc_had_html for i in with_desc)}건 · 이미지 포함 {sum(i.desc_had_img for i in with_desc)}건")
    full = sum(i.has_full_content for i in items)
    print(f"  본문 필드(content:encoded 등) 있음 {full}건" + (" → 수집기는 읽지 않음" if full else ""))
    sample = next((i for i in with_desc if i.description), None)
    if sample:
        print(f"  정리된 예: {sample.description[:120]}…")

    # 6. URL ------------------------------------------------------------------
    _print_header("기사 URL")
    rules = url_rules()
    bad = []
    for i in items:
        try:
            clean_url(i.link, rules)
        except ValueError:
            bad.append(i)
    if bad:
        print(f"  ⚠ http(s)가 아닌 링크 {len(bad)}건 → 수집 시 건너뜀. 예: {bad[0].link!r}")
        items = [i for i in items if i not in bad]
        if not items:
            return 1
    hosts = Counter(urlsplit(i.link).hostname for i in items)
    sections = Counter(_section(i.link) for i in items)
    print("  호스트      : " + ", ".join(f"{h} {n}건" for h, n in hosts.most_common()))
    print("  섹션 경로   : (filter_rules.yaml include_paths 작성용)")
    for sec, n in sections.most_common(10):
        print(f"    {n:4d}건  {sec}")
    changed = [i for i in items if clean_url(i.link, rules) != i.link]
    print(f"  추적 파라미터 등이 지워진 링크 {len(changed)}건")
    for i in changed[:2]:
        print(f"    {i.link}\n      → {clean_url(i.link, rules)}")
    hashes = Counter(url_hash(i.link, rules) for i in items)
    dup = sum(n - 1 for n in hashes.values() if n > 1)
    print(f"  피드 안 중복 기사 {dup}건 (정규화 후 같은 주소)")
    if items:
        print(f"  해시용 주소 예: {canonical_url(items[0].link, rules)}")

    # 7. 해외야구 --------------------------------------------------------------
    overseas = [i for i in items if any(h.casefold() in i.title.casefold() for h in OVERSEAS_HINTS)]
    _print_header("해외야구 의심 기사 (제목 기준)")
    print(f"  {len(overseas)}/{len(items)}건")
    for i in overseas[:5]:
        print(f"    - {i.title}")

    # 8. 필터 ------------------------------------------------------------------
    results = {}
    if use_filter:
        _print_header("야구 필터 결과 (config/filter_rules.yaml)")
        results = {id(i): is_baseball_article(i.link, i.title, i.categories) for i in items}
        kept = sum(r.keep for r in results.values())
        print(f"  통과 {kept}건 · 제외 {len(items) - kept}건")
        reasons = Counter(r.reason for r in results.values())
        for reason, n in reasons.most_common(8):
            print(f"    {n:4d}건  {reason}")

    # 9. 항목 목록 --------------------------------------------------------------
    _print_header(f"항목 (최신 {min(limit, len(items))}건)")
    ordered = sorted(items, key=lambda i: i.published_at or now, reverse=True)
    for i in ordered[:limit]:
        mark = ""
        if use_filter:
            mark = "✔ " if results[id(i)].keep else "✘ "
        print(f"  {mark}{_kst(i.published_at)}  {i.title}")
        print(f"      {i.link}")
    return 0

