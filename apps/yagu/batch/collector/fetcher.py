"""피드 HTTP 요청 (조건부 요청 지원).

조건부 요청이란?
  지난번 응답에서 받은 ETag / Last-Modified 값을 다음 요청 헤더
  (If-None-Match / If-Modified-Since)에 실어 보내면, 서버는 피드가 바뀌지 않았을 때
  본문 없이 304 Not Modified만 돌려준다. 서버와 우리 모두 트래픽을 아낀다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5"


class FetchError(Exception):
    """HTTP 오류(4xx·5xx)나 네트워크 오류. status는 응답이 없으면 None."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class FetchResult:
    status: int                 # 200 또는 304
    content: bytes | None       # 304면 None
    etag: str | None            # 다음 요청에 쓸 값 (304면 이전 값 유지)
    last_modified: str | None
    final_url: str              # 리다이렉트 후 최종 주소
    content_type: str | None
    elapsed_ms: int

    @property
    def not_modified(self) -> bool:
        return self.status == 304


def fetch_feed(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    user_agent: str,
    timeout: float,
) -> FetchResult:
    """피드를 내려받는다. 200·304가 아니면 FetchError를 낸다."""
    headers = {"User-Agent": user_agent, "Accept": _ACCEPT}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    started = time.monotonic()
    try:
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
    except requests.RequestException as e:
        raise FetchError(f"{type(e).__name__}: {e}") from e
    elapsed_ms = int((time.monotonic() - started) * 1000)

    if resp.status_code not in (200, 304):
        raise FetchError(f"HTTP {resp.status_code} {resp.reason}", status=resp.status_code)

    return FetchResult(
        status=resp.status_code,
        content=resp.content if resp.status_code == 200 else None,
        etag=resp.headers.get("ETag") or etag,
        last_modified=resp.headers.get("Last-Modified") or last_modified,
        final_url=resp.url,
        content_type=resp.headers.get("Content-Type"),
        elapsed_ms=elapsed_ms,
    )
