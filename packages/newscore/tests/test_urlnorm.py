"""URL 정규화 테스트."""

import pytest

from newscore.urlnorm import (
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


def test_규칙_파일을_읽을_수_있다(tmp_path):
    path = tmp_path / "url_rules.yaml"
    path.write_text("tracking_params:\n  prefixes: [utm_]\n", encoding="utf-8")
    rules = load_url_rules(path)
    assert "utm_" in rules["prefixes"]
    assert clean_url("https://a.com/x?utm_source=y&id=3", rules) == "https://a.com/x?id=3"


def test_새_규칙_항목이_없으면_기존_해시와_같다():
    # strip_host_prefixes·strip_path_suffixes를 추가해도, 쓰지 않는 서비스(야구한줄)의 해시는 그대로
    assert RULES["strip_host_prefixes"] == ()
    assert RULES["strip_path_suffixes"] == ()
    assert canonical_url("https://www.example.com/news/123/amp", RULES) == "https://www.example.com/news/123/amp"


# --- TECH_SPEC 6장 규칙 (코리안리거 브리핑 예정) ------------------------------
# 스킴 https 통일, 호스트 소문자, www.·m.·amp. 접두 제거,
# utm_*·fbclid·gclid·ocid·cmpid·ref 제거, 경로 끝 /amp·/amp/·.amp와 # 제거

SPEC6 = compile_url_rules({
    "tracking_params": {"prefixes": ["utm_"], "exact": ["fbclid", "gclid", "ocid", "cmpid", "ref"]},
    "strip_host_prefixes": ["www.", "m.", "amp."],
    "strip_path_suffixes": ["/amp", ".amp"],
})
SPEC6_BASE = "https://espn.com/mlb/story/_/id/1"


@pytest.mark.parametrize("variant", [
    "http://www.espn.com/mlb/story/_/id/1",                    # http + www.
    "https://M.ESPN.com/mlb/story/_/id/1",                     # m. + 대문자 호스트
    "https://amp.espn.com/mlb/story/_/id/1",                   # amp.
    "https://www.espn.com/mlb/story/_/id/1/amp",               # 경로 끝 /amp
    "https://www.espn.com/mlb/story/_/id/1/amp/",              # 경로 끝 /amp/
    "https://espn.com/mlb/story/_/id/1#comments",              # #조각
    "https://espn.com/mlb/story/_/id/1?ocid=x&cmpid=y&ref=z",  # 추적 파라미터
    "https://espn.com/mlb/story/_/id/1?utm_source=a&fbclid=b&gclid=c",
])
def test_6장_같은_기사는_같은_주소(variant):
    assert canonical_url(variant, SPEC6) == SPEC6_BASE
    assert url_hash(variant, SPEC6) == url_hash(SPEC6_BASE, SPEC6)


def test_6장_점_amp_확장자_제거():
    assert canonical_url("https://www.marca.com/futbol/123.html.amp", SPEC6) == "https://marca.com/futbol/123.html"


def test_6장_접두를_지워도_도메인은_남긴다():
    # 'm.com'처럼 접두를 지우면 도메인이 사라지는 경우는 그대로 둔다
    assert canonical_url("https://m.com/a", SPEC6) == "https://m.com/a"


def test_6장_경로_중간의_amp는_지우지_않는다():
    assert canonical_url("https://a.com/amp/story/1", SPEC6) == "https://a.com/amp/story/1"


def test_6장_저장용_주소는_접두를_지우지_않는다():
    # 저장용(clean_url)은 링크가 열려야 하므로 호스트를 바꾸지 않는다
    assert clean_url("https://www.espn.com/x?ocid=1", SPEC6) == "https://www.espn.com/x"
