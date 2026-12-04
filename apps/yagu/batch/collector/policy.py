"""야구한줄 수집 정책: newscore에 넘기는 서비스별 값과 classify.

여기 있는 값은 야구한줄의 원칙·운영 결정이다. 바꾸면 동작이 바뀐다.
"""

from __future__ import annotations

from datetime import timedelta, timezone

from newscore.parse import Item
from newscore.urlnorm import load_url_rules

from collector import CONFIG_DIR
from collector.filters import is_baseball_article

# description 저장 최대 글자 수 (2026-12-03 결정: 앞 200자)
# 마이데일리 점검 결과 description이 평균 1,200자 이상 = 사실상 본문이라,
# 리드 문단 수준만 남겨 본문 저장 금지 원칙을 지킨다.
MAX_DESC_LEN = 200

# 시간대 없는 pubDate는 한국 시각으로 본다 (일간스포츠 등).
# 한국은 서머타임이 없어 zoneinfo 대신 고정 +9시간을 쓴다 (Windows에 시간대 데이터가 없음).
KST = timezone(timedelta(hours=9), "KST")

ALERT_FAIL_COUNT = 3           # 연속 실패가 이 횟수가 되면 종료 코드 1 (GitHub 실패 메일)

# GitHub Actions 크론은 몇 분씩 늦게 도는 일이 잦다.
# 직전 실행이 늦고 이번 실행이 제때 돌면 간격이 15분보다 짧아져 피드를 건너뛰게 되므로 여유를 둔다.
DUE_GRACE = "5 minutes"

# feed 테이블의 야구한줄 전용 컬럼 (Item.feed_attrs로 전달)
FEED_EXTRA_COLUMNS = ("needs_filter",)

URL_RULES_PATH = CONFIG_DIR / "url_rules.yaml"


def url_rules() -> dict:
    """야구한줄 URL 정규화 규칙 (www 유지, 호스트 별칭 방식). 바꾸면 url_hash가 바뀐다."""
    return load_url_rules(URL_RULES_PATH)


def classify(item: Item) -> str:
    """야구한줄의 '우리 기사인가' 판단.

    - needs_filter = false 피드(야구 전용 피드): 모두 keep
    - needs_filter = true 피드(스포츠 전체 피드): config/filter_rules.yaml 규칙으로 keep / exclude
    야구한줄은 후보(candidate)를 쓰지 않는다.
    """
    if not item.feed_attrs.get("needs_filter"):
        return "keep"
    result = is_baseball_article(item.url, item.title, item.categories)
    return "keep" if result.keep else "exclude"
