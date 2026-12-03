"""URL 정규화 테스트."""

import pytest

from collector.urlnorm import (
    canonical_url,
    clean_url,
    compile_url_rules,
    load_url_rules,
    url_hash,
)

# 테스트는 실제 설정 파일 대신 고정 규칙을 쓴다 (설정을 바꿔도 테스트가 흔들리지 않게)
RULES = compile_url_rules({
    "tracking_params": {"prefixes": ["utm_"], "exact": ["fbclid", "gclid"]},
    "host_aliases": {"m.example.com": "www.example.com"},
})

BASE = "https://www.example.com/news/123"


# --- clean_url: 저장용 ------------------------------------------------------

def test_utm_파라미터_제거():
    url = BASE + "?utm_source=naver&utm_medium=rss"
    assert clean_url(url, RULES) == BASE


def test_추적_파라미터만_지우고_기사번호는_유지():
    url = "https://www.example.com/view?idx=55&fbclid=abc&UTM_Campaign=x"
    assert clean_url(url, RULES) == "https://www.example.com/view?idx=55"


def test_fragment_제거():
    assert clean_url(BASE + "#comment", RULES) == BASE


def test_호스트_소문자_기본포트_제거():
    assert clean_url("HTTPS://WWW.Example.COM:443/news/123", RULES) == BASE


def test_저장용은_http와_원래_호스트를_유지():
    # 링크가 그대로 열려야 하므로 scheme과 호스트는 바꾸지 않는다
    assert clean_url("http://m.example.com/news/123", RULES) == "http://m.example.com/news/123"


def test_파라미터_원래_인코딩_유지():
    url = "https://www.example.com/search?q=%EC%95%BC%EA%B5%AC&utm_source=x"
    assert clean_url(url, RULES) == "https://www.example.com/search?q=%EC%95%BC%EA%B5%AC"


def test_앞뒤_공백_제거():
    assert clean_url("  " + BASE + "\n", RULES) == BASE


@pytest.mark.parametrize("bad", ["ftp://example.com/a", "javascript:alert(1)", "/news/123", ""])
def test_http가_아닌_주소는_오류(bad):
    with pytest.raises(ValueError):
        clean_url(bad, RULES)


# --- canonical_url / url_hash: 중복 판정용 ----------------------------------

@pytest.mark.parametrize("variant", [
    "http://www.example.com/news/123",                   # http
    "https://m.example.com/news/123",                    # 모바일 호스트
    "https://www.example.com/news/123/",                 # 끝의 /
    "https://www.example.com/news/123?utm_source=x",     # 추적 파라미터
    "https://www.example.com/news/123#top",              # fragment
])
def test_같은_기사의_다른_주소는_해시가_같다(variant):
    assert url_hash(variant, RULES) == url_hash(BASE, RULES)


def test_파라미터_순서가_달라도_해시가_같다():
    a = "https://www.example.com/view?a=1&b=2"
    b = "https://www.example.com/view?b=2&a=1"
    assert url_hash(a, RULES) == url_hash(b, RULES)


def test_기사번호가_다르면_해시가_다르다():
    a = "https://www.example.com/view?idx=1"
    b = "https://www.example.com/view?idx=2"
    assert url_hash(a, RULES) != url_hash(b, RULES)


def test_경로_대소문자는_구분한다():
    # 경로는 서버마다 대소문자를 구분할 수 있으므로 바꾸지 않는다
    assert canonical_url("https://www.example.com/News/1", RULES) != canonical_url(BASE, RULES)


def test_해시는_64자_16진수():
    h = url_hash(BASE, RULES)
    assert len(h) == 64
    int(h, 16)  # 16진수가 아니면 ValueError


def test_비표준_포트는_유지():
    assert canonical_url("http://www.example.com:8080/a", RULES) == "https://www.example.com:8080/a"


def test_실제_설정_파일을_읽을_수_있다():
    rules = load_url_rules()
    assert "utm_" in rules["prefixes"]
    assert clean_url("https://a.com/x?utm_source=y&id=3", rules) == "https://a.com/x?id=3"
