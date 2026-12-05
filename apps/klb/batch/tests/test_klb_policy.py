"""klb 수집 정책 테스트: 원칙 값, URL 규칙(TECH_SPEC 6장), classify(차단 도메인), 수집 대상 조회."""

from datetime import timedelta, timezone

import pytest
from newscore.parse import Item
from newscore.urlnorm import canonical_url, clean_url, url_hash
from psycopg import sql

from klb import policy


def make_item(url):
    return Item(url=url, title="t", desc=None, published_at=None, source_name="매체",
                source_url=None, lang=None, feed_id=26)


def test_원칙_값():
    assert policy.MAX_DESC_LEN == 200                     # 12/4 결정 (1주 측정 후 재결정)
    assert policy.DEFAULT_TZ == timezone.utc              # 12/4 결정
    assert policy.MAX_FUTURE == timedelta(minutes=10)
    assert policy.ALERT_FAIL_COUNT == 5                   # TECH_SPEC 4-3
    assert policy.DUE_GRACE == "2 minutes"
    assert policy.SCHEMA == "klb"


# --- URL 규칙 (TECH_SPEC 6장) ------------------------------------------------

@pytest.fixture(scope="module")
def rules():
    return policy.url_rules()


@pytest.mark.parametrize("url, kept", [
    ("https://a.com/x?utm_source=y&id=3", "https://a.com/x?id=3"),
    ("https://a.com/x?fbclid=1&gclid=2&ocid=3&cmpid=4&ref=5", "https://a.com/x"),
    ("https://a.com/x?id=3#comments", "https://a.com/x?id=3"),
])
def test_추적_파라미터와_조각을_지운다(rules, url, kept):
    assert clean_url(url, rules) == kept


@pytest.mark.parametrize("variant", [
    "http://www.marca.com/futbol/1.html",
    "https://m.marca.com/futbol/1.html",
    "https://amp.marca.com/futbol/1.html",
    "https://www.marca.com/futbol/1.html/amp",
    "https://www.marca.com/futbol/1.html/amp/",
    "https://marca.com/futbol/1.html?utm_medium=social",
])
def test_같은_기사의_여러_주소는_같은_해시(rules, variant):
    assert url_hash(variant, rules) == url_hash("https://marca.com/futbol/1.html", rules)


def test_amp가_경로_중간이면_지우지_않는다(rules):
    assert canonical_url("https://a.com/amp/story", rules) == "https://a.com/amp/story"


def test_저장용_링크는_호스트를_바꾸지_않는다(rules):
    # 해시용으로만 www.를 지운다. 저장하는 링크는 그대로 열려야 한다.
    assert clean_url("https://www.espn.com/mlb/story?utm_source=x", rules) == "https://www.espn.com/mlb/story"


# --- classify ------------------------------------------------------------------

def test_차단_목록이_없으면_모두_keep():
    classify = policy.make_classify(set())
    assert classify(make_item("https://www.marca.com/a")) == "keep"


@pytest.mark.parametrize("url, expected", [
    ("https://example.com/a", "exclude"),
    ("https://www.example.com/a", "exclude"),          # 하위 도메인도 차단
    ("https://sports.example.com/a", "exclude"),
    ("https://notexample.com/a", "keep"),              # 이름 일부만 같은 다른 도메인
    ("https://example.com.evil.net/a", "keep"),
])
def test_차단_도메인과_하위_도메인은_exclude(url, expected):
    classify = policy.make_classify({" Example.COM "})   # 공백·대소문자 정리
    assert classify(make_item(url)) == expected


# --- 수집 대상 조회 (TECH_SPEC 4-2) ------------------------------------------

def _render(q) -> str:
    if isinstance(q, sql.Composed):
        return "".join(_render(p) for p in q)
    if isinstance(q, sql.SQL):
        return q._obj
    if isinstance(q, sql.Identifier):
        return ".".join(f'"{s}"' for s in q._obj)
    raise TypeError(type(q))


def test_수집_대상_조회는_klb_스키마와_여유를_쓴다():
    text = " ".join(_render(policy.due_feeds_query()).split())
    for name in ("league_window", "v_player_current", "league", "feed"):
        assert f'"klb"."{name}"' in text
    assert "last_fetched_at + eff_interval - %(grace)s::interval <= now()" in text
    assert "public" not in text


def test_due_feed_ids는_id_목록을_돌려준다():
    class Conn:
        def execute(self, query, params):
            self.params = params
            return self

        def fetchall(self):
            return [(26,), (27,)]

    conn = Conn()
    assert policy.due_feed_ids(conn, "klb") == [26, 27]
    assert conn.params == {"grace": "2 minutes"}
