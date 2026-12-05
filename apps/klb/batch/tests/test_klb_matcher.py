"""선수 매칭 엔진 테스트 (TECH_SPEC 5-1). DB 없이 문장만으로 확인한다."""

from klb.matcher import Matcher, PlayerTerms, normalize

SON, KIM_MJ, LEE_KI, KIM_MS, KIM_HS = 1, 2, 3, 4, 5

PLAYERS = [
    PlayerTerms(SON, [("Son Heung-min", False), ("손흥민", False), ("ソン・フンミン", False), ("Sonny", True)],
                ["Los Angeles FC", "LAFC", "Los Angeles Football Club"]),
    PlayerTerms(KIM_MJ, [("Kim Min-jae", False), ("김민재", False)], ["Bayern Munich", "바이에른 뮌헨", "Bayern"]),
    PlayerTerms(LEE_KI, [("Lee Kang-in", False), ("Kang-in Lee", False)], ["Paris Saint-Germain", "PSG"]),
    PlayerTerms(KIM_MS, [("Kim Min-su", True)], ["Rangers", "Rangers FC"]),
    PlayerTerms(KIM_HS, [("Kim Ha-seong", False)], []),   # 현재 소속 없음
]
M = Matcher(PLAYERS)


def test_normalize():
    assert normalize("  Kim Min–jae’s  ") == "kim min-jae's"
    assert normalize("ＬＡＦＣ") == "lafc"          # 전각 → 반각 (NFKC)
    assert normalize(None) == ""


def test_plain_alias():
    assert M.match("Kim Min-jae starts for Bayern", None) == {KIM_MJ: "alias"}


def test_case_hyphen_space_and_possessive():
    assert M.match("KIM MIN JAE injury update", "") == {KIM_MJ: "alias"}
    assert M.match("Kim Min‑jae's header", "") == {KIM_MJ: "alias"}


def test_alias_in_description_and_foreign_sentence():
    assert M.match("PSG gana", "El coreano Lee Kang-in marcó el segundo gol") == {LEE_KI: "alias"}


def test_word_boundary_blocks_partial_latin():
    assert M.match("Leeds beat Kingston", "Lee Kang-inho is a fake name") == {}


def test_korean_and_japanese_partial():
    assert M.match("손흥민이 골을 넣었다", None) == {SON: "alias"}
    assert M.match("ソン・フンミンが得点", None) == {SON: "alias"}


def test_ambiguous_needs_current_club():
    assert M.match("Kim Min-su scores", None) == {}
    assert M.match("Kim Min-su scores for Rangers", None) == {KIM_MS: "alias+club"}


def test_sonny_gray_is_not_son():
    assert M.match("Sonny Gray signs with the Cardinals", None) == {}
    assert M.match("Sonny scores again for LAFC", None) == {SON: "alias+club"}


def test_unambiguous_alias_wins_over_alias_club():
    assert M.match("Sonny and Son Heung-min: LAFC captain", None) == {SON: "alias"}


def test_multiple_players():
    found = M.match("Korean derby: Kim Min-jae vs Lee Kang-in", "손흥민 watched")
    assert found == {KIM_MJ: "alias", LEE_KI: "alias", SON: "alias"}


def test_player_without_club_still_matches_unambiguous():
    assert M.match("Kim Ha-seong free agency", None) == {KIM_HS: "alias"}


def test_given_name_only_alias_spanish_press():
    # Marca 표기 "Kang in" (2026-12-05) — 별칭 'Kang-in'이 하이픈·공백 같게 보기로 잡힌다
    m = Matcher([PlayerTerms(LEE_KI, [("Kang-in", False), ("Kangin", False)], [])])
    assert m.match('Kang in: "¿Si Simeone nos faltó el respeto? No pienso así"', None) == {LEE_KI: "alias"}
    assert m.match("Kang-In Lee: \"Estamos bien\"", None) == {LEE_KI: "alias"}
    assert m.match("Kangaroo Kingston", None) == {}


def test_alias_count():
    assert M.alias_count == 10   # 4 + 2 + 2 + 1 + 1
