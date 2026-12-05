"""pubDate 변환 테스트."""

from datetime import datetime, timedelta, timezone
from functools import partial

import pytest

from newscore.dates import parse_pub_date as _parse_pub_date

KST = timezone(timedelta(hours=9), "KST")
# 시간대 없는 값의 기준 시간대는 서비스가 넘긴다. 여기서는 야구한줄과 같은 KST로 검사한다.
parse_pub_date = partial(_parse_pub_date, default_tz=KST)

# 기준 시각: 한국 시각 2026-12-03 19:30:00 = UTC 10:30:00
EXPECTED = datetime(2026, 12, 3, 10, 30, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("raw", [
    "Thu, 03 Dec 2026 19:30:00 +0900",   # RFC 822, 숫자 오프셋
    "Thu, 03 Dec 2026 10:30:00 GMT",     # RFC 822, GMT
    "Thu, 03 Dec 2026 19:30:00 KST",     # 비표준 약어 KST
    "Thu, 03 Dec 2026 19:30:00",         # 시간대 없음 → KST로 가정
    "2026-12-03T19:30:00+09:00",         # ISO 8601
    "2026-12-03T10:30:00Z",              # ISO 8601, UTC
    "2026-12-03 19:30:00",               # ISO, 시간대 없음 → KST
    "2026.12.03 19:30:00",               # 국내 사이트 형식
    "2026/12/03 19:30",                  # 국내 사이트 형식, 초 없음
    "  Thu, 03 Dec 2026 19:30:00 +0900\n",  # 앞뒤 공백
])
def test_여러_형식이_같은_시각으로_변환된다(raw):
    assert parse_pub_date(raw) == EXPECTED


def test_결과는_UTC_aware():
    dt = parse_pub_date("Thu, 03 Dec 2026 19:30:00 +0900")
    assert dt.tzinfo is not None
    assert dt.utcoffset().total_seconds() == 0


def test_기본_시간대를_바꿀_수_있다():
    # 시간대 없는 값을 UTC로 보도록 지정하면 9시간 차이가 난다
    dt = parse_pub_date("2026-12-03 19:30:00", default_tz=timezone.utc)
    assert dt == datetime(2026, 12, 3, 19, 30, tzinfo=timezone.utc)


def test_자정_넘어가는_날짜_변환():
    # 한국 12월 4일 새벽 1시 = UTC 12월 3일 16시
    dt = parse_pub_date("Fri, 04 Dec 2026 01:00:00 +0900")
    assert dt == datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("raw", [None, "", "   ", "어제 오후", "2026-13-45", "not a date"])
def test_해석할_수_없으면_None(raw):
    assert parse_pub_date(raw) is None



@pytest.mark.parametrize("raw, expected", [
    # 유럽 겨울 +1 → UTC 전날 23시 (Sport Bild 형식)
    ("Sat, 05 Dec 2026 00:26:43 CET", datetime(2026, 12, 4, 23, 26, 43, tzinfo=timezone.utc)),
    # 유럽 여름 +2
    ("Sat, 04 Jul 2026 00:26:43 CEST", datetime(2026, 7, 3, 22, 26, 43, tzinfo=timezone.utc)),
    # 미국 동부 -5 (ESPN 형식, 파이썬이 원래 아는 약어)
    ("Fri, 4 Dec 2026 13:51:24 EST", datetime(2026, 12, 4, 18, 51, 24, tzinfo=timezone.utc)),
])
def test_시간대_약어를_시차로_바꾼다(raw, expected):
    assert _parse_pub_date(raw, default_tz=timezone.utc) == expected


def test_모르는_약어는_시간대_없음으로_보고_기본_시간대를_쓴다():
    # 'CETX'처럼 목록에 없는 약어는 바꾸지 않는다 → default_tz(UTC) 기준
    dt = _parse_pub_date("Sat, 05 Dec 2026 00:26:43 CETX", default_tz=timezone.utc)
    assert dt == datetime(2026, 12, 5, 0, 26, 43, tzinfo=timezone.utc)
