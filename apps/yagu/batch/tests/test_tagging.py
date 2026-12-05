"""구단 태깅 테스트 (2단계 1회차). 제목은 실제 수집 기사(2026-11-22~12-05)에서 골랐다."""

import re
from pathlib import Path

import pytest

from processor.tagging import compile_rules, load_rules, tag_title

KBO_CODES = {"LG", "DOOSAN", "KIWOOM", "HANWHA", "LOTTE", "SAMSUNG", "KIA", "KT", "NC", "SSG"}
MIGRATION = Path(__file__).resolve().parents[4] / "db" / "yagu" / "migrations" / "008_seed_teams.sql"


@pytest.fixture(scope="module")
def rules():
    return load_rules()


def test_설정의_구단_코드가_마이그레이션과_같다(rules):
    assert {code for code, _ in rules.teams} == KBO_CODES
    sql = MIGRATION.read_text(encoding="utf-8")
    body = sql.split("INSERT INTO team", 1)[1]           # 주석의 시험 블록은 빼고 본문만
    assert set(re.findall(r"\(\s*\d+,\s*'([A-Z]+)'", body)) == KBO_CODES


def test_코드는_컬럼_길이_안이다():
    assert max(len(c) for c in KBO_CODES) <= 10           # team.code varchar(10)


@pytest.mark.parametrize("title, teams", [
    ("‘87만8000달러’ SSG, 새 외국인 타자 하인즈 영입…2027시즌 외인 구성 완료", ("SSG",)),
    ("'결국 좌절' 307억 포기 각오했는데, 노시환 한화 떠나지 않는다", ("HANWHA",)),
    ("강민호로 롯데 울린 삼성, 구자욱으로 피눈물 흘렸다", ("LOTTE", "SAMSUNG")),
    ("KBO리그 타자들의 ‘레벨 업’ 체감한 LG 고우석 “장타 많이 나오더라”", ("LG",)),
    ("[공식발표]홀드왕 떠난 자리. 꼭 필요한 왼손 아쿼 영입. KT 호주 루이스 소토와 계약", ("KT",)),
    ("원태인 or 홍창기? 꽃범호는 계약 마지막 시즌에 FA 선물을 받을 수 있을까…KIA는 지금 바쁘다", ("KIA",)),
    ("‘4명에 401억 원 투자’ 2026년 겨울, KBO리그의 주인공은 SSG 랜더스", ("SSG",)),
    ("장재영과 하현승 모두 참가…키움, 대만 마무리캠프 마치고 30일 귀국", ("KIWOOM",)),
])
def test_구단_이름으로_태그(rules, title, teams):
    r = tag_title(title, rules)
    assert r.teams == teams
    assert r.scope == "kbo"


@pytest.mark.parametrize("title", [
    "KTX 타고 이동한 선수단",          # 'KT'가 다른 영단어 안에 있음
    "NCAA 출신 유망주",                 # 'NC'
    "BLG 응원단",                       # 'LG'
])
def test_영문_별칭은_다른_단어_안에서_맞지_않는다(rules, title):
    assert tag_title(title, rules).teams == ()


def test_영문_별칭_뒤에_한글_조사는_맞는다(rules):
    assert tag_title("NC와 재계약", rules).teams == ("NC",)
    assert tag_title("lg 트윈스", rules).teams == ("LG",)  # 대소문자 무시


def test_해외_구단_이름은_KBO_별칭으로_잡지_않는다(rules):
    r = tag_title("이정후, 샌프란시스코 자이언츠 개막 라인업", rules)
    assert r.teams == () and r.scope == "overseas"
    r = tag_title("디트로이트 타이거스 뎁스차트로 본 경쟁구도, 김하성", rules)
    assert r.teams == () and r.scope == "overseas"


@pytest.mark.parametrize("title", [
    "삼성 12년 만의 통합우승 이끈 페덱, 일본 지바롯데 입단",
    "구자욱 이어 페덱도 삼성 떠난다···일본프로야구 지바 롯데 입단",
    "“우리는 치바 롯데입니다” 페덱도 떠났다…삼성 겨울 대충격",
])
def test_지바_롯데는_롯데가_아니다(rules, title):
    assert tag_title(title, rules).teams == ("SAMSUNG",)


@pytest.mark.parametrize("title", [
    "‘최고 마무리’ 밀러, 샌디에이고와 ‘6년-최대 1억 1000만 달러’ 계약",
    "‘샐러리캡 놓고 대립’ MLB, 역대 5번째 직장폐쇄…막판 협상도 결렬",
    "FA 일본인투수 이마나가 쇼타, 컵스 떠나 텍사스와 3년 5100만 달러 계약",
    "김혜성, 또 날벼락 맞았다!…다저스 \"직장폐쇄 끝나면 '우타 내야수' 영입 추진\"",
])
def test_해외야구(rules, title):
    r = tag_title(title, rules)
    assert r.scope == "overseas" and r.teams == ()


def test_구단이_있으면_해외_용어가_있어도_kbo(rules):
    r = tag_title("'끝내 무산' 한화 구단 공식 발표 떴다! \"노시환 포스팅 마감, 한화 잔류 확정\"", rules)
    assert r.scope == "kbo" and r.teams == ("HANWHA",)


def test_KBO_용어만_있으면_kbo(rules):
    r = tag_title("NPB 212홈런 용병이 풀렸다! → 1루+거포 필요한 팀 과연.. KBO 가능성은", rules)
    assert r.scope == "kbo" and r.teams == ()


def test_아무_단서가_없으면_unknown(rules):
    r = tag_title("[포토] 구대성, 힘찬 피칭", rules)
    assert r.scope == "unknown" and r.teams == () and r.reason == ""


def test_빈_제목(rules):
    assert tag_title("", rules).scope == "unknown"


def test_규칙_검사():
    with pytest.raises(ValueError):
        compile_rules({"teams": {}})
    with pytest.raises(ValueError):
        compile_rules({"teams": {"LG": []}})
