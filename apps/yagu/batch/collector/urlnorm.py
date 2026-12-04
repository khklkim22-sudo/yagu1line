"""URL 정규화와 url_hash 계산.

함수가 두 단계로 나뉜다.
- clean_url()     : 저장용. 추적 파라미터·#조각만 지운다. 링크는 그대로 열린다.
- canonical_url() : 해시용. clean_url 결과에서 http/https, 모바일/PC 호스트,
                    파라미터 순서, 끝의 / 차이까지 없애 '같은 기사면 같은 문자열'로 만든다.
                    호스트를 바꾸므로 이 주소로 접속이 안 될 수도 있어 저장하지 않는다.
- url_hash()      : canonical_url의 sha256 (article.url_hash, char(64))

쿼리 파라미터는 원문 인코딩을 건드리지 않으려고 'a=1&b=2'를 & 단위 문자열로 다룬다.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit, urlunsplit

import yaml

from collector import CONFIG_DIR

DEFAULT_RULES_PATH = CONFIG_DIR / "url_rules.yaml"
_DEFAULT_PORTS = {"http": 80, "https": 443}


def compile_url_rules(raw: dict | None) -> dict:
    """YAML에서 읽은 규칙을 비교하기 쉬운 형태(소문자, set, tuple)로 바꾼다."""
    raw = raw or {}
    tracking = raw.get("tracking_params") or {}
    aliases = raw.get("host_aliases") or {}
    return {
        "exact": frozenset(p.lower() for p in tracking.get("exact") or []),
        "prefixes": tuple(p.lower() for p in tracking.get("prefixes") or []),
        "host_aliases": {k.lower(): v.lower() for k, v in aliases.items()},
    }


@lru_cache(maxsize=4)
def load_url_rules(path: Path = DEFAULT_RULES_PATH) -> dict:
    """config/url_rules.yaml을 읽는다. 한 번 읽으면 캐시해서 재사용한다."""
    with open(path, encoding="utf-8") as f:
        return compile_url_rules(yaml.safe_load(f))


def _is_tracking_param(segment: str, rules: dict) -> bool:
    """'utm_source=naver' 같은 쿼리 조각이 추적 파라미터인지 판단한다."""
    name = unquote_plus(segment.split("=", 1)[0]).strip().lower()
    return name in rules["exact"] or name.startswith(rules["prefixes"])


def _build_netloc(scheme: str, host: str, port: int | None) -> str:
    """호스트와 포트를 합친다. 기본 포트(80, 443)는 생략한다."""
    if port is None or port == _DEFAULT_PORTS.get(scheme):
        return host
    return f"{host}:{port}"


def clean_url(url: str, rules: dict | None = None) -> str:
    """저장용 URL: 추적 파라미터와 #조각을 제거하고, scheme·호스트를 소문자로 바꾼다.

    http(s)가 아닌 주소나 호스트가 없는 주소는 ValueError를 낸다.
    """
    rules = rules if rules is not None else load_url_rules()
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()  # hostname은 아이디·비밀번호 부분을 빼고 준다
    if scheme not in _DEFAULT_PORTS or not host:
        raise ValueError(f"http(s) 기사 주소가 아닙니다: {url!r}")

    kept = [
        seg for seg in parts.query.split("&")
        if seg and not _is_tracking_param(seg, rules)
    ]
    netloc = _build_netloc(scheme, host, parts.port)
    return urlunsplit((scheme, netloc, parts.path, "&".join(kept), ""))


def canonical_url(url: str, rules: dict | None = None) -> str:
    """해시용 URL: 같은 기사를 가리키는 여러 주소를 한 가지 문자열로 맞춘다."""
    rules = rules if rules is not None else load_url_rules()
    parts = urlsplit(clean_url(url, rules))

    host = rules["host_aliases"].get(parts.hostname, parts.hostname)
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    query = "&".join(sorted(parts.query.split("&"))) if parts.query else ""

    # https로 통일. 포트는 기본값이 아닐 때만 남는다.
    port = parts.port if parts.port not in (80, 443) else None
    return urlunsplit(("https", _build_netloc("https", host, port), path, query, ""))


def url_hash(url: str, rules: dict | None = None) -> str:
    """article.url_hash에 넣을 값 (sha256 16진수 64자)."""
    return hashlib.sha256(canonical_url(url, rules).encode("utf-8")).hexdigest()
