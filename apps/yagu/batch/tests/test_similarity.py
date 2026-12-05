"""제목 유사도(글자 2-gram TF-IDF) 테스트 (2단계 2회차)."""

import pytest

from processor.similarity import (TfidfModel, bigrams, compile_cluster_rules, cosine,
                                  load_cluster_rules)

CORPUS = [
    "‘KS MVP’ 구자욱, 삼성 떠나 SSG로 ‘8년-308억 원’",
    "8년 308억 초대박 베팅…FA 최대어 구자욱의 선택은 SSG",
    "구자욱 떠나보낸 삼성, 이제는 원태인 잔류에 사활",
    "[포토] 구대성, 힘찬 피칭",
    "‘샐러리캡 놓고 대립’ MLB, 역대 5번째 직장폐쇄",
    "노시환 한화 잔류 확정, 포스팅 마감",
    "KIA 박재현은 아직 배가 고프다",
]


@pytest.fixture(scope="module")
def model():
    return TfidfModel(CORPUS)


def test_2gram은_단어_안에서만():
    assert bigrams("구자욱 삼성") == ["구자", "자욱", "삼성"]
    assert bigrams("a 김하성") == ["a", "김하", "하성"]
    assert bigrams("") == []


def test_같은_제목은_1(model):
    v = model.vector(CORPUS[0])
    assert cosine(v, v) == pytest.approx(1.0)


def test_꼬리표만_다른_제목은_1(model):
    assert cosine(model.vector("[포토] 구대성, 힘찬 피칭"),
                  model.vector("구대성 힘찬 피칭 [MD고척]")) == pytest.approx(1.0)


def test_겹치는_글자가_없으면_0(model):
    assert cosine(model.vector("구자욱 SSG"), model.vector("직장폐쇄 MLB")) == 0.0


def test_같은_소식이_다른_소식보다_높다(model):
    a, b, c = (model.vector(t) for t in CORPUS[:3])
    same = cosine(a, b)        # 구자욱 SSG 계약 두 기사
    other = cosine(a, model.vector(CORPUS[5]))   # 노시환 기사
    assert same > other


def test_흔한_2gram은_IDF가_낮다(model):
    # '구자'는 3개 제목에 나오고 '대성'은 1개 → 흔한 쪽 가중치가 낮다
    assert model.idf("구자") < model.idf("대성")
    assert model.idf("처음보는말") > model.idf("대성")     # 학습에 없던 2-gram이 가장 크다


def test_빈_제목은_빈_벡터(model):
    assert model.vector("[포토]") == {}
    assert cosine({}, model.vector(CORPUS[0])) == 0.0


def test_점수는_0과_1_사이(model):
    vecs = [model.vector(t) for t in CORPUS]
    for a in vecs:
        for b in vecs:
            assert -1e-9 <= cosine(a, b) <= 1 + 1e-9


# --- 묶기 규칙 값 ----------------------------------------------------------------

def test_설정_파일을_읽는다():
    r = load_cluster_rules()
    assert 0 < r.ai_threshold < r.assign_threshold <= 1
    assert r.window_hours == 24 and r.idf_days == 7 and r.max_candidates == 8
    assert r.max_story_hours == 36 and r.anchor_titles == 3   # 12/5 6회차 사용자 승인
    assert r.merge_threshold == 0.08 and r.merge_max_candidates == 8   # 12/5 7회차 사용자 승인
    assert r.merge_by_team is False                                       # 12/5 첫 시험 실패 뒤
    assert r.llm_model == "claude-haiku-5-5"          # 12/3 사용자 결정
    assert r.llm_effort == "low" and r.llm_max_tokens > 0


VALID = {"window_hours": 24, "max_story_hours": 36, "anchor_titles": 3, "merge_threshold": 0.08, "merge_max_candidates": 8, "merge_by_team": False, "assign_threshold": 0.45, "ai_threshold": 0.08, "max_candidates": 8,
         "idf_days": 7, "llm_model": "claude-haiku-5-5", "llm_effort": "low", "llm_max_tokens": 2048}


def test_올바른_규칙():
    assert compile_cluster_rules(VALID).assign_threshold == 0.45


@pytest.mark.parametrize("change", [
    {"assign_threshold": 0.3, "ai_threshold": 0.5},     # AI 기준이 바로 묶기보다 높음
    {"window_hours": 0},
    {"anchor_titles": 0},
    {"merge_threshold": 0},
    {"merge_max_candidates": 0},
    {"max_story_hours": 12},                           # 사건 수명이 시간창보다 짧음
    {"llm_max_tokens": 0},
    {"llm_effort": "fast"},
])
def test_잘못된_규칙은_거부(change):
    with pytest.raises(ValueError):
        compile_cluster_rules({**VALID, **change})


def test_빠진_값은_거부():
    raw = dict(VALID)
    del raw["llm_model"]
    with pytest.raises(ValueError, match="llm_model"):
        compile_cluster_rules(raw)
