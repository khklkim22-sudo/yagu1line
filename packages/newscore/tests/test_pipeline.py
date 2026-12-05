"""공통 수집 루프 중 DB를 쓰지 않는 부분(prepare_articles) 테스트: classify 주입."""

from datetime import datetime, timedelta, timezone

import pytest

from newscore.parse import FeedItem, ParsedFeed
from newscore.pipeline import prepare_articles
from newscore.store import FeedRow
from newscore.urlnorm import compile_url_rules, url_hash

RULES = compile_url_rules({"tracking_params": {"prefixes": ["utm_"]}})
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
PUB = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
FEED = FeedRow(feed_id=7, source_id=3, source_name="매체", feed_url="https://a.com/rss",
               etag=None, last_modified=None, fail_count=0, attrs={"flag": True})


def fi(title, link, published_at=PUB, categories=()):
    return FeedItem(title=title, link=link, published_raw="x" if published_at else None,
                    published_at=published_at, description="설명", categories=list(categories))


def prepare(classify, *items):
    return prepare_articles(ParsedFeed(title="t", items=list(items), skipped=0, warning=None),
                            FEED, classify, url_rules=RULES, fallback_time=NOW)


def test_keep은_status_new로_저장():
    articles, stats = prepare(lambda item: "keep", fi("A", "https://a.com/1?utm_source=x"))
    a = articles[0]
    assert a["url"] == "https://a.com/1"
    assert a["url_hash"] == url_hash("https://a.com/1", RULES)
    assert a["status"] == "new"
    assert a["published_at"] == PUB
    assert stats.fetched == 1


def test_candidate는_status_candidate로_저장():
    articles, stats = prepare(lambda item: "candidate", fi("A", "https://a.com/1"))
    assert articles[0]["status"] == "candidate"
    assert stats.candidate == 1


def test_exclude는_저장하지_않고_제목을_남긴다():
    articles, stats = prepare(lambda item: "exclude" if "축구" in item.title else "keep",
                              fi("야구 기사", "https://a.com/1"), fi("축구 기사", "https://a.com/2"))
    assert [a["title"] for a in articles] == ["야구 기사"]
    assert stats.excluded == 1
    assert stats.excluded_titles == ["축구 기사"]


def test_classify는_공통_Item을_받는다():
    seen = []
    prepare(lambda item: seen.append(item) or "keep",
            fi("A", "https://a.com/1?utm_source=x", categories=["야구"]))
    item = seen[0]
    assert item.url == "https://a.com/1"          # 정리된 링크
    assert item.source_name == "매체"
    assert item.categories == ("야구",)
    assert item.feed_id == 7
    assert item.feed_attrs == {"flag": True}      # 서비스 전용 feed 컬럼


def test_classify_결과가_잘못되면_오류():
    with pytest.raises(ValueError):
        prepare(lambda item: "maybe", fi("A", "https://a.com/1"))


def test_피드_안_중복은_하나만():
    articles, stats = prepare(lambda item: "keep",
                              fi("A", "https://a.com/1"), fi("A", "http://a.com/1/?utm_source=x"))
    assert len(articles) == 1
    assert stats.dup_in_feed == 1


def test_잘못된_링크는_classify_전에_건너뜀():
    called = []
    articles, stats = prepare(lambda item: called.append(1) or "keep", fi("A", "javascript:void(0)"))
    assert articles == [] and called == []
    assert stats.invalid_link == 1


def test_날짜_없으면_수집_시각으로():
    articles, stats = prepare(lambda item: "keep", fi("A", "https://a.com/1", published_at=None))
    assert articles[0]["published_at"] == NOW
    assert stats.no_date == 1


def test_max_future가_없으면_미래_날짜도_그대로():
    future = NOW + timedelta(hours=3)
    articles, stats = prepare(lambda item: "keep", fi("A", "https://a.com/1", published_at=future))
    assert articles[0]["published_at"] == future and stats.future_date == 0


def test_max_future보다_미래면_수집_시각으로_대체():
    items = [fi("A", "https://a.com/1", published_at=NOW + timedelta(minutes=30)),
             fi("B", "https://a.com/2", published_at=NOW + timedelta(minutes=5))]
    articles, stats = prepare_articles(ParsedFeed(title="t", items=items, skipped=0, warning=None),
                                       FEED, lambda item: "keep", url_rules=RULES, fallback_time=NOW,
                                       max_future=timedelta(minutes=10))
    assert articles[0]["published_at"] == NOW                          # 30분 미래 → 대체
    assert articles[1]["published_at"] == NOW + timedelta(minutes=5)   # 허용 범위 안 → 그대로
    assert stats.future_date == 1
