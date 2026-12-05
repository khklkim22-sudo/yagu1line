"""선수 매칭 엔진 (TECH_SPEC 5-1). DB를 쓰지 않는다 → 테스트는 문장만으로 한다.

규칙
  1. 제목 + 설명을 정규화(NFKC, 대소문자 무시, 따옴표·하이픈 통일, 공백 정리)해서 비교한다.
  2. 라틴 문자 별칭은 단어 경계로 찾는다 ("Lee"가 "Leeds"에 걸리지 않게).
     별칭 안의 하이픈·공백은 서로 바꿔 써도 같게 본다 ("Kim Min-jae" = "Kim Min jae").
     한글·일본어·한자가 들어간 별칭은 부분 일치를 허용한다 ("손흥민이", "손흥민의").
  3. is_ambiguous = false 별칭이 나오면 바로 매칭 → 'alias'
  4. is_ambiguous = true 별칭은 그 선수의 현재 소속 클럽 이름·별칭이 같은 글에 있을 때만 → 'alias+club'
  5. 한 글에 여러 선수가 나오면 모두 돌려준다. 같은 선수는 'alias'가 'alias+club'보다 우선.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# 정규화할 때 같은 문자로 바꿀 것
_QUOTES = str.maketrans({"‘": "'", "’": "'", "ʼ": "'", "`": "'", "´": "'"})
_HYPHENS = re.compile(r"[‐‑‒–—―−]")
_SPACES = re.compile(r"\s+")

# 한글·일본어(가나)·한자 → 부분 일치 허용
_CJK = re.compile(r"[ᄀ-ᇿ぀-ヿ㄰-㆏㐀-鿿가-힯]")


def normalize(text: str | None) -> str:
    """비교용 정규화. 화면·저장에는 쓰지 않는다."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.translate(_QUOTES)
    t = _HYPHENS.sub("-", t)
    t = _SPACES.sub(" ", t).strip()
    return t.casefold()


def compile_term(term: str) -> re.Pattern | None:
    """별칭·클럽 이름 하나를 찾는 정규식. 비어 있으면 None."""
    t = normalize(term)
    if not t:
        return None
    if _CJK.search(t):
        return re.compile(re.escape(t))                      # 부분 일치
    body = re.escape(t)
    body = body.replace(r"\-", "[- ]").replace(r"\ ", "[- ]")  # 하이픈·공백 같게
    return re.compile(rf"(?<!\w){body}(?!\w)")               # 단어 경계


@dataclass
class PlayerTerms:
    """매칭에 필요한 선수 한 명의 정보."""
    player_id: int
    aliases: list[tuple[str, bool]]                       # (별칭, is_ambiguous)
    club_terms: list[str] = field(default_factory=list)   # 현재 소속 클럽 name_en·name_ko·aliases


class Matcher:
    def __init__(self, players: list[PlayerTerms]):
        # (player_id, 정규식, 모호 여부, 클럽 정규식 목록)
        self._entries: list[tuple[int, re.Pattern, bool, list[re.Pattern]]] = []
        for p in players:
            clubs = [c for c in (compile_term(t) for t in p.club_terms) if c]
            for alias, ambiguous in p.aliases:
                pat = compile_term(alias)
                if pat:
                    self._entries.append((p.player_id, pat, ambiguous, clubs))

    @property
    def alias_count(self) -> int:
        return len(self._entries)

    def match(self, title: str | None, desc: str | None) -> dict[int, str]:
        """{player_id: matched_by}. 매칭이 없으면 빈 dict."""
        text = normalize(f"{title or ''} {desc or ''}")
        found: dict[int, str] = {}
        for player_id, pat, ambiguous, clubs in self._entries:
            if found.get(player_id) == "alias" or not pat.search(text):
                continue
            if not ambiguous:
                found[player_id] = "alias"
            elif any(c.search(text) for c in clubs):
                found.setdefault(player_id, "alias+club")
        return found
