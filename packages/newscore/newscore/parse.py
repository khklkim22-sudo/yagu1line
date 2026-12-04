"""피드 본문(XML) → 기사 항목 목록.

저장 원칙: 제목, 링크, 발행 시각, description(처리용)만 꺼낸다.
- <content:encoded> 등 본문 필드는 읽지 않는다.
- description은 HTML 태그·이미지를 지운 텍스트로 만들고 max_desc_len자로 자른다.
  길이는 서비스의 저작권 원칙에 따라 다르므로 기본값을 두지 않는다 (야구한줄 200자).

두 가지 데이터클래스
- FeedItem : 피드 항목을 읽은 그대로 + 점검용 정보 (inspect 명령이 씀)
- Item     : 공통 계약(TECH_SPEC 3-1)의 기사 항목. 서비스의 classify(item)에 넘긴다.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, tzinfo

import feedparser

from newscore.dates import parse_pub_date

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


def clean_description(raw: str | None, max_len: int) -> str | None:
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
    source_url: str | None = None      # <source url="..."> (Google 뉴스 등 경유 피드의 원 매체)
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


@dataclass(frozen=True)
class Item:
    """공통 계약의 기사 항목 (TECH_SPEC 3-1).

    계약 필드: url, title, desc, published_at, source_name, source_url, lang
    추가 필드 (야구한줄 동작 유지에 필요, docs/newscore-contract.md 참고)
      categories : RSS <category> 값. 일간스포츠는 이 값으로 야구 기사를 판정한다.
      feed_id    : 수집 경로
      feed_attrs : 서비스 전용 feed 컬럼 값 (야구한줄: needs_filter)
    """
    url: str                           # 저장용으로 정리한 링크 (추적 파라미터 제거)
    title: str
    desc: str | None                   # 정리·길이 제한된 description
    published_at: datetime | None      # 해석 실패면 None (적재 시 수집 시각으로 대체)
    source_name: str
    source_url: str | None
    lang: str | None
    categories: tuple[str, ...] = ()
    feed_id: int | None = None
    feed_attrs: dict = field(default_factory=dict)


def parse_feed(content: bytes, *, max_desc_len: int, default_tz: tzinfo) -> ParsedFeed:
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
        source = entry.get("source") or {}

        items.append(FeedItem(
            title=title,
            link=link,
            published_raw=published_raw,
            published_at=parse_pub_date(published_raw, default_tz=default_tz),
            description=clean_desc,
            categories=[t.get("term") for t in entry.get("tags", []) if t.get("term")],
            source_url=source.get("href"),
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
