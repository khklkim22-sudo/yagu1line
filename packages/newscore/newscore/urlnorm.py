"""URL 정규화와 url_hash 계산 (엔진만 공통, 규칙은 서비스가 넘긴다).

함수가 두 단계로 나뉜다.
- clean_url()     : 저장용. 추적 파라미터·#조각만 지운다. 링크는 그대로 열린다.
- canonical_url() : 해시용. clean_url 결과에서 http/https, 모바일/PC 호스트,
                    파라미터 순서, 끝의 / 차이까지 없애 '같은 기사면 같은 문자열'로 만든다.
                    호스트를 바꾸므로 이 주소로 접속이 안 될 수도 있어 저장하지 않는다.
- url_hash()      : canonical_url의 sha256 (article.url_hash, char(64))

규칙(dict, compile_url_rules 결과)
  tracking_params.prefixes / exact : 지울 쿼리 파라미터 이름
  host_aliases         : 같은 기사를 가리키는 다른 호스트 → 기준 호스트 (해시용)
  strip_host_prefixes  : 해시용 호스트에서 지울 앞부분 (예: www., m., amp.)
  strip_path_suffixes  : 해시용 경로에서 지울 끝부분 (예: /amp, .amp)
규칙이 바뀌면 url_hash가 바뀌어 이미 저장된 기사가 다시 들어간다. 운영 중인 서비스의 규칙은 함부로 바꾸지 않는다.
  - 야구한줄: apps/yagu/batch/config/url_rules.yaml (www 유지, 호스트 별칭 방식)
  - TECH_SPEC 6장 규칙(코리안리거 브리핑 예정): 접두·/amp 제거 방식

쿼리 파라미터는 원문 인코딩을 건드리지 않으려고 'a=1&b=2'를 & 단위 문자열로 다룬다.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit, urlunsplit

import yaml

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
        "strip_host_prefixes": tuple(p.lower() for p in raw.get("strip_host_prefixes") or []),
        "strip_path_suffixes": tuple(raw.get("strip_path_suffixes") or []),
    }


@lru_cache(maxsize=8)
def load_url_rules(path: Path) -> dict:
    """서비스의 URL 규칙 YAML을 읽는다. 한 번 읽으면 캐시해서 재사용한다."""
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


def _strip_host_prefixes(host: str, prefixes: tuple[str, ...]) -> str:
    """'www.m.a.com' → 'a.com'. 점이 하나 남을 때까지만 지운다 ('m.com' 같은 도메인 보호)."""
    changed = True
    while changed:
        changed = False
        for p in prefixes:
            rest = host[len(p):]
            if host.startswith(p) and "." in rest:
                host, changed = rest, True
                break
    return host


def _strip_path_suffix(path: str, suffixes: tuple[str, ...]) -> str:
    for s in suffixes:
        if path.endswith(s) and len(path) > len(s):
            return path[: -len(s)].rstrip("/") or "/"
    return path


def clean_url(url: str, rules: dict) -> str:
    """저장용 URL: 추적 파라미터와 #조각을 제거하고, scheme·호스트를 소문자로 바꾼다.

    http(s)가 아닌 주소나 호스트가 없는 주소는 ValueError를 낸다.
    """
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


def canonical_url(url: str, rules: dict) -> str:
    """해시용 URL: 같은 기사를 가리키는 여러 주소를 한 가지 문자열로 맞춘다."""
    parts = urlsplit(clean_url(url, rules))

    host = rules["host_aliases"].get(parts.hostname, parts.hostname)
    host = _strip_host_prefixes(host, rules["strip_host_prefixes"])
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    path = _strip_path_suffix(path, rules["strip_path_suffixes"])
    query = "&".join(sorted(parts.query.split("&"))) if parts.query else ""

    # https로 통일. 포트는 기본값이 아닐 때만 남는다.
    port = parts.port if parts.port not in (80, 443) else None
    return urlunsplit(("https", _build_netloc("https", host, port), path, query, ""))


def url_hash(url: str, rules: dict) -> str:
    """article.url_hash에 넣을 값 (sha256 16진수 64자)."""
    return hashlib.sha256(canonical_url(url, rules).encode("utf-8")).hexdigest()
