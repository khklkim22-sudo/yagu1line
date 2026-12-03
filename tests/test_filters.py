"""야구 기사 필터 테스트."""

import pytest

from collector.filters import compile_filter_rules, is_baseball_article, load_filter_rules

RULES = compile_filter_rules({
    "domains": {
        # 섹션 경로로 판정하고, 안 맞으면 키워드로 한 번 더 본다
        "sports.example.com": {
            "include_paths": [r"^/baseball/"],
            "exclude_paths": [r"^/baseball/photo/"],
            "fallback": "keyword",
        },
        # 섹션 경로만으로 판정하는 매체
        "strict.example.com": {
            "include_paths": [r"^/kbo/"],
            "fallback": "drop",
        },
    },
    "keywords": ["KBO", "야구", "트윈스"],
})


def check(url, title="", categories=()):
    return is_baseball_article(url, title, categories, rules=RULES)


def test_야구_섹션_경로면_통과():
    r = check("https://sports.example.com/baseball/2026/1203/1", "제목에 키워드 없음")
    assert r.keep
    assert "경로" in r.reason


def test_제외_경로가_우선():
    r = check("https://sports.example.com/baseball/photo/1", "KBO 화보")
    assert not r.keep


def test_www가_붙은_호스트도_도메인_규칙_적용():
    assert check("https://www.sports.example.com/baseball/1").keep


def test_경로가_안_맞으면_키워드로_판정():
    assert check("https://sports.example.com/news/1", "LG 트윈스, FA 영입").keep
    assert not check("https://sports.example.com/news/2", "손흥민 결승골").keep


def test_fallback_drop이면_키워드가_있어도_제외():
    r = check("https://strict.example.com/soccer/1", "야구장 옆 축구장")
    assert not r.keep


def test_도메인_규칙이_없으면_키워드로_판정():
    assert check("https://other.com/a/1", "kbo 시상식").keep   # 대소문자 무시
    assert not check("https://other.com/a/2", "V리그 개막").keep


def test_카테고리도_키워드_판정에_쓴다():
    assert check("https://other.com/a/3", "역전승", categories=["야구"]).keep


CAT_RULES = compile_filter_rules({
    "domains": {"cat.example.com": {"include_categories": ["프로야구"], "fallback": "drop"}},
    "keywords": ["야구"],
})


def test_카테고리가_맞으면_통과():
    r = is_baseball_article("https://cat.example.com/article/view/1", "제목", [" 프로야구 "], rules=CAT_RULES)
    assert r.keep
    assert "카테고리" in r.reason


def test_카테고리가_다르면_제목에_키워드가_있어도_제외():
    r = is_baseball_article("https://cat.example.com/article/view/2", "야구장 데이트한 배우", ["연예일반"],
                            rules=CAT_RULES)
    assert not r.keep
    assert "연예일반" in r.reason


def test_카테고리가_없어도_제외():
    assert not is_baseball_article("https://cat.example.com/a/3", "야구", [], rules=CAT_RULES).keep


def test_카테고리는_부분_일치가_아니다():
    # '프로야구'만 허용했을 때 '프로야구 화보' 같은 다른 카테고리는 통과시키지 않는다
    assert not is_baseball_article("https://cat.example.com/a/4", "t", ["프로야구 화보"], rules=CAT_RULES).keep


def test_실제_설정_일간스포츠_카테고리():
    rules = load_filter_rules()
    assert is_baseball_article("https://isplus.com/article/view/1", "원태인 잔류", ["프로야구"], rules=rules).keep
    assert not is_baseball_article("https://isplus.com/article/view/2", "배우 결혼", ["스타"], rules=rules).keep


def test_잘못된_fallback은_오류():
    with pytest.raises(ValueError):
        compile_filter_rules({"domains": {"a.com": {"fallback": "maybe"}}})


# --- 실제 설정 파일 --------------------------------------------------------

def test_실제_설정_파일을_읽을_수_있다():
    rules = load_filter_rules()
    assert rules["keywords"]


@pytest.mark.parametrize("title, expected", [
    ("KIA 타이거즈, 외국인 투수 영입", True),
    ("MLB 포스팅 마감 임박", True),
    ("축구대표팀 트레이닝 공개", False),     # '이닝'이 들어 있어도 야구 아님
    ("KT 소닉붐, 3연승", False),             # 농구단 — 'KT'만으로는 통과시키지 않음
    ("LG 세이커스 홈 개막전", False),        # 농구단
])
def test_실제_키워드_규칙(title, expected):
    rules = load_filter_rules()
    assert is_baseball_article("https://unknown.example/a", title, rules=rules).keep is expected
