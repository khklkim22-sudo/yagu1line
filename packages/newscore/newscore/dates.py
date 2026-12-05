"""RSS pubDate 문자열 → timestamptz에 넣을 시간대 있는(aware) datetime.

지원하는 형식 (위에서부터 차례로 시도)
1. RFC 822  : 'Wed, 03 Dec 2026 19:30:00 +0900' / '... GMT'  (RSS 표준)
2. ISO 8601 : '2026-12-03T19:30:00+09:00' / '...Z' / '2026-12-03 19:30:00'
3. 국내 사이트에서 보이는 형식 : '2026.12.03 19:30:00', '2026/12/03 19:30'

시간대 처리
- 'KST'는 표준 약어가 아니라서 파이썬이 모른다 → +0900으로 바꿔서 해석한다.
  유럽 약어 'CET'(+0100)·'CEST'(+0200)도 같다 (klb Sport Bild, 2026-12-05 확인).
  미국 약어 EST/EDT/CST/CDT/MST/MDT/PST/PDT, GMT/UT/UTC는 파이썬이 원래 안다 (ESPN 'EST' 확인).
  뜻이 여럿인 약어(IST, BST 등)는 넣지 않는다 — 모르는 약어는 시간대 없음으로 보고 default_tz를 쓴다.
- 시간대가 없는 값('-0000' 포함)은 default_tz로 본다. 서비스마다 다르므로 기본값을 두지 않고
  호출하는 쪽이 반드시 넘긴다 (야구한줄은 KST).
- 결과는 UTC로 바꿔서 돌려준다. PostgreSQL timestamptz는 내부적으로 UTC로 저장하므로
  어느 시간대로 넘겨도 같은 시각이지만, 로그를 읽기 쉽게 하나로 맞춘다.

주의: 'GMT'라고 적혀 있지만 실제로는 한국 시각인 피드가 종종 있다.
      그러면 시각이 9시간 미래로 저장된다. inspect의 '미래 시각' 경고로 확인한다.

참고: 한국은 서머타임이 없어서 zoneinfo('Asia/Seoul') 대신 고정 +9시간을 쓴다.
      (Windows에는 zoneinfo용 시간대 데이터가 기본으로 없다)
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9), "KST")

# 표준이 아니어서 숫자 오프셋으로 바꿔 줄 시간대 약어
_TZ_ABBREVIATIONS = {"KST": "+0900", "CEST": "+0200", "CET": "+0100"}
_TZ_ABBR_RE = re.compile(r"\b(" + "|".join(_TZ_ABBREVIATIONS) + r")\b")

_EXTRA_FORMATS = (
    "%Y.%m.%d %H:%M:%S",
    "%Y.%m.%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)


def _try_rfc822(text: str) -> datetime | None:
    replaced = _TZ_ABBR_RE.sub(lambda m: _TZ_ABBREVIATIONS[m.group(1)], text)
    try:
        return parsedate_to_datetime(replaced)
    except (TypeError, ValueError, IndexError):
        return None


def _try_iso(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)  # 3.11부터 'Z'와 공백 구분도 지원
    except ValueError:
        return None


def _try_extra_formats(text: str) -> datetime | None:
    for fmt in _EXTRA_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_pub_date(raw: str | None, *, default_tz: timezone) -> datetime | None:
    """pubDate 문자열을 UTC aware datetime으로 바꾼다. 해석할 수 없으면 None."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None

    dt = _try_rfc822(text) or _try_iso(text) or _try_extra_formats(text)
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=default_tz)
    return dt.astimezone(timezone.utc)
