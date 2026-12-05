"""제목 정규화 테스트 (2단계 2회차). 예시는 실제 수집 제목."""

import pytest

from processor.textnorm import normalize_title


@pytest.mark.parametrize("title, expected", [
    ("[포토] 구대성, 힘찬 피칭", "구대성 힘찬 피칭"),
    ("[오피셜] 롯데도 공식발표 떴다!", "롯데도 공식발표 떴다"),
    ("김도영 3관왕 미쳤다 [MD장충]", "김도영 3관왕 미쳤다"),
    ("다년계약 못 잡은 부메랑 [IS 포커스]", "다년계약 못 잡은 부메랑"),
    ("[스경X인터뷰]“구자욱이 삼성이 아닌 다른 팀으로”", "구자욱이 삼성이 아닌 다른 팀으로"),
    ("‘KS MVP’ 구자욱, 삼성 떠나 SSG로 ‘8년-308억 원’→‘KBO 최고액 경신’",
     "ks mvp 구자욱 삼성 떠나 ssg로 8년 308억 원 kbo 최고액 경신"),
])
def test_꼬리표와_기호를_지운다(title, expected):
    assert normalize_title(title) == expected


def test_긴_대괄호는_내용일_수_있어_남긴다():
    long_tag = "[" + "가" * 21 + "]"
    assert "가" * 21 in normalize_title(long_tag + " 제목")


def test_빈_값():
    assert normalize_title(None) == ""
    assert normalize_title("  [포토]  ") == ""
