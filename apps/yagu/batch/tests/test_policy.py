"""야구한줄 수집 정책 테스트: newscore에 넘기는 값과 classify."""

from datetime import timedelta

from newscore.parse import Item
from newscore.urlnorm import canonical_url, clean_url

from collector import policy


def make_item(url, title="", categories=(), needs_filter=True):
    return Item(url=url, title=title, desc=None, published_at=None, source_name="매체",
                source_url=None, lang=None, categories=tuple(categories), feed_id=6,
                feed_attrs={"needs_filter": needs_filter})


def test_원칙_값():
    assert policy.MAX_DESC_LEN == 200                    # 본문 저장 금지 원칙 (CLAUDE.md)
    assert policy.KST.utcoffset(None) == timedelta(hours=9)
    assert policy.ALERT_FAIL_COUNT == 3
    assert policy.FEED_EXTRA_COLUMNS == ("needs_filter",)


def test_실제_URL_규칙_파일을_읽을_수_있다():
    rules = policy.url_rules()
    assert "utm_" in rules["prefixes"]
    assert clean_url("https://a.com/x?utm_source=y&id=3", rules) == "https://a.com/x?id=3"


def test_야구한줄_규칙은_www를_유지한다():
    # TECH_SPEC 6장(접두 제거)과 다르다. 바꾸면 이미 저장된 기사의 url_hash가 달라진다.
    rules = policy.url_rules()
    assert rules["strip_host_prefixes"] == ()
    assert canonical_url("http://mydaily.co.kr/page/view/1", rules) == "https://www.mydaily.co.kr/page/view/1"


def test_needs_filter_아닌_피드는_모두_keep():
    assert policy.classify(make_item("https://a.com/1", "손흥민 결승골", needs_filter=False)) == "keep"


def test_needs_filter_피드는_야구_필터로_판정():
    assert policy.classify(make_item("https://isplus.com/article/view/1", "원태인 잔류", ["프로야구"])) == "keep"
    assert policy.classify(make_item("https://isplus.com/article/view/2", "배우 결혼", ["스타"])) == "exclude"


def test_야구한줄은_candidate를_쓰지_않는다():
    for needs_filter in (True, False):
        assert policy.classify(make_item("https://a.com/1", "KBO", needs_filter=needs_filter)) in ("keep", "exclude")
