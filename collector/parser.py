"""피드 본문(XML) → 기사 항목 목록.

저장 원칙: 제목, 링크, 발행 시각, description(처리용)만 꺼낸다.
- <content:encoded> 등 본문 필드는 읽지 않는다.
- description은 HTML 태그·이미지를 지운 텍스트로 만들고 MAX_DESC_LEN자로 자른다.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime

import feedparser

from collector.dates import parse_pub_date

# description 저장 최대 글자 수 (2026-12-03 결정: 앞 200자)
# 마이데일리 점검 결과 description이 평균 1,200자 이상 = 사실상 본문이라,
# 리드 문단 수준만 남겨 본문 저장 금지 원칙을 지킨다.
MAX_DESC_LEN = 200

_TAG_RE = re.compile(r"<[^>]+>")
# 맨 앞의 기자명 표기. 예: '[마이데일리 = 이정원 기자]', '[스포츠조선 김OO 기자]'
_BYLINE_RE = re.compile(r"^\[[^\]]{1,40}\]\s*")
_IMG_RE = re.compile(r"<img\b", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")


def strip_html(text: str | None) -> str:
    """HTML 태그를 지우고, &amp; 같은 엔티티를 글자로 바꾸고, 공백을 하나로 모은다."""
    if not text:
        return ""
    no_tags = _TAG_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", html.unescape(no_tags)).strip()


def clean_description(raw: str | None, max_len: int = MAX_DESC_LEN) -> str | None:
    """저장용 description: HTML 제거 → 맨 앞 기자명 제거 → max_len자로 자르기."""
    text = _BYLINE_RE.sub("", strip_html(raw))
    return text[:max_len].rstrip() or None


@dataclass
class FeedItem:
    title: str
    link: str
    published_raw: str | None          # 피드에 적힌 원문 (점검용)
    published_at: datetime | None      # 변환 결과 (UTC). 해석 실패면 None
    description: str | None            # 정리된 텍스트 (저장용)
    categories: list[str] = field(default_factory=list)
    # 점검용 정보 (저장하지 않음)
    desc_raw_len: int = 0
    desc_had_html: bool = False
    desc_had_img: bool = False
    has_full_content: bool = False     # <content:encoded> 등 본문 필드가 있었는지


@dataclass
class ParsedFeed:
    title: str | None
    items: list[FeedItem]
    skipped: int                       # 제목이나 링크가 없어 건너뛴 항목 수
    warning: str | None                # XML 형식 문제 (feedparser bozo)


def parse_feed(content: bytes, max_desc_len: int = MAX_DESC_LEN) -> ParsedFeed:
    parsed = feedparser.parse(content)

    # bozo: XML이 규격에 조금 어긋남. 항목을 읽었다면 경고로만 다룬다.
    warning = None
    if parsed.get("bozo"):
        warning = f"{type(parsed.bozo_exception).__name__}: {parsed.bozo_exception}"

    items: list[FeedItem] = []
    skipped = 0
    for entry in parsed.entries:
        title = strip_html(entry.get("title"))
        link = (entry.get("link") or "").strip()
        if not title or not link:
            skipped += 1
            continue

        published_raw = entry.get("published") or entry.get("updated")
        raw_desc = entry.get("summary") or ""
        clean_desc = clean_description(raw_desc, max_desc_len)

        items.append(FeedItem(
            title=title,
            link=link,
            published_raw=published_raw,
            published_at=parse_pub_date(published_raw),
            description=clean_desc,
            categories=[t.get("term") for t in entry.get("tags", []) if t.get("term")],
            desc_raw_len=len(raw_desc),
            desc_had_html=bool(_TAG_RE.search(raw_desc)),
            desc_had_img=bool(_IMG_RE.search(raw_desc)),
            has_full_content=bool(entry.get("content")),
        ))

    return ParsedFeed(
        title=parsed.feed.get("title"),
        items=items,
        skipped=skipped,
        warning=warning,
    )
