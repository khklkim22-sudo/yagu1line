"""야구한줄 수집 흐름 중 DB를 쓰지 않는 부분 테스트.

newscore의 공통 루프(prepare_articles)에 야구한줄 classify와 규칙을 넣었을 때
리팩터링 전과 같은 결과가 나오는지 본다.
"""

from datetime import datetime, timezone

from newscore.parse import FeedItem, ParsedFeed
from newscore.pipeline import prepare_articles
from newscore.store import FeedRow
from newscore.urlnorm import url_hash

from collector import policy

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
PUB = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
RULES = policy.url_rules()


def item(title, link, published_at=PUB, desc="설명"):
    return FeedItem(title=title, link=link, published_raw="x" if published_at else None,
                    published_at=published_at, description=desc)


def feed(*items):
    return ParsedFeed(title="t", items=list(items), skipped=0, warning=None)


def prepare(parsed, needs_filter):
    row = FeedRow(feed_id=2, source_id=1, source_name="매체", feed_url="https://a.com/rss",
                  etag=None, last_modified=None, fail_count=0, attrs={"needs_filter": needs_filter})
    return prepare_articles(parsed, row, policy.classify, url_rules=RULES, fallback_time=NOW)


def test_기본_변환():
    articles, stats = prepare(
        feed(item("KBO 시상식", "https://www.mydaily.co.kr/page/view/1?utm_source=rss")),
        needs_filter=False)
    assert stats.fetched == 1
    a = articles[0]
    assert a["url"] == "https://www.mydaily.co.kr/page/view/1"                 # 추적 파라미터 제거
    assert a["url_hash"] == url_hash("https://mydaily.co.kr/page/view/1", RULES)  # 호스트 별칭 반영
    assert a["published_at"] == PUB
    assert a["rss_desc"] == "설명"
    assert a["status"] == "new"


def test_needs_filter면_야구_아닌_기사_제외():
    articles, stats = prepare(
        feed(item("KIA 타이거즈 FA 계약", "https://a.com/1"),
             item("손흥민 결승골", "https://a.com/2")),
        needs_filter=True)
    assert [a["title"] for a in articles] == ["KIA 타이거즈 FA 계약"]
    assert stats.excluded == 1
    assert stats.excluded_titles == ["손흥민 결승골"]


def test_needs_filter_아니면_필터_안_함():
    articles, _ = prepare(feed(item("손흥민 결승골", "https://a.com/2")), needs_filter=False)
    assert len(articles) == 1


def test_피드_안_중복은_하나만():
    articles, stats = prepare(
        feed(item("A", "https://a.com/1"), item("A", "http://a.com/1/?utm_source=x")),
        needs_filter=False)
    assert len(articles) == 1
    assert stats.dup_in_feed == 1


def test_잘못된_링크는_건너뜀():
    articles, stats = prepare(feed(item("A", "javascript:void(0)")), needs_filter=False)
    assert articles == []
    assert stats.invalid_link == 1


def test_날짜_없으면_수집_시각으로():
    articles, stats = prepare(feed(item("A", "https://a.com/1", published_at=None)), needs_filter=False)
    assert articles[0]["published_at"] == NOW
    assert stats.no_date == 1
