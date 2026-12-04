"""newscore: 야구한줄·코리안리거 브리핑 공통 뉴스 수집 모듈.

"기사를 가져와 저장하는 일"만 한다. "우리 기사인가" 판단은 서비스가 classify로 넘긴다.

  fetch     조건부 요청(ETag·Last-Modified), HTTP 오류 → FetchError
  parse     RSS/Atom → FeedItem, 공통 Item
  dates     pubDate → UTC aware datetime
  urlnorm   URL 정규화·sha256 (규칙은 서비스가 넘김)
  store     feed 조회·상태 갱신, article 적재 (ON CONFLICT DO NOTHING)
  batchlog  batch_run 기록 (토큰 사용량 포함)
  notify    장애 알림 인터페이스
  pipeline  run_collect(conn, schema, classify, options=...)

읽고 쓰는 DB 컬럼: docs/newscore-contract.md
"""

__version__ = "0.1.0"
