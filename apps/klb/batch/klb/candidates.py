"""후보 선수 발견 엔진 (TECH_SPEC 5-2). DB를 쓰지 않는다 → 테스트는 문장만으로 한다.

매칭된 선수가 없는 기사에서만 쓴다.
  1. 국적 단서(언어별)가 있는 문장을 찾는다.
  2. 그 문장에서 대문자로 시작하는 2~3단어 이름 중 한국 성이 있거나 하이픈 이름(Kang-in)인 것을 뽑는다.
     - 영어 단어와 겹치는 성(In, So, Do ...)은 하이픈 이름과 함께 나올 때만 인정한다 (2026-12-05 결정).
  3. 혈통 단서(Korean-born, of Korean descent) 바로 앞뒤에 붙은 이름은 성과 상관없이 후보로 올린다
     (영어 성의 한국계 선수, 2026-12-05 결정).
  4. 일본어는 단서 문장의 가타카나 이름(X・Y)을 뽑는다.

정밀도는 1단계에서 측정한다 [검증]. 후보는 3회 이상 나와야 검수 큐에 오르고 사람이 승인한다.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# 국적 단서: (언어, 정규식, 혈통 단서 여부)  — TECH_SPEC 5-2 ①
CUES: list[tuple[str, re.Pattern, bool]] = [
    ("en", re.compile(r"\bSouth[- ]Koreans?\b", re.I), False),
    ("en", re.compile(r"\bKorea Republic\b", re.I), False),
    ("en", re.compile(r"\bKorean international\b", re.I), False),
    ("en", re.compile(r"\bKorean-born\b", re.I), True),
    ("en", re.compile(r"\bof Korean descent\b", re.I), True),
    ("es", re.compile(r"\b(?:sur)?corean[oa]s?\b", re.I), False),
    ("de", re.compile(r"\bsüdkoreaner(?:in|innen|n)?\b", re.I), False),
    ("de", re.compile(r"\bsüdkoreanisch\w*", re.I), False),
    ("nl", re.compile(r"\bZuid-Korea(?:an|aanse|anen)\b", re.I), False),
    ("fr", re.compile(r"\bsud-coréen(?:ne)?s?\b", re.I), False),
    ("ja", re.compile(r"韓国人|韓国出身|韓国代表"), False),
]

# 흔한 한국 성 (TECH_SPEC 5-2 ②)
SURNAMES = {
    "Kim", "Lee", "Park", "Choi", "Jung", "Kang", "Cho", "Yoon", "Jang", "Lim", "Han", "Oh", "Seo", "Shin",
    "Kwon", "Hwang", "Ahn", "Song", "Yoo", "Hong", "Jeon", "Ko", "Moon", "Yang", "Son", "Bae", "Baek", "Heo",
    "Nam", "Shim", "Noh", "Ha", "Kwak", "Seong", "Cha", "Joo", "Woo", "Ku", "Min", "Ryu", "Na", "Jin", "Ji",
    "Um", "Chae", "Won", "Cheon", "Bang", "Gong", "Hyun", "Ham", "Byun", "Yeom", "Yeo", "Choo", "Do", "So",
    "Seok", "Sun", "Seol", "Ma", "Gil", "Yeon", "Wi", "Pyo", "Myung", "Ki", "Ban", "Wang", "Geum", "Ok", "Yook",
    "In", "Maeng", "Je", "Mo", "Tak", "Kook", "Eo", "Eun", "Pyeon", "Yong", "Ye",
}

# 영어(·독일어) 단어와 겹치는 성 → 하이픈 이름과 함께 나올 때만 인정 (2026-12-05 결정)
#   Min(독일어 'Min.' = 분), Um(독일어 문장 첫머리 'Um')은 구현하며 추가
RESTRICTED_SURNAMES = {"In", "So", "Do", "Ma", "Won", "Sun", "Song", "Ban", "Ok", "Ha", "Na", "Ye", "Je", "Mo",
                       "Min", "Um"}

# 대문자로 시작하지만 이름이 아닌 말 (이름 후보를 끊는 자리)
STOP_TOKENS = {
    "South", "North", "Korea", "Korean", "Koreans", "Republic", "Korean-born", "The", "A", "An", "And", "Of",
    "FC", "CF", "SC", "AC", "Real", "Club", "El", "La", "Los", "Las", "Der", "Die", "Das", "Le", "Les", "De",
    "Del", "Van", "Von", "St", "Premier", "League", "Liga", "Bundesliga", "MLB", "MLS", "Champions", "Cup",
    "World", "Asian", "Asia", "Japan", "Japanese", "National", "Team", "Coach", "Manager",
    "Südkoreaner", "Südkoreanerin", "Zuid-Korea", "Zuid-Koreaan", "Zuid-Koreaanse",
}

_QUOTES = str.maketrans({"‘": "'", "’": "'", "ʼ": "'", "`": "'", "´": "'"})
_HYPHENS = re.compile(r"[‐‑‒–—―−]")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;:。！？])\s*|\s*\|\s*|\n+")

_UP = "A-ZÀ-ÖØ-ÞŁŒŠŽ"
_LOW = "a-zß-öø-ÿłœšž"
_TOKEN = rf"[{_UP}][{_LOW}]*(?:-[{_UP}{_LOW}][{_LOW}]*)?(?:'s)?"
_RUN = re.compile(rf"{_TOKEN}(?:\s+{_TOKEN})*")
_HYPHEN_NAME = re.compile(rf"^[{_UP}][{_LOW}]+-[{_UP}{_LOW}][{_LOW}]+$")
_NAME_AFTER = re.compile(rf"^,?\s+({_TOKEN}(?:\s+{_TOKEN}){{1,2}})")
_NAME_BEFORE = re.compile(rf"({_TOKEN}(?:\s+{_TOKEN}){{1,2}}),?\s*$")
_KATAKANA_NAME = re.compile(r"[ァ-ヴー]{1,8}・[ァ-ヴー]{1,8}")

MAX_NAME_LEN = 80   # player_candidate.name_raw varchar(80)


@dataclass(frozen=True)
class Candidate:
    name: str
    cue: str          # 찾은 단서 표현 그대로 (hint에 쓴다)
    lang: str


def _prep(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = t.translate(_QUOTES)
    return _HYPHENS.sub("-", t)


def _clean(token: str) -> str:
    return token[:-2] if token.endswith("'s") else token


def _is_hyphen_name(tok: str) -> bool:
    return bool(_HYPHEN_NAME.match(tok))


def _is_surname(tok: str, has_hyphen: bool) -> bool:
    if tok not in SURNAMES:
        return False
    return has_hyphen or tok not in RESTRICTED_SURNAMES


def _pick(seg: list[str]) -> str | None:
    """이름 조각(불용어로 끊긴 대문자 단어들)에서 한국식 이름 하나를 고른다."""
    if len(seg) < 2:
        return None
    has_hyphen = any(_is_hyphen_name(t) for t in seg)
    if len(seg) <= 3:
        if has_hyphen or any(_is_surname(t, has_hyphen) for t in seg):
            return " ".join(seg)
        return None
    # 4단어 이상: 성이나 하이픈 이름이 처음 나오는 자리 기준으로 2~3단어
    for i, tok in enumerate(seg):
        if _is_surname(tok, has_hyphen):
            if i + 1 < len(seg) and _is_hyphen_name(seg[i + 1]):
                return f"{tok} {seg[i + 1]}"                    # Kim Min-jae
            if i + 2 < len(seg):
                return " ".join(seg[i:i + 3])                     # Lee Jae Sung
            if i + 1 < len(seg):
                return " ".join(seg[i:i + 2])
            return " ".join(seg[i - 1:i + 1])                     # 끝에 오는 성: Kang-in Lee
        if _is_hyphen_name(tok):
            if i + 1 < len(seg) and _is_surname(seg[i + 1], True):
                return f"{tok} {seg[i + 1]}"                    # Min-jae Kim
            if i > 0:
                return f"{seg[i - 1]} {tok}"
            return f"{tok} {seg[i + 1]}"
    return None


def _names_in_sentence(sentence: str) -> list[str]:
    names = []
    for m in _RUN.finditer(sentence):
        seg: list[str] = []
        for tok in [_clean(t) for t in m.group(0).split()] + [None]:
            if tok is None or tok in STOP_TOKENS:
                name = _pick(seg)
                if name:
                    names.append(name)
                seg = []
            else:
                seg.append(tok)
    return names


def _names_next_to(sentence: str, start: int, end: int) -> list[str]:
    """혈통 단서 바로 앞뒤에 붙은 2~3단어 이름 (성 무관)."""
    out = []
    for m in (_NAME_AFTER.match(sentence[end:]), _NAME_BEFORE.search(sentence[:start])):
        if m:
            toks = [_clean(t) for t in m.group(1).split()]
            if not any(t in STOP_TOKENS for t in toks):
                out.append(" ".join(toks))
    return out


def find_candidates(title: str | None, desc: str | None) -> list[Candidate]:
    """국적 단서 주변의 이름 후보. 같은 이름은 한 번만 (먼저 찾은 단서로)."""
    text = _prep(f"{title or ''} | {desc or ''}")
    found: dict[str, Candidate] = {}
    for sentence in _SENTENCE_SPLIT.split(text):
        if not sentence:
            continue
        hits = [(lang, cm, descent) for lang, pat, descent in CUES for cm in pat.finditer(sentence)]
        if not hits:
            continue
        # 단서 표현 자리는 '#'로 가린다 → 대문자 단서(Sud-Coréen, Südkoreaner)가 이름에 붙지 않는다. 위치는 그대로.
        masked = list(sentence)
        for _, cm, _ in hits:
            masked[cm.start():cm.end()] = "#" * (cm.end() - cm.start())
        masked = "".join(masked)
        for lang, cm, descent in hits:
            cue = cm.group(0)
            if lang == "ja":
                names = _KATAKANA_NAME.findall(sentence)
            else:
                names = _names_in_sentence(masked)
                if descent:
                    names += _names_next_to(masked, cm.start(), cm.end())
            for name in names:
                if len(name) <= MAX_NAME_LEN and name not in found:
                    found[name] = Candidate(name, cue, lang)
    return list(found.values())
