"""사건 한 줄 요약 (2단계 10회차). DB 읽기·쓰기는 processor/store.py, 명령은 processor/__main__.py.

사건(story)에 묶인 기사의 제목(--input desc면 RSS 설명 앞부분도)만 Claude에 넘겨, 사건 카드에 붙일 한 줄 요약을 새로 쓰게 한다.
원칙 (docs/yagu/PRD.md 6장):
  - 사건 자체를 설명하고, 특정 기사 문장을 그대로 옮기지 않는다 → 기계적 검사(copy_chars)로 한 번 더 막는다
  - 제목·설명에 있는 사실 범위를 넘지 않는다, 원문을 안 읽어도 될 만큼 길게 쓰지 않는다 (max_chars)
  - 팬 친화적이되 10개 구단 중립, 이적설·루머는 확정이 아님을 표시
규칙 값은 config/summary_rules.yaml. 모델 설정은 cluster_rules.yaml의 llm_* 를 같이 쓴다.
검사에 걸리면 이유를 알려 주고 한 번 다시 요청한다. 그래도 걸리면 요약을 비운다 (검수 대상).
저장(11회차): 요약을 비운 사건도 summarized_at·summary_article_count를 기록하고, needs_summary 기준을 넘을 때만 다시 시도한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

import yaml

from processor import CONFIG_DIR

KST = timezone(timedelta(hours=9))
DEFAULT_SUMMARY_RULES_PATH = CONFIG_DIR / "summary_rules.yaml"


# --- 규칙 ---

@dataclass(frozen=True)
class SummaryRules:
    target_chars: int
    max_chars: int
    max_titles: int
    copy_chars: int
    desc_chars: int
    resummary_ratio: int
    resummary_min_added: int
    photo_prefixes: tuple[str, ...] = ()
    banned_endings: tuple[str, ...] = ()


def compile_summary_rules(raw: dict[str, Any]) -> SummaryRules:
    names = ("target_chars", "max_chars", "max_titles", "copy_chars", "desc_chars",
             "resummary_ratio", "resummary_min_added")
    missing = [n for n in names + ("photo_prefixes", "banned_endings") if n not in (raw or {})]
    if missing:
        raise ValueError(f"summary_rules.yaml에 값이 없습니다: {', '.join(missing)}")
    prefixes = raw["photo_prefixes"]
    if not isinstance(prefixes, list) or not all(isinstance(p, str) and p.strip() for p in prefixes):
        raise ValueError(f"summary_rules.yaml의 photo_prefixes는 빈 값이 아닌 문자열 목록이어야 합니다: {prefixes!r}")
    endings = raw["banned_endings"]
    if not isinstance(endings, list) or not all(isinstance(e, str) and e.strip() for e in endings):
        raise ValueError(f"summary_rules.yaml의 banned_endings는 빈 값이 아닌 문자열 목록이어야 합니다: {endings!r}")
    values = {n: raw[n] for n in names}
    for n, v in values.items():
        if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
            raise ValueError(f"summary_rules.yaml의 {n}는 양의 정수여야 합니다: {v!r}")
    if values["target_chars"] > values["max_chars"]:
        raise ValueError("target_chars는 max_chars보다 클 수 없습니다")
    if values["max_chars"] > 200:
        raise ValueError("max_chars는 200 이하여야 합니다 (story.summary_line varchar(200))")
    if values["max_titles"] < 2:
        raise ValueError("max_titles는 2 이상이어야 합니다 (첫 기사 + 최근 기사)")
    if values["resummary_ratio"] < 2:
        raise ValueError("resummary_ratio는 2 이상이어야 합니다 (1이면 기사가 늘 때마다 다시 요약한다)")
    return SummaryRules(**values, photo_prefixes=tuple(prefixes), banned_endings=tuple(e.strip() for e in endings))


@lru_cache(maxsize=4)
def load_summary_rules(path: Path = DEFAULT_SUMMARY_RULES_PATH) -> SummaryRules:
    with open(path, encoding="utf-8") as f:
        return compile_summary_rules(yaml.safe_load(f))


def needs_summary(article_count: int, summary_article_count: int | None, rules: SummaryRules) -> bool:
    """요약(또는 다시 요약)할 사건인가 (11회차, 12/6 결정).
    아직 요약 안 함(None) → True. 요약했으면 기사 수가 ratio배 이상이고 min_added건 이상 늘었을 때만 True (예: 1→6, 3→10)."""
    if article_count <= 0:
        return False
    if summary_article_count is None:
        return True
    return (article_count >= summary_article_count * rules.resummary_ratio
            and article_count - summary_article_count >= rules.resummary_min_added)


# --- 입력 ---

@dataclass(frozen=True)
class SummaryArticle:
    article_id: int
    title: str
    source: str
    published_at: datetime
    desc: str | None = None      # rss_desc (처리용, 화면에 내보내지 않는다). --input desc일 때만 채운다


@dataclass
class SummaryStory:
    story_id: int
    article_count: int
    headline: str
    teams: str                   # 구단 코드 "LG,SAMSUNG" (없으면 "")
    articles: list[SummaryArticle] = field(default_factory=list)    # 발행 순


def pick_articles(articles: list[SummaryArticle], max_titles: int) -> list[SummaryArticle]:
    """첫 기사(사건을 연 기사) + 최근 기사로 max_titles개, 발행 순."""
    if len(articles) <= max_titles:
        return list(articles)
    return [articles[0]] + list(articles[-(max_titles - 1):])


SUMMARY_SYSTEM = """너는 KBO 야구 뉴스 큐레이션 서비스 '야구한줄'의 편집자다.
같은 사건을 다룬 기사들의 제목(과 짧은 설명)을 보고, 사건 카드에 붙일 한 줄 요약을 새로 쓴다.

규칙:
1. 주어진 제목·설명에 있는 사실만 쓴다. 배경지식·추측·없는 숫자를 보태지 않는다.
   사람의 직함·전직/현직·나이·국적 같은 수식어도 제목에 없으면 덧붙이지 않는다 (예: 제목이 '트럼프'면 '트럼프 전 대통령'으로 쓰지 않는다).
   점수·숫자·기록은 제목의 뜻을 바꾸지 않는다 (예: '4대0 만드는 홈런'은 홈런으로 4대0이 됐다는 뜻이지, 4대0 상황에서 친 홈런이 아니다).
2. 기사 문장을 그대로 옮기지 않는다. 제목의 표현을 이어 붙이지 말고 무슨 일인지를 자기 말로 다시 쓴다.
3. 정확히 한 문장, 공백 포함 {target}자 안팎(최대 {max}자)으로 핵심만 쓴다. 마침표는 문장 끝에 한 번만 쓴다.
   원문을 읽지 않아도 될 만큼 자세히 쓰지 않는다.
4. 기사가 아니라 사건을 설명한다. 사람·구단을 주어로 쓰고, '~기사로', '~소식이다', '~장면이 전해졌다', '~사진이다'처럼
   기사·사진을 주어로 쓰지 않는다. '~기사다', '~보도다', '~소식이다', '~내용이다'로 끝내지 않는다.
5. 기사들에 공통된 핵심 사건 하나만 쓴다. 배경으로 함께 언급된 다른 사건(다른 선수의 계약 등)은 넣지 않는다.
6. 팬이 읽기 편한 평서문으로 쓰되 10개 구단에 중립을 지킨다. 특정 팀 편향·비하, '충격', '경악' 같은 자극적 표현을 쓰지 않는다.
7. 확정되지 않은 이적설·루머·전망에만 "~설", "보도에 따르면", "~전망"을 써서 확정이 아님을 드러낸다.
   기사들끼리 말이 엇갈리면 공통된 사실만 쓰거나 엇갈린다고 쓴다.
8. 사람·구단 이름은 제목에 나온 대로 쓴다. 따옴표 인용은 쓰지 않는다.

먼저 reason에 기사들이 공통으로 말하는 사실과 확정 여부를 짧게 정리하고, 그다음 summary를 쓴다."""

SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "description": "기사들의 공통 사실과 확정 여부 (먼저 쓴다)"},
        "summary": {"type": "string", "description": "사건 한 줄 요약"},
    },
    "required": ["reason", "summary"],
    "additionalProperties": False,
}


def summary_system(rules: SummaryRules) -> str:
    return SUMMARY_SYSTEM.format(target=rules.target_chars, max=rules.max_chars)


def summary_prompt(story: SummaryStory, rules: SummaryRules, use_desc: bool) -> str:
    picked = pick_articles(story.articles, rules.max_titles)
    head = f"사건의 기사 {story.article_count}건"
    if len(picked) < story.article_count:
        head += f" 중 {len(picked)}건 (첫 기사와 최근 기사)"
    lines = [head + ":"]
    for i, a in enumerate(picked, 1):
        lines.append(f"{i}. [{a.source}, {a.published_at.astimezone(KST):%m-%d %H:%M}] {a.title}")
        if use_desc and a.desc:
            lines.append(f"   설명: {a.desc[:rules.desc_chars]}")
    return "\n".join(lines)


# --- 검사 ---

# 문장 끝: 마침표·느낌표·물음표 뒤가 공백이거나 문자열 끝 (2.95 같은 소수점은 해당 없음)
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")


def is_photo_only(story: SummaryStory, rules: SummaryRules) -> bool:
    """모든 기사 제목이 사진 기사 머리말([포토] 등)로 시작하면 True → 요약하지 않는다 (10회차 결정 (가))."""
    return bool(story.articles) and all(
        a.title.lstrip().startswith(tuple(rules.photo_prefixes)) for a in story.articles)


def _squeeze(text: str) -> str:
    return "".join(text.split())


def longest_common_run(a: str, b: str) -> int:
    """공백을 뺀 두 문자열의 가장 긴 공통 연속 글자 수."""
    a, b = _squeeze(a), _squeeze(b)
    if not a or not b:
        return 0
    best, prev = 0, [0] * (len(b) + 1)
    for ca in a:
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def check_summary(summary: str, sources: list[str], rules: SummaryRules) -> str | None:
    """규칙 위반이면 이유(다시 요청할 때 Claude에 알려 준다), 괜찮으면 None."""
    s = summary.strip()
    if not s:
        return "요약이 비어 있다"
    if "\n" in s:
        return "한 줄이 아니다 (줄바꿈이 있다)"
    if len(s) > rules.max_chars:
        return f"{len(s)}자로 최대 {rules.max_chars}자를 넘는다"
    if len(_SENTENCE_END.findall(s)) > 1:
        return "한 문장이 아니다 (문장 끝맺음이 두 번 이상이다)"
    tail = s.rstrip(" .!?…")
    for ending in rules.banned_endings:
        if tail.endswith(ending):
            return f"'{ending}'로 끝나 기사·보도를 주어로 썼다 (사람·구단을 주어로 사건 자체를 설명해야 한다)"
    for src in sources:
        run = longest_common_run(s, src)
        if run >= rules.copy_chars:
            return f"입력 문장 '{src[:30]}…'과 연속 {run}자가 같다 (기사 문장 재현)"
    return None


# --- 요약 ---

@dataclass
class SummaryResult:
    story_id: int
    summary: str | None          # 검사를 통과한 요약. 실패면 None (검수 대상)
    reason: str = ""
    attempts: int = 0            # Claude 호출 횟수 (1 또는 2)
    first_problem: str | None = None     # 첫 답이 걸린 이유 (다시 요청했으면)
    problem: str | None = None   # 마지막 답이 걸린 이유 (summary None일 때)
    rejected: str | None = None  # 마지막으로 걸린 답 (검수용)
    error: str | None = None     # 호출 오류 (인증·네트워크·형식 등)
    skipped: str | None = None   # 요약하지 않은 이유 (사진 기사만 모인 사건). Claude를 부르지 않는다
    tokens_in: int = 0
    tokens_out: int = 0


# (system, user) → (답 JSON, 입력 토큰, 출력 토큰)
Ask = Callable[[str, str], tuple[dict[str, Any], int, int]]


def summarize_story(story: SummaryStory, ask: Ask, rules: SummaryRules, use_desc: bool) -> SummaryResult:
    """사건 하나를 요약한다. 검사에 걸리면 이유를 붙여 한 번 다시 묻는다. 호출 오류는 error에 담고 예외를 내지 않는다.
    사진 기사만 모인 사건은 Claude를 부르지 않고 skipped로 돌려준다 (요약 없음)."""
    if is_photo_only(story, rules):
        return SummaryResult(story_id=story.story_id, summary=None, skipped="사진 기사만 모인 사건")
    system = summary_system(rules)
    user = summary_prompt(story, rules, use_desc)
    picked = pick_articles(story.articles, rules.max_titles)
    sources = [a.title for a in picked] + ([a.desc[:rules.desc_chars] for a in picked if a.desc] if use_desc else [])
    result = SummaryResult(story_id=story.story_id, summary=None)
    try:
        for attempt in (1, 2):
            data, tin, tout = ask(system, user)
            result.attempts = attempt
            result.tokens_in += tin
            result.tokens_out += tout
            text = data.get("summary")
            if not isinstance(text, str):
                raise ValueError(f"summary가 문자열이 아님: {text!r}")
            result.reason = str(data.get("reason", ""))
            problem = check_summary(text, sources, rules)
            if problem is None:
                result.summary = text.strip()
                result.problem = None
                return result
            result.problem, result.rejected = problem, text.strip()
            if attempt == 1:
                result.first_problem = problem
                user = (f"{user}\n\n직전에 쓴 요약: {text.strip()}\n문제: {problem}\n"
                        "규칙을 지켜 다시 써라.")
    except Exception as e:    # 인증·네트워크·형식 오류: 이 사건만 건너뛰고 다음 사건으로
        result.error = f"{type(e).__name__}: {e}"[:500]
    return result


def make_llm_ask(client, cluster_rules) -> Ask:
    """newscore.llm으로 묻는 함수. 모델·effort·max_tokens는 cluster_rules.yaml의 llm_* 값."""
    from newscore.llm import ask_json

    def ask(system: str, user: str) -> tuple[dict[str, Any], int, int]:
        r = ask_json(client, model=cluster_rules.llm_model, system=system, user=user, schema=SUMMARY_SCHEMA,
                     max_tokens=cluster_rules.llm_max_tokens, effort=cluster_rules.llm_effort)
        return r.data, r.tokens_in, r.tokens_out

    return ask
