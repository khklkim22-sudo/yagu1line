"""구단 태깅: 기사 제목 → 구단 코드 + 기사 범위(kbo / overseas / unknown).

규칙은 config/team_aliases.yaml에 있다. 이 파일은 규칙을 적용만 한다 (DB를 쓰지 않는 순수 함수).
비용이 들지 않는 규칙 기반이다. 정확도는 `python -m processor tag-report`와 검수로 확인한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from processor import CONFIG_DIR

DEFAULT_RULES_PATH = CONFIG_DIR / "team_aliases.yaml"
SCOPES = ("kbo", "overseas", "unknown")


@dataclass(frozen=True)
class TagResult:
    teams: tuple[str, ...]      # 구단 코드 (team_aliases.yaml 순서)
    scope: str                  # kbo / overseas / unknown
    reason: str                 # 판정 근거 (점검용): 맞은 별칭·용어


def _term_pattern(term: str) -> re.Pattern:
    """별칭 하나를 정규식으로. 영문·숫자로 시작/끝나는 별칭은 앞뒤가 영문자가 아닐 때만 맞게 한다.
    예: 'KT' → 'KT 위즈', 'KT와'는 맞고 'KTX'는 아님. 한글 별칭은 부분 일치 ('한화가' 맞음)."""
    body = re.escape(term)
    if term[:1].isascii() and term[:1].isalnum():
        body = r"(?<![A-Za-z])" + body
    if term[-1:].isascii() and term[-1:].isalnum():
        body = body + r"(?![A-Za-z])"
    return re.compile(body, re.IGNORECASE if term.isascii() else 0)


@dataclass(frozen=True)
class TagRules:
    masks: tuple[str, ...]
    teams: tuple[tuple[str, tuple[tuple[str, re.Pattern], ...]], ...]   # (코드, ((별칭, 패턴), ...))
    kbo_terms: tuple[tuple[str, re.Pattern], ...]
    overseas_terms: tuple[tuple[str, re.Pattern], ...]


def compile_rules(raw: dict | None) -> TagRules:
    """YAML 규칙을 검사하고 정규식을 미리 만든다. 규칙이 잘못되면 ValueError."""
    raw = raw or {}
    teams_raw = raw.get("teams") or {}
    if not teams_raw:
        raise ValueError("teams가 비어 있습니다")
    teams = []
    for code, aliases in teams_raw.items():
        if not aliases:
            raise ValueError(f"{code}: 별칭이 없습니다")
        teams.append((str(code), tuple((str(a), _term_pattern(str(a))) for a in aliases)))

    def terms(key: str):
        return tuple((str(t), _term_pattern(str(t))) for t in raw.get(key) or [])

    return TagRules(
        masks=tuple(str(m) for m in raw.get("mask_phrases") or []),
        teams=tuple(teams),
        kbo_terms=terms("kbo_terms"),
        overseas_terms=terms("overseas_terms"),
    )


@lru_cache(maxsize=4)
def load_rules(path: Path = DEFAULT_RULES_PATH) -> TagRules:
    with open(path, encoding="utf-8") as f:
        return compile_rules(yaml.safe_load(f))


def _found(text: str, terms) -> list[str]:
    return [t for t, pat in terms if pat.search(text)]


def tag_title(title: str, rules: TagRules | None = None) -> TagResult:
    """제목 하나를 태깅한다."""
    rules = rules or load_rules()
    text = title or ""
    # 해외 구단 이름은 구단 별칭을 찾을 때만 가린다 (KBO·해외 용어는 원래 제목에서 찾는다)
    masked = text
    for m in rules.masks:
        masked = masked.replace(m, " ")

    teams, hits = [], []
    for code, aliases in rules.teams:
        found = _found(masked, aliases)
        if found:
            teams.append(code)
            hits.append(f"{code}({'·'.join(found)})")
    if teams:
        return TagResult(tuple(teams), "kbo", " ".join(hits))

    kbo = _found(text, rules.kbo_terms)
    if kbo:
        return TagResult((), "kbo", "KBO 용어(" + "·".join(kbo) + ")")
    overseas = _found(text, rules.overseas_terms)
    if overseas:
        return TagResult((), "overseas", "해외 용어(" + "·".join(overseas) + ")")
    return TagResult((), "unknown", "")
