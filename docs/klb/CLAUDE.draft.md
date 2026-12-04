# CLAUDE.md

1인 개발자가 운영하는 스포츠 뉴스 사이트 두 개의 모노레포다.

- **야구한줄** (`apps/yagu`): KBO 뉴스를 사건별로 묶어 요약. 1단계(수집 배치·스키마) 완료, 운영 중.
- **코리안리거 브리핑** (`apps/klb`): 해외파 한국 선수에 대한 외신을 선수별로 묶어 한국어 한 줄로 요약.
- 두 서비스는 별도 사이트이고, 수집·정규화·적재·배치 기록·LLM 호출은 `packages/newscore`를 함께 쓴다.

## 작업 전에 읽을 문서

| 문서 | 언제 읽나 |
| --- | --- |
| `docs/klb/PRD.md` | 기능·화면·범위를 정할 때 |
| `docs/klb/TECH_SPEC.md` | 구현 규칙(매칭, 묶기, 요약, 스케줄, 권한)이 필요할 때 |
| `docs/klb/schema.sql` | klb 테이블을 만들거나 바꿀 때 (최종 스키마의 원본) |
| `docs/klb/seed.sql` | 초기 데이터를 넣거나 시드 선수를 바꿀 때 |
| `docs/newscore-contract.md` | newscore가 읽고 쓰는 컬럼을 바꿀 때 (TECH_SPEC 3-3) |

문서와 코드가 다르면 임의로 맞추지 말고 나에게 먼저 알려라.

## 현재 단계

- 0단계: 모노레포 전환 + newscore 추출 (야구한줄 동작은 그대로)
- 다음: 코리안리거 1단계 (수집·선수 매칭·후보 발견)
- 단계별 완료 기준은 TECH_SPEC 14장을 따른다.

## 폴더

```
packages/newscore/   공통 Python 패키지 (서비스 로직을 넣지 않는다)
apps/yagu/           야구한줄 batch/ web/
apps/klb/            코리안리거 브리핑 batch/ web/
db/yagu/, db/klb/    서비스별 마이그레이션
docs/                공통 문서 (newscore-contract.md 등)
docs/klb/            코리안리거 브리핑 기획·설계 문서
tools/               일회성 스크립트 (비교, 시드 생성 등)
```

## 반드시 지킬 것

1. **계획 먼저:** 파일을 여러 개 고치는 작업은 먼저 계획(바뀌는 파일, 이유, 확인 방법)을 보여주고 승인을 받는다.
2. **운영 DB 보호:** DROP, TRUNCATE, DELETE, 컬럼 삭제·이름 변경을 직접 실행하지 않는다. 스키마 변경은 `db/<서비스>/migrations/`에 SQL 파일로만 만든다.
3. **스키마 분리:** 코리안리거 객체는 `klb` 스키마에만 만든다. 야구한줄 스키마를 건드리지 않는다.
4. **공통 모듈 경계:** newscore에는 "기사를 가져와 저장하는 일"만 둔다. "우리 기사인가" 판단은 서비스가 `classify`로 주입한다. 계약 컬럼을 바꾸면 두 서비스 스키마와 계약 문서를 함께 고친다.
5. **저작권:** 기사 본문을 저장·표시하지 않는다. 요약은 원문 번역이 아니라 사실만 새로 쓴다. `rss_desc`는 처리용이며 화면에 내보내지 않는다.
6. **시간:** DB는 timestamptz(UTC)로 저장하고, 화면과 일자별 페이지는 KST다. event_date 규칙은 TECH_SPEC 7-2를 따른다.
7. **비밀값:** 키와 접속 문자열은 코드·로그·커밋에 넣지 않는다. 환경변수 이름은 TECH_SPEC 13장을 따른다.
8. **파일 이동:** `git mv`로 이력을 유지한다.
9. **의존성:** 새 라이브러리는 꼭 필요할 때만 추가하고 이유를 적는다.
10. **GitHub Actions:** 스케줄을 바꾸면 월 실행 시간 영향을 함께 적는다 (TECH_SPEC 11장).

## 명령어

0단계에서 실제 값으로 채운다.

```bash
# 테스트
pytest packages/newscore

# 야구한줄 수집 (dry-run, DB 쓰기 없음)
# TODO

# 코리안리거 스키마·시드 적용 (로컬 DB)
# psql "$KLB_DATABASE_URL" -f docs/klb/schema.sql && psql "$KLB_DATABASE_URL" -f docs/klb/seed.sql
```

## 작업을 마칠 때

- 무엇을 바꿨는지, 테스트 결과, 내가 직접 확인할 것을 짧게 정리한다.
- 결정이 바뀌었으면 해당 문서(PRD·TECH_SPEC)도 같이 고친다.
