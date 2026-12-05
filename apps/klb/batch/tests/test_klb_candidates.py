"""후보 발견 엔진 테스트 (TECH_SPEC 5-2). DB 없이 문장만으로 확인한다."""

from klb.candidates import find_candidates


def names(title, desc=None):
    return [c.name for c in find_candidates(title, desc)]


def test_no_cue_no_candidate():
    assert names("Kim Min-jae starts for Bayern", "Lee Jae-sung scored twice") == []


def test_english_cue_korean_order():
    found = find_candidates("South Korean midfielder Park Ji-sung joins Leeds", None)
    assert [(c.name, c.cue, c.lang) for c in found] == [("Park Ji-sung", "South Korean", "en")]


def test_english_cue_western_order():
    assert names("Gyeong-min Kim, a South Korean defender, signs with Hull") == ["Gyeong-min Kim"]


def test_spanish_cue():
    found = find_candidates("El surcoreano Kim Ji-soo debuta con el Brentford", None)
    assert [(c.name, c.cue, c.lang) for c in found] == [("Kim Ji-soo", "surcoreano", "es")]


def test_german_cue_capitalised_nouns_are_cut():
    # 독일어 명사도 대문자 → 'Der Südkoreaner'는 불용어로 끊긴다
    assert names("Der Südkoreaner Jeong Woo-yeong trifft für Union") == ["Jeong Woo-yeong"]


def test_dutch_and_french_cues():
    assert names("De Zuid-Koreaan Oh Hyeon-gyu scoort voor Genk") == ["Oh Hyeon-gyu"]
    assert names("Le Sud-Coréen Hwang Ui-jo marque", None) == ["Hwang Ui-jo"]


def test_three_word_name_without_hyphen():
    assert names("South Korean Lee Jae Sung scored", None) == ["Lee Jae Sung"]


def test_restricted_surname_needs_hyphen():
    # 'In Madrid'는 후보가 아니다, 'Song Min-kyu'는 후보
    assert names("South Korean fans In Madrid celebrate", None) == []
    assert names("South Korean Song Min-kyu signs", None) == ["Song Min-kyu"]


def test_german_minute_abbreviation_is_not_a_name():
    assert names("Der Südkoreaner wurde in der 80. Min Lange eingewechselt", None) == []


def test_descent_cue_takes_adjacent_name_regardless_of_surname():
    assert names("Korean-born Jens Castrop called up", None) == ["Jens Castrop"]
    assert names("Dane Ellis, of Korean descent, debuts", None) == ["Dane Ellis"]


def test_cue_in_title_name_in_other_sentence_is_ignored():
    # 단서가 있는 문장에서만 찾는다
    assert names("A South Korean prospect impresses", "Coach praised Kim Do-yeon later.") == []


def test_japanese_katakana():
    assert names("韓国代表のイ・ジェソンが得点", None) == ["イ・ジェソン"]


def test_multiple_candidates_and_dedup():
    found = names("South Korean duo Kim Ji-soo and Park Seung-ho shine", "South Korean Kim Ji-soo again")
    assert found == ["Kim Ji-soo", "Park Seung-ho"]


def test_possessive_and_curly_quote():
    assert names("South Korean Bae Jun-ho’s goal", None) == ["Bae Jun-ho"]
