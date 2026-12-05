# 코리안리거 브리핑 (apps/klb)

해외파 한국 선수에 대한 외신을 선수별로 묶어 한국어 한 줄로 요약하는 서비스.

- 기획: [docs/klb/PRD.md](../../docs/klb/PRD.md)
- 기술 설계: [docs/klb/TECH_SPEC.md](../../docs/klb/TECH_SPEC.md)
- DB: 스키마 원본 [docs/klb/schema.sql](../../docs/klb/schema.sql), 운영 적용은 `db/klb/migrations/` (001~008 적용됨)

## 구조

```
apps/klb/
├─ batch/
│  ├─ klb/            # python -m klb <명령>  (지금: collect, match, retention)
│  │  ├─ policy.py    # klb 정책 값·보관 기간, classify(차단 도메인 + 13일 넘은 항목[스위치]), 수집 대상 조회(league_window)
│  │  ├─ retention.py # 보관 작업: excluded 14일 삭제, rss_desc 30일 NULL, batch_run 90일 삭제
│  │  ├─ matcher.py   # 선수 매칭 엔진 (DB 없음, TECH_SPEC 5-1)
│  │  ├─ candidates.py # 후보 선수 발견 엔진 (DB 없음, TECH_SPEC 5-2)
│  │  ├─ match_job.py # new 기사 → matched / candidate / excluded
│  │  ├─ run.py       # newscore.pipeline.run_collect에 정책을 넘겨 실행
│  │  └─ settings.py  # KLB_DATABASE_URL, KLB_USER_AGENT, KLB_TIMEOUT
│  ├─ config/url_rules.yaml   # URL 정규화 (TECH_SPEC 6장)
│  ├─ tests/
│  └─ requirements.txt
└─ web/               # 예정: Next.js (공개 화면 + 관리자 화면)
```

## 실행 (저장소 최상위에서 가상환경을 켠 뒤)

```powershell
cd apps\klb\batch
python -m klb collect --dry-run          # DB에 쓰지 않고 결과만
python -m klb collect --feed-id 27       # 피드 하나만 (수집 주기 무시)
python -m klb match --dry-run            # 매칭·후보 결과만 출력 (DB 변경 없음)
python -m klb match --recheck-excluded 14   # 최근 14일 excluded 기사 다시 보기 (별칭 추가·후보 승인 뒤)
python -m klb retention --dry-run        # 보관 기간이 지나 지우거나 비울 건수만 출력 (DB 변경 없음)
```

- 자동 실행: `.github/workflows/klb-collect.yml`을 Supabase pg_cron이 10분마다 요청한다 (`db/klb/migrations/005`).
  수동 실행·되돌리기 SQL은 005 파일 주석에 있다. GitHub Secret은 `KLB_DATABASE_URL`.
- 수집 단계에서는 선수 매칭을 하지 않는다. 차단 도메인만 빼고 모두 `new`로 저장하고,
  매칭·후보 발견은 별도 `match` 작업이 한다 (TECH_SPEC 3-2, 2026-12-05 결정).
  워크플로에서 수집 다음 단계로 `python -m klb match`가 돈다 (매칭 없는 기사는 후보 발견까지).
- 보관(`python -m klb retention`, TECH_SPEC 12장): 아직 자동 실행에 붙이지 않았다. 12/12 1단계 판정 뒤
  `policy.MAX_ITEM_AGE_ENABLED = True`(13일 넘은 항목 저장 안 함)로 바꾸고, 그다음 워크플로에 하루 한 번 붙인다.
  순서를 지키는 이유: 지운 excluded 기사가 피드에 남아 있으면 다시 저장되기 때문이다.
- 1단계 리포트·오매칭/누락 확인 표본: `tools/klb_stage1_report.sql` (조회만, SQL Editor에서 블록 하나씩, TECH_SPEC 14장).
