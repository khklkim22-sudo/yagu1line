"""제목 유사도: 글자 2-gram TF-IDF + 코사인 (2단계 2회차, 외부 라이브러리 없음).

왜 pg_trgm이 아닌가 (2026-12-03 실측, TECH_SPEC 원칙 1):
  한글 제목에서 같은 사건 쌍의 pg_trgm 유사도 평균이 0.066(무작위 0.016)으로 너무 낮다.
  글자 2-gram TF-IDF는 흔한 글자(야구·선수 등)의 무게를 IDF로 낮춰, 점수가 높은 쌍은 거의 모두 같은 소식이다.

- 2-gram은 단어 안에서만 만든다 ("구자욱 삼성" → 구자, 자욱, 삼성). 한 글자 단어는 그 글자 그대로.
- IDF는 비교 대상 기간(기본 최근 7일)의 제목으로 계산한다: idf = ln((1+N)/(1+df)) + 1
- 벡터는 L2 정규화 → 코사인 = 내적. 0~1.
- 임계값 등 묶기 규칙 값은 config/cluster_rules.yaml (load_cluster_rules).
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import yaml

from processor import CONFIG_DIR
from processor.textnorm import normalize_title

DEFAULT_RULES_PATH = CONFIG_DIR / "cluster_rules.yaml"

Vector = dict[str, float]


def bigrams(text: str) -> list[str]:
    """정규화된 문자열 → 단어별 글자 2-gram 목록 (중복 포함)."""
    grams: list[str] = []
    for word in text.split():
        if len(word) == 1:
            grams.append(word)
        else:
            grams.extend(word[i:i + 2] for i in range(len(word) - 1))
    return grams


class TfidfModel:
    """제목 묶음으로 IDF를 만들고, 제목을 정규화된 TF-IDF 벡터로 바꾼다."""

    def __init__(self, titles: Iterable[str]):
        docs = [set(bigrams(normalize_title(t))) for t in titles]
        self.n_docs = len(docs)
        df = Counter(g for d in docs for g in d)
        self._idf = {g: math.log((1 + self.n_docs) / (1 + n)) + 1 for g, n in df.items()}
        self._idf_unseen = math.log(1 + self.n_docs) + 1      # 학습 때 없던 2-gram (df = 0)

    def idf(self, gram: str) -> float:
        return self._idf.get(gram, self._idf_unseen)

    def vector(self, title: str) -> Vector:
        tf = Counter(bigrams(normalize_title(title)))
        vec = {g: n * self.idf(g) for g, n in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values()))
        return {g: v / norm for g, v in vec.items()} if norm else {}


def cosine(a: Vector, b: Vector) -> float:
    """정규화된 벡터의 코사인 (= 내적). 작은 쪽을 돌며 계산한다."""
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(g, 0.0) for g, v in a.items())


@dataclass(frozen=True)
class ClusterRules:
    window_hours: float        # 후보 사건: last_at이 이 시간 안
    max_story_hours: float     # 후보 사건: first_at이 이 시간 안 (사건 수명 상한, 6회차)
    anchor_titles: int         # 사건 점수 = 처음 N개 기사 제목과의 최고값 (사슬 방지, 6회차)
    assign_threshold: float    # 이 점수 이상이면 바로 그 사건에 붙인다
    ai_threshold: float        # 이 점수 이상 ~ assign 미만이면 AI 판정 후보
    max_candidates: int        # AI 판정에 넘길 후보 사건 수
    merge_threshold: float     # 사건 합치기 후보: 전체 제목 간 최고 점수가 이 이상 (또는 구단 공유, 7회차)
    merge_max_candidates: int  # 사건 합치기 판정에 넘길 후보 사건 수
    merge_by_team: bool        # 구단 태그만 같아도 합치기 후보로 볼지 (12/5 첫 시험 뒤 기본 false)
    idf_days: int              # IDF 계산에 쓰는 기간 (일)
    llm_model: str             # AI 판정·요약 모델 (newscore.llm에 넘김)
    llm_effort: str            # low / medium / high
    llm_max_tokens: int        # 생각 + 답 토큰 상한 (한 번 호출)


def compile_cluster_rules(raw: dict | None) -> ClusterRules:
    raw = raw or {}
    try:
        rules = ClusterRules(
            window_hours=float(raw["window_hours"]),
            max_story_hours=float(raw["max_story_hours"]),
            anchor_titles=int(raw["anchor_titles"]),
            assign_threshold=float(raw["assign_threshold"]),
            ai_threshold=float(raw["ai_threshold"]),
            max_candidates=int(raw["max_candidates"]),
            merge_threshold=float(raw["merge_threshold"]),
            merge_max_candidates=int(raw["merge_max_candidates"]),
            merge_by_team=bool(raw["merge_by_team"]),
            idf_days=int(raw["idf_days"]),
            llm_model=str(raw["llm_model"]),
            llm_effort=str(raw["llm_effort"]),
            llm_max_tokens=int(raw["llm_max_tokens"]),
        )
    except KeyError as e:
        raise ValueError(f"cluster_rules.yaml에 {e.args[0]} 값이 없습니다") from None
    if not 0 < rules.ai_threshold < rules.assign_threshold <= 1:
        raise ValueError("0 < ai_threshold < assign_threshold <= 1 이어야 합니다")
    if rules.window_hours <= 0 or rules.max_candidates <= 0 or rules.idf_days <= 0 or rules.llm_max_tokens <= 0:
        raise ValueError("window_hours·max_candidates·idf_days·llm_max_tokens는 0보다 커야 합니다")
    if rules.anchor_titles <= 0 or rules.max_story_hours < rules.window_hours:
        raise ValueError("anchor_titles는 0보다 크고, max_story_hours는 window_hours 이상이어야 합니다")
    if not 0 < rules.merge_threshold <= 1 or rules.merge_max_candidates <= 0:
        raise ValueError("0 < merge_threshold <= 1, merge_max_candidates > 0 이어야 합니다")
    if rules.llm_effort not in ("low", "medium", "high", "xhigh", "max"):
        raise ValueError(f"llm_effort 값이 잘못됐습니다: {rules.llm_effort!r}")
    return rules


@lru_cache(maxsize=4)
def load_cluster_rules(path: Path = DEFAULT_RULES_PATH) -> ClusterRules:
    with open(path, encoding="utf-8") as f:
        return compile_cluster_rules(yaml.safe_load(f))
