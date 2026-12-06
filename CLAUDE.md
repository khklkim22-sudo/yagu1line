# CLAUDE.md

1인 개발자가 운영하는 스포츠 뉴스 사이트 두 개의 모노레포다 (광고 수익).

- **야구한줄** (`apps/yagu`): KBO 뉴스를 사건별로 묶어 요약. 1단계(수집 배치·스키마) 완료, 운영 중.
  서비스 규칙은 **`apps/yagu/CLAUDE.md`** — 야구한줄 작업 전에 반드시 읽는다.
- **코리안리거 브리핑** (`apps/klb`): 해외파 한국 선수에 대한 외신을 선수별로 묶어 한국어 한 줄로 요약. 아직 코드 없음.
- 두 서비스는 별도 사이트이고, 수집·정규화·적재·배치 기록·알림(이후 LLM 호출)은 `packages/newscore`를 함께 쓴다.

## 사용자
- DBA(Oracle, PostgreSQL). DB·SQL은 익숙하고 Python·웹은 바이브코딩으로 배우는 중.
- 평일 하루 약 2시간 작업 → 한 번에 끝낼 수 있는 작은 단위로 나눈다.
- 설명·주석·커밋 메시지는 **한국어**.
- 명령을 실행하기 전에 무엇을 하는 명령인지 한 줄로 설명한다.

## 작업 전에 읽을 문서

| 문서 | 언제 읽나 |
| --- | --- |
| `apps/yagu/CLAUDE.md` | 야구한줄 코드·DB·피드를 다룰 때 |
| `docs/yagu/PRD.md`, `docs/yagu/TECH_SPEC.md` | 야구한줄 기능·구현 규칙 |
| `docs/klb/PRD.md` | 코리안리거 기능·화면·범위를 정할 때 |
| `docs/klb/TECH_SPEC.md` | 코리안리거 구현 규칙(매칭, 묶기, 요약, 스케줄, 권한), 단계별 완료 기준(14장) |
| `docs/klb/schema.sql` | klb 테이블을 만들거나 바꿀 때 (최종 스키마의 원본) |
| `docs/klb/seed.sql` | klb 초기 데이터를 넣거나 시드 선수를 바꿀 때 |
| `docs/newscore-contract.md` | newscore가 읽고 쓰는 컬럼·인터페이스를 바꿀 때 (TECH_SPEC 3-3) |

문서와 코드가 다르면 임의로 맞추지 말고 나에게 먼저 알려라.

## 현재 단계
- 0단계: 모노레포 전환 + newscore 추출 (야구한줄 동작은 그대로). **완료**, main 병합 (2026-12-04). 기준점은 `before-monorepo` 브랜치.
- 진행: 코리안리거 1단계 (수집·선수 매칭·후보 발견). 1~9회차 완료 (5회차: 무료 다국어 검색 소스 없음 → 구단별 RSS·별칭 보강, 8회차: 후보 발견, 9회차: 리포트 SQL). **klb 수집 시작 2026-12-05 14:54 KST** → 7일 집계 중. Google 뉴스 RSS는 robots.txt 금지로 미사용 (TECH_SPEC 4-1). 다음: 12/12 14:54 KST 이후 `tools/klb_stage1_report.sql`로 1단계 판정(TECH_SPEC 14장) → 범위 재검토.
- 야구한줄 2단계(묶기·요약)는 **1~11회차 완료, 2026-12-06 닫음** (구단 태깅, 제목 유사도, Claude 연결, 묶기·합치기, Actions 자동 묶기, 한 줄 요약 저장·Actions 자동 요약 — `apps/yagu/CLAUDE.md`).
  **12/6 추가 결정: klb 측정이 끝나는 12/12까지 야구한줄 3단계(웹) 1회차를 한다** (로컬 전용, 읽기 전용 3개 화면). 12/12부터는 klb 판정이 우선.
  남은 과제(klb 다음에 다시 정함): 합치기 누락(원태인 잔류 494·509·504 등), 긴 고유명사의 15자 재현 검사 오탐(339·259·245), 묶기 정확도 검수.
  **순서 변경 (2026-12-06 결정): 야구한줄은 11회차(요약 저장·기존 사건 채우기·Actions 자동 요약)까지 마치고 2단계를 닫은 뒤 klb로 전환한다.**
  이후 야구한줄은 수집·묶기·요약 자동 운영만 한다 (묶기 정확도 검수·3단계 이후는 klb 다음에 다시 정한다).
  11회차는 klb 측정이 끝나는 12/12 전에 마친다. **11회차 (12/6)**: 011 적용, 기존 사건 292개 요약 저장(batch_run 825), Actions 자동 요약 push(5330c17)·정기 실행 확인 → 2단계 닫음. **지금은 klb 차례.** 그 사이 klb는 점검(리포트·피드)만 한다.
  베타까지는 LLM 동작 여부만 확인하고 토큰 상한은 베타 테스트 이후 정한다 (12/5 결정).
  klb 측정 기간에는 klb 수집·매칭 코드를 바꾸지 않는다. 웹은 요청이 있을 때만 한다.
- 단계별 완료 기준은 `docs/klb/TECH_SPEC.md` 14장을 따른다.

## 폴더

```
packages/newscore/   공통 Python 패키지 (서비스 로직을 넣지 않는다) — newscore/, tests/
apps/yagu/batch/     야구한줄 배치 — collector/(수집), processor/(2단계 묶기·요약·태깅), config/, tests/, requirements.txt
apps/yagu/web/       야구한줄 웹 (Next.js 16, 로컬 전용 — 홈·팀 피드·사건 상세는 yagu_web 읽기 전용, /admin은 매직 링크 로그인 + yagu_admin)
apps/klb/batch/      코리안리거 배치 — klb/(collect, match+후보, retention), config/, tests/, requirements.txt (web/은 아직 없음)
db/yagu/migrations/  야구한줄 마이그레이션 (001~013 적용됨)
db/klb/migrations/   코리안리거 마이그레이션 (001~008 적용됨)
docs/                공통 문서 (newscore-contract.md)
docs/yagu/           야구한줄 기획·설계 문서
docs/klb/            코리안리거 브리핑 기획·설계 문서
tools/               일회성·점검 스크립트 (compare_collect.py, klb_inspect_feeds.py, klb_stage1_report.sql·.py — .py는 SQL 블록을 읽기 전용으로 실행, yagu_cluster_reset.sql — 사용자가 한 번 실행)
.github/workflows/   collect.yml (야구한줄 수집 + 사건 묶기 + 한 줄 요약), klb-collect.yml (코리안리거 수집) — 둘 다 pg_cron이 실행 요청
```

## 반드시 지킬 것

1. **계획 먼저:** 파일을 여러 개 고치는 작업은 먼저 계획(바뀌는 파일, 이유, 확인 방법)을 보여주고 승인을 받는다.
2. **운영 DB 보호:** DROP, TRUNCATE, DELETE, ALTER, 컬럼 삭제·이름 변경을 직접 실행하지 않는다.
   - 스키마 변경은 바로 하지 않는다. 이유와 함께 제안하고, 승인되면 `db/<서비스>/migrations/`에 새 번호 SQL 파일로만 만든다.
     적용은 사용자가 Supabase SQL Editor에서 번호 순서대로 수동 실행한다.
   - 이미 적용된 마이그레이션 파일은 고치지 않는다.
   - 새 CHECK 값·컬럼 값을 정할 때는 **컬럼 길이**도 확인한다.
   - 확인용 INSERT·UPDATE를 안내할 때는 `begin; … rollback;`으로 감싼다.
3. **스키마 분리:** 코리안리거 객체는 `klb` 스키마에만 만든다. 야구한줄 스키마(`public`)는 건드리지 않는다.
   예외: newscore 계약 컬럼을 맞출 때만 제안 → 승인 → `db/yagu/migrations/` 새 번호 파일로 바꾼다.
4. **공통 모듈 경계:** newscore에는 "기사를 가져와 저장하는 일"만 둔다. "우리 기사인가" 판단은 서비스가 `classify`로 주입한다.
   - 원칙과 직결되는 값(description 길이, 기본 시간대, URL 규칙, 알림 횟수)은 newscore에 기본값을 두지 않고 서비스가 넘긴다.
   - 계약 컬럼을 바꾸면 두 서비스 스키마와 `docs/newscore-contract.md`를 함께 고친다.
   - URL 규칙이 바뀌면 url_hash가 바뀌어 기사가 다시 저장된다. 운영 중인 서비스의 규칙 변경은 제안 먼저.
   - newscore를 고치면 `python tools/compare_collect.py`로 야구한줄 수집 결과가 그대로인지 확인한다.
5. **저작권:** 기사 본문을 수집·저장·표시하지 않는다. `<content:encoded>` 등 본문 필드는 읽지 않는다.
   - description은 HTML·맨 앞 기자명을 지우고 **서비스가 정한 길이만** 저장한다 (야구한줄 200자, klb 200자로 시작 — 1단계 1주 측정 후 재결정).
   - `rss_desc`는 처리용이며 화면에 내보내지 않는다.
   - 요약은 원문 번역이 아니라 사실만 새로 쓴다.
6. **시간:** DB는 timestamptz(UTC)로 저장하고, 화면과 일자별 페이지는 KST다.
   시간대 없는 pubDate를 어느 시간대로 볼지는 서비스가 정한다 (야구한줄 KST, klb UTC). event_date 규칙은 klb TECH_SPEC 7-2.
7. **비밀값:** 키와 접속 문자열은 코드·로그·커밋에 넣지 않는다. 로컬은 최상위 `.env`, 배치는 GitHub Secrets.
   새 환경 변수 이름은 `docs/klb/TECH_SPEC.md` 13장을 따른다.
   예외: 야구한줄은 운영 중인 `DATABASE_URL`을 유지한다 (바꾸려면 Secret·.env·코드를 함께 바꾸는 별도 작업).
8. **미결정 사항:** 임의로 정하지 않는다. 관련 작업이 나오면 해당 항목을 알려 주고 묻는다
   (`docs/yagu/PRD.md` 9장, klb TECH_SPEC의 [결정 필요]·[검증] 항목).
9. **비용:** 베타까지 무료 플랜만 사용한다.
10. **GitHub Actions:** 스케줄을 바꾸면 월 실행 시간 영향을 함께 적는다 (klb TECH_SPEC 11장. 공개 저장소는 표준 러너 시간 제한 없음).
11. **의존성:** 새 라이브러리는 꼭 필요할 때만 추가하고 이유를 적는다. 버전 고정은 서비스의 `requirements.txt`에서 한다.
12. **Git:** 커밋·push는 사용자가 요청할 때만 한다. `.env`는 절대 커밋하지 않는다. 파일 이동은 `git mv`로 이력을 유지한다.

## 명령어 (Windows PowerShell, 저장소 최상위, 가상환경 `.venv`)

```powershell
.\.venv\Scripts\Activate.ps1                                          # 가상환경 켜기
pip install -r apps/yagu/batch/requirements.txt -e packages/newscore  # 처음 한 번 (newscore는 편집 가능 모드)

# 테스트
pytest -q                          # 전체 (newscore + 야구한줄 + klb)
pytest packages/newscore           # newscore만
python tools/compare_collect.py    # newscore 변경 후: 리팩터링 전(before-monorepo)과 야구한줄 수집 결과 비교 (DB 읽기만)

# 야구한줄 수집 (dry-run, DB 쓰기 없음) — apps/yagu/batch에서 실행
cd apps\yagu\batch
python -m collector run --dry-run
cd ..\..\..

# 야구한줄 웹 (로컬 전용, YAGU_WEB_DATABASE_URL 사용) — apps/yagu/web에서 실행
cd apps\yagu\web
npm install        # 처음 한 번
npm run dev        # http://localhost:3000
npm run build      # 타입 검사 + 빌드 확인
cd ..\..\..

# 코리안리거 수집 (dry-run, DB 쓰기 없음, KLB_DATABASE_URL 사용) — apps/klb/batch에서 실행
cd apps\klb\batch
python -m klb collect --dry-run
python -m klb retention --dry-run   # 보관 대상 건수만 (자동 실행은 12/12 판정 뒤 붙인다, apps/klb/README.md)
cd ..\..\..

# 코리안리거 스키마·시드·역할: db/klb/migrations/ 파일을 Supabase SQL Editor에서 번호 순서대로 실행한다
# (스키마·시드의 원본은 docs/klb/schema.sql, docs/klb/seed.sql. 바꾸면 새 번호 마이그레이션도 만든다)
```

## 작업을 마칠 때

- 무엇을 바꿨는지, 테스트 결과, 내가 직접 확인할 것(명령 포함)을 짧게 정리한다.
- 결정이 바뀌었으면 해당 문서(PRD·TECH_SPEC·이 파일)도 같이 고친다.
