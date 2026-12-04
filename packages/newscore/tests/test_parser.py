"""피드 파싱 테스트 (네트워크 없이 XML 문자열로 검사)."""

from datetime import datetime, timedelta, timezone
from functools import partial

import pytest

from newscore.parse import clean_description as _clean_description
from newscore.parse import parse_feed as _parse_feed
from newscore.parse import strip_html

# 서비스가 넘기는 값. 여기서는 야구한줄과 같은 값으로 검사한다.
MAX_DESC_LEN = 200
KST = timezone(timedelta(hours=9), "KST")
clean_description = partial(_clean_description, max_len=MAX_DESC_LEN)
parse_feed = partial(_parse_feed, max_desc_len=MAX_DESC_LEN, default_tz=KST)

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel>
  <title>테스트 매체</title>
  <item>
    <title>LG 트윈스 &amp; 두산 베어스</title>
    <link>https://www.example.com/news/1?utm_source=rss</link>
    <pubDate>Thu, 03 Dec 2026 19:30:00 +0900</pubDate>
    <description><![CDATA[[테스트 = 홍길동 기자] <p>첫 문장.</p><img src="a.jpg"> 둘째 문장.]]></description>
    <content:encoded><![CDATA[<p>여기는 본문이라 읽으면 안 됨</p>]]></content:encoded>
    <category>야구</category>
  </item>
  <item>
    <title>링크 없는 항목</title>
  </item>
  <item>
    <title>날짜 없는 항목</title>
    <link>https://www.example.com/news/2</link>
  </item>
</channel>
</rss>""".encode("utf-8")


def test_strip_html():
    assert strip_html("<b>홈런</b>&nbsp;&amp;  <br/>타점") == "홈런 & 타점"
    assert strip_html(None) == ""


def test_clean_description_기자명_제거와_길이_제한():
    assert clean_description("[마이데일리 = 이정원 기자] 본문 시작") == "본문 시작"
    assert len(clean_description("가" * 1000)) == MAX_DESC_LEN
    assert clean_description("") is None
    assert clean_description("<p> </p>") is None


def test_clean_description_중간의_대괄호는_유지():
    assert clean_description("SSG는 [오피셜] 발표") == "SSG는 [오피셜] 발표"


def test_parse_feed_항목_추출():
    feed = parse_feed(RSS)
    assert feed.title == "테스트 매체"
    assert len(feed.items) == 2
    assert feed.skipped == 1  # 링크 없는 항목

    first = feed.items[0]
    assert first.title == "LG 트윈스 & 두산 베어스"
    assert first.published_at == datetime(2026, 12, 3, 10, 30, tzinfo=timezone.utc)
    assert first.description == "첫 문장. 둘째 문장."
    assert first.desc_had_img
    assert first.categories == ["야구"]


def test_본문_필드는_description에_섞이지_않는다():
    first = parse_feed(RSS).items[0]
    assert first.has_full_content
    assert "본문" not in (first.description or "")


def test_날짜_없는_항목은_None():
    second = parse_feed(RSS).items[1]
    assert second.published_raw is None
    assert second.published_at is None


# --- newscore: 서비스가 넘기는 값이 반영되는지 -----------------------------

@pytest.mark.parametrize("max_len", [10, 300])
def test_description_길이는_서비스가_정한다(max_len):
    long_rss = RSS.replace("첫 문장.".encode(), ("가" * 500).encode())
    first = _parse_feed(long_rss, max_desc_len=max_len, default_tz=KST).items[0]
    assert len(first.description) == max_len


def test_시간대_없는_pubDate는_서비스의_기준_시간대로_본다():
    rss = RSS.replace(b"19:30:00 +0900", b"19:30:00")
    kst = _parse_feed(rss, max_desc_len=MAX_DESC_LEN, default_tz=KST).items[0]
    utc = _parse_feed(rss, max_desc_len=MAX_DESC_LEN, default_tz=timezone.utc).items[0]
    assert kst.published_at == datetime(2026, 12, 3, 10, 30, tzinfo=timezone.utc)
    assert utc.published_at == datetime(2026, 12, 3, 19, 30, tzinfo=timezone.utc)


def test_source_요소의_매체_주소를_읽는다():
    # Google 뉴스 RSS처럼 <source url="...">로 원 매체를 알려 주는 피드
    rss = RSS.replace(b"<category>",
                      b'<source url="https://www.marca.com">Marca</source><category>')
    first = parse_feed(rss).items[0]
    assert first.source_url == "https://www.marca.com"
    assert parse_feed(rss).items[1].source_url is None


ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Atom 매체</title>
  <entry>
    <title>Lee Kang-in assist</title>
    <link href="https://example.org/a/1"/>
    <updated>2026-12-03T10:30:00Z</updated>
    <summary>Short summary.</summary>
  </entry>
</feed>""".encode("utf-8")


def test_Atom_피드도_읽는다():
    feed = parse_feed(ATOM)
    assert feed.title == "Atom 매체"
    item = feed.items[0]
    assert item.link == "https://example.org/a/1"
    assert item.published_at == datetime(2026, 12, 3, 10, 30, tzinfo=timezone.utc)
    assert item.description == "Short summary."
