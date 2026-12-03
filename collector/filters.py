"""스포츠 전체 피드(needs_filter = true)에서 야구 기사만 남기는 필터.

판정 규칙은 config/filter_rules.yaml에 있다. 이 파일은 규칙을 적용만 한다.
결과에 이유(reason)를 함께 돌려줘서 inspect 명령에서 왜 통과·제외됐는지 볼 수 있다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable
from urllib.parse import urlsplit

import yaml

from collector import CONFIG_DIR

DEFAULT_RULES_PATH = CONFIG_DIR / "filter_rules.yaml"
_FALLBACKS = ("keyword", "drop")


@dataclass(frozen=True)
class FilterResult:
    keep: bool    # True = 야구 기사로 보고 저장
    reason: str   # 판정 이유 (로그·점검용)


def compile_filter_rules(raw: dict | None) -> dict:
    """YAML 규칙을 검사하고 정규식을 미리 컴파일한다. 규칙이 잘못되면 ValueError."""
    raw = raw or {}
    domains = {}
    for domain, rule in (raw.get("domains") or {}).items():
        rule = rule or {}
        fallback = rule.get("fallback", "keyword")
        if fallback not in _FALLBACKS:
            raise ValueError(f"{domain}: fallback은 {_FALLBACKS} 중 하나여야 합니다 ({fallback!r})")
        domains[domain.lower()] = {
            "include": [re.compile(p) for p in rule.get("include_paths") or []],
            "exclude": [re.compile(p) for p in rule.get("exclude_paths") or []],
            "categories": frozenset(c.strip() for c in rule.get("include_categories") or []),
            "fallback": fallback,
        }
    keywords = [(k, k.casefold()) for k in raw.get("keywords") or []]
    return {"domains": domains, "keywords": keywords}


@lru_cache(maxsize=4)
def load_filter_rules(path: Path = DEFAULT_RULES_PATH) -> dict:
    """config/filter_rules.yaml을 읽는다. 한 번 읽으면 캐시해서 재사용한다."""
    with open(path, encoding="utf-8") as f:
        return compile_filter_rules(yaml.safe_load(f))


def _find_domain_rule(host: str, domains: dict) -> tuple[str, dict] | tuple[None, None]:
    """호스트에 맞는 도메인 규칙을 찾는다. 'www.a.com'은 'a.com' 규칙에도 맞는다."""
    for domain, rule in domains.items():
        if host == domain or host.endswith("." + domain):
            return domain, rule
    return None, None


def _match_keyword(text: str, keywords: list[tuple[str, str]]) -> str | None:
    folded = text.casefold()
    for original, key in keywords:
        if key in folded:
            return original
    return None


def is_baseball_article(
    url: str,
    title: str,
    categories: Iterable[str] = (),
    rules: dict | None = None,
) -> FilterResult:
    """기사 하나가 야구 기사인지 판정한다.

    url        : 기사 링크
    title      : 기사 제목
    categories : RSS <category> 값들 (없으면 빈 목록)
    """
    rules = rules if rules is not None else load_filter_rules()
    categories = list(categories)  # 두 번 읽으므로 목록으로 고정
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    path = parts.path or "/"

    domain, rule = _find_domain_rule(host, rules["domains"])
    if rule is not None:
        for pattern in rule["exclude"]:
            if pattern.search(path):
                return FilterResult(False, f"제외 경로 일치({domain}): {pattern.pattern}")
        for pattern in rule["include"]:
            if pattern.search(path):
                return FilterResult(True, f"야구 경로 일치({domain}): {pattern.pattern}")
        categories = [c.strip() for c in categories]
        for category in categories:
            if category in rule["categories"]:
                return FilterResult(True, f"야구 카테고리 일치({domain}): {category}")
        if rule["fallback"] == "drop":
            if rule["categories"]:
                shown = ", ".join(categories) or "없음"
                return FilterResult(False, f"야구 카테고리 아님({domain}): {shown}")
            return FilterResult(False, f"야구 경로 아님({domain})")

    text = " ".join([title or "", *categories])
    keyword = _match_keyword(text, rules["keywords"])
    if keyword:
        return FilterResult(True, f"키워드 일치: {keyword}")
    return FilterResult(False, "야구 키워드 없음")
