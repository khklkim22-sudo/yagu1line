"""제목 정규화: 유사도 비교 전에 매체마다 다른 꾸밈을 지운다 (2단계 2회차).

- 대괄호 꼬리표: [포토] [오피셜] [공식발표] [MD강남] [IS 포커스] [스경X인터뷰] [SD 고척 리포트] …
  (20자 이하만 지운다. 긴 대괄호는 내용일 수 있다)
- 따옴표·화살표·말줄임 등 기호 → 공백
- 영문 소문자, 공백 정리

원문 제목은 그대로 두고 비교용 문자열만 만든다 (화면에는 원문 제목을 쓴다).
"""

from __future__ import annotations

import re

_BRACKET_TAG = re.compile(r"\[[^\[\]]{1,20}\]")
# 한글·영문·숫자·공백·% 만 남긴다 (308억, 2.65, 6년-최대 → 숫자는 남기고 기호는 공백)
_NOT_WORD = re.compile(r"[^0-9A-Za-z가-힣%\s]")
_SPACES = re.compile(r"\s+")


def normalize_title(title: str | None) -> str:
    """비교용 제목. 예: "[포토] '308억' 구자욱, SSG行!" → "308억 구자욱 ssg"."""
    text = _BRACKET_TAG.sub(" ", title or "")
    text = _NOT_WORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip().lower()
