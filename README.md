# 스포츠 뉴스 모노레포 (야구한줄 · 코리안리거 브리핑)

1인 운영 스포츠 뉴스 사이트 두 개와 공통 수집 모듈을 한 저장소에서 관리한다.

| 서비스 | 내용 | 상태 |
| --- | --- | --- |
| **야구한줄** (`apps/yagu`) | KBO 뉴스를 언론사 RSS로 모아 같은 사건 기사를 '사건 카드'로 묶고 한 줄 요약을 붙인다 | 1단계(수집 기반) 운영 중 |
| **코리안리거 브리핑** (`apps/klb`) | 해외파 한국 선수에 대한 외신을 선수별로 묶어 한국어 한 줄로 요약한다 | 기획·설계 완료, 코드 없음 |
| **newscore** (`packages/newscore`) | 두 서비스가 함께 쓰는 수집·정규화·적재·배치 기록 모듈 | 0단계에서 추출 |

- 야구한줄 문서: [기획](docs/yagu/PRD.md) · [기술 설계](docs/yagu/TECH_SPEC.md)
- 코리안리거 브리핑 문서: [기획](docs/klb/PRD.md) · [기술 설계](docs/klb/TECH_SPEC.md)
- 공통 모듈 계약: [docs/newscore-contract.md](docs/newscore-contract.md)
- 작업 규칙: [CLAUDE.md](CLAUDE.md) (공통), [apps/yagu/CLAUDE.md](apps/yagu/CLAUDE.md) (야구한줄)

## 폴더 구조

| 경로 | 내용 |
| --- | --- |
| `packages/newscore/` | 공통 Python 패키지 — 피드 받기(조건부 요청), 파싱, URL 정규화·해시, article 적재, batch_run 기록, 알림, 공통 수집 루프 |
| `apps/yagu/batch/` | 야구한줄 수집 배치 — `collector/`(명령·정책·야구 필터), `config/`(필터·URL 규칙), `tests/` |
| `apps/klb/` | 코리안리거 브리핑 (README만) |
| `db/yagu/migrations/` | 야구한줄 DB 마이그레이션 (번호 순서대로 적용, 001~006 적용됨) |
| `db/klb/migrations/` | 코리안리거 브리핑 마이그레이션 (비어 있음) |
| `docs/` | 공통 문서, `docs/yagu/`·`docs/klb/` 서비스별 기획·설계 |
| `tools/` | 점검 스크립트 (`compare_collect.py`: 리팩터링 전후 수집 결과 비교) |
| `.github/workflows/` | GitHub Actions 수집 스케줄 |

```
packages/newscore ◀── apps/yagu/batch (classify·규칙·200자·KST를 넘김)
                  ◀── apps/klb/batch  (예정)
```

## 로컬 준비 (Windows PowerShell, 저장소 최상위)

```powershell
py -3.12 -m venv .venv                                                # 가상환경 만들기 (처음 한 번)
.\.venv\Scripts\Activate.ps1                                          # 가상환경 켜기
pip install -r apps/yagu/batch/requirements.txt -e packages/newscore  # 패키지 설치 (newscore는 편집 가능 모드)
Copy-Item .env.example .env                                           # .env 만든 뒤 DATABASE_URL 채우기
```

- `.env`는 저장소 **최상위**에 둔다 (Git에 올라가지 않는다).
- `-e`(편집 가능 모드)라서 `packages/newscore`를 고치면 다시 설치하지 않아도 바로 반영된다.

## 주요 명령

```powershell
# 테스트 (최상위에서)
pytest -q                          # 전체: newscore + 야구한줄
pytest packages/newscore           # newscore만
python tools/compare_collect.py    # 리팩터링 전(before-monorepo)과 야구한줄 수집 결과 비교 (DB는 읽기만)

# 야구한줄 수집기 (apps/yagu/batch에서)
cd apps\yagu\batch
python -m collector inspect <피드URL> [--filter]   # DB 없이 피드 하나 점검
python -m collector run --dry-run                 # DB에 쓰지 않고 수집 결과만 출력
python -m collector run                           # 실제 수집
```

## DB 마이그레이션

Supabase 대시보드 > SQL Editor에서 `db/<서비스>/migrations/` 파일을 번호 순서대로 실행한다.
이미 적용한 파일은 고치지 않고, 바꿀 내용은 새 번호 파일로 만든다.

## 자동 수집 (GitHub Actions)

`.github/workflows/collect.yml`이 15분마다(매시 7·22·37·52분, UTC 기준) 야구한줄 수집을 실행한다.

**실행 요청은 Supabase가 한다** (`db/yagu/migrations/006`, 2026-12-04부터).
GitHub schedule이 거의 실행되지 않아서, DB의 예약 작업 `yagu-collect-dispatch`(pg_cron)가
같은 시각에 GitHub API로 `main`의 collect 워크플로를 실행시킨다(`pg_net`, workflow_dispatch).
워크플로의 schedule은 백업으로 남겨 두었다.

- 저장소 Settings > Secrets and variables > Actions에 `DATABASE_URL`을 등록해야 한다 (Session pooler 주소, 비밀번호 특수문자는 URL 인코딩).
- GitHub 토큰: Fine-grained personal access token, 저장소 `yagu1line`만, 권한 Actions: Read and write만.
  Supabase Vault에 `github_dispatch_token` 이름으로 저장한다 (코드·Git에 넣지 않는다). 만료되면 수집이 멈추므로 만료 전에 교체한다.
- 확인 (SQL Editor, 조회만):
  ```sql
  select status, start_time from cron.job_run_details order by start_time desc limit 5;   -- 예약 작업 실행
  select status_code, created from net._http_response order by created desc limit 5;     -- 204 = 정상
  ```
  401 = 토큰 값이 틀림, 403 = 토큰 권한(Actions 쓰기) 또는 저장소 선택 문제, 404 = 주소·워크플로 경로 문제.
- 토큰 교체: `select vault.update_secret((select id from vault.secrets where name = 'github_dispatch_token'), '<새 토큰>');`
- 중지: `select cron.unschedule('yagu-collect-dispatch');`
- Actions 탭 > collect > Run workflow로 수동 실행할 수 있다 (dry_run, feed_id 선택 가능).
- 연속 3회 실패한 피드가 있으면 실행이 실패로 표시되고 GitHub가 메일로 알려 준다.
- 실행 요청은 `main`의 워크플로를 쓴다. 60일 동안 커밋이 없으면 schedule은 꺼지지만 Supabase 요청은 계속 동작한다.

## 새 서비스 추가 방법

코리안리거 브리핑(`klb`)을 예로 든다. 자세한 규칙은 [CLAUDE.md](CLAUDE.md)와 [docs/newscore-contract.md](docs/newscore-contract.md).

1. **DB 스키마:** 서비스 전용 스키마(예: `klb`)를 쓰고, `db/<서비스>/migrations/001_…sql`부터 번호 순서로 만든다.
   newscore 계약 컬럼(source·feed·article·batch_run의 공통 컬럼)은 이름·타입을 계약 문서와 맞춘다.
2. **폴더:** `apps/<서비스>/batch/`를 만든다. 야구한줄(`apps/yagu/batch`)과 같은 구조를 따른다.
   ```
   apps/<서비스>/batch/
   ├─ <패키지>/policy.py   서비스 값과 classify
   ├─ <패키지>/run.py      설정 확인·DB 접속·run_collect 호출·종료 코드
   ├─ config/              URL 규칙 등 자주 바뀌는 값
   ├─ tests/
   └─ requirements.txt     고정 버전 + newscore가 쓰는 라이브러리
   ```
3. **정책 정하기 (`policy.py`):** newscore에 기본값이 없는 값을 정한다 — description 저장 길이, 시간대 없는 pubDate의 기준 시간대,
   URL 정규화 규칙(예: TECH_SPEC 6장), 연속 실패 알림 횟수, 수집 간격 여유. 저작권·미결정 사항은 사용자에게 확인한다.
4. **classify 작성:** `classify(item) -> 'keep' | 'candidate' | 'exclude'`. 서비스 전용 feed 컬럼이 필요하면
   `CollectOptions(feed_extra_columns=(...))`로 읽어 `item.feed_attrs`에서 쓴다.
5. **실행:**
   ```python
   from newscore import pipeline, store
   conn = store.connect(database_url, application_name="<서비스>-collector")
   with conn:
       result = pipeline.run_collect(conn, "<스키마>", policy.classify, options=pipeline.CollectOptions(...))
   sys.exit(result.exit_code)
   ```
6. **테스트·설정:** 최상위 `pyproject.toml`의 `testpaths`·`pythonpath`에 새 폴더를 추가한다. 테스트 파일 이름이 다른 폴더와 겹치지 않게 한다.
7. **환경 변수·Secrets:** 이름은 `docs/klb/TECH_SPEC.md` 13장을 따른다 (예: `KLB_DATABASE_URL`). `.env.example`에 빈 값으로 추가한다.
8. **워크플로:** 설치는 `pip install -r apps/<서비스>/batch/requirements.txt -e packages/newscore`,
   실행 단계에 `working-directory: apps/<서비스>/batch`. 스케줄을 추가·변경하면 월 실행 시간 영향을 함께 적는다.
9. **웹(Vercel):** `apps/<서비스>/web/`에 만들고, Vercel 프로젝트의 Root Directory를 그 폴더로 지정한다.

## 원칙

- 기사 본문은 수집·저장하지 않는다 (제목, 링크, 발행 시각, 서비스가 정한 길이의 RSS description만 처리용으로 저장. 야구한줄 200자).
- 비밀값은 `.env`(로컬)와 GitHub Secrets(배치)에만 둔다.
