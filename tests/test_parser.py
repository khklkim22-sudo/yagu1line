"""피드 파싱 테스트 (네트워크 없이 XML 문자열로 검사)."""

from datetime import datetime, timezone

from collector.parser import MAX_DESC_LEN, clean_description, parse_feed, strip_html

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
